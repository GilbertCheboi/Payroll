"""Server-owned leave transitions. Lock organization before leave rows throughout."""

from datetime import date
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from .models import EmployeeProfile, LeaveRequest, Organization
from .leave_models import (
    LeaveApproval,
    LeaveHandover,
    LeaveTransition,
    LeaveEntitlement,
)
from .organization_models import (
    ApprovalDelegation,
    OrganizationMembership,
    OrganizationPolicy,
    WorkflowDefinition,
)
from .organization_access import ROLES, has_role, roles_for, record_audit
from .notification_service import notify

DEFAULT_STAGES = ["DEPARTMENT_MANAGER", "HR"]


class LeaveConflict(APIException):
    status_code = 409
    default_detail = "This leave request has already changed."


def policy_for(org):
    return OrganizationPolicy.objects.filter(
        organization=org
    ).first() or OrganizationPolicy(organization=org)


def today_for(org):
    return timezone.localdate(timezone=ZoneInfo(policy_for(org).time_zone))


def membership_for(user, org):
    return OrganizationMembership.objects.filter(user=user, organization=org).first()


def profile_scope(profile, org):
    member = membership_for(profile.user, org)
    return profile.department_id, member.branch_id if member else None


def in_scope(user, org, department_id, branch_id, role):
    if not has_role(user, org, role):
        return False
    member = membership_for(user, org)
    if role == "DEPARTMENT_MANAGER" and (not member or not member.department_id):
        return False
    return not member or (
        (not member.department_id or member.department_id == department_id)
        and (not member.branch_id or member.branch_id == branch_id)
    )


def can_manage_profile(actor, org, profile):
    department, branch = profile_scope(profile, org)
    return any(
        in_scope(actor, org, department, branch, role)
        for role in ("ADMIN", "HR", "DEPARTMENT_MANAGER")
    )


def scope_filter(actor, org, role, prefix=""):
    """Query equivalent of current membership scope, including branch assignments."""
    member = membership_for(actor, org)
    if role == "DEPARTMENT_MANAGER" and (not member or not member.department_id):
        return Q(pk__in=[])
    result = Q(pk__isnull=False)
    if member and member.department_id:
        result &= Q(**{prefix + "department_id": member.department_id})
    if member and member.branch_id:
        users = OrganizationMembership.objects.filter(
            organization=org, active=True, branch_id=member.branch_id
        ).values("user_id")
        result &= Q(**{prefix + "user_id__in": users})
    return result


def visible_leaves(actor, org):
    """Requester, current nominee and appropriately scoped operational reviewers."""
    roles = roles_for(actor, org)
    queryset = LeaveRequest.objects.filter(organization=org)
    if not roles:
        return queryset.none()
    access = Q(employee_profile__user=actor) | Q(
        handovers__nominee__user=actor, handovers__active=True
    )
    for role in roles:
        scoped = scope_filter(actor, org, role, "employee_profile__")
        if role in ("ADMIN", "HR", "DEPARTMENT_MANAGER"):
            access |= scoped
        else:
            access |= scoped & Q(workflow_snapshot__stages__contains=[role])
    return queryset.filter(access).distinct()


def overlaps(org, profile, start, end, statuses=("PENDING", "APPROVED"), exclude=None):
    result = LeaveRequest.objects.filter(
        organization=org,
        employee_profile=profile,
        status__in=statuses,
        start_date__lte=end,
        end_date__gte=start,
    )
    if exclude:
        result = result.exclude(pk=exclude)
    return result


