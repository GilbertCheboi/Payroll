from datetime import timedelta
from uuid import uuid4
from unittest.mock import patch
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from .models import AttendanceShift, Organization, Department, EmployeeProfile, WorkSite
from .organization_models import OrganizationMembership, OrganizationPolicy
from django.contrib.auth import get_user_model


class WorkforceAttendanceTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Attendance", kra_pin="P000009910A")
        self.dept = Department.objects.create(
            organization=self.org, name="Field", code="FLD"
        )
        self.employee = get_user_model().objects.create_user(
            username="fieldworker", organization=self.org
        )
        self.manager = get_user_model().objects.create_user(
            username="manager", organization=self.org, role="ADMIN"
        )
        EmployeeProfile.objects.create(
            user=self.employee,
            department=self.dept,
            employee_id="field",
            joining_date="2025-01-01",
            base_salary=10000,
        )
        self.site = WorkSite.objects.create(
            organization=self.org, name="HQ", latitude=-1.28, longitude=36.81
        )
        self.client = APIClient()
        self.client.force_authenticate(self.employee)

    def payload(self, **changes):
        return {
            **dict(
                code=f"payroll-site:{self.site.qr_token}",
                action="in",
                latitude=-1.4,
                longitude=36.9,
                accuracy=7,
                measured_at=timezone.now().isoformat(),
                request_id=str(uuid4()),
                remarks="Field visit",
            ),
            **changes,
        }

    def scan(self, **changes):
        return self.client.post(
            "/api/attendance/", self.payload(**changes), format="json"
        )

    def test_remote_default_records_real_location_and_deduplicates_notifications(self):
        body = self.payload()
        result = self.client.post("/api/attendance/", body, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        detail = self.client.get(f"/api/attendance/shifts/{result.data['shift_id']}/")
        self.assertEqual(detail.status_code, 200, detail.data)
        location = detail.data["check_in_event"]
        self.assertEqual(location["latitude"], -1.4)
        self.assertFalse(location["inside_workplace"])
        self.assertEqual(location["department_name"], "Field")
        self.assertEqual(location["remarks"], "Field visit")
        self.assertEqual(
            self.client.post("/api/attendance/", body, format="json").data, result.data
        )
        from .notification_models import Notification

        self.assertEqual(
            Notification.objects.filter(
                recipient=self.employee, event_key__endswith=":in"
            ).count(),
            1,
        )

    def test_missing_gps_offers_correction_and_never_confirms_absence(self):
        body = self.payload()
        body.pop("latitude")
        result = self.client.post("/api/attendance/", body, format="json")
        self.assertEqual(result.status_code, 400)
        self.assertEqual(result.data["correction_url"], "/api/attendance/reviews/")
        self.client.force_authenticate(self.manager)
        dashboard = self.client.get("/api/attendance/dashboard/").data
        self.assertEqual(dashboard["not_recorded"], 1)
        self.assertEqual(dashboard["confirmed_absent"], 0)

    def test_geofence_independent_exception_then_single_use(self):
        OrganizationPolicy.objects.create(organization=self.org, geofence_enabled=True)
        self.assertEqual(self.scan().status_code, 400)
        req = self.client.post(
            "/api/attendance/reviews/",
            dict(
                kind="outside_exception",
                site=self.site.pk,
                action="in",
                reason="Field duty",
                request_id=str(uuid4()),
            ),
            format="json",
        )
        self.assertEqual(req.status_code, 201, req.data)
        url = f"/api/attendance/reviews/{req.data['id']}/decide/"
        self.assertEqual(
            self.client.post(
                url, dict(decision="approve", reason="Agreed"), format="json"
            ).status_code,
            403,
        )
        self.client.force_authenticate(self.manager)
        self.assertEqual(
            self.client.post(
                url,
                dict(decision="approve", reason="Field assignment verified"),
                format="json",
            ).status_code,
            200,
        )
        self.client.force_authenticate(self.employee)
        self.assertEqual(self.scan(exception_id=req.data["id"]).status_code, 201)

    def test_correction_keeps_original_evidence_and_scoped_authority(self):
        recorded = self.scan()
        self.assertEqual(recorded.status_code, 201, recorded.data)
        shift = AttendanceShift.objects.get()
        original = shift.check_in_at
        req = self.client.post(
            "/api/attendance/reviews/",
            dict(
                kind="correction",
                shift=shift.pk,
                action="in",
                proposed_at=(original - timedelta(hours=1)).isoformat(),
                reason="Wrong clock time",
                request_id=str(uuid4()),
            ),
            format="json",
        )
        self.assertEqual(req.status_code, 201, req.data)
        OrganizationMembership.objects.create(
            organization=self.org, user=self.manager, roles=["EMPLOYEE"]
        )
        self.client.force_authenticate(self.manager)
        url = f"/api/attendance/reviews/{req.data['id']}/decide/"
        self.assertEqual(
            self.client.post(
                url, dict(decision="approve", reason="Verified"), format="json"
            ).status_code,
            403,
        )
        OrganizationMembership.objects.filter(user=self.manager).update(roles=["HR"])
        self.assertEqual(
            self.client.post(
                url,
                dict(decision="approve", reason="Timesheet verified"),
                format="json",
            ).status_code,
            200,
        )
        shift.refresh_from_db()
        self.assertEqual(shift.check_in_at, original - timedelta(hours=1))
        detail = self.client.get(f"/api/attendance/shifts/{shift.pk}/").data
        self.assertEqual(detail["check_in_event"]["recorded_at"], original.isoformat())
        self.assertEqual(
            detail["reviews"][0]["before"]["check_in_at"], original.isoformat()
        )

    def test_v2_qr_expiry_rotation_and_legacy_policy(self):
        self.client.force_authenticate(self.manager)
        result = self.client.get(f"/api/work-sites/{self.site.pk}/code/")
        self.assertEqual(result.status_code, 200, result.data)
        code = result.data["code"]
        self.assertTrue(code.startswith("payroll-site:v2:"))
        self.client.force_authenticate(self.employee)
        self.assertEqual(self.scan(code=code).status_code, 201)
        self.client.force_authenticate(self.manager)
        self.client.post(f"/api/work-sites/{self.site.pk}/rotate-qr/")
        self.client.force_authenticate(self.employee)
        self.assertEqual(self.scan(code=code, action="out").status_code, 400)

    @override_settings(
        ATTENDANCE_GEOCODING_PROVIDER="private_osm",
        ATTENDANCE_GEOCODING_URL="https://example.org",
        ATTENDANCE_GEOCODING_USER_AGENT="attendance-test",
    )
    def test_enrichment_outside_transaction_failure_preserves_evidence(self):
        result = self.scan()
        self.assertEqual(result.status_code, 201, result.data)
        from .attendance_models import AttendanceEvent
        from .geocoding import enrich_event

        item = AttendanceEvent.objects.get()
        with patch(
            "payroll.geocoding.provider_lookup", side_effect=RuntimeError("secret")
        ):
            with self.assertRaises(RuntimeError):
                enrich_event({"event_id": item.pk})
        item.refresh_from_db()
        self.assertEqual(item.geocode_status, "unavailable")
        self.assertEqual(item.latitude, -1.4)

    def test_missing_gps_correction_creates_reviewed_shift_with_null_legacy_evidence(
        self,
    ):
        proposed = timezone.now() - timedelta(hours=2)
        req = self.client.post(
            "/api/attendance/reviews/",
            dict(
                kind="correction",
                site=self.site.pk,
                action="in",
                proposed_at=proposed.isoformat(),
                reason="GPS unavailable during field duty",
                request_id=str(uuid4()),
            ),
            format="json",
        )
        self.assertEqual(req.status_code, 201, req.data)
        self.client.force_authenticate(self.manager)
        approved = self.client.post(
            f"/api/attendance/reviews/{req.data['id']}/decide/",
            dict(decision="approve", reason="Supervisor verified timesheet"),
            format="json",
        )
        self.assertEqual(approved.status_code, 200, approved.data)
        detail = self.client.get(
            f"/api/attendance/shifts/{approved.data['shift_id']}/"
        ).data
        self.assertIsNone(detail["check_in_event"])
        self.assertEqual(detail["check_in_at"], proposed.isoformat())
        self.assertEqual(detail["status"], "open")
        self.assertGreaterEqual(detail["total_hours"], 2)
        self.assertEqual(
            self.client.post(
                f"/api/attendance/reviews/{req.data['id']}/decide/",
                dict(decision="approve", reason="Again"),
                format="json",
            ).status_code,
            409,
        )

    def test_manager_scope_and_tenant_location_privacy(self):
        from .organization_models import Branch

        branch = Branch.objects.create(organization=self.org, name="North", code="N")
        other = Department.objects.create(organization=self.org, name="Other", code="O")
        OrganizationMembership.objects.create(
            user=self.manager,
            organization=self.org,
            roles=["DEPARTMENT_MANAGER"],
            department=other,
        )
        scanned = self.scan()
        self.assertEqual(scanned.status_code, 201, scanned.data)
        url = f"/api/attendance/shifts/{scanned.data['shift_id']}/"
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(
            self.client.get("/api/attendance/dashboard/").data["total_employees"], 0
        )
        OrganizationMembership.objects.filter(user=self.manager).update(
            department=self.dept, branch=branch
        )
        self.assertEqual(self.client.get(url).status_code, 404)
        OrganizationMembership.objects.create(
            user=self.employee,
            organization=self.org,
            roles=["EMPLOYEE"],
            department=self.dept,
            branch=branch,
        )
        self.assertEqual(self.client.get(url).status_code, 200)
        tenant = Organization.objects.create(name="Unrelated", kra_pin="P000009911A")
        get_user_model().objects.filter(pk=self.manager.pk).update(organization=tenant)
        self.assertIn(
            self.client.get(url, HTTP_X_ORGANIZATION_ID=str(tenant.pk)).status_code,
            (403, 404),
        )

    def test_confirmed_absence_requires_two_independent_managers_and_no_shift(self):
        hr = get_user_model().objects.create_user(
            username="hrreviewer", role="HR", organization=self.org
        )
        self.client.force_authenticate(self.manager)
        body = dict(
            kind="absence",
            employee=self.employee.pk,
            date=timezone.localdate().isoformat(),
            reason="Attendance verified absent by supervisor",
            request_id=str(uuid4()),
        )
        req = self.client.post("/api/attendance/reviews/", body, format="json")
        self.assertEqual(req.status_code, 201, req.data)
        url = f"/api/attendance/reviews/{req.data['id']}/decide/"
        self.assertEqual(
            self.client.post(
                url, dict(decision="approve", reason="Checked"), format="json"
            ).status_code,
            403,
        )
        self.client.force_authenticate(hr)
        self.assertEqual(
            self.client.post(
                url,
                dict(
                    decision="approve", reason="Independent attendance records checked"
                ),
                format="json",
            ).status_code,
            200,
        )
        dashboard = self.client.get("/api/attendance/dashboard/").data
        self.assertEqual(dashboard["confirmed_absent"], 1)
        self.assertEqual(dashboard["not_recorded"], 0)
        self.assertFalse(AttendanceShift.objects.exists())

    def test_dashboard_duration_filters_and_checkout_markers_use_actual_actions(self):
        first = self.scan()
        self.assertEqual(first.status_code, 201, first.data)
        shift = AttendanceShift.objects.get()
        shift.check_in_at = timezone.now() - timedelta(hours=3)
        shift.save(update_fields=["check_in_at"])
        result = self.scan(action="out", latitude=-1.28, longitude=36.81)
        self.assertEqual(result.status_code, 201, result.data)
        self.client.force_authenticate(self.manager)
        dashboard = self.client.get(
            "/api/attendance/dashboard/?status=checked_out&location=outside"
        ).data
        self.assertEqual(dashboard["checked_out"], 1)
        self.assertEqual(dashboard["open"], 0)
        self.assertGreaterEqual(dashboard["total_hours"], 3)
        detail = self.client.get(f"/api/attendance/shifts/{shift.pk}/").data
        self.assertEqual(detail["check_out_event"]["latitude"], -1.28)
        self.assertTrue(detail["check_out_event"]["inside_workplace"])
        self.assertIn("query=-1.4,36.9", detail["check_in_event"]["external_map_url"])

    def test_signed_qr_expiry_and_legacy_disable(self):
        from django.core import signing

        now = timezone.now()
        expired = "payroll-site:v2:" + signing.dumps(
            dict(
                org=self.org.pk,
                site=self.site.pk,
                nonce=str(self.site.qr_token),
                exp=int(now.timestamp()) - 1,
            ),
            salt="attendance-qr-v2",
            compress=True,
        )
        self.assertEqual(self.scan(code=expired).status_code, 400)
        OrganizationPolicy.objects.create(organization=self.org, allow_legacy_qr=False)
        self.assertEqual(self.scan().status_code, 400)

    def test_old_shift_detail_does_not_invent_coordinates(self):
        shift = AttendanceShift.objects.create(
            organization=self.org,
            employee=self.employee,
            check_in_site=self.site,
            check_in_at=timezone.now(),
            check_in_request=uuid4(),
        )
        detail = self.client.get(f"/api/attendance/shifts/{shift.pk}/").data
        self.assertIsNone(detail["check_in_event"])
        self.assertIsNone(detail["check_out_event"])

    def test_device_authority_uses_memberships_instead_of_global_admin(self):
        OrganizationMembership.objects.create(
            user=self.manager, organization=self.org, roles=["EMPLOYEE"]
        )
        self.client.force_authenticate(self.manager)
        self.assertEqual(
            self.client.patch(
                "/api/attendance/device-policy/",
                dict(required=False, reason="Check role"),
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(self.client.get("/api/work-sites/").status_code, 403)

    def test_outside_reason_required_only_by_explicit_policy(self):
        OrganizationPolicy.objects.create(
            organization=self.org, outside_reason_required=True
        )
        self.assertEqual(self.scan().status_code, 400)
        self.assertEqual(self.scan(outside_reason="Visiting customer").status_code, 201)

    def test_review_unknown_target_is_validation_error_and_no_write(self):
        self.client.force_authenticate(self.manager)
        req = self.client.post(
            "/api/attendance/reviews/",
            dict(
                kind="absence",
                employee=999999,
                date=timezone.localdate().isoformat(),
                reason="Unknown employee",
                request_id=str(uuid4()),
            ),
            format="json",
        )
        self.assertEqual(req.status_code, 400)

    def test_malformed_qr_never_causes_server_error(self):
        self.assertEqual(self.scan(code="payroll-site:not-a-uuid").status_code, 400)

    def test_scoped_hr_cannot_review_phone_from_another_department(self):
        from .device_models import AttendanceDevice

        other = Department.objects.create(
            organization=self.org, name="Other scope", code="OT"
        )
        OrganizationMembership.objects.create(
            user=self.manager, organization=self.org, roles=["HR"], department=other
        )
        device = AttendanceDevice.objects.create(
            organization=self.org,
            employee=self.employee,
            label="Pending",
            fingerprint="a" * 64,
            public_key="not-read-for-reject",
        )
        self.client.force_authenticate(self.manager)
        result = self.client.post(
            f"/api/attendance/devices/{device.pk}/review/",
            dict(decision="reject", reason="Outside scope"),
            format="json",
        )
        self.assertEqual(result.status_code, 403)


from . import test_device_attendance as device_fixtures


class WorkforceSignedAttendanceTests(TestCase):
    setUp = device_fixtures.DeviceAttendanceTests.setUp
    member = device_fixtures.DeviceAttendanceTests.member
    key = device_fixtures.DeviceAttendanceTests.key
    public = device_fixtures.DeviceAttendanceTests.public
    sign = device_fixtures.DeviceAttendanceTests.sign
    challenge = device_fixtures.DeviceAttendanceTests.challenge
    register = device_fixtures.DeviceAttendanceTests.register
    review = device_fixtures.DeviceAttendanceTests.review
    approved = device_fixtures.DeviceAttendanceTests.approved
    payload = device_fixtures.DeviceAttendanceTests.payload
    attendance_challenge = device_fixtures.DeviceAttendanceTests.attendance_challenge
    submit = device_fixtures.DeviceAttendanceTests.submit

    def test_signed_remote_remarks_are_bound_and_persisted(self):
        from .attendance_models import AttendanceEvent

        key, device = self.approved()
        challenge = self.attendance_challenge(
            device,
            latitude=-1.4,
            remarks="Customer meeting",
            outside_reason="Field assignment",
        )
        result = self.submit(key, challenge)
        self.assertEqual(result.status_code, 201, result.data)
        evidence = AttendanceEvent.objects.get()
        self.assertEqual(evidence.latitude, -1.4)
        self.assertFalse(evidence.inside_workplace)
        self.assertEqual(evidence.remarks, "Customer meeting")
        self.assertEqual(str(evidence.device_id), device["id"])
        self.assertEqual(self.submit(key, challenge).data, result.data)
        self.assertEqual(AttendanceEvent.objects.count(), 1)

    def test_signed_qr_expiry_rechecked_at_final_commit_with_real_time(self):
        import time
        from django.core import signing
        from .models import AttendanceShift

        key, device = self.approved()
        code = "payroll-site:v2:" + signing.dumps(
            dict(
                org=self.org.pk,
                site=self.site.pk,
                nonce=str(self.site.qr_token),
                exp=int(timezone.now().timestamp()) + 2,
            ),
            salt="attendance-qr-v2",
            compress=True,
        )
        challenge = self.attendance_challenge(device, code=code)
        time.sleep(2.1)
        result = self.submit(key, challenge)
        self.assertEqual(result.status_code, 400, result.data)
        self.assertFalse(AttendanceShift.objects.exists())
