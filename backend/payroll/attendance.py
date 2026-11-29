from datetime import datetime, time, timedelta
from io import BytesIO
from math import asin, cos, isfinite, radians, sin, sqrt
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing, String
from reportlab.graphics import renderPDF
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination
from rest_framework.views import APIView

from .documents import PDFRenderer
from .models import AttendanceShift, EmployeeProfile, WorkSite
from .permissions import BillingAccessPermission
from .tenancy import organization_for


def verify_coordinates(latitude, longitude):
    if latitude is None or longitude is None or not (isfinite(latitude) and isfinite(longitude) and -90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValidationError({'detail': 'Invalid location coordinates.'})


class WorkSiteSerializer(serializers.ModelSerializer):
    radius_metres = serializers.IntegerField(min_value=10, max_value=5000)

    class Meta:
        model = WorkSite
        fields = ('id', 'name', 'latitude', 'longitude', 'radius_metres', 'time_zone', 'active')

    def validate(self, attrs):
        site = self.instance
        verify_coordinates(attrs.get('latitude', getattr(site, 'latitude', None)),
                           attrs.get('longitude', getattr(site, 'longitude', None)))
        return attrs

    def validate_time_zone(self, value):
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError):
            raise serializers.ValidationError('Enter a valid IANA time zone.')
        return value


class WorkSiteViewSet(viewsets.ModelViewSet):
    permission_classes = [BillingAccessPermission]
    serializer_class = WorkSiteSerializer
    http_method_names = ['get', 'post', 'patch', 'head', 'options']

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        from .organization_access import has_role
        org = organization_for(request)
        if self.action == 'choices' and request.method == 'GET':
            return
        if not has_role(request.user, org, 'ADMIN'):
            raise PermissionDenied('Only administrators can manage work sites.')

    def get_queryset(self):
        return WorkSite.objects.filter(organization=organization_for(self.request)).order_by('name')

    def perform_create(self, serializer):
        serializer.save(organization=organization_for(self.request))

    @action(detail=False, methods=['get'])
    def choices(self, request):
        # Employees need named choices for independently reviewed missed scans.
        # Keep QR generation, coordinates and all administration behind ADMIN.
        rows = self.get_queryset().filter(active=True).values('id', 'name')
        page = self.paginate_queryset(rows)
        if page is not None:
            return self.get_paginated_response(list(page))
        return Response({'count': rows.count(), 'next': None, 'previous': None, 'results': list(rows)})

    @action(detail=True, methods=['post'], url_path='rotate-qr')
    @transaction.atomic
    def rotate_qr(self, request, pk=None):
        org = organization_for(request)
        type(org).objects.select_for_update().get(pk=org.pk)
        site = self.get_queryset().select_for_update().get(pk=self.get_object().pk)
        site.qr_token = uuid4()
        site.save(update_fields=['qr_token'])
        from .organization_access import record_audit
        record_audit(org, request.user, 'attendance.qr_rotated', 'work_site', site.pk, after={'id': site.pk}, reason='Administrator rotated attendance QR.')
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['get'], url_path='code')
    def current_code(self, request, pk=None):
        from .attendance_service import signed_code
        return Response(signed_code(self.get_object()))

    @action(detail=True, methods=['get'], url_path='qr', renderer_classes=[JSONRenderer, PDFRenderer])
    def printable_qr(self, request, pk=None):
        site = self.get_object()
        drawing = Drawing(420, 390)
        drawing.add(String(210, 354, 'Payroll attendance', fontSize=24, textAnchor='middle'))
        drawing.add(String(210, 323, site.name, fontSize=16, textAnchor='middle'))
        from .attendance_service import signed_code
        qr = signed_code(site)
        drawing.add(String(210, 18, 'Expires ' + qr['expires_at'], fontSize=8, textAnchor='middle'))
        drawing.add(QrCodeWidget(qr['code'], x=90, y=65, barWidth=240, barHeight=240))
        drawing.add(String(210, 37, 'Scan with the payroll app to check in or out.', textAnchor='middle'))
        buffer = BytesIO()
        renderPDF.drawToFile(drawing, buffer)
        response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
        response['Cache-Control'] = 'private, no-store'
        response['Content-Disposition'] = f'attachment; filename="work-site-{site.pk}-qr.pdf"'
        return response


class AttendanceScanSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=1000)
    action = serializers.ChoiceField(choices=['in', 'out'])
    latitude = serializers.FloatField(required=False, allow_null=True)
    longitude = serializers.FloatField(required=False, allow_null=True)
    accuracy = serializers.FloatField(required=False, allow_null=True)
    measured_at = serializers.DateTimeField(required=False, allow_null=True)
    request_id = serializers.UUIDField()

    remarks = serializers.CharField(max_length=2000, required=False, allow_blank=True, default='')
    outside_reason = serializers.CharField(max_length=2000, required=False, allow_blank=True, default='')
    exception_id = serializers.UUIDField(required=False)

    def validate(self, attrs):
        from .attendance_service import location_error
        for key in ('latitude','longitude','accuracy','measured_at'):
            if attrs.get(key) is None:
                location_error('GPS is unavailable. Retry or request an independently reviewed correction.')
        verify_coordinates(attrs['latitude'], attrs['longitude'])
        return attrs

    def validate_code(self, value):
        if not value.startswith('payroll-site:'):
            raise serializers.ValidationError('Scan an authorized payroll QR code.')
        return value


class AttendanceConflict(APIException):
    status_code = 409


def event(shift, action):
    site = shift.check_in_site if action == 'in' else shift.check_out_site
    time = shift.check_in_at if action == 'in' else shift.check_out_at
    return {'shift_id': shift.pk, 'action': action, 'site': site.name, 'recorded_at': time.isoformat(), 'time_zone': site.time_zone}


def verify_location(data, site, now, user=None):
    from .attendance_service import verify_location as validate
    return validate(data, site, now, user)