def relief_available(org, requester, nominee, start, end, exclude_leave=None):
    if nominee.pk == requester.pk or nominee.department_id != requester.department_id:
        return False
    if nominee.department.organization_id != org.pk or not roles_for(nominee.user, org):
        return False
    member = membership_for(nominee.user, org)
    if (
        member
        and member.department_id
        and member.department_id != nominee.department_id
    ):
        return False
    if overlaps(
        org, nominee, start, end, statuses=("APPROVED",), exclude=exclude_leave
    ).exists():
        return False
    return (
        not LeaveHandover.objects.filter(
            nominee=nominee,
            active=True,
            status="accepted",
            leave__organization=org,
            leave__status="APPROVED",
            leave__handover_waived_by__isnull=True,
            leave__start_date__lte=end,
            leave__end_date__gte=start,
        )
        .exclude(leave_id=exclude_leave)
        .exists()
    )


def validate_nominee(org, profile, nominee_id, start, end, exclude_leave=None):
    nominee = (
        EmployeeProfile.objects.select_related("user", "department")
        .filter(pk=nominee_id, department__organization=org)
        .first()
    )
    if not nominee or not relief_available(
        org, profile, nominee, start, end, exclude_leave
    ):
        raise ValidationError(
            {
                "relief_employee": "Choose another active employee in your department without approved leave or an overlapping confirmed relief assignment."
            }
        )
    return nominee


def workflow_for(org, profile, leave_type):
    department, branch = profile_scope(profile, org)
    candidates = (
        WorkflowDefinition.objects.filter(
            organization=org,
            kind="leave",
            active=True,
            amount_min__isnull=True,
            amount_max__isnull=True,
        )
        .filter(Q(category="") | Q(category=leave_type))
        .filter(Q(department__isnull=True) | Q(department_id=department))
        .filter(Q(branch__isnull=True) | Q(branch_id=branch))
    )
    rules = list(candidates)
    if rules:
        rule = max(
            rules,
            key=lambda r: (
                sum(bool(v) for v in (r.category, r.department_id, r.branch_id)),
                bool(r.department_id),
                bool(r.branch_id),
                r.version,
                r.pk,
            ),
        )
        snapshot = rule.snapshot()
    else:
        snapshot = dict(
            definition_id=None,
            version=1,
            kind="leave",
            stages=list(DEFAULT_STAGES),
            exception_reason="",
        )
    stages = snapshot["stages"]
    if (
        not stages
        or any(role not in ROLES for role in stages)
        or len(set(stages)) != len(stages)
    ):
        raise ValidationError(
            {
                "workflow": "The configured leave workflow needs valid, distinct approval stages."
            }
        )
    if (
        any(role not in stages for role in DEFAULT_STAGES)
        and not snapshot.get("exception_reason", "").strip()
    ):
        raise ValidationError(
            {
                "workflow": "An alternate hierarchy requires an administrator exception reason."
            }
        )
    snapshot.update(department_id=department, branch_id=branch, category=leave_type)
    return snapshot


def independent_actor(item, actor, principal):
    identities = {actor.pk, principal.pk}
    if item.employee_profile.user_id in identities:
        raise PermissionDenied(
            "You cannot approve your own leave, including through delegation."
        )
    previous = item.approvals.values_list("actor_id", "principal_id")
    if any(identities.intersection(pair) for pair in previous):
        raise PermissionDenied(
            "Each approval stage requires an independent actor and principal."
        )


def stage_authority(item, actor, delegation_id=None):
    stages = item.workflow_snapshot.get("stages", [])
    if item.current_stage >= len(stages):
        raise LeaveConflict()
    role = stages[item.current_stage]
    department = item.workflow_snapshot.get("department_id")
    branch = item.workflow_snapshot.get("branch_id")
    principal = actor
    delegation = None
    if delegation_id:
        now = timezone.now()
        delegation = (
            ApprovalDelegation.objects.select_related(
                "principal__user", "delegate__user"
            )
            .filter(
                pk=delegation_id,
                organization=item.organization,
                delegate__user=actor,
                active=True,
                starts_at__lte=now,
                ends_at__gt=now,
                role=role,
                principal__active=True,
                delegate__active=True,
                principal__organization=item.organization,
                delegate__organization=item.organization,
            )
            .first()
        )
        if (
            not delegation
            or (delegation.department_id and delegation.department_id != department)
            or (delegation.branch_id and delegation.branch_id != branch)
        ):
            raise PermissionDenied(
                "The delegation is expired or outside this request scope."
            )
        principal = delegation.principal.user
    if not in_scope(actor, item.organization, department, branch, role) or not in_scope(
        principal, item.organization, department, branch, role
    ):
        raise PermissionDenied(
            "Only the current scoped stage reviewer can decide this request."
        )
    independent_actor(item, actor, principal)
    return role, principal, delegation


