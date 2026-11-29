import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone

CATEGORIES = tuple((x, x.title()) for x in ('attendance', 'leave', 'expense', 'payroll', 'system'))


class Notification(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey('payroll.Organization', on_delete=models.CASCADE)
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    event_key = models.CharField(max_length=255)
    category = models.CharField(max_length=20, choices=CATEGORIES)
    title = models.CharField(max_length=150)
    body = models.TextField()
    target_type = models.CharField(max_length=60)
    target_id = models.CharField(max_length=100)
    action_required = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['organization', 'recipient', 'event_key'], name='unique_recipient_notification_event')]
        ordering = ['-created_at', '-id']


class NotificationPreference(models.Model):
    organization = models.ForeignKey('payroll.Organization', on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    category = models.CharField(max_length=20, choices=CATEGORIES)
    push_enabled = models.BooleanField(default=True)
    reminders_enabled = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['organization', 'user', 'category'], name='unique_notification_preference')]


class PushDevice(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    token = models.TextField()
    token_hash = models.CharField(max_length=64, unique=True)
    platform = models.CharField(max_length=10, choices=[('android', 'Android'), ('ios', 'iOS'), ('web', 'Web')])
    active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)


class OperationsJob(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=30)
    event_key = models.CharField(max_length=255)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=12, default='pending')
    attempts = models.PositiveSmallIntegerField(default=0)
    available_at = models.DateTimeField(default=timezone.now)
    leased_until = models.DateTimeField(null=True)
    lease_token = models.UUIDField(null=True)
    result = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['kind', 'event_key'], name='unique_operations_event')]
        indexes = [models.Index(fields=['status', 'available_at'])]
