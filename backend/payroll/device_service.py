"""Tenant-serialized lifecycle and attendance operations; callers use atomic blocks.

Lock order: Organization, User (numeric order if several), AttendanceDevice,
DeviceChallenge. The organization lock also serializes same-key approvals for
separate employees and policy readiness checks with approval/revocation.
No network, provider or other external I/O runs inside these transactions.
"""
import secrets
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from .attendance import AttendanceConflict, AttendanceScanSerializer, event, record_attendance, verify_location
from .device_models import AttendanceDevice, DeviceAudit, DeviceChallenge, DevicePolicy
from .device_security import public_key, signing_message, verify_signature
from .models import AttendanceShift, EmployeeProfile, Organization, WorkSite
from .tenancy import organization_for
from .organization_access import roles_for, has_role


class DeviceRateLimit(APIException):
    status_code = 429
    default_detail = 'Too many device challenges. Wait one minute and retry.'


def member_query(org):
    return Q(organization=org) | Q(organizations=org) | Q(owned_organizations=org)


def is_member(user, org):
    return bool(roles_for(user, org))


def require_actor(request, org):
    if not is_member(request.user, org):
        raise PermissionDenied('Active organization membership is required.')


def require_manager(request, org, admin_only=False):
    require_actor(request, org)
    if not has_role(request.user, org, *(('ADMIN',) if admin_only else ('ADMIN', 'HR'))):
        raise PermissionDenied('Only authorized organization managers can perform this action.')


def eligible(user, org):
    if not is_member(user, org) or not EmployeeProfile.objects.filter(user=user, department__organization=org).exists():
        raise PermissionDenied('An active payroll employee in this organization is required.')


def locked_context(request, target_id=None):
    org = Organization.objects.select_for_update().get(pk=organization_for(request).pk)
    ids = sorted({request.user.pk, target_id or request.user.pk})
    users = {u.pk: u for u in get_user_model().objects.select_for_update().filter(pk__in=ids).order_by('pk')}
    # Reload actor state rather than trusting an authentication object from before locks.
    request.user = users[request.user.pk]
    require_actor(request, org)
    if (target_id or request.user.pk) not in users:
        raise ValidationError({'employee': 'Employee is unavailable.'})
    return org, users[target_id or request.user.pk]


def readiness(org, employee):
    users = get_user_model().objects.filter(is_active=True, payroll_profile__department__organization=org).filter(member_query(org)).distinct()
    user_ids = {user.pk for user in get_user_model().objects.filter(is_active=True, payroll_profile__department__organization=org) if is_member(user, org)}
    approved = set(AttendanceDevice.objects.filter(organization=org, status='active', employee_id__in=user_ids).values_list('employee_id', flat=True))
    manager_ids = {u.pk for u in get_user_model().objects.filter(is_active=True) if has_role(u, org, 'ADMIN', 'HR')}
    from .attendance_service import can_manage
    managers = list(get_user_model().objects.filter(pk__in=manager_ids))
    employees = list(get_user_model().objects.filter(pk__in=user_ids))
    independent = bool(managers) and all(any(m.pk != u.pk and can_manage(m, org, u) for m in managers) for u in employees)
    return {'required': DevicePolicy.objects.filter(organization=org, required=True).exists(),
            'organization_id': org.pk, 'employee_id': employee.pk, 'active_employees': len(user_ids),
            'approved_employees': len(approved), 'missing_employees': len(user_ids - approved),
            'independent_approver_available': independent}


def audit(org, actor, name, reason, device=None):
    DeviceAudit.objects.create(organization=org, actor=actor, employee_id=device.employee_id if device else None,
                              device=device, fingerprint=device.fingerprint if device else '', event=name, reason=reason)


def new_challenge(org, user, purpose, payload, device=None):
    now = timezone.now()
    if DeviceChallenge.objects.filter(organization=org, employee=user, created_at__gte=now - timedelta(minutes=1)).count() >= 20:
        raise DeviceRateLimit()
    challenge = DeviceChallenge(organization=org, employee=user, purpose=purpose, payload=payload,
                                device=device, nonce=secrets.token_urlsafe(32), expires_at=now + timedelta(seconds=60))
    challenge.message = signing_message(challenge)
    challenge.save()
    return challenge


def key_available(org, user, fingerprint):
    rows = AttendanceDevice.objects.filter(organization=org, fingerprint=fingerprint)
    if rows.filter(status='active').exists():
        raise AttendanceConflict('This key is already active. Generate a new phone key for a replacement.')
    if rows.filter(employee=user, status='pending').exists():
        raise AttendanceConflict('This phone already awaits approval. Open its existing registration.')
    if rows.filter(status='revoked').exists():
        raise AttendanceConflict('This key was revoked. Generate a new phone key and request approval.')
    if AttendanceDevice.objects.filter(organization=org, employee=user, status='pending').count() >= 3:
        raise AttendanceConflict('Three phone registrations already await approval. Ask a manager to review them.')


def owned_challenge(org, user, challenge_id, purpose):
    challenge = DeviceChallenge.objects.select_for_update().filter(pk=challenge_id, organization=org, employee=user).first()
    if not challenge:
        raise PermissionDenied('This device challenge is unavailable to this employee and organization.')
    if challenge.purpose != purpose or challenge.message != signing_message(challenge):
        raise ValidationError({'challenge_id': 'The challenge purpose or stored bindings are invalid.'})
    return challenge


def verify_live_challenge(challenge):
    if challenge.invalidated_at:
        raise AttendanceConflict('This device challenge was revoked. Request a fresh challenge.')
    if challenge.expires_at <= timezone.now():
        raise ValidationError({'challenge_id': 'The challenge expired. Request a fresh challenge.'})


