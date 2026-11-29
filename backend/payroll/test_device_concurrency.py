from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest import skipUnless
from django.db import close_old_connections, connection, connections, transaction
from django.test import TransactionTestCase
from rest_framework.test import APIClient
from .device_models import AttendanceDevice, DeviceChallenge
from .models import AttendanceShift, Organization
from . import test_device_attendance as fixtures

@skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL row locks')
class DeviceConcurrencyTests(TransactionTestCase):
    setUp = fixtures.DeviceAttendanceTests.setUp
    member = fixtures.DeviceAttendanceTests.member
    key = fixtures.DeviceAttendanceTests.key
    public = fixtures.DeviceAttendanceTests.public
    sign = fixtures.DeviceAttendanceTests.sign
    challenge = fixtures.DeviceAttendanceTests.challenge
    register = fixtures.DeviceAttendanceTests.register
    review = fixtures.DeviceAttendanceTests.review
    approved = fixtures.DeviceAttendanceTests.approved
    payload = fixtures.DeviceAttendanceTests.payload
    attendance_challenge = fixtures.DeviceAttendanceTests.attendance_challenge

    def post(self, actor, path, body, barrier=None, started=None):
        close_old_connections()
        try:
            client = APIClient()
            client.force_authenticate(actor)
            if barrier:
                barrier.wait(timeout=10)
            if started:
                started.set()
            response = client.post(path, body, format='json')
            return response.status_code, dict(response.data)
        finally:
            connections.close_all()

    def test_concurrent_same_signed_proof_records_one_event(self):
        key, device = self.approved()
        challenge = self.attendance_challenge(device)
        body = {'challenge_id': challenge['id'], 'signature': self.sign(key, challenge['message'])}
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(self.post, self.employee, '/api/attendance/device-submit/', body, barrier) for _ in range(2)]
            results = [f.result(timeout=20) for f in futures]
        self.assertEqual([r[0] for r in results], [201, 201])
        self.assertEqual(results[0][1], results[1][1])
        self.assertEqual(AttendanceShift.objects.count(), 1)
        self.assertEqual(DeviceChallenge.objects.filter(purpose='attendance', consumed_at__isnull=False).count(), 1)

    def test_competing_approvals_leave_one_active_device(self):
        _, first = self.register()
        _, second = self.register()
        body = {'decision': 'approve', 'reason': 'Identity verified', 'verified_in_person': True}
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(self.post, self.admin, f"/api/attendance/devices/{device['id']}/review/", body, barrier) for device in (first, second)]
            results = [f.result(timeout=20) for f in futures]
        self.assertEqual([r[0] for r in results], [200, 200])
        self.assertEqual(AttendanceDevice.objects.filter(employee=self.employee, status='active').count(), 1)
        self.assertEqual(AttendanceDevice.objects.filter(employee=self.employee, status='revoked').count(), 1)

    def test_submission_waiting_for_revocation_cannot_commit(self):
        key, device = self.approved()
        challenge = self.attendance_challenge(device)
        body = {'challenge_id': challenge['id'], 'signature': self.sign(key, challenge['message'])}
        started = Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                Organization.objects.select_for_update().get(pk=self.org.pk)
                future = pool.submit(self.post, self.employee, '/api/attendance/device-submit/', body, None, started)
                self.assertTrue(started.wait(timeout=10))
                self.assertEqual(self.review(device, decision='revoke').status_code, 200)
                self.assertFalse(future.done())
            result = future.result(timeout=20)
        self.assertEqual(result[0], 403, result)
        self.assertFalse(AttendanceShift.objects.exists())
        self.assertIsNone(DeviceChallenge.objects.get(pk=challenge['id']).consumed_at)
