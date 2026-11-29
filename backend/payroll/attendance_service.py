"""Policy validation and attendance workflow; callers serialize organization then user."""

from datetime import timedelta
from math import asin, cos, isfinite, radians, sin, sqrt
from zoneinfo import ZoneInfo
from uuid import uuid4
from django.core import signing
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from .organization_access import has_role, roles_for, record_audit
from .organization_models import OrganizationPolicy, OrganizationMembership
from .notification_service import notify, enqueue_job
from .attendance_models import AttendanceEvent, AttendanceReview

CORRECTION_URL = "/api/attendance/reviews/"


def policy_for(org):
    policy = OrganizationPolicy.objects.filter(
        organization=org
    ).first() or OrganizationPolicy(organization=org)
    if isinstance(policy.workday_start, str):
        policy.workday_start = timezone.datetime.strptime(
            policy.workday_start, "%H:%M"
        ).time()
    return policy


def late_arrival(first_shift, day_start, policy):
    """Only the first intersecting shift establishes daily arrival; overnight is on time."""
    if (
        not first_shift
        or not policy.workday_start
        or first_shift.check_in_at < day_start
    ):
        return False
    deadline = timezone.datetime.combine(
        day_start.date(), policy.workday_start, tzinfo=day_start.tzinfo
    ) + timedelta(minutes=policy.late_grace_minutes)
    return first_shift.check_in_at > deadline


def correction_action_id(org, employee):
    """Keep review idempotency separate from recorded scan action identifiers."""
    from django.db.models import Q
    from .models import AttendanceShift
    from .attendance import AttendanceConflict

    action_id = uuid4()
    if (
        AttendanceShift.objects.filter(organization=org, employee=employee)
        .filter(Q(check_in_request=action_id) | Q(check_out_request=action_id))
        .exists()
    ):
        raise AttendanceConflict(
            "Attendance action identifier collision. Retry this decision."
        )
    return action_id


class LocationProblem(APIException):
    status_code = 400


def location_error(message):
    raise LocationProblem({"detail": message, "correction_url": CORRECTION_URL})


def signed_code(site):
    policy = policy_for(site.organization)
    now = timezone.now()
    token = signing.dumps(
        {
            "org": site.organization_id,
            "site": site.pk,
            "nonce": str(site.qr_token),
            "exp": int(now.timestamp()) + policy.qr_max_age_seconds,
        },
        salt="attendance-qr-v2",
        compress=True,
    )
    return {
        "code": "payroll-site:v2:" + token,
        "expires_at": (now + timedelta(seconds=policy.qr_max_age_seconds)).isoformat(),
        "version": "v2",
        "legacy_allowed": policy.allow_legacy_qr,
    }


def resolve_site(org, code):
    from .models import WorkSite

    policy = policy_for(org)
    if code.startswith("payroll-site:v2:"):
        try:
            payload = signing.loads(
                code[len("payroll-site:v2:") :], salt="attendance-qr-v2"
            )
            if payload["org"] != org.pk or payload["exp"] <= timezone.now().timestamp():
                raise ValueError
            site = (
                WorkSite.objects.select_for_update()
                .filter(
                    pk=payload["site"],
                    organization=org,
                    active=True,
                    qr_token=payload["nonce"],
                )
                .first()
            )
        except (
            signing.BadSignature,
            ValueError,
            KeyError,
            TypeError,
            DjangoValidationError,
        ):
            site = None
    else:
        site = None
        if policy.allow_legacy_qr and code.startswith("payroll-site:"):
            try:
                site = (
                    WorkSite.objects.select_for_update()
                    .filter(
                        organization=org, active=True, qr_token=code.split(":", 1)[1]
                    )
                    .first()
                )
            except (ValueError, ValidationError, DjangoValidationError):
                pass
    if not site:
        raise ValidationError(
            {
                "code": "This QR code expired, was rotated or is unavailable in this organization."
            }
        )
    return site