class AttendanceView(APIView):
    permission_classes = [BillingAccessPermission]

    def get(self, request):
        organization = organization_for(request)
        shifts = AttendanceShift.objects.filter(organization=organization, employee=request.user)
        latest = shifts.select_related('check_in_site', 'check_out_site').order_by('-check_in_at', '-pk').first()
        checked_in = latest is not None and latest.check_out_at is None
        response = {
            'checked_in': checked_in,
            'last_event': event(latest, 'in' if checked_in else 'out') if latest else None,
        }

        paginator = PageNumberPagination()
        from .organization_access import has_role
        if has_role(request.user, organization, 'ADMIN', 'HR', 'DEPARTMENT_MANAGER'):
            target_date_raw = request.query_params.get('date')
            try:
                target_date = parse_date(target_date_raw) if target_date_raw else timezone.localdate(timezone=ZoneInfo('Africa/Nairobi'))
            except ValueError:
                target_date = None
            if target_date is None:
                raise ValidationError({'date': 'Enter a valid date in YYYY-MM-DD format.'})

            day_start = datetime.combine(target_date, time.min, tzinfo=ZoneInfo('Africa/Nairobi'))
            day_end = day_start + timedelta(days=1)
            employees = EmployeeProfile.objects.filter(
                user__is_active=True,
                department__organization=organization,
            ).select_related('user', 'department').order_by(
                'user__last_name', 'user__first_name', 'user_id',
            )
            search = request.query_params.get('search', '').strip()
            if search:
                employees = employees.filter(Q(user__first_name__icontains=search) |
                    Q(user__last_name__icontains=search) | Q(user__username__icontains=search) |
                    Q(employee_id__icontains=search) | Q(department__name__icontains=search))
            from .attendance_service import can_manage
            employees = [profile for profile in employees if can_manage(request.user, organization, profile.user)]
            page = paginator.paginate_queryset(employees, request, view=self)
            employee_ids = [profile.user_id for profile in page]
            page_shifts = AttendanceShift.objects.filter(
                organization=organization,
                employee_id__in=employee_ids,
                check_in_at__lt=day_end,
            ).filter(
                Q(check_out_at__isnull=True) | Q(check_out_at__gte=day_start),
            ).select_related('check_in_site', 'check_out_site').order_by('employee_id', '-check_in_at', '-pk')
            shift_by_employee = {}
            for shift in page_shifts:
                shift_by_employee.setdefault(shift.employee_id, shift)

            roster = []
            for profile in page:
                shift = shift_by_employee.get(profile.user_id)
                user = profile.user
                status_value = 'NOT_RECORDED' if shift is None else (
                    'CHECKED_IN' if shift.check_out_at is None else 'CHECKED_OUT'
                )
                roster.append({
                    'employee_id': profile.employee_id,
                    'employee_name': user.get_full_name().strip() or user.username,
                    'department_name': profile.department.name,
                    'status': status_value,
                    'check_in_at': timezone.localtime(shift.check_in_at, ZoneInfo('Africa/Nairobi')).isoformat()
                        if shift else None,
                    'check_in_site': shift.check_in_site.name if shift else None,
                    'check_out_at': timezone.localtime(shift.check_out_at, ZoneInfo('Africa/Nairobi')).isoformat()
                        if shift and shift.check_out_at else None,
                    'check_out_site': shift.check_out_site.name if shift and shift.check_out_site else None,
                })
            response['date'] = target_date.isoformat()
            response['roster'] = paginator.get_paginated_response(roster).data
        else:
            history = shifts.select_related('check_in_site', 'check_out_site').order_by('-check_in_at', '-pk')
            page = paginator.paginate_queryset(history, request, view=self)
            response['history'] = paginator.get_paginated_response([
                {
                    'id': shift.pk,
                    'check_in_at': timezone.localtime(shift.check_in_at, ZoneInfo('Africa/Nairobi')).isoformat(),
                    'check_in_site': shift.check_in_site.name,
                    'check_out_at': timezone.localtime(shift.check_out_at, ZoneInfo('Africa/Nairobi')).isoformat()
                        if shift.check_out_at else None,
                    'check_out_site': shift.check_out_site.name if shift.check_out_site else None,
                }
                for shift in page
            ]).data
        return Response(response)

    @transaction.atomic
    def post(self, request):
        serializer = AttendanceScanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        organization = organization_for(request)
        # Lock organisation before employee, matching policy/revocation operations.
        type(organization).objects.select_for_update().get(pk=organization.pk)
        user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
        from .device_models import DevicePolicy
        if DevicePolicy.objects.filter(organization=organization, required=True).exists():
            raise PermissionDenied('Use an approved attendance phone and the updated app to record attendance.')
        shifts = AttendanceShift.objects.filter(organization=organization, employee=user)
        action = data['action']
        request_field = 'check_in_request' if action == 'in' else 'check_out_request'
        previous = shifts.filter(**{request_field: data['request_id']}).first()
        if previous:
            return Response(event(previous, action), status=status.HTTP_201_CREATED)

        from .attendance_service import resolve_site
        site = resolve_site(organization, data['code'])
        now = timezone.now()
        verify_location(data, site, now, user)
        shift = record_attendance(organization, user, site, action, data['request_id'], now)
        from .attendance_service import save_evidence
        save_evidence(shift, site, user, data, now)
        return Response(event(shift, action), status=status.HTTP_201_CREATED)


def record_attendance(organization, user, site, action, request_id, now):
    """Caller holds the employee lock and an atomic transaction."""
    shifts = AttendanceShift.objects.filter(organization=organization, employee=user)
    request_field = 'check_in_request' if action == 'in' else 'check_out_request'
    previous = shifts.filter(**{request_field: request_id}).first()
    if previous:
        return previous
    open_shift = shifts.filter(check_out_at__isnull=True).first()
    if action == 'in':
        if open_shift:
            raise AttendanceConflict('You are already checked in.')
        return shifts.create(organization=organization, employee=user, check_in_site=site,
                             check_in_at=now, check_in_request=request_id)
    if not open_shift:
        raise AttendanceConflict('Check in before checking out.')
    open_shift.check_out_site = site
    open_shift.check_out_at = now
    open_shift.check_out_request = request_id
    open_shift.save(update_fields=['check_out_site', 'check_out_at', 'check_out_request'])
    return open_shift
