"""Immutable action evidence and independently reviewed attendance adjustments."""

from uuid import uuid4
from django.conf import settings
from django.db import models


class AttendanceEvent(models.Model):
    shift = models.ForeignKey(
        "payroll.AttendanceShift", on_delete=models.CASCADE, related_name="events"
    )
    action = models.CharField(max_length=3, choices=[("in", "In"), ("out", "Out")])
    site = models.ForeignKey("payroll.WorkSite", on_delete=models.PROTECT)
    latitude = models.FloatField(null=True)
    longitude = models.FloatField(null=True)
    accuracy = models.FloatField(null=True)
    measured_at = models.DateTimeField(null=True)
    recorded_at = models.DateTimeField()
    employee_name = models.CharField(max_length=200)
    department_id_snapshot = models.PositiveBigIntegerField(null=True)
    department_name = models.CharField(max_length=150, blank=True)
    branch_id_snapshot = models.PositiveBigIntegerField(null=True)
    branch_name = models.CharField(max_length=150, blank=True)
    inside_workplace = models.BooleanField(null=True)
    remarks = models.TextField(blank=True)
    outside_reason = models.TextField(blank=True)
    qr_version = models.CharField(max_length=12, default="legacy")
    device = models.ForeignKey(
        "payroll.AttendanceDevice", null=True, on_delete=models.SET_NULL
    )
    geocode_status = models.CharField(max_length=20, default="pending")
    location_label = models.CharField(max_length=500, blank=True)
    landmark = models.CharField(max_length=250, blank=True)
    area = models.CharField(max_length=250, blank=True)
    provider = models.CharField(max_length=50, blank=True)
    attribution = models.CharField(max_length=250, blank=True)
    approximate = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["shift", "action"], name="unique_shift_action_evidence"
            )
        ]


class AttendanceReview(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey("payroll.Organization", on_delete=models.CASCADE)
    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    shift = models.ForeignKey(
        "payroll.AttendanceShift",
        null=True,
        on_delete=models.PROTECT,
        related_name="reviews",
    )
    site = models.ForeignKey("payroll.WorkSite", null=True, on_delete=models.PROTECT)
    kind = models.CharField(
        max_length=24,
        choices=[
            ("correction", "Correction"),
            ("outside_exception", "Outside exception"),
            ("absence", "Confirmed absence"),
        ],
    )
    action = models.CharField(max_length=3, default="in")
    date = models.DateField(null=True)
    proposed_at = models.DateTimeField(null=True)
    reason = models.TextField()
    request_id = models.UUIDField()
    status = models.CharField(max_length=12, default="pending")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    review_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True)
    expires_at = models.DateTimeField(null=True)
    consumed_at = models.DateTimeField(null=True)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "requested_by", "request_id"],
                name="unique_attendance_review_request",
            )
        ]