def stage_recipients(item):
    stages = item.workflow_snapshot.get("stages", [])
    if item.status != "PENDING" or item.current_stage >= len(stages):
        return []
    recipients = []
    for user in tenant_users(item.organization):
        try:
            stage_authority(item, user)
        except (PermissionDenied, LeaveConflict):
            continue
        recipients.append(user)
    return recipients


def tenant_users(org):
    return (
        get_user_model()
        .objects.filter(
            Q(organization=org)
            | Q(organizations=org)
            | Q(organization_memberships__organization=org)
            | Q(owned_organizations=org),
            is_active=True,
        )
        .distinct()
    )


def transition_state(item):
    handover = item.handovers.filter(active=True).first()
    return {
        "status": item.status,
        "current_stage": item.current_stage,
        "leave_type": item.leave_type,
        "start_date": item.start_date.isoformat(),
        "end_date": item.end_date.isoformat(),
        "relief_employee": handover.nominee_id if handover else None,
        "handover_status": (
            "waived"
            if item.handover_waived_by_id
            else handover.status if handover else "not_nominated"
        ),
        "notice_exception_status": item.notice_exception_status,
    }


def transition(item, actor, action, reason="", data=None, before=None):
    data = data or {}
    after = transition_state(item)
    event = LeaveTransition.objects.create(
        leave=item,
        actor=actor,
        action=action,
        reason=reason,
        data={**data, "before": before or {}, "after": after},
    )
    record_audit(
        item.organization,
        actor,
        "leave." + action,
        "leave",
        item.pk,
        before=before,
        after={
            **after,
            "action": action,
            "version": item.workflow_snapshot.get("version"),
            "user": actor.pk,
            "stages": item.workflow_snapshot.get("stages", []),
        },
        reason=reason,
    )
    recipients = {item.employee_profile.user_id: (item.employee_profile.user, False)}
    handover = (
        item.handovers.filter(active=True).select_related("nominee__user").first()
    )
    if handover:
        recipients[handover.nominee.user_id] = (
            handover.nominee.user,
            item.status == "PENDING"
            and handover.status == "pending"
            and not item.handover_waived_by_id,
        )
    for reviewer in stage_recipients(item):
        recipients[reviewer.pk] = (reviewer, True)
    for recipient, actionable in recipients.values():
        if roles_for(recipient, item.organization):
            notify(
                item.organization,
                recipient,
                f"leave:{item.pk}:event:{event.pk}",
                "leave",
                "Leave request updated",
                (
                    "A leave request or handover requires your attention."
                    if actionable
                    else "A leave request you are involved in was updated."
                ),
                "leave",
                item.pk,
                action_required=actionable,
            )
    return event


def assert_pending(item):
    if item.status != "PENDING":
        raise LeaveConflict("Only pending leave requests can be changed.")


def require_independent_hr(item, actor):
    department, branch = profile_scope(item.employee_profile, item.organization)
    if item.employee_profile.user_id == actor.pk or not in_scope(
        actor, item.organization, department, branch, "HR"
    ):
        raise PermissionDenied(
            "An independent HR officer in this scope must decide the exception."
        )


