"""Authenticated HTTP contracts for approved attendance phones."""
from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from .attendance import AttendanceScanSerializer
from .device_models import AttendanceDevice, DevicePolicy
from .device_security import public_key
from . import device_service as service
from .permissions import BillingAccessPermission
from .tenancy import organization_for


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict):
            raise ValidationError({'detail': 'Supply a JSON object.'})
        unknown = set(data) - set(self.fields)
        if unknown:
            raise ValidationError({key: 'Unexpected field.' for key in sorted(unknown)})
        return super().to_internal_value(data)


class RegistrationChallengeSerializer(StrictSerializer):
    public_key = serializers.CharField(max_length=256, trim_whitespace=False)
    label = serializers.CharField(max_length=100)

    def validate_public_key(self, value):
        public_key(value)
        return value


class ProofSerializer(StrictSerializer):
    challenge_id = serializers.UUIDField()
    signature = serializers.CharField(max_length=128, trim_whitespace=False)


class ReviewSerializer(StrictSerializer):
    decision = serializers.ChoiceField(choices=['approve', 'reject', 'revoke'])
    reason = serializers.CharField(max_length=500)
    verified_in_person = serializers.BooleanField(required=False, default=False)


class PolicySerializer(StrictSerializer):
    required = serializers.BooleanField()
    reason = serializers.CharField(max_length=500)


class DeviceScanSerializer(StrictSerializer, AttendanceScanSerializer):
    device_id = serializers.UUIDField()


def validated(kind, request):
    serializer = kind(data=request.data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def device_data(device):
    return {'id': str(device.pk), 'employee_id': device.employee_id,
            'employee_name': device.employee.get_full_name().strip() or device.employee.username,
            'label': device.label, 'fingerprint': device.fingerprint, 'status': device.status,
            'created_at': device.created_at.isoformat(), 'reviewed_at': device.reviewed_at.isoformat() if device.reviewed_at else None,
            'review_reason': device.review_reason}


def challenge_data(challenge):
    return {'id': str(challenge.pk), 'message': challenge.message, 'expires_at': challenge.expires_at.isoformat()}


class DevicePolicyView(APIView):
    permission_classes = [BillingAccessPermission]

    def get(self, request):
        org = organization_for(request)
        service.require_actor(request, org)
        return Response(service.readiness(org, request.user))

    @transaction.atomic
    def patch(self, request):
        data = validated(PolicySerializer, request)
        org, _ = service.locked_context(request)
        service.require_manager(request, org, admin_only=True)
        ready = service.readiness(org, request.user)
        if data['required'] and (ready['missing_employees'] or not ready['independent_approver_available']):
            from .attendance import AttendanceConflict
            raise AttendanceConflict('Approve a phone for every active payroll employee and appoint independent approvers before enabling.')
        policy, _ = DevicePolicy.objects.get_or_create(organization=org)
        policy.required = data['required']
        policy.save(update_fields=['required'])
        service.audit(org, request.user, 'policy_enabled' if policy.required else 'policy_disabled', data['reason'])
        return Response(service.readiness(org, request.user))


class RegistrationChallengeView(APIView):
    permission_classes = [BillingAccessPermission]

    @transaction.atomic
    def post(self, request):
        data = validated(RegistrationChallengeSerializer, request)
        org, user = service.locked_context(request)
        service.eligible(user, org)
        _, fingerprint = public_key(data['public_key'])
        service.key_available(org, user, fingerprint)
        challenge = service.new_challenge(org, user, 'registration', dict(data))
        return Response(challenge_data(challenge), status=201)


class DevicesView(APIView):
    permission_classes = [BillingAccessPermission]

    def get(self, request):
        org = organization_for(request)
        service.require_actor(request, org)
        rows = AttendanceDevice.objects.filter(organization=org).select_related('employee').order_by('-created_at', '-pk')
        employee_id = request.query_params.get('employee_id')
        if employee_id is not None:
            try:
                employee_id = int(employee_id)
                if employee_id < 1:
                    raise ValueError
            except (ValueError, TypeError):
                raise ValidationError({'employee_id': 'Supply a positive numeric User ID.'})
            rows = rows.filter(employee_id=employee_id)
        from .organization_access import has_role
        if has_role(request.user, org, 'ADMIN', 'HR'):
            from .attendance_service import can_manage
            allowed = [row.pk for row in rows if can_manage(request.user, org, row.employee)]
            rows = rows.filter(pk__in=allowed)
        else:
            if employee_id is not None and employee_id != request.user.pk:
                raise PermissionDenied('You can only view your own attendance phones.')
            rows = rows.filter(employee=request.user)
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response([device_data(device) for device in page])

    @transaction.atomic
    def post(self, request):
        data = validated(ProofSerializer, request)
        org, user = service.locked_context(request)
        return Response(device_data(service.register_device(org, user, data['challenge_id'], data['signature'])), status=201)


class DeviceReviewView(APIView):
    permission_classes = [BillingAccessPermission]

    @transaction.atomic
    def post(self, request, pk):
        data = validated(ReviewSerializer, request)
        org = organization_for(request)
        service.require_manager(request, org)
        target = AttendanceDevice.objects.filter(pk=pk, organization=org).values_list('employee_id', flat=True).first()
        if target is None:
            raise PermissionDenied('This phone is unavailable in this organization.')
        org, user = service.locked_context(request, target)
        return Response(device_data(service.review_device(request, org, user, pk, data)))


class DeviceChallengeView(APIView):
    permission_classes = [BillingAccessPermission]

    @transaction.atomic
    def post(self, request):
        data = validated(DeviceScanSerializer, request)
        org, user = service.locked_context(request)
        service.eligible(user, org)
        device = service.active_device(org, user, data.pop('device_id'))
        # Store a serializer-normalized JSON payload. QR stays in its public wire form.
        payload = {**data, 'code': data['code'], 'request_id': str(data['request_id']),
                   'measured_at': data['measured_at'].isoformat()}
        if 'exception_id' in payload: payload['exception_id'] = str(payload['exception_id'])
        service.valid_site(org, payload, user)
        if service.used_request(org, user, data['request_id']):
            from .attendance import AttendanceConflict
            raise AttendanceConflict('This request UUID is already used. Start a new attendance scan.')
        return Response(challenge_data(service.new_challenge(org, user, 'attendance', payload, device)), status=201)


class DeviceSubmitView(APIView):
    permission_classes = [BillingAccessPermission]

    @transaction.atomic
    def post(self, request):
        data = validated(ProofSerializer, request)
        org, user = service.locked_context(request)
        return Response(service.submit_attendance(org, user, data['challenge_id'], data['signature']), status=201)