def register_device(org, user, challenge_id, signature):
    eligible(user, org)
    challenge = owned_challenge(org, user, challenge_id, 'registration')
    verify_signature(challenge.payload['public_key'], challenge.message, signature)
    if challenge.consumed_at:
        device = AttendanceDevice.objects.get(pk=challenge.result_device_id)
        if device.status == 'revoked':
            raise AttendanceConflict('This phone was revoked. Generate a new key and request approval.')
        return device
    verify_live_challenge(challenge)
    _, fingerprint = public_key(challenge.payload['public_key'])
    key_available(org, user, fingerprint)
    device = AttendanceDevice.objects.create(organization=org, employee=user, label=challenge.payload['label'],
                                public_key=challenge.payload['public_key'], fingerprint=fingerprint)
    challenge.consumed_at = timezone.now()
    challenge.result_device = device
    challenge.save(update_fields=['consumed_at', 'result_device'])
    audit(org, user, 'registration', 'Phone possession verified; awaiting independent approval.', device)
    return device


def invalidate_devices(org, ids, now):
    DeviceChallenge.objects.filter(organization=org, device_id__in=ids, invalidated_at__isnull=True).update(invalidated_at=now)


def review_device(request, org, user, device_id, data):
    require_manager(request, org)
    from .attendance_service import can_manage
    if not can_manage(request.user, org, user):
        raise PermissionDenied('Employee is outside your attendance management scope.')
    device = AttendanceDevice.objects.select_for_update().filter(pk=device_id, organization=org, employee=user).first()
    if not device:
        raise PermissionDenied('This phone is unavailable in this organization.')
    decision = data['decision']
    if decision == 'approve':
        if request.user.pk == user.pk:
            raise PermissionDenied('Another administrator or HR manager must approve your phone.')
        if not data.get('verified_in_person', False):
            raise ValidationError({'verified_in_person': 'Check the employee and fingerprint in person before approval.'})
        eligible(user, org)
        if device.status != 'pending':
            raise AttendanceConflict('Only a pending phone registration can be approved.')
        if AttendanceDevice.objects.filter(organization=org, fingerprint=device.fingerprint, status='revoked').exists():
            raise AttendanceConflict('This key was revoked. Generate a new key.')
        if AttendanceDevice.objects.filter(organization=org, fingerprint=device.fingerprint, status='active').exclude(employee=user).exists():
            raise AttendanceConflict('This phone key is already approved for another employee.')
    elif decision == 'reject' and device.status != 'pending':
        raise AttendanceConflict('Only a pending phone registration can be rejected.')
    elif decision == 'revoke' and device.status != 'active':
        raise AttendanceConflict('Only an active phone can be revoked.')
    now = timezone.now()
    if decision == 'approve':
        previous = list(AttendanceDevice.objects.select_for_update().filter(organization=org, employee=user, status='active'))
        for old in previous:
            old.status, old.reviewed_at, old.reviewed_by, old.review_reason = 'revoked', now, request.user, data['reason']
            old.save(update_fields=['status', 'reviewed_at', 'reviewed_by', 'review_reason'])
            audit(org, request.user, 'replaced', data['reason'], old)
        invalidate_devices(org, [old.pk for old in previous], now)
    device.status = {'approve': 'active', 'reject': 'rejected', 'revoke': 'revoked'}[decision]
    device.reviewed_at, device.reviewed_by, device.review_reason = now, request.user, data['reason']
    device.save(update_fields=['status', 'reviewed_at', 'reviewed_by', 'review_reason'])
    if decision == 'revoke':
        invalidate_devices(org, [device.pk], now)
    audit(org, request.user, decision, data['reason'], device)
    return device


def active_device(org, user, device_id):
    device = AttendanceDevice.objects.select_for_update().filter(pk=device_id, organization=org, employee=user, status='active').first()
    if not device:
        raise PermissionDenied('Register this attendance phone and obtain manager approval before scanning.')
    return device


def valid_site(org, payload, user=None):
    serializer = AttendanceScanSerializer(data=payload)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    from .attendance_service import resolve_site
    site = resolve_site(org, data['code'])
    verify_location(data, site, timezone.now(), user)
    return site, data


def used_request(org, user, request_id):
    return AttendanceShift.objects.filter(organization=org, employee=user).filter(Q(check_in_request=request_id) | Q(check_out_request=request_id)).exists()


def submit_attendance(org, user, challenge_id, signature):
    eligible(user, org)
    # Organization lock prevents lifecycle changes while reading the owning device.
    lookup = DeviceChallenge.objects.filter(pk=challenge_id, organization=org, employee=user, purpose='attendance').first()
    if not lookup:
        raise PermissionDenied('This attendance challenge is unavailable to this employee and organization.')
    device = active_device(org, user, lookup.device_id)
    challenge = owned_challenge(org, user, challenge_id, 'attendance')
    verify_signature(device.public_key, challenge.message, signature)
    # Only the original consumed proof authorizes an expired retry. Device is still active.
    if challenge.consumed_at:
        if challenge.invalidated_at or not challenge.attendance_id or not challenge.response:
            raise AttendanceConflict('This attendance proof is no longer available.')
        return challenge.response
    verify_live_challenge(challenge)
    site, data = valid_site(org, challenge.payload, user)
    if used_request(org, user, data['request_id']):
        raise AttendanceConflict('This request UUID is already used. Start a new attendance scan.')
    now = timezone.now()
    shift = record_attendance(org, user, site, data['action'], data['request_id'], now)
    from .attendance_service import save_evidence
    save_evidence(shift, site, user, data, now, device)
    challenge.consumed_at, challenge.attendance, challenge.response = now, shift, event(shift, data['action'])
    challenge.save(update_fields=['consumed_at', 'attendance', 'response'])
    return challenge.response