@transaction.atomic
def submit(org, actor, data):
    Organization.objects.select_for_update().get(pk=org.pk)
    if not roles_for(actor, org):
        raise PermissionDenied("Active organization membership is required.")
    profile = (
        EmployeeProfile.objects.select_related("user", "department")
        .filter(user=actor, department__organization=org)
        .first()
    )
    if not profile:
        raise ValidationError(
            {"employee": "An employee profile is required to submit leave."}
        )
    member = membership_for(actor, org)
    if (
        member
        and member.department_id
        and member.department_id != profile.department_id
    ):
        raise ValidationError(
            {"department": "Your employee and membership departments must agree."}
        )
    start, end = data["start_date"], data["end_date"]
    if end < start:
        raise ValidationError(
            {"end_date": "End date must be on or after the start date."}
        )
    if overlaps(org, profile, start, end).exists():
        raise ValidationError(
            {"start_date": "This request overlaps existing pending or approved leave."}
        )
    policy = policy_for(org)
    today = today_for(org)
    category = data.get("notice_category") or {
        "SICK": "sick",
        "MATERNITY": "protected",
        "PATERNITY": "protected",
    }.get(data["leave_type"], "planned")
    exception_reason = data.get("notice_exception_reason", "").strip()
    if category == "sick" and data["leave_type"] != "SICK":
        raise ValidationError(
            {"notice_category": "Use the sick category only for sick leave."}
        )
    if (
        category == "planned"
        and (start - today).days < policy.planned_leave_notice_days
    ):
        raise ValidationError(
            {
                "start_date": f"Planned leave requests must be submitted at least {policy.planned_leave_notice_days} calendar days before the intended start date."
            }
        )
    if category != "planned" and not exception_reason:
        raise ValidationError(
            {
                "notice_exception_reason": "Explain the sick, urgent or protected leave exception for independent HR review."
            }
        )
    nominee_id = data.get("relief_employee")
    if category == "planned" and not nominee_id:
        raise ValidationError(
            {
                "relief_employee": "Planned leave requires a relieving employee nomination."
            }
        )
    nominee = (
        validate_nominee(org, profile, nominee_id, start, end) if nominee_id else None
    )
    snapshot = workflow_for(org, profile, data["leave_type"])
    snapshot.update(
        notice_days=policy.planned_leave_notice_days,
        time_zone=policy.time_zone,
        submitted_local_date=today.isoformat(),
    )
    item = LeaveRequest.objects.create(
        organization=org,
        employee_profile=profile,
        leave_type=data["leave_type"],
        start_date=start,
        end_date=end,
        reason=data["reason"],
        workflow_kind="staged",
        workflow_snapshot=snapshot,
        notice_category=category,
        notice_exception_reason=exception_reason,
        notice_exception_status="pending" if category != "planned" else "not_required",
    )
    if nominee:
        LeaveHandover.objects.create(
            leave=item, nominee=nominee, notes=data.get("handover_notes", "")
        )
    transition(
        item,
        actor,
        "submitted",
        data={"current_stage": 0, "relief_employee": nominee.pk if nominee else None},
    )
    return item


def final_validation(item):
    org, profile = item.organization, item.employee_profile
    if not roles_for(profile.user, org) or profile.department.organization_id != org.pk:
        raise ValidationError(
            {"employee": "The requester is no longer active in this organization."}
        )
    if overlaps(
        org,
        profile,
        item.start_date,
        item.end_date,
        statuses=("APPROVED",),
        exclude=item.pk,
    ).exists():
        raise ValidationError(
            {"start_date": "Approved leave now overlaps this request."}
        )
    if (
        LeaveHandover.objects.filter(
            nominee=profile,
            active=True,
            status="accepted",
            leave__organization=org,
            leave__status="APPROVED",
            leave__handover_waived_by__isnull=True,
            leave__start_date__lte=item.end_date,
            leave__end_date__gte=item.start_date,
        )
        .exclude(leave=item)
        .exists()
    ):
        raise ValidationError(
            {
                "relief_employee": "This employee has an overlapping confirmed relief commitment."
            }
        )
    if item.workflow_kind == "legacy":
        return
    department, branch = profile_scope(profile, org)
    member = membership_for(profile.user, org)
    if (
        department != item.workflow_snapshot.get("department_id")
        or branch != item.workflow_snapshot.get("branch_id")
        or (member and member.department_id and member.department_id != department)
    ):
        raise ValidationError(
            {
                "department": "The requester department or branch changed after submission; submit a new request."
            }
        )
    if item.notice_exception_status not in ("not_required", "approved"):
        raise ValidationError(
            {
                "notice_exception_status": "Independent HR must approve the documented exception before final approval."
            }
        )
    handover = (
        item.handovers.filter(active=True)
        .select_related("nominee__user", "nominee__department")
        .first()
    )
    if item.handover_waived_by_id:
        return
    if item.notice_category == "planned" and (
        not handover or handover.status != "accepted"
    ):
        raise ValidationError(
            {
                "handover": "Accepted handover or a documented independent HR waiver is required for final approval."
            }
        )
    if handover:
        validate_nominee(
            org, profile, handover.nominee_id, item.start_date, item.end_date, item.pk
        )


