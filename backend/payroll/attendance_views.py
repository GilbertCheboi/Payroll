"""Own and scoped manager attendance reads and independent review HTTP API."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError, NotFound
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView
from .models import AttendanceShift, EmployeeProfile, LeaveRequest
from .attendance_models import AttendanceReview
from .organization_access import has_role, roles_for
from .organization_models import OrganizationMembership
from .attendance_service import (
    can_manage,
    policy_for,
    create_review,
    decide_review,
    late_arrival,
)
from .device_views import StrictSerializer, validated
from .device_service import locked_context
from .permissions import BillingAccessPermission
from .tenancy import organization_for


def event_data(item):
    if not item:
        return None
    return {
        key: getattr(item, key)
        for key in (
            "id",
            "action",
            "latitude",
            "longitude",
            "accuracy",
            "inside_workplace",
            "employee_name",
            "department_name",
            "department_id_snapshot",
            "branch_name",
            "branch_id_snapshot",
            "remarks",
            "outside_reason",
            "location_label",
            "landmark",
            "area",
            "geocode_status",
            "provider",
            "attribution",
            "approximate",
            "qr_version",
        )
    } | {
        "recorded_at": item.recorded_at.isoformat(),
        "measured_at": item.measured_at.isoformat() if item.measured_at else None,
        "external_map_url": (
            f"https://www.google.com/maps/search/?api=1&query={item.latitude},{item.longitude}"
            if item.latitude is not None
            else None
        ),
    }


def review_data(item):
    return {
        key: (
            str(getattr(item, key))
            if key in ("id", "request_id")
            else getattr(item, key)
        )
        for key in (
            "id",
            "employee_id",
            "shift_id",
            "site_id",
            "kind",
            "action",
            "reason",
            "status",
            "request_id",
            "review_reason",
            "reviewed_by_id",
            "before",
            "after",
        )
    } | {
        key: getattr(item, key).isoformat() if getattr(item, key) else None
        for key in (
            "date",
            "proposed_at",
            "created_at",
            "reviewed_at",
            "expires_at",
            "consumed_at",
        )
    }


def shift_data(shift, detail=False):
    events = {e.action: e for e in shift.events.all()}
    result = {
        "id": shift.pk,
        "employee_id": shift.employee_id,
        "employee_name": shift.employee.get_full_name().strip()
        or shift.employee.username,
        "check_in_at": shift.check_in_at.isoformat(),
        "check_out_at": shift.check_out_at.isoformat() if shift.check_out_at else None,
        "check_in_site": shift.check_in_site.name,
        "check_out_site": shift.check_out_site.name if shift.check_out_site else None,
        "status": "checked_out" if shift.check_out_at else "open",
        "total_hours": round(
            max(
                0,
                (
                    (shift.check_out_at or timezone.now()) - shift.check_in_at
                ).total_seconds(),
            )
            / 3600,
            4,
        ),
        "check_in_event": event_data(events.get("in")),
        "check_out_event": event_data(events.get("out")),
    }
    if detail:
        result["reviews"] = [
            review_data(item) for item in shift.reviews.order_by("created_at")
        ]
    return result


def accessible_profiles(request, org):
    profiles = EmployeeProfile.objects.filter(
        department__organization=org, user__is_active=True
    ).select_related("user", "department")
    return [
        p
        for p in profiles
        if roles_for(p.user, org)
        and (p.user_id == request.user.pk or can_manage(request.user, org, p.user))
    ]


def day_range(request, org):
    zone = ZoneInfo(policy_for(org).time_zone)
    raw = request.query_params.get("date")
    try:
        day = parse_date(raw) if raw else timezone.localdate(timezone=zone)
    except ValueError:
        day = None
    if day is None:
        raise ValidationError({"date": "Enter YYYY-MM-DD."})
    start = datetime.combine(day, time.min, tzinfo=zone)
    return day, start, start + timedelta(days=1)


def filtered_profiles(request, org):
    profiles = accessible_profiles(request, org)
    for key in ("employee", "department", "branch"):
        raw = request.query_params.get(key)
        if raw:
            try:
                value = int(raw)
            except ValueError:
                raise ValidationError({key: "Supply a numeric ID."})
            if key == "employee":
                profiles = [p for p in profiles if p.user_id == value]
            elif key == "department":
                profiles = [p for p in profiles if p.department_id == value]
            else:
                ids = OrganizationMembership.objects.filter(
                    organization=org, active=True, branch_id=value
                ).values_list("user_id", flat=True)
                profiles = [p for p in profiles if p.user_id in ids]
    return profiles


class AttendanceFilterChoicesView(APIView):
    permission_classes = [BillingAccessPermission]

    def get(self, request):
        org = organization_for(request)
        profiles = accessible_profiles(request, org)
        departments = {p.department_id: p.department.name for p in profiles}
        memberships = OrganizationMembership.objects.filter(
            organization=org, active=True, user_id__in=[p.user_id for p in profiles],
            branch__organization=org,
        ).select_related('branch')
        branches = {m.branch_id: m.branch.name for m in memberships}
        return Response({
            'employees': sorted([
                {'id': p.user_id, 'name': p.user.get_full_name().strip() or p.user.username}
                for p in profiles
            ], key=lambda row: (row['name'].casefold(), row['id'])),
            'departments': [{'id': key, 'name': name} for key, name in sorted(departments.items(), key=lambda pair: (pair[1].casefold(), pair[0]))],
            'branches': [{'id': key, 'name': name} for key, name in sorted(branches.items(), key=lambda pair: (pair[1].casefold(), pair[0]))],
        })


class AttendanceHistoryView(APIView):
    permission_classes = [BillingAccessPermission]

    def get(self, request, pk=None):
        org = organization_for(request)
        rows = (
            AttendanceShift.objects.filter(organization=org)
            .select_related("employee", "check_in_site", "check_out_site")
            .prefetch_related("events")
        )
        if pk is not None:
            shift = rows.filter(pk=pk).first()
            if not shift or (
                shift.employee_id != request.user.pk
                and not can_manage(request.user, org, shift.employee)
            ):
                raise NotFound()
            return Response(shift_data(shift, True))
        ids = [p.user_id for p in filtered_profiles(request, org)]
        if request.user.pk not in ids and not has_role(
            request.user, org, "ADMIN", "HR", "DEPARTMENT_MANAGER"
        ):
            # The profile-less self-history fallback must obey the same filters.
            employee = request.query_params.get("employee")
            department = request.query_params.get("department")
            branch = request.query_params.get("branch")
            if (
                (not employee or int(employee) == request.user.pk)
                and (
                    not department
                    or EmployeeProfile.objects.filter(
                        user=request.user,
                        department__organization=org,
                        department_id=int(department),
                    ).exists()
                )
                and (
                    not branch
                    or OrganizationMembership.objects.filter(
                        organization=org,
                        user=request.user,
                        active=True,
                        branch_id=int(branch),
                    ).exists()
                )
            ):
                ids.append(request.user.pk)
        rows = rows.filter(employee_id__in=ids).order_by("-check_in_at", "-pk")
        if request.query_params.get("date"):
            _, start, end = day_range(request, org)
            rows = rows.filter(check_in_at__lt=end).filter(
                Q(check_out_at__isnull=True) | Q(check_out_at__gt=start)
            )
        if request.query_params.get("status") in ("open", "checked_out"):
            rows = rows.filter(
                check_out_at__isnull=request.query_params["status"] == "open"
            )
        if request.query_params.get("location") in ("inside", "outside"):
            rows = rows.filter(
                events__inside_workplace=request.query_params["location"] == "inside"
            ).distinct()
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response([shift_data(s) for s in page])


class AttendanceDashboardView(APIView):
    permission_classes = [BillingAccessPermission]

    def get(self, request):
        org = organization_for(request)
        day, start, end = day_range(request, org)
        policy = policy_for(org)
        profiles = filtered_profiles(request, org)
        rows = []
        for p in profiles:
            shifts = list(
                AttendanceShift.objects.filter(
                    organization=org, employee=p.user, check_in_at__lt=end
                )
                .filter(Q(check_out_at__isnull=True) | Q(check_out_at__gt=start))
                .prefetch_related("events")
                .order_by("check_in_at")
            )
            leave = LeaveRequest.objects.filter(
                organization=org,
                employee_profile=p,
                status="APPROVED",
                start_date__lte=day,
                end_date__gte=day,
            ).exists()
            absence = AttendanceReview.objects.filter(
                organization=org,
                employee=p.user,
                kind="absence",
                status="approved",
                date=day,
            ).exists()
            late = late_arrival(shifts[0] if shifts else None, start, policy)
            outside = any(
                e.inside_workplace is False for s in shifts for e in s.events.all()
            )
            inside = any(
                e.inside_workplace is True for s in shifts for e in s.events.all()
            )
            status = (
                "open"
                if any(s.check_out_at is None for s in shifts)
                else (
                    "checked_out"
                    if shifts
                    else (
                        "on_leave"
                        if leave
                        else "confirmed_absent" if absence else "not_recorded"
                    )
                )
            )
            rows.append(
                {
                    "employee_id": p.user_id,
                    "employee_reference": p.employee_id,
                    "employee_name": p.user.get_full_name().strip() or p.user.username,
                    "department_id": p.department_id,
                    "department_name": p.department.name,
                    "status": status,
                    "late": bool(late),
                    "outside": outside,
                    "inside": inside,
                    "location_status": (
                        "mixed"
                        if inside and outside
                        else "inside" if inside else "outside" if outside else "unknown"
                    ),
                    "on_leave": leave,
                    "total_hours": round(
                        sum(
                            max(
                                0,
                                (
                                    min(s.check_out_at or timezone.now(), end)
                                    - max(s.check_in_at, start)
                                ).total_seconds(),
                            )
                            / 3600
                            for s in shifts
                        ),
                        4,
                    ),
                    "shift_ids": [s.pk for s in shifts],
                }
            )
        status = request.query_params.get("status")
        location = request.query_params.get("location")
        if status:
            rows = [
                r
                for r in rows
                if r["status"] == status
                or (status == "late" and r["late"])
                or (status == "present" and r["shift_ids"])
                or (status == "outside" and r["outside"])
            ]
        if location in ("outside", "inside"):
            rows = [r for r in rows if r[location]]
        counts = {
            "date": day.isoformat(),
            "total_employees": len(rows),
            "present": sum(bool(r["shift_ids"]) for r in rows),
            "late": sum(r["late"] for r in rows),
            "outside": sum(r["outside"] for r in rows),
            "on_leave": sum(r["on_leave"] for r in rows),
            "total_hours": round(sum(r["total_hours"] for r in rows), 4),
        }
        counts.update(
            {
                key: sum(r["status"] == key for r in rows)
                for key in ("open", "checked_out", "not_recorded", "confirmed_absent")
            }
        )
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        counts["roster"] = paginator.get_paginated_response(page).data
        return Response(counts)


class ReviewSerializer(StrictSerializer):
    kind = serializers.ChoiceField(
        choices=["correction", "outside_exception", "absence"]
    )
    employee = serializers.IntegerField(required=False, min_value=1)
    shift = serializers.IntegerField(required=False, min_value=1)
    site = serializers.IntegerField(required=False, min_value=1)
    action = serializers.ChoiceField(choices=["in", "out"], default="in")
    proposed_at = serializers.DateTimeField(required=False)
    date = serializers.DateField(required=False)
    reason = serializers.CharField(max_length=2000)
    request_id = serializers.UUIDField()


class DecisionSerializer(StrictSerializer):
    decision = serializers.ChoiceField(choices=["approve", "reject"])
    reason = serializers.CharField(max_length=2000)


class AttendanceReviewsView(APIView):
    permission_classes = [BillingAccessPermission]

    def get(self, request, pk=None):
        org = organization_for(request)
        rows = (
            AttendanceReview.objects.filter(organization=org)
            .select_related("employee")
            .order_by("-created_at")
        )
        rows = [
            r
            for r in rows
            if r.employee_id == request.user.pk
            or can_manage(request.user, org, r.employee)
        ]
        if pk:
            item = next((r for r in rows if r.pk == pk), None)
            if not item:
                raise NotFound()
            return Response(review_data(item))
        if request.query_params.get("status"):
            rows = [r for r in rows if r.status == request.query_params["status"]]
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response([review_data(r) for r in page])

    @transaction.atomic
    def post(self, request, pk=None):
        if pk:
            data = validated(DecisionSerializer, request)
            lookup = AttendanceReview.objects.filter(
                pk=pk, organization=organization_for(request)
            ).first()
            if not lookup:
                raise NotFound()
            org, user = locked_context(request, lookup.employee_id)
            item = AttendanceReview.objects.select_for_update().get(
                pk=pk, organization=org
            )
            return Response(review_data(decide_review(request, org, item, data)))
        data = validated(ReviewSerializer, request)
        org, user = locked_context(request, data.get("employee"))
        return Response(
            review_data(create_review(request, org, user, data)), status=201
        )
