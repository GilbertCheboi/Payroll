"""Leave workflow evidence and explicit contractual allocations."""

from django.conf import settings
from django.db import models


class LeaveHandover(models.Model):
    leave = models.ForeignKey(
        "payroll.LeaveRequest", on_delete=models.CASCADE, related_name="handovers"
    )
    nominee = models.ForeignKey(
        "payroll.EmployeeProfile",
        on_delete=models.PROTECT,
        related_name="relief_assignments",
    )
    notes = models.TextField(max_length=4000, blank=True)
    status = models.CharField(
        max_length=10,
        default="pending",
        choices=[
            ("pending", "Pending"),
            ("accepted", "Accepted"),
            ("declined", "Declined"),
        ],
    )
    active = models.BooleanField(default=True)
    response_reason = models.TextField(max_length=2000, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["leave"],
                condition=models.Q(active=True),
                name="one_active_leave_handover",
            )
        ]


class LeaveApproval(models.Model):
    leave = models.ForeignKey(
        "payroll.LeaveRequest", on_delete=models.CASCADE, related_name="approvals"
    )
    stage_index = models.PositiveIntegerField()
    role = models.CharField(max_length=32)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="leave_stage_decisions",
    )
    principal = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="leave_principal_decisions",
    )
    delegation = models.ForeignKey(
        "payroll.ApprovalDelegation", null=True, blank=True, on_delete=models.PROTECT
    )
    decision = models.CharField(
        max_length=10, choices=[("approve", "Approve"), ("reject", "Reject")]
    )
    reason = models.TextField(max_length=2000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["stage_index"]
        constraints = [
            models.UniqueConstraint(
                fields=["leave", "stage_index"], name="unique_leave_stage_decision"
            )
        ]


class LeaveTransition(models.Model):
    leave = models.ForeignKey(
        "payroll.LeaveRequest", on_delete=models.CASCADE, related_name="timeline"
    )
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=40)
    data = models.JSONField(default=dict)
    reason = models.TextField(max_length=4000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]


class LeaveEntitlement(models.Model):
    organization = models.ForeignKey("payroll.Organization", on_delete=models.CASCADE)
    employee_profile = models.ForeignKey(
        "payroll.EmployeeProfile",
        on_delete=models.CASCADE,
        related_name="leave_entitlements",
    )
    leave_type = models.CharField(max_length=15)
    year = models.PositiveIntegerField()
    days = models.PositiveIntegerField()
    reason = models.TextField(max_length=2000)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["year", "employee_profile_id", "leave_type"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "employee_profile", "leave_type", "year"],
                name="unique_leave_allocation",
            )
        ]