def decide(item, actor, decision, reason, delegation_id=None):
    if item.workflow_kind == "legacy" and item.status != "PENDING":
        raise ValidationError({"status": "Only pending requests can be reviewed."})
    assert_pending(item)
    before = transition_state(item)
    if decision == "reject" and not reason:
        raise ValidationError({"reason": "Explain the rejection."})
    if item.workflow_kind == "legacy":
        if (
            actor.pk == item.employee_profile.user_id
            or not can_manage_profile(actor, item.organization, item.employee_profile)
            or not has_role(actor, item.organization, "ADMIN", "HR")
        ):
            raise PermissionDenied(
                "An independent scoped HR officer or administrator must review legacy leave."
            )
        if decision == "approve":
            final_validation(item)
        item.status = "APPROVED" if decision == "approve" else "REJECTED"
    else:
        role, principal, delegation = stage_authority(item, actor, delegation_id)
        final = item.current_stage + 1 == len(item.workflow_snapshot["stages"])
        if decision == "approve" and final:
            final_validation(item)
        LeaveApproval.objects.create(
            leave=item,
            stage_index=item.current_stage,
            role=role,
            actor=actor,
            principal=principal,
            delegation=delegation,
            decision=decision,
            reason=reason,
        )
        if decision == "approve":
            item.current_stage += 1
            if final:
                item.status = "APPROVED"
        else:
            item.status = "REJECTED"
    if item.status != "PENDING":
        item.reviewed_by = actor
        item.reviewed_at = timezone.now()
        item.review_note = reason
    item.save()
    transition(
        item,
        actor,
        "approved" if decision == "approve" else "rejected",
        reason,
        {"current_stage": item.current_stage, "status": item.status},
        before=before,
    )
    return item


def cancel(item, actor, reason):
    if item.workflow_kind != "staged":
        raise ValidationError({"workflow_kind": "Only staged leave can be cancelled."})
    if actor.pk != item.employee_profile.user_id or not roles_for(
        actor, item.organization
    ):
        raise PermissionDenied(
            "Only the active requester can cancel their leave request."
        )
    assert_pending(item)
    if not reason.strip():
        raise ValidationError(
            {"reason": "Explain why this leave request is being cancelled."}
        )
    before = transition_state(item)
    item.status = "CANCELLED"
    item.save(update_fields=["status"])
    transition(item, actor, "cancelled", reason, before=before)
    return item


def respond_handover(item, actor, data):
    assert_pending(item)
    before = transition_state(item)
    handover = item.handovers.filter(active=True).first()
    if not handover or handover.nominee.user_id != actor.pk:
        raise PermissionDenied(
            "Only the current nominated employee can respond to this handover."
        )
    if item.handover_waived_by_id or handover.status != "pending":
        raise LeaveConflict("This handover is no longer awaiting a response.")
    if data["decision"] == "accept":
        validate_nominee(
            item.organization,
            item.employee_profile,
            handover.nominee_id,
            item.start_date,
            item.end_date,
            item.pk,
        )
    handover.status = "accepted" if data["decision"] == "accept" else "declined"
    handover.response_reason = data.get("reason", "")
    handover.responded_at = timezone.now()
    handover.save()
    transition(
        item,
        actor,
        "handover_" + handover.status,
        handover.response_reason,
        {"handover_id": handover.pk},
        before=before,
    )
    return item


