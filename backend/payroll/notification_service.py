"""Durable outbox. Provider I/O only occurs after the short job claim commits."""
import hashlib
import json
import uuid
from threading import RLock
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .notification_models import Notification, NotificationPreference, PushDevice, OperationsJob
from .organization_access import roles_for
from .operations_exceptions import DeferredOperationsJob

HANDLERS = {}
_FIREBASE_APP_LOCK = RLock()


def register_job_handler(kind, handler):
    HANDLERS[kind] = handler


def enqueue_job(kind, event_key, payload):
    return OperationsJob.objects.get_or_create(kind=kind, event_key=event_key, defaults={'payload': payload})[0]


@transaction.atomic
def notify(org, recipient, event_key, category, title, body, target_type, target_id, action_required=False):
    if not roles_for(recipient, org):
        raise ValueError('Recipient must be an active organization member.')
    if category not in {'attendance', 'leave', 'expense', 'payroll', 'system'}:
        raise ValueError('Unknown notification category.')
    item, created = Notification.objects.get_or_create(organization=org, recipient=recipient, event_key=event_key, defaults=dict(category=category, title=title, body=body, target_type=target_type, target_id=str(target_id), action_required=action_required))
    if created:
        enqueue_job('push', str(item.pk), {'notification_id': str(item.pk)})
    return item


@transaction.atomic
def register_device(user, token, platform):
    digest = hashlib.sha256(token.encode()).hexdigest()
    device, _ = PushDevice.objects.update_or_create(token_hash=digest, defaults={'user': user, 'token': token, 'platform': platform, 'active': True})
    return device


def firebase_readiness():
    project = getattr(settings, 'FIREBASE_PROJECT_ID', '')
    if not project:
        return False, 'unconfigured'
    try:
        import google.auth
        credentials, adc_project = google.auth.default(scopes=['https://www.googleapis.com/auth/firebase.messaging'])
        credential_project = getattr(credentials, 'project_id', None) or adc_project
        if credential_project and credential_project != project:
            return False, 'project_mismatch'
    except Exception:
        return False, 'credentials_unavailable'
    return True, 'configured'


def send_fcm(token, data):
    """Send data-only FCM HTTP v1 messages through the official Admin SDK.

    The worker owns retry scheduling. SDK transport calls have a bounded
    timeout; invalid registration tokens are permanent failures.
    """
    import firebase_admin
    import google.auth
    from firebase_admin import messaging

    project = getattr(settings, 'FIREBASE_PROJECT_ID', '')
    if not project:
        raise ValueError('Firebase project is not configured')
    credentials, adc_project = google.auth.default(
        scopes=['https://www.googleapis.com/auth/firebase.messaging'],
    )
    credential_project = getattr(credentials, 'project_id', None) or adc_project
    if credential_project and credential_project != project:
        raise ValueError('Firebase credential project mismatch')

    # A named app avoids changing another SDK consumer's default application.
    # Worker configuration and ADC are fixed for the lifetime of the process.
    app_name = 'payroll-messaging-' + hashlib.sha256(project.encode()).hexdigest()[:20]
    with _FIREBASE_APP_LOCK:
        try:
            app = firebase_admin.get_app(app_name)
        except ValueError:
            app = firebase_admin.initialize_app(
                credentials,
                {'projectId': project, 'httpTimeout': 20},
                name=app_name,
            )
    try:
        messaging.send(messaging.Message(token=token, data=data), app=app)
    except messaging.UnregisteredError:
        return 'invalid_token'
    return 'delivered'


def push_job(payload):
    item = Notification.objects.select_related('recipient', 'organization').filter(pk=payload.get('notification_id')).first()
    if not item or not roles_for(item.recipient, item.organization):
        return 'recipient_unavailable'
    pref = NotificationPreference.objects.filter(organization=item.organization, user=item.recipient, category=item.category).first()
    if pref and not pref.push_enabled:
        return 'disabled'
    ready, _ = firebase_readiness()
    devices = list(PushDevice.objects.filter(user=item.recipient, active=True))
    if not devices:
        return 'processed'
    if not ready:
        raise RuntimeError('provider_unconfigured')
    # Query current token ownership at delivery, never snapshot tokens in jobs.
    for device in devices:
        if not PushDevice.objects.filter(pk=device.pk, user=item.recipient, active=True, updated_at=device.updated_at).exists():
            continue
        outcome = send_fcm(device.token, {'notification_id': str(item.pk), 'category': item.category})
        if outcome == 'invalid_token':
            PushDevice.objects.filter(pk=device.pk, user=item.recipient, updated_at=device.updated_at).update(active=False)
    return 'processed'


register_job_handler('push', push_job)


def claim_job():
    now = timezone.now()
    with transaction.atomic():
        job = OperationsJob.objects.select_for_update(skip_locked=True).filter(Q(status='pending', available_at__lte=now) | Q(status='running', leased_until__lte=now)).order_by('available_at', 'created_at').first()
        if not job:
            return None
        if job.attempts >= 8:
            job.status = 'failed'
            job.result = 'attempts_exhausted'
            job.save(update_fields=['status', 'result'])
            return None
        job.status = 'running'
        job.attempts += 1
        job.lease_token = uuid.uuid4()
        job.leased_until = now + timedelta(seconds=120)
        job.save(update_fields=['status', 'attempts', 'lease_token', 'leased_until'])
        return job


def process_one():
    job = claim_job()
    if job is None:
        return False
    try:
        handler = HANDLERS.get(job.kind)
        if handler is None:
            raise RuntimeError('handler_unconfigured')
        result = handler(job.payload)
        values = {'status': 'complete', 'result': result if result in {'processed', 'disabled', 'recipient_unavailable'} else 'processed'}
    except DeferredOperationsJob as deferred:
        # Capacity contention is not a provider failure. Return the attempt
        # consumed by claiming, preserving the bounded delivery-failure budget.
        values = {
            'status': 'pending',
            'attempts': max(0, job.attempts - 1),
            'result': 'deferred',
            'available_at': timezone.now() + timedelta(seconds=deferred.delay_seconds),
        }
    except Exception:
        # Never persist raw exceptions, credential strings, tokens or provider payloads.
        values = {'status': 'failed' if job.attempts >= 8 else 'pending', 'result': 'delivery_unavailable', 'available_at': timezone.now() + timedelta(seconds=min(15 * 2 ** (job.attempts - 1), 3600))}
    values.update(lease_token=None, leased_until=None)
    OperationsJob.objects.filter(pk=job.pk, lease_token=job.lease_token, status='running').update(**values)
    return True
