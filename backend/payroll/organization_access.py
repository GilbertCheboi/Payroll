from rest_framework.exceptions import PermissionDenied

ROLES = frozenset(('ADMIN', 'HR', 'EMPLOYEE', 'ACCOUNTANT', 'FINANCE_MANAGER', 'GENERAL_MANAGER', 'DIRECTOR', 'DEPARTMENT_MANAGER'))


def roles_for(user, org):
    if not user or not user.is_authenticated or not user.is_active or not org:
        return set()
    from .organization_models import OrganizationMembership
    membership = OrganizationMembership.objects.filter(user=user, organization=org).first()
    if membership is not None:
        return set(membership.roles) & ROLES if membership.active else set()
    legacy = user.organization_id == org.pk or user.organizations.filter(pk=org.pk).exists() or org.created_by_id == user.pk
    return {user.role} & ROLES if legacy else set()


def has_role(user, org, *roles):
    return bool(roles_for(user, org).intersection(roles))


def require_roles(request, *roles):
    from .tenancy import organization_for
    org = organization_for(request)
    if not has_role(request.user, org, *roles):
        raise PermissionDenied('Your organization role does not permit this action.')
    return org


def record_audit(org, actor, action, resource_type, resource_id, before=None, after=None, reason=''):
    from .organization_models import OperationsAudit
    # Allow only operational fields; never store credential or payroll payloads.
    allowed = {'id', 'user', 'roles', 'active', 'department', 'branch', 'reporting_manager', 'name', 'code', 'time_zone', 'geofence_enabled', 'outside_reason_required', 'qr_max_age_seconds', 'allow_legacy_qr', 'max_location_accuracy_metres', 'planned_leave_notice_days', 'workday_start', 'late_grace_minutes', 'reminder_enabled', 'checkout_reminder_hours', 'overdue_approval_hours', 'kind', 'version', 'stages', 'amount_min', 'amount_max', 'category', 'exception_reason', 'principal', 'delegate', 'role', 'starts_at', 'ends_at', 'expires_at', 'action', 'recorded_at', 'latitude', 'longitude', 'inside_workplace', 'check_in_at', 'check_out_at', 'status', 'kind', 'proposed_at', 'reviewed_by', 'reason', 'leave_type', 'year', 'days', 'current_stage', 'relief_employee', 'handover_status', 'start_date', 'end_date', 'notice_exception_status'}
    def safe(value):
        return {key: val for key, val in (value or {}).items() if key in allowed}
    return OperationsAudit.objects.create(organization=org, actor=actor, action=action, resource_type=resource_type, resource_id=str(resource_id), before=safe(before), after=safe(after), reason=reason)