def renominate(item, actor, data):
    assert_pending(item)
    before = transition_state(item)
    if item.employee_profile.user_id != actor.pk:
        raise PermissionDenied("Only the requester can change the handover nomination.")
    nominee = validate_nominee(
        item.organization,
        item.employee_profile,
        data["relief_employee"],
        item.start_date,
        item.end_date,
        item.pk,
    )
    old = item.handovers.filter(active=True).first()
    if old and old.status != "declined":
        raise ValidationError(
            {
                "handover": "Renomination is available after the current nominee declines."
            }
        )
    item.handovers.filter(active=True).update(active=False)
    handover = LeaveHandover.objects.create(
        leave=item, nominee=nominee, notes=data.get("handover_notes", "")
    )
    item.handover_waived_by = None
    item.handover_waived_at = None
    item.handover_waiver_reason = ""
    item.save()
    transition(
        item,
        actor,
        "renominated",
        data={"handover_id": handover.pk, "relief_employee": nominee.pk},
        before=before,
    )
    return item


def waive_handover(item, actor, reason):
    assert_pending(item)
    before = transition_state(item)
    require_independent_hr(item, actor)
    if not reason:
        raise ValidationError(
            {"reason": "Document the alternate coverage or handover exception."}
        )
    if item.handover_waived_by_id:
        raise LeaveConflict("Handover is already waived.")
    if item.handovers.filter(active=True, nominee__user=actor).exists():
        raise PermissionDenied(
            "The nominated employee cannot waive their own handover."
        )
    item.handover_waived_by = actor
    item.handover_waiver_reason = reason
    item.handover_waived_at = timezone.now()
    item.save()
    transition(item, actor, "handover_waived", reason, before=before)
    return item


def decide_notice_exception(item, actor, data):
    assert_pending(item)
    before = transition_state(item)
    require_independent_hr(item, actor)
    if item.notice_exception_status != "pending":
        raise LeaveConflict("This notice exception is not awaiting review.")
    item.notice_exception_status = (
        "approved" if data["decision"] == "approve" else "rejected"
    )
    item.notice_reviewed_by = actor
    item.notice_reviewed_at = timezone.now()
    item.notice_review_reason = data["reason"]
    if data["decision"] == "reject":
        item.status = "REJECTED"
        item.reviewed_by = actor
        item.reviewed_at = timezone.now()
        item.review_note = data["reason"]
    item.save()
    transition(
        item,
        actor,
        "notice_" + item.notice_exception_status,
        data["reason"],
        before=before,
    )
    return item


def balances(org, profile, year):
    start, end = date(year, 1, 1), date(year, 12, 31)
    allocations = {
        a.leave_type: a.days
        for a in LeaveEntitlement.objects.filter(
            organization=org, employee_profile=profile, year=year
        )
    }
    requests = list(overlaps(org, profile, start, end, statuses=("APPROVED",)))
    result = []
    for kind, label in LeaveRequest.LeaveType.choices:
        # Union of approved dates prevents historical duplicate records doubling usage.
        days = set()
        for item in requests:
            if item.leave_type == kind:
                days.update(
                    range(
                        max(start, item.start_date).toordinal(),
                        min(end, item.end_date).toordinal() + 1,
                    )
                )
        allocation = allocations.get(kind)
        result.append(
            dict(
                employee_profile=profile.pk,
                leave_type=kind,
                label=label,
                year=year,
                configuration=(
                    "configured" if allocation is not None else "unconfigured"
                ),
                allocated=allocation,
                used=len(days),
                remaining=allocation - len(days) if allocation is not None else None,
            )
        )
    return result