def verify_location(data, site, now, user=None):
    policy = policy_for(site.organization)
    for field, bound in [("latitude", 90), ("longitude", 180)]:
        value = data.get(field)
        if value is None or not isfinite(value) or not -bound <= value <= bound:
            location_error(
                "A valid GPS reading is required. Request a reviewed correction if GPS is unavailable."
            )
    accuracy = data.get("accuracy")
    if (
        accuracy is None
        or not isfinite(accuracy)
        or not 0
        < accuracy
        <= min(policy.max_location_accuracy_metres, site.radius_metres)
    ):
        location_error(
            "The location is too imprecise. Retry or request a reviewed correction."
        )
    measured = data.get("measured_at")
    if measured is None or not now - timedelta(
        seconds=60
    ) <= measured <= now + timedelta(seconds=10):
        location_error(
            "The location reading expired. Retry or request a reviewed correction."
        )
    lat, lon, slat, slon = map(
        radians, [data["latitude"], data["longitude"], site.latitude, site.longitude]
    )
    chord = (
        sin((lat - slat) / 2) ** 2 + cos(lat) * cos(slat) * sin((lon - slon) / 2) ** 2
    )
    inside = 2 * 6371000 * asin(sqrt(min(1, chord))) <= site.radius_metres
    if (
        not inside
        and policy.outside_reason_required
        and not data.get("outside_reason", "").strip()
    ):
        raise ValidationError(
            {"outside_reason": "Explain the outside workplace attendance."}
        )
    if not inside and policy.geofence_enabled:
        exception = (
            AttendanceReview.objects.select_for_update()
            .filter(
                pk=data.get("exception_id"),
                organization=site.organization,
                employee=user,
                site=site,
                action=data["action"],
                kind="outside_exception",
                status="approved",
                consumed_at__isnull=True,
                expires_at__gt=now,
            )
            .first()
            if data.get("exception_id") and user
            else None
        )
        if not exception:
            location_error(
                "Outside workplace attendance requires independent exception approval."
            )
    return inside


def can_manage(actor, org, employee):
    if not has_role(actor, org, "ADMIN", "HR", "DEPARTMENT_MANAGER"):
        return False
    scope = OrganizationMembership.objects.filter(
        organization=org, user=actor, active=True
    ).first()
    target = OrganizationMembership.objects.filter(
        organization=org, user=employee, active=True
    ).first()
    from .models import EmployeeProfile

    dept = (
        EmployeeProfile.objects.filter(user=employee, department__organization=org)
        .values_list("department_id", flat=True)
        .first()
    )
    if (
        has_role(actor, org, "DEPARTMENT_MANAGER")
        and not has_role(actor, org, "ADMIN", "HR")
        and (not scope or not scope.department_id)
    ):
        return False
    return not scope or (
        (not scope.department_id or scope.department_id == dept)
        and (not scope.branch_id or (target and target.branch_id == scope.branch_id))
    )


def save_evidence(shift, site, user, data, now, device=None):
    from .models import EmployeeProfile

    profile = (
        EmployeeProfile.objects.select_related("department")
        .filter(user=user, department__organization=shift.organization)
        .first()
    )
    member = (
        OrganizationMembership.objects.select_related("branch")
        .filter(user=user, organization=shift.organization, active=True)
        .first()
    )
    inside = verify_location(data, site, now, user)
    item = AttendanceEvent.objects.create(
        shift=shift,
        action=data["action"],
        site=site,
        latitude=data["latitude"],
        longitude=data["longitude"],
        accuracy=data["accuracy"],
        measured_at=data["measured_at"],
        recorded_at=now,
        employee_name=user.get_full_name().strip() or user.username,
        department_id_snapshot=profile.department_id if profile else None,
        department_name=profile.department.name if profile else "",
        branch_id_snapshot=member.branch_id if member else None,
        branch_name=member.branch.name if member and member.branch_id else "",
        inside_workplace=inside,
        remarks=data.get("remarks", ""),
        outside_reason=data.get("outside_reason", ""),
        qr_version="v2" if data["code"].startswith("payroll-site:v2:") else "legacy",
        device=device,
    )
    if not inside and policy_for(shift.organization).geofence_enabled:
        AttendanceReview.objects.filter(pk=data["exception_id"]).update(
            consumed_at=now, shift=shift
        )
    enqueue_job("geocode", f"attendance:{item.pk}", {"event_id": item.pk})
    record_audit(
        shift.organization,
        user,
        "attendance.recorded",
        "attendance",
        shift.pk,
        after={
            "id": item.pk,
            "action": data["action"],
            "recorded_at": now.isoformat(),
            "latitude": item.latitude,
            "longitude": item.longitude,
            "inside_workplace": inside,
        },
    )
    notify(
        shift.organization,
        user,
        f'attendance:{shift.pk}:{data["action"]}',
        "attendance",
        "Attendance recorded",
        "Your attendance action was recorded.",
        "attendance",
        shift.pk,
    )
    policy = policy_for(shift.organization)
    if data["action"] == "in":
        from django.db.models import Q
        from .models import AttendanceShift

        local = timezone.localtime(now, ZoneInfo(policy.time_zone))
        day_start = local.replace(hour=0, minute=0, second=0, microsecond=0)
        first = (
            AttendanceShift.objects.filter(
                organization=shift.organization,
                employee=user,
                check_in_at__lt=day_start + timedelta(days=1),
            )
            .filter(Q(check_out_at__isnull=True) | Q(check_out_at__gt=day_start))
            .order_by("check_in_at", "pk")
            .first()
        )
        if first and first.pk == shift.pk and late_arrival(first, day_start, policy):
            notify(
                shift.organization,
                user,
                f"attendance:{shift.pk}:late",
                "attendance",
                "Late attendance",
                "Your check-in was after the configured start time.",
                "attendance",
                shift.pk,
            )
        if policy.reminder_enabled:
            job = enqueue_job(
                "reminder",
                f"attendance:{shift.pk}:checkout",
                {"attendance_shift_id": shift.pk},
            )
            job.available_at = now + timedelta(hours=policy.checkout_reminder_hours)
            job.save(update_fields=["available_at"])
    return item


