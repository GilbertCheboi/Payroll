from datetime import datetime, timedelta, timezone as dt_timezone
from uuid import uuid4
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from . import test_workforce_attendance as fixtures
from .models import AttendanceShift
from .organization_models import OrganizationPolicy
from .notification_models import Notification


class AttendanceReviewRegressionTests(TestCase):
    setUp = fixtures.WorkforceAttendanceTests.setUp
    payload = fixtures.WorkforceAttendanceTests.payload
    scan = fixtures.WorkforceAttendanceTests.scan

    def shift(self, start, end=None, **kwargs):
        return AttendanceShift.objects.create(
            organization=self.org,
            employee=self.employee,
            check_in_site=self.site,
            check_in_at=start,
            check_out_at=end,
            check_out_site=self.site if end else None,
            check_in_request=kwargs.pop("check_in_request", uuid4()),
            check_out_request=kwargs.pop("check_out_request", uuid4() if end else None),
            **kwargs,
        )

    def approve_correction(self, **kwargs):
        body = dict(
            kind="correction",
            action="in",
            site=self.site.pk,
            reason="Verified missed scan",
            request_id=str(uuid4()),
        )
        body.update(kwargs)
        response = self.client.post("/api/attendance/reviews/", body, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.client.force_authenticate(self.manager)
        return self.client.post(
            f"/api/attendance/reviews/{response.data['id']}/decide/",
            dict(decision="approve", reason="Verified independently"),
            format="json",
        )

    def test_history_employee_department_and_branch_filters_exclude_own_history(self):
        from django.utils import timezone

        self.shift(timezone.now())
        for field in ("employee", "department", "branch"):
            with self.subTest(field=field):
                response = self.client.get("/api/attendance/history/", {field: 999999})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["count"], 0)
        self.assertEqual(
            self.client.get(
                "/api/attendance/history/", {"employee": self.employee.pk}
            ).data["count"],
            1,
        )

    def test_dashboard_without_evidence_is_unknown_not_inside(self):
        from django.utils import timezone

        self.shift(timezone.now())
        self.client.force_authenticate(self.manager)
        response = self.client.get("/api/attendance/dashboard/", {"location": "inside"})
        self.assertEqual(response.data["present"], 0)
        response = self.client.get("/api/attendance/dashboard/")
        self.assertEqual(
            response.data["roster"]["results"][0]["location_status"], "unknown"
        )

    def test_missing_scan_correction_reusing_scan_uuid_creates_new_shift(self):
        from django.utils import timezone

        now = timezone.now()
        request_id = uuid4()
        old = self.shift(
            now - timedelta(days=2),
            now - timedelta(days=1),
            check_in_request=request_id,
        )
        response = self.approve_correction(
            proposed_at=(now - timedelta(hours=1)).isoformat(),
            request_id=str(request_id),
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertNotEqual(response.data["shift_id"], old.pk)
        self.assertEqual(AttendanceShift.objects.count(), 2)

    def test_checkout_correction_reusing_scan_uuid_uses_independent_action_id(self):
        from django.utils import timezone

        now = timezone.now()
        request_id = uuid4()
        self.shift(
            now - timedelta(days=2),
            now - timedelta(days=1),
            check_out_request=request_id,
        )
        current = self.shift(now - timedelta(hours=2))
        response = self.approve_correction(
            shift=current.pk,
            action="out",
            proposed_at=(now - timedelta(hours=1)).isoformat(),
            request_id=str(request_id),
        )
        self.assertEqual(response.status_code, 200, response.data)
        current.refresh_from_db()
        self.assertNotEqual(current.check_out_request, request_id)

    def test_generated_correction_action_collision_returns_conflict(self):
        from django.utils import timezone

        now = timezone.now()
        collision = uuid4()
        self.shift(
            now - timedelta(days=2), now - timedelta(days=1), check_in_request=collision
        )
        with patch(
            "payroll.attendance_service.uuid4", return_value=collision, create=True
        ):
            response = self.approve_correction(
                proposed_at=(now - timedelta(hours=1)).isoformat()
            )
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(AttendanceShift.objects.count(), 1)

    def test_lunch_return_is_not_late_or_notified_as_late(self):
        OrganizationPolicy.objects.create(
            organization=self.org, time_zone="UTC", workday_start="08:00"
        )
        morning = datetime(2026, 1, 20, 8, tzinfo=dt_timezone.utc)
        self.shift(morning, morning + timedelta(hours=4))
        with patch(
            "django.utils.timezone.now", return_value=morning + timedelta(hours=5)
        ):
            response = self.scan()
            self.assertEqual(response.status_code, 201, response.data)
            dashboard = self.client.get(
                "/api/attendance/dashboard/", {"date": "2026-01-20"}
            )
        self.assertEqual(dashboard.data["late"], 0)
        self.assertFalse(
            Notification.objects.filter(event_key__endswith=":late").exists()
        )

    def test_overnight_arrival_prevents_second_day_return_late(self):
        OrganizationPolicy.objects.create(
            organization=self.org, time_zone="UTC", workday_start="08:00"
        )
        morning = datetime(2026, 1, 20, 8, tzinfo=dt_timezone.utc)
        self.shift(morning - timedelta(hours=10), morning + timedelta(hours=1))
        with patch(
            "django.utils.timezone.now", return_value=morning + timedelta(hours=5)
        ):
            response = self.scan()
            self.assertEqual(response.status_code, 201, response.data)
            dashboard = self.client.get(
                "/api/attendance/dashboard/", {"date": "2026-01-20"}
            )
        self.assertEqual(dashboard.data["late"], 0)
        self.assertFalse(
            Notification.objects.filter(event_key__endswith=":late").exists()
        )

    def test_first_late_arrival_counts_once_and_only_first_shift_notifies(self):
        OrganizationPolicy.objects.create(
            organization=self.org,
            time_zone="UTC",
            workday_start="08:00",
            late_grace_minutes=15,
        )
        arrival = datetime(2026, 1, 20, 8, 16, tzinfo=dt_timezone.utc)
        with patch("django.utils.timezone.now", return_value=arrival):
            self.assertEqual(self.scan().status_code, 201)
        with patch(
            "django.utils.timezone.now", return_value=arrival + timedelta(hours=3)
        ):
            self.assertEqual(self.scan(action="out").status_code, 201)
        with patch(
            "django.utils.timezone.now", return_value=arrival + timedelta(hours=4)
        ):
            self.assertEqual(self.scan().status_code, 201)
            dashboard = self.client.get(
                "/api/attendance/dashboard/", {"date": "2026-01-20"}
            )
        self.assertEqual(dashboard.data["late"], 1)
        self.assertEqual(
            Notification.objects.filter(event_key__endswith=":late").count(), 1
        )

    def test_existing_checkout_correction_preserves_original_action_identifier_and_evidence(
        self,
    ):
        from django.utils import timezone

        start = timezone.now() - timedelta(hours=3)
        with patch("django.utils.timezone.now", return_value=start):
            self.assertEqual(self.scan().status_code, 201)
        with patch(
            "django.utils.timezone.now", return_value=start + timedelta(hours=1)
        ):
            self.assertEqual(self.scan(action="out").status_code, 201)
        shift = AttendanceShift.objects.get()
        original_id = shift.check_out_request
        recorded = shift.events.get(action="out").recorded_at
        response = self.approve_correction(
            shift=shift.pk,
            action="out",
            proposed_at=(start + timedelta(hours=2)).isoformat(),
        )
        self.assertEqual(response.status_code, 200, response.data)
        shift.refresh_from_db()
        self.assertEqual(shift.check_out_request, original_id)
        self.assertEqual(shift.events.get(action="out").recorded_at, recorded)

    def test_mixed_location_evidence_matches_both_filters(self):
        self.assertEqual(self.scan().status_code, 201)
        self.assertEqual(
            self.scan(action="out", latitude=-1.28, longitude=36.81).status_code, 201
        )
        for location in ("inside", "outside"):
            with self.subTest(location=location):
                response = self.client.get(
                    "/api/attendance/dashboard/", {"location": location}
                )
                self.assertEqual(response.data["present"], 1)
                self.assertEqual(
                    response.data["roster"]["results"][0]["location_status"], "mixed"
                )

    @override_settings(
        ATTENDANCE_GEOCODING_PROVIDER="private_osm",
        ATTENDANCE_GEOCODING_URL="https://maps.internal.example",
        ATTENDANCE_GEOCODING_USER_AGENT="payroll",
        ATTENDANCE_GEOCODING_INTERVAL_SECONDS=5,
    )
    def test_geocoder_throttle_preserves_pending_evidence_and_signals_deferral(self):
        from .geocoding import enrich_event
        from .attendance_models import AttendanceEvent

        cache.clear()
        self.addCleanup(cache.clear)
        self.assertEqual(self.scan().status_code, 201)
        event = AttendanceEvent.objects.get()
        cache.add("attendance-geocode-throttle:private_osm", True, timeout=5)
        with patch(
            "payroll.geocoding.urlopen",
            side_effect=AssertionError("Provider must not be contacted"),
        ):
            try:
                enrich_event({"event_id": event.pk})
            except Exception as exc:
                self.assertEqual(type(exc).__name__, "DeferredOperationsJob")
                self.assertEqual(exc.delay_seconds, 5)
            else:
                self.fail("Throttled job must defer")
        event.refresh_from_db()
        self.assertEqual(event.geocode_status, "pending")
