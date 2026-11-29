"""Approved public keys and short-lived possession challenges; no private keys."""
from uuid import uuid4
from django.conf import settings
from django.db import models


class DevicePolicy(models.Model):
    organization = models.OneToOneField('Organization', on_delete=models.CASCADE)
    required = models.BooleanField(default=False)


class AttendanceDevice(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey('Organization', on_delete=models.CASCADE)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    label = models.CharField(max_length=100)
    public_key = models.CharField(max_length=256)
    fingerprint = models.CharField(max_length=64)
    status = models.CharField(max_length=16, default='pending', choices=[(s, s) for s in ('pending', 'active', 'rejected', 'revoked')])
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name='+')
    review_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['organization', 'employee'], condition=models.Q(status='active'), name='one_active_attendance_device'),
            models.UniqueConstraint(fields=['organization', 'fingerprint'], condition=models.Q(status='active'), name='one_active_attendance_key'),
            models.UniqueConstraint(fields=['organization', 'employee', 'fingerprint'], condition=models.Q(status='pending'), name='one_pending_attendance_key'),
        ]


class DeviceChallenge(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey('Organization', on_delete=models.CASCADE)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    purpose = models.CharField(max_length=16, choices=[('registration', 'registration'), ('attendance', 'attendance')])
    device = models.ForeignKey(AttendanceDevice, on_delete=models.PROTECT, null=True, related_name='+')
    nonce = models.CharField(max_length=64)
    payload = models.JSONField()
    message = models.TextField()
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    consumed_at = models.DateTimeField(null=True)
    invalidated_at = models.DateTimeField(null=True)
    result_device = models.ForeignKey(AttendanceDevice, on_delete=models.PROTECT, null=True, related_name='+')
    attendance = models.ForeignKey('AttendanceShift', on_delete=models.PROTECT, null=True)
    response = models.JSONField(null=True)

    class Meta:
        indexes = [models.Index(fields=['organization', 'employee', 'created_at'], name='device_challenge_rate_idx')]


class DeviceAudit(models.Model):
    organization = models.ForeignKey('Organization', on_delete=models.CASCADE)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name='+')
    device = models.ForeignKey(AttendanceDevice, on_delete=models.PROTECT, null=True)
    event = models.CharField(max_length=32)
    fingerprint = models.CharField(max_length=64, blank=True)
    reason = models.CharField(max_length=500)
    recorded_at = models.DateTimeField(auto_now_add=True)
