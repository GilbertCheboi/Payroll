"""Real P-256 possession proofs through the public attendance APIs."""
import base64
from datetime import timedelta
from uuid import uuid4

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Department, EmployeeProfile, Organization, WorkSite


class DeviceAttendanceTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Devices', kra_pin='P000009001A')
        self.other_org = Organization.objects.create(name='Other', kra_pin='P000009002A')
        self.department = Department.objects.create(organization=self.org, name='Staff', code='staff')
        self.employee = self.member('employee')
        self.admin = self.member('admin', 'ADMIN')
        self.hr = self.member('hr', 'HR')
        self.outsider = get_user_model().objects.create_user(username='outsider', role='ADMIN', organization=self.other_org)
        self.site = WorkSite.objects.create(organization=self.org, name='Office', latitude=-1.2864,
                                           longitude=36.8172, radius_metres=100)
        self.client = APIClient()
        self.client.force_authenticate(self.employee)

    def member(self, name, role='EMPLOYEE'):
        user = get_user_model().objects.create_user(username=name, role=role, organization=self.org)
        EmployeeProfile.objects.create(user=user, department=self.department, employee_id=name,
                                       joining_date='2025-01-01', base_salary=10000)
        return user

    def key(self, curve=None):
        return ec.generate_private_key(curve or ec.SECP256R1())

    def public(self, key):
        return base64.b64encode(key.public_key().public_bytes(serialization.Encoding.DER,
                                    serialization.PublicFormat.SubjectPublicKeyInfo)).decode()

    def sign(self, key, message):
        return base64.b64encode(key.sign(message.encode(), ec.ECDSA(hashes.SHA256()))).decode()

    def challenge(self, key=None, **changes):
        key = key or self.key()
        response = self.client.post('/api/attendance/device-registration-challenges/',
                    {'public_key': self.public(key), 'label': 'My phone', **changes}, format='json')
        self.assertEqual(response.status_code, 201, getattr(response, 'data', response.content))
        return key, response.data

    def register(self, key=None):
        key, challenge = self.challenge(key)
        response = self.client.post('/api/attendance/devices/',
            {'challenge_id': challenge['id'], 'signature': self.sign(key, challenge['message'])}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['status'], 'pending')
        return key, response.data

    def review(self, device, decision='approve', actor=None, **changes):
        self.client.force_authenticate(actor or self.admin)
        response = self.client.post(f"/api/attendance/devices/{device['id']}/review/",
            {'decision': decision, 'reason': 'Identity and fingerprint checked', 'verified_in_person': True, **changes}, format='json')
        self.client.force_authenticate(self.employee)
        return response

    def approved(self):
        key, device = self.register()
        response = self.review(device)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['status'], 'active')
        return key, response.data

    def payload(self, device, **changes):
        return {'code': f'payroll-site:{self.site.qr_token}', 'action': 'in',
                'latitude': self.site.latitude, 'longitude': self.site.longitude, 'accuracy': 7,
                'measured_at': timezone.now().isoformat(), 'request_id': str(uuid4()),
                'device_id': device['id'], **changes}

    def attendance_challenge(self, device, **changes):
        response = self.client.post('/api/attendance/device-challenges/', self.payload(device, **changes), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def submit(self, key, challenge, **changes):
        return self.client.post('/api/attendance/device-submit/', {'challenge_id': challenge['id'],
            'signature': self.sign(key, challenge['message']), **changes}, format='json')

    def test_real_key_registration_is_pending_and_retries_are_verified(self):
        key, challenge = self.challenge()
        body = {'challenge_id': challenge['id'], 'signature': self.sign(key, challenge['message'])}
        first = self.client.post('/api/attendance/devices/', body, format='json')
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data['status'], 'pending')
        self.assertEqual(self.client.post('/api/attendance/devices/', body, format='json').data, first.data)
        body['signature'] = self.sign(self.key(), challenge['message'])
        self.assertEqual(self.client.post('/api/attendance/devices/', body, format='json').status_code, 400)
        self.assertNotIn('public_key', first.data)

    def test_unsigned_and_wrong_key_cannot_register(self):
        key, challenge = self.challenge()
        for signature in ['', '!', self.sign(self.key(), challenge['message'])]:
            response = self.client.post('/api/attendance/devices/', {'challenge_id': challenge['id'],
                                         'signature': signature}, format='json')
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get('/api/attendance/devices/').data['count'], 0)

    def test_admin_and_hr_approve_others_but_not_self(self):
        _, device = self.register()
        self.assertEqual(self.review(device, actor=self.hr).status_code, 200)
        self.client.force_authenticate(self.admin)
        _, own = self.register()
        self.assertEqual(self.review(own, actor=self.admin).status_code, 403)
        self.assertEqual(self.review(own, actor=self.hr).status_code, 200)

    def test_employees_and_other_tenants_cannot_approve(self):
        _, device = self.register()
        self.assertEqual(self.review(device, actor=self.employee).status_code, 403)
        self.assertEqual(self.review(device, actor=self.outsider).status_code, 403)

    def test_approval_requires_in_person_check_and_reason(self):
        _, device = self.register()
        self.assertEqual(self.review(device, verified_in_person=False).status_code, 400)
        self.assertEqual(self.review(device, reason=' ').status_code, 400)
        self.assertEqual(self.review(device, reason='x' * 501).status_code, 400)

    def test_policy_off_legacy_works(self):
        policy = self.client.get('/api/attendance/device-policy/')
        self.assertEqual(policy.status_code, 200)
        self.assertFalse(policy.data['required'])
        self.assertEqual(policy.data['employee_id'], self.employee.pk)
        self.assertEqual(self.client.post('/api/attendance/', self.payload({'id': str(uuid4())}), format='json').status_code, 201)

    def test_signed_check_in_and_exact_retry(self):
        key, device = self.approved()
        challenge = self.attendance_challenge(device)
        first = self.submit(key, challenge)
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data['action'], 'in')
        self.assertEqual(self.submit(key, challenge).data, first.data)
        self.assertEqual(self.submit(self.key(), challenge).status_code, 400)

    def test_policy_readiness_admin_only_and_audited(self):
        from .device_models import DeviceAudit
        self.client.force_authenticate(self.hr)
        body = {'required': True, 'reason': 'Pilot ready'}
        self.assertEqual(self.client.patch('/api/attendance/device-policy/', body, format='json').status_code, 403)
        self.client.force_authenticate(self.admin)
        ready = self.client.get('/api/attendance/device-policy/').data
        self.assertEqual((ready['active_employees'], ready['approved_employees'], ready['missing_employees']), (3, 0, 3))
        self.assertTrue(ready['independent_approver_available'])
        self.assertEqual(self.client.patch('/api/attendance/device-policy/', body, format='json').status_code, 409)
        for user in [self.employee, self.admin, self.hr]:
            self.client.force_authenticate(user)
            _, device = self.register()
            self.assertEqual(self.review(device, actor=self.hr if user == self.admin else self.admin).status_code, 200)
        self.client.force_authenticate(self.admin)
        response = self.client.patch('/api/attendance/device-policy/', body, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['required'])
        self.assertEqual(response.data['missing_employees'], 0)
        self.assertEqual(DeviceAudit.objects.filter(event='policy_enabled', actor=self.admin).count(), 1)
        self.assertEqual(self.client.patch('/api/attendance/device-policy/', {'required': False, 'reason': 'Pilot paused'}, format='json').status_code, 200)
        self.assertEqual(DeviceAudit.objects.filter(event='policy_disabled').count(), 1)

    def test_readiness_requires_independent_manager_for_attending_manager(self):
        self.hr.is_active = False
        self.hr.save(update_fields=['is_active'])
        self.assertFalse(self.client.get('/api/attendance/device-policy/').data['independent_approver_available'])
        self.admin.payroll_profile.delete()
        self.assertTrue(self.client.get('/api/attendance/device-policy/').data['independent_approver_available'])

    def test_enforced_legacy_rejects_previously_used_uuid(self):
        from .device_models import DevicePolicy
        payload = self.payload({'id': str(uuid4())})
        self.assertEqual(self.client.post('/api/attendance/', payload, format='json').status_code, 201)
        DevicePolicy.objects.create(organization=self.org, required=True)
        self.assertEqual(self.client.post('/api/attendance/', payload, format='json').status_code, 403)
        self.assertEqual(self.client.post('/api/attendance/', self.payload({'id': str(uuid4())}), format='json').status_code, 403)

    def test_registration_rejects_noncanonical_or_wrong_curve_keys_and_labels(self):
        from .device_models import DeviceChallenge
        for changes in [{'public_key': self.public(self.key(ec.SECP384R1()))}, {'public_key': 'a' * 257},
                        {'public_key': 'not base64'}, {'public_key': self.public(self.key()) + '\n'},
                        {'label': ' '}, {'label': 'x' * 101}]:
            response = self.client.post('/api/attendance/device-registration-challenges/',
                {'public_key': self.public(self.key()), 'label': 'Phone', **changes}, format='json')
            self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(DeviceChallenge.objects.count(), 0)

    def test_signature_bounds_der_and_unknown_input_are_rejected_without_writes(self):
        from .device_models import AttendanceDevice, DeviceChallenge
        key, challenge = self.challenge()
        for signature in ['x' * 129, base64.b64encode(b'not a DER signature').decode(), self.sign(key, 'different message')]:
            self.assertEqual(self.client.post('/api/attendance/devices/', {'challenge_id': challenge['id'], 'signature': signature}, format='json').status_code, 400)
        self.assertEqual(self.client.post('/api/attendance/devices/', {'challenge_id': challenge['id'], 'signature': self.sign(key, challenge['message']), 'public_key': self.public(key)}, format='json').status_code, 400)
        self.assertFalse(AttendanceDevice.objects.exists())
        self.assertIsNone(DeviceChallenge.objects.get(pk=challenge['id']).consumed_at)

    def test_expired_registration_has_no_side_effects(self):
        from .device_models import AttendanceDevice, DeviceChallenge
        key, challenge = self.challenge()
        DeviceChallenge.objects.filter(pk=challenge['id']).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.post('/api/attendance/devices/', {'challenge_id': challenge['id'], 'signature': self.sign(key, challenge['message'])}, format='json').status_code, 400)
        self.assertFalse(AttendanceDevice.objects.exists())
        self.assertIsNone(DeviceChallenge.objects.get(pk=challenge['id']).consumed_at)

    def test_pending_limit_and_duplicate_fingerprint(self):
        from .device_models import AttendanceDevice
        key, _ = self.register()
        response = self.client.post('/api/attendance/device-registration-challenges/', {'public_key': self.public(key), 'label': 'Duplicate'}, format='json')
        self.assertEqual(response.status_code, 409)
        self.register()
        self.register()
        self.assertEqual(self.client.post('/api/attendance/device-registration-challenges/', {'public_key': self.public(self.key()), 'label': 'Fourth'}, format='json').status_code, 409)
        self.assertEqual(AttendanceDevice.objects.filter(status='pending').count(), 3)

    def test_pending_limit_rechecked_when_challenges_precede_registrations(self):
        from .device_models import AttendanceDevice
        challenges = [self.challenge() for _ in range(4)]
        for index, (key, challenge) in enumerate(challenges):
            response = self.client.post('/api/attendance/devices/', {'challenge_id': challenge['id'], 'signature': self.sign(key, challenge['message'])}, format='json')
            self.assertEqual(response.status_code, 201 if index < 3 else 409)
        self.assertEqual(AttendanceDevice.objects.count(), 3)

    def test_challenge_creation_rate_limit_counts_both_purposes(self):
        from .device_models import DeviceChallenge
        key, device = self.approved()  # one registration challenge
        for _ in range(19):
            self.attendance_challenge(device)
        self.assertEqual(self.client.post('/api/attendance/device-challenges/', self.payload(device), format='json').status_code, 429)
        self.assertEqual(self.client.post('/api/attendance/device-registration-challenges/', {'public_key': self.public(self.key()), 'label': 'New phone'}, format='json').status_code, 429)
        self.assertEqual(DeviceChallenge.objects.count(), 20)

    def test_replacement_preserves_working_phone_until_approved_and_invalidates_old_proofs(self):
        from .device_models import AttendanceDevice, DeviceAudit
        old_key, old = self.approved()
        challenge = self.attendance_challenge(old)
        _, replacement = self.register()
        self.assertEqual(AttendanceDevice.objects.get(pk=old['id']).status, 'active')
        self.assertEqual(self.review(replacement).status_code, 200)
        self.assertEqual(AttendanceDevice.objects.get(pk=old['id']).status, 'revoked')
        self.assertEqual(self.submit(old_key, challenge).status_code, 403)
        self.assertEqual(self.review(old).status_code, 409)
        self.assertEqual(self.client.post('/api/attendance/device-registration-challenges/', {'public_key': self.public(old_key), 'label': 'Old key'}, format='json').status_code, 409)
        self.assertEqual(DeviceAudit.objects.filter(event='replaced', fingerprint=old['fingerprint']).count(), 1)

    def test_rejection_keeps_active_device_and_revocation_blocks_signed_retry(self):
        from .device_models import AttendanceDevice
        key, device = self.approved()
        _, pending = self.register()
        self.assertEqual(self.review(pending, decision='reject').status_code, 200)
        self.assertEqual(AttendanceDevice.objects.get(pk=device['id']).status, 'active')
        challenge = self.attendance_challenge(device)
        self.assertEqual(self.submit(key, challenge).status_code, 201)
        self.assertEqual(self.review(device, decision='revoke').status_code, 200)
        self.assertEqual(self.submit(key, challenge).status_code, 403)

    def test_same_key_cannot_be_approved_for_different_employees(self):
        key, first = self.register()
        self.client.force_authenticate(self.hr)
        _, second = self.register(key)
        self.assertEqual(first['fingerprint'], second['fingerprint'])
        self.assertEqual(self.review(first).status_code, 200)
        self.assertEqual(self.review(second).status_code, 409)

    def test_registration_proof_bound_to_employee_org_purpose_and_stored_payload(self):
        from .device_models import DeviceChallenge
        key, challenge = self.challenge()
        proof = {'challenge_id': challenge['id'], 'signature': self.sign(key, challenge['message'])}
        self.client.force_authenticate(self.hr)
        self.assertEqual(self.client.post('/api/attendance/devices/', proof, format='json').status_code, 403)
        self.client.force_authenticate(self.outsider)
        self.assertEqual(self.client.post('/api/attendance/devices/', proof, format='json').status_code, 403)
        self.client.force_authenticate(self.employee)
        self.assertEqual(self.client.post('/api/attendance/device-submit/', proof, format='json').status_code, 403)
        row = DeviceChallenge.objects.get(pk=challenge['id'])
        row.payload['label'] = 'Altered'
        row.save(update_fields=['payload'])
        self.assertEqual(self.client.post('/api/attendance/devices/', proof, format='json').status_code, 400)

    def test_attendance_requires_approved_own_device_even_with_policy_off(self):
        _, pending = self.register()
        self.assertEqual(self.client.post('/api/attendance/device-challenges/', self.payload(pending), format='json').status_code, 403)
        self.assertEqual(self.review(pending).status_code, 200)
        self.client.force_authenticate(self.hr)
        self.assertEqual(self.client.post('/api/attendance/device-challenges/', self.payload(pending), format='json').status_code, 403)

    def test_inactive_or_nonmember_employee_and_inactive_actor_are_denied(self):
        _, device = self.register()
        self.employee.is_active = False
        self.employee.save(update_fields=['is_active'])
        self.assertEqual(self.review(device).status_code, 403)
        self.assertEqual(self.client.get('/api/attendance/devices/').status_code, 403)
        self.employee.is_active = True
        self.employee.organization = self.other_org
        self.employee.save(update_fields=['is_active', 'organization'])
        self.assertEqual(self.review(device).status_code, 403)
        self.admin.is_active = False
        self.admin.save(update_fields=['is_active'])
        self.assertEqual(self.review(device).status_code, 403)

    def test_manager_membership_supports_selected_organization(self):
        self.admin.organization = self.other_org
        self.admin.save(update_fields=['organization'])
        self.admin.organizations.add(self.org)
        _, device = self.register()
        self.client.force_authenticate(self.admin)
        response = self.client.post(f"/api/attendance/devices/{device['id']}/review/", {'decision': 'approve',
            'reason': 'Checked employee', 'verified_in_person': True}, HTTP_X_ORGANIZATION_ID=str(self.org.pk), format='json')
        self.assertEqual(response.status_code, 200, response.data)

    def test_expired_attendance_rejected_but_consumed_signed_retry_survives_expiry(self):
        from .device_models import DeviceChallenge
        key, device = self.approved()
        challenge = self.attendance_challenge(device)
        DeviceChallenge.objects.filter(pk=challenge['id']).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.submit(key, challenge).status_code, 400)
        challenge = self.attendance_challenge(device)
        first = self.submit(key, challenge)
        self.assertEqual(first.status_code, 201)
        DeviceChallenge.objects.filter(pk=challenge['id']).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.submit(key, challenge).data, first.data)
        self.assertEqual(self.submit(self.key(), challenge).status_code, 400)

    def test_attendance_proof_cannot_be_used_for_other_user_or_purpose(self):
        key, device = self.approved()
        challenge = self.attendance_challenge(device)
        proof = {'challenge_id': challenge['id'], 'signature': self.sign(key, challenge['message'])}
        self.client.force_authenticate(self.hr)
        self.assertEqual(self.client.post('/api/attendance/device-submit/', proof, format='json').status_code, 403)
        self.client.force_authenticate(self.outsider)
        self.assertEqual(self.client.post('/api/attendance/device-submit/', proof, format='json').status_code, 403)
        self.client.force_authenticate(self.employee)
        self.assertEqual(self.client.post('/api/attendance/devices/', proof, format='json').status_code, 400)
        self.assertEqual(self.submit(key, challenge).status_code, 201)

    def test_stored_attendance_payload_and_device_bindings_cannot_be_tampered(self):
        from .device_models import DeviceChallenge
        key, device = self.approved()
        challenge = self.attendance_challenge(device)
        row = DeviceChallenge.objects.get(pk=challenge['id'])
        row.payload['action'] = 'out'
        row.save(update_fields=['payload'])
        self.assertEqual(self.submit(key, challenge).status_code, 400)
        self.assertIsNone(DeviceChallenge.objects.get(pk=row.pk).consumed_at)

    def test_submit_rejects_replacement_payload_instead_of_using_unsigned_fields(self):
        key, device = self.approved()
        challenge = self.attendance_challenge(device)
        self.assertEqual(self.submit(key, challenge, action='out').status_code, 400)
        self.assertEqual(self.submit(key, challenge).status_code, 201)

    def test_gps_accuracy_freshness_and_qr_are_checked_at_issue(self):
        from .device_models import DeviceChallenge
        _, device = self.approved()
        before = DeviceChallenge.objects.count()
        for changes in [{'accuracy': 51}, {'accuracy': 0},
                        {'measured_at': (timezone.now() - timedelta(seconds=61)).isoformat()},
                        {'measured_at': (timezone.now() + timedelta(seconds=11)).isoformat()},
                        {'code': f'payroll-site:{uuid4()}'}, {'latitude': 91}]:
            self.assertEqual(self.client.post('/api/attendance/device-challenges/', self.payload(device, **changes), format='json').status_code, 400)
        self.assertEqual(DeviceChallenge.objects.count(), before)
        self.site.radius_metres = 10
        self.site.save(update_fields=['radius_metres'])
        self.assertEqual(self.client.post('/api/attendance/device-challenges/', self.payload(device, accuracy=11), format='json').status_code, 400)

    def test_qr_rotation_and_location_expiry_are_rechecked_at_commit(self):
        from .device_models import DeviceChallenge
        key, device = self.approved()
        challenge = self.attendance_challenge(device)
        self.site.qr_token = uuid4()
        self.site.save(update_fields=['qr_token'])
        self.assertEqual(self.submit(key, challenge).status_code, 400)
        challenge = self.attendance_challenge(device, measured_at=(timezone.now() - timedelta(seconds=59)).isoformat())
        # Simulate elapsed server time without altering the signed payload.
        from unittest.mock import patch
        future = timezone.now() + timedelta(seconds=2)
        with patch('payroll.device_service.timezone.now', return_value=future):
            self.assertEqual(self.submit(key, challenge).status_code, 400)
        self.assertIsNone(DeviceChallenge.objects.get(pk=challenge['id']).consumed_at)

    def test_request_uuid_conflict_between_different_challenges_and_legacy_events(self):
        from .models import AttendanceShift
        key, device = self.approved()
        request_id = str(uuid4())
        first = self.attendance_challenge(device, request_id=request_id)
        second = self.attendance_challenge(device, request_id=request_id)
        self.assertEqual(self.submit(key, first).status_code, 201)
        self.assertEqual(self.submit(key, second).status_code, 409)
        self.assertEqual(AttendanceShift.objects.count(), 1)
        self.assertEqual(self.client.post('/api/attendance/device-challenges/', self.payload(device, action='out', request_id=request_id), format='json').status_code, 409)

    def test_legacy_record_created_after_challenge_is_not_returned_by_signed_submit(self):
        key, device = self.approved()
        payload = self.payload(device)
        challenge = self.client.post('/api/attendance/device-challenges/', payload, format='json').data
        self.assertEqual(self.client.post('/api/attendance/', payload, format='json').status_code, 201)
        self.assertEqual(self.submit(key, challenge).status_code, 409)

    def test_signed_checkout_preserves_original_checkin_retry_response(self):
        key, device = self.approved()
        first = self.attendance_challenge(device)
        original = self.submit(key, first)
        second = self.attendance_challenge(device, action='out')
        self.assertEqual(self.submit(key, second).status_code, 201)
        self.site.name = 'Renamed'
        self.site.save(update_fields=['name'])
        self.assertEqual(self.submit(key, first).data, original.data)
        self.assertFalse(self.client.get('/api/attendance/').data['checked_in'])

    def test_lists_are_paginated_tenant_scoped_and_never_expose_key(self):
        _, own = self.register()
        self.client.force_authenticate(self.hr)
        self.register()
        response = self.client.get('/api/attendance/devices/')
        self.assertEqual(response.data['count'], 2)
        self.assertEqual(set(response.data), {'count', 'next', 'previous', 'results'})
        for row in response.data['results']:
            self.assertNotIn('public_key', row)
            self.assertEqual(len(row['fingerprint']), 64)
        self.assertEqual(self.client.get(f'/api/attendance/devices/?employee_id={self.employee.pk}').data['count'], 1)
        self.client.force_authenticate(self.employee)
        self.assertEqual(self.client.get('/api/attendance/devices/').data['count'], 1)
        self.assertEqual(self.client.get(f'/api/attendance/devices/?employee_id={self.hr.pk}').status_code, 403)
        self.assertEqual(self.client.get('/api/attendance/devices/?employee_id=no').status_code, 400)
        self.client.force_authenticate(self.outsider)
        self.assertEqual(self.client.get('/api/attendance/devices/').data['count'], 0)

    def test_billing_guard_covers_every_device_endpoint(self):
        from decimal import Decimal
        from .models import MonthlyInvoice
        _, device = self.register()
        MonthlyInvoice.objects.create(organization=self.org, period_start=timezone.now() - timedelta(days=50),
            period_end=timezone.now() - timedelta(days=20), employee_count=1, amount=Decimal('200'), status='DUE')
        for method, path, body in [('get', 'device-policy/', None), ('patch', 'device-policy/', {'required': False, 'reason': 'x'}),
             ('get', 'devices/', None), ('post', 'device-registration-challenges/', {'public_key': self.public(self.key()), 'label': 'Phone'}),
             ('post', 'devices/', {}), ('post', f"devices/{device['id']}/review/", {}),
             ('post', 'device-challenges/', {}), ('post', 'device-submit/', {})]:
            response = getattr(self.client, method)('/api/attendance/' + path, body, format='json')
            self.assertEqual(response.status_code, 403, (path, response.data))
