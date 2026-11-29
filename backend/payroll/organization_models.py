from django.conf import settings
from django.db import models


class OrganizationMembership(models.Model):
    organization = models.ForeignKey('payroll.Organization', on_delete=models.CASCADE, related_name='role_memberships')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='organization_memberships')
    roles = models.JSONField(default=list)
    active = models.BooleanField(default=True)
    department = models.ForeignKey('payroll.Department', null=True, blank=True, on_delete=models.SET_NULL)
    branch = models.ForeignKey('payroll.Branch', null=True, blank=True, on_delete=models.SET_NULL)
    reporting_manager = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['organization', 'user'], name='unique_org_role_membership')]


class Branch(models.Model):
    organization = models.ForeignKey('payroll.Organization', on_delete=models.CASCADE)
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=50)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['organization', 'code'], name='unique_org_branch_code')]


class CostCentre(models.Model):
    organization = models.ForeignKey('payroll.Organization', on_delete=models.CASCADE)
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=50)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['organization', 'code'], name='unique_org_cost_centre_code')]


class OrganizationPolicy(models.Model):
    organization = models.OneToOneField('payroll.Organization', on_delete=models.CASCADE)
    time_zone = models.CharField(max_length=64, default='Africa/Nairobi')
    geofence_enabled = models.BooleanField(default=False)
    outside_reason_required = models.BooleanField(default=False)
    qr_max_age_seconds = models.PositiveIntegerField(default=86400)
    allow_legacy_qr = models.BooleanField(default=True)
    max_location_accuracy_metres = models.PositiveIntegerField(default=50)
    planned_leave_notice_days = models.PositiveIntegerField(default=7)
    workday_start = models.TimeField(default='08:00', null=True, blank=True)
    late_grace_minutes = models.PositiveIntegerField(default=15)
    reminder_enabled = models.BooleanField(default=True)
    checkout_reminder_hours = models.PositiveIntegerField(default=12)
    overdue_approval_hours = models.PositiveIntegerField(default=48)


class WorkflowDefinition(models.Model):
    organization = models.ForeignKey('payroll.Organization', on_delete=models.CASCADE)
    kind = models.CharField(max_length=10, choices=[('expense', 'Expense'), ('leave', 'Leave')])
    version = models.PositiveIntegerField(default=1)
    stages = models.JSONField(default=list)
    amount_min = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    amount_max = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    category = models.CharField(max_length=60, blank=True)
    department = models.ForeignKey('payroll.Department', null=True, blank=True, on_delete=models.PROTECT)
    branch = models.ForeignKey('payroll.Branch', null=True, blank=True, on_delete=models.PROTECT)
    exception_reason = models.TextField(blank=True)
    active = models.BooleanField(default=True)
    def snapshot(self):
        return {'definition_id': self.pk, 'version': self.version, 'kind': self.kind, 'stages': list(self.stages), 'exception_reason': self.exception_reason}


class ApprovalDelegation(models.Model):
    organization = models.ForeignKey('payroll.Organization', on_delete=models.CASCADE)
    principal = models.ForeignKey('payroll.OrganizationMembership', related_name='delegations_given', on_delete=models.PROTECT)
    delegate = models.ForeignKey('payroll.OrganizationMembership', related_name='delegations_received', on_delete=models.PROTECT)
    role = models.CharField(max_length=32)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    department = models.ForeignKey('payroll.Department', null=True, blank=True, on_delete=models.PROTECT)
    branch = models.ForeignKey('payroll.Branch', null=True, blank=True, on_delete=models.PROTECT)
    active = models.BooleanField(default=True)


class OrganizationInvitation(models.Model):
    organization = models.ForeignKey('payroll.Organization', on_delete=models.CASCADE)
    email = models.EmailField()
    roles = models.JSONField(default=list)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)


class OperationsAudit(models.Model):
    organization = models.ForeignKey('payroll.Organization', on_delete=models.CASCADE)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    action = models.CharField(max_length=80)
    resource_type = models.CharField(max_length=80)
    resource_id = models.CharField(max_length=100)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
