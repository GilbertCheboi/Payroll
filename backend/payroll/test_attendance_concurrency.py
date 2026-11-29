from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4
from datetime import timedelta
from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from . import test_workforce_attendance as fixtures
from .models import AttendanceShift
from .attendance_models import AttendanceEvent, AttendanceReview


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
class WorkforceAttendanceConcurrencyTests(TransactionTestCase):
    setUp = fixtures.WorkforceAttendanceTests.setUp
    payload = fixtures.WorkforceAttendanceTests.payload
    scan = fixtures.WorkforceAttendanceTests.scan

    def post(self, actor, url, body, barrier):
        close_old_connections()
        try:
            client = APIClient()
            client.force_authenticate(actor)
            barrier.wait(timeout=10)
            result = client.post(url, body, format="json")
            return result.status_code, result.data
        finally:
            connections.close_all()

    def test_competing_remote_checkins_create_one_shift_and_evidence(self):
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(
                    self.post,
                    self.employee,
                    "/api/attendance/",
                    self.payload(),
                    barrier,
                )
                for _ in range(2)
            ]
            results = [f.result(timeout=30) for f in futures]
        self.assertEqual(sorted(r[0] for r in results), [201, 409])
        self.assertEqual(AttendanceShift.objects.count(), 1)
        self.assertEqual(AttendanceEvent.objects.count(), 1)

    def test_competing_approvals_apply_correction_once_preserve_evidence(self):
        self.assertEqual(self.scan().status_code, 201)
        shift = AttendanceShift.objects.get()
        original = shift.check_in_at
        req = self.client.post(
            "/api/attendance/reviews/",
            dict(
                kind="correction",
                shift=shift.pk,
                action="in",
                proposed_at=(original - timedelta(hours=1)).isoformat(),
                reason="Timesheet verified",
                request_id=str(uuid4()),
            ),
            format="json",
        ).data
        barrier = Barrier(2)
        url = f"/api/attendance/reviews/{req['id']}/decide/"
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(
                    self.post,
                    self.manager,
                    url,
                    dict(decision="approve", reason="Checked independently"),
                    barrier,
                )
                for _ in range(2)
            ]
            results = [f.result(timeout=30) for f in futures]
        self.assertEqual(sorted(r[0] for r in results), [200, 409])
        shift.refresh_from_db()
        self.assertEqual(shift.check_in_at, original - timedelta(hours=1))
        self.assertEqual(AttendanceEvent.objects.get().recorded_at, original)
        self.assertEqual(AttendanceReview.objects.filter(status="approved").count(), 1)

    @override_settings(
        ATTENDANCE_GEOCODING_PROVIDER="private_osm",
        ATTENDANCE_GEOCODING_USER_AGENT="test",
        ATTENDANCE_GEOCODING_URL="https://maps.internal.example",
    )
    def test_worker_provider_runs_outside_transaction_and_uses_cache(self):
        from unittest.mock import patch
        from django.core.cache import cache
        from .geocoding import enrich_event
        from .notification_service import process_one
        from .notification_models import OperationsJob

        cache.clear()
        self.assertEqual(self.scan().status_code, 201)

        def lookup(lat, lon):
            self.assertFalse(connection.in_atomic_block)
            self.assertEqual((lat, lon), (-1.4, 36.9))
            return dict(
                location_label="Provider supplied label",
                landmark="Provider landmark",
                area="Provider area",
                provider="private_osm",
                attribution="OpenStreetMap",
                approximate=True,
            )

        with patch("payroll.geocoding.provider_lookup", side_effect=lookup):
            self.assertTrue(process_one())
            item = AttendanceEvent.objects.get()
            self.assertEqual(item.geocode_status, "enriched")
            item.geocode_status = "pending"
            item.save(update_fields=["geocode_status"])
            enrich_event({"event_id": item.pk})
        item.refresh_from_db()
        self.assertEqual(item.location_label, "Provider supplied label")
        self.assertEqual(OperationsJob.objects.get(kind="geocode").status, "complete")