def reminder_job(payload):
    from .models import AttendanceShift
    from .notification_models import NotificationPreference

    shift = (
        AttendanceShift.objects.select_related("employee", "organization")
        .filter(pk=payload.get("attendance_shift_id"), check_out_at__isnull=True)
        .first()
    )
    if (
        shift
        and roles_for(shift.employee, shift.organization)
        and policy_for(shift.organization).reminder_enabled
    ):
        pref = NotificationPreference.objects.filter(
            organization=shift.organization, user=shift.employee, category="attendance"
        ).first()
        if not pref or pref.reminders_enabled:
            notify(
                shift.organization,
                shift.employee,
                f"attendance:{shift.pk}:missed-checkout",
                "attendance",
                "Check-out reminder",
                "Your attendance shift is still open.",
                "attendance",
                shift.pk,
            )
    return "processed"


def review_snapshot(shift):
    return {
        "check_in_at": shift.check_in_at.isoformat(),
        "check_out_at": shift.check_out_at.isoformat() if shift.check_out_at else None,
    }


def create_review(request, org, employee, data):
    from .models import AttendanceShift, WorkSite
    from .attendance import AttendanceConflict

    if not roles_for(employee, org):
        raise PermissionDenied("Active employee membership is required.")
    if employee.pk != request.user.pk and not can_manage(request.user, org, employee):
        raise PermissionDenied("Employee is outside your attendance scope.")
    existing = AttendanceReview.objects.filter(
        organization=org, requested_by=request.user, request_id=data["request_id"]
    ).first()
    if existing:
        return existing
    shift = None
    if data.get("shift"):
        shift = (
            AttendanceShift.objects.select_for_update()
            .filter(pk=data["shift"], organization=org, employee=employee)
            .first()
        )
        if not shift:
            raise ValidationError({"shift": "Shift is unavailable to this employee."})
    site = (
        WorkSite.objects.filter(
            pk=data.get("site"), organization=org, active=True
        ).first()
        if data.get("site")
        else None
    )
    if data.get("site") and not site:
        raise ValidationError({"site": "Site is unavailable in this organization."})
    kind = data["kind"]
    if kind == "outside_exception" and not site:
        raise ValidationError({"site": "An exception must name the workplace."})
    if kind == "correction":
        if not data.get("proposed_at"):
            raise ValidationError({"proposed_at": "Supply the actual attendance time."})
        if data["proposed_at"] > timezone.now() + timedelta(seconds=10):
            raise ValidationError(
                {"proposed_at": "Attendance cannot be in the future."}
            )
        if not shift and (data["action"] != "in" or not site):
            raise ValidationError(
                {"shift": "New corrected shifts require an in action and site."}
            )
    if kind == "absence":
        if not data.get("date") or data["date"] > timezone.localdate(
            timezone=ZoneInfo(policy_for(org).time_zone)
        ):
            raise ValidationError({"date": "Supply a past or current attendance date."})
        if not can_manage(request.user, org, employee):
            raise PermissionDenied(
                "Only an authorized manager may request a confirmed absence."
            )
    item = AttendanceReview.objects.create(
        organization=org,
        employee=employee,
        requested_by=request.user,
        shift=shift,
        site=site,
        kind=kind,
        action=data.get("action", "in"),
        date=data.get("date"),
        proposed_at=data.get("proposed_at"),
        reason=data["reason"],
        request_id=data["request_id"],
        before=review_snapshot(shift) if shift else {},
    )
    record_audit(
        org,
        request.user,
        "attendance.review_requested",
        "attendance_review",
        item.pk,
        after={"kind": kind, "status": "pending"},
        reason=item.reason,
    )
    from django.contrib.auth import get_user_model

    for actor in (
        get_user_model()
        .objects.filter(is_active=True)
        .exclude(pk=employee.pk)
        .exclude(pk=request.user.pk)
    ):
        if can_manage(actor, org, employee):
            notify(
                org,
                actor,
                f"attendance-review:{item.pk}:requested",
                "attendance",
                "Attendance review required",
                "An attendance request needs your review.",
                "attendance_review",
                item.pk,
                True,
            )
    return item


def decide_review(request, org, item, data):
    from .models import AttendanceShift
    from .attendance import AttendanceConflict, record_attendance

    if request.user.pk in (item.employee_id, item.requested_by_id):
        raise PermissionDenied(
            "An independent manager must decide this attendance request."
        )
    if not can_manage(request.user, org, item.employee):
        raise PermissionDenied("Employee is outside your attendance review scope.")
    if item.status != "pending":
        raise AttendanceConflict("This attendance request has already been decided.")
    if not roles_for(item.employee, org):
        raise PermissionDenied("Employee membership is no longer active.")
    now = timezone.now()
    if data["decision"] == "approve":
        if item.kind == "outside_exception":
            item.expires_at = now + timedelta(hours=24)
        elif item.kind == "correction":
            if item.shift_id:
                shift = AttendanceShift.objects.select_for_update().get(
                    pk=item.shift_id, organization=org, employee=item.employee
                )
                current = review_snapshot(shift)
                if current != item.before:
                    raise AttendanceConflict(
                        "Attendance changed after this request. Submit a fresh correction."
                    )
                proposed = item.proposed_at
                if (
                    item.action == "in"
                    and shift.check_out_at
                    and proposed >= shift.check_out_at
                ):
                    raise ValidationError(
                        {"proposed_at": "Check-in must precede check-out."}
                    )
                if item.action == "out" and proposed <= shift.check_in_at:
                    raise ValidationError(
                        {"proposed_at": "Check-out must follow check-in."}
                    )
                start = proposed if item.action == "in" else shift.check_in_at
                end = proposed if item.action == "out" else shift.check_out_at
                others = AttendanceShift.objects.filter(
                    organization=org, employee=item.employee
                ).exclude(pk=shift.pk)
                if end:
                    others = others.filter(check_in_at__lt=end)
                from django.db.models import Q

                if others.filter(
                    Q(check_out_at__isnull=True) | Q(check_out_at__gt=start)
                ).exists():
                    raise AttendanceConflict("The correction overlaps another shift.")
                setattr(
                    shift,
                    "check_in_at" if item.action == "in" else "check_out_at",
                    proposed,
                )
                if item.action == "out" and shift.check_out_site_id is None:
                    shift.check_out_site = item.site or shift.check_in_site
                if item.action == "out" and shift.check_out_request is None:
                    shift.check_out_request = correction_action_id(org, item.employee)
                shift.save()
            else:
                from django.db.models import Q

                if (
                    AttendanceShift.objects.filter(
                        organization=org, employee=item.employee
                    )
                    .filter(
                        Q(check_out_at__isnull=True)
                        | Q(check_out_at__gt=item.proposed_at)
                    )
                    .exists()
                ):
                    raise AttendanceConflict(
                        "A corrected open shift overlaps existing attendance."
                    )
                shift = record_attendance(
                    org,
                    item.employee,
                    item.site,
                    "in",
                    correction_action_id(org, item.employee),
                    item.proposed_at,
                )
                item.shift = shift
            item.after = review_snapshot(shift)
        else:
            zone = ZoneInfo(policy_for(org).time_zone)
            start = timezone.datetime.combine(
                item.date, timezone.datetime.min.time(), tzinfo=zone
            )
            end = start + timedelta(days=1)
            from django.db.models import Q

            if (
                AttendanceShift.objects.filter(
                    organization=org, employee=item.employee, check_in_at__lt=end
                )
                .filter(Q(check_out_at__isnull=True) | Q(check_out_at__gt=start))
                .exists()
            ):
                raise AttendanceConflict(
                    "Recorded attendance conflicts with absence confirmation."
                )
            if AttendanceReview.objects.filter(
                organization=org,
                employee=item.employee,
                kind="absence",
                date=item.date,
                status="approved",
            ).exists():
                raise AttendanceConflict("Absence is already confirmed for this date.")
            item.after = {"status": "confirmed_absent", "date": item.date.isoformat()}
    item.status = "approved" if data["decision"] == "approve" else "rejected"
    item.reviewed_by = request.user
    item.review_reason = data["reason"]
    item.reviewed_at = now
    item.save()
    record_audit(
        org,
        request.user,
        "attendance.review_decided",
        "attendance_review",
        item.pk,
        before=item.before,
        after=item.after or {"status": item.status},
        reason=data["reason"],
    )
    notify(
        org,
        item.employee,
        f"attendance-review:{item.pk}:decision",
        "attendance",
        "Attendance review decision",
        "Your attendance request was reviewed.",
        "attendance_review",
        item.pk,
    )
    return item
