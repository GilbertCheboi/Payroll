from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from .leave_models import LeaveApproval
from .models import LeaveRequest
from .organization_models import OperationsAudit
from .test_workforce_leave import LeaveFixtures


@skipUnless(
    connection.vendor == "postgresql", "Requires PostgreSQL organization row locks"
)
class LeaveConcurrencyTests(LeaveFixtures, TransactionTestCase):
    def concurrent_post(self, actor, url, body, barrier):
        close_old_connections()
        try:
            client = APIClient()
            client.force_authenticate(actor)
            barrier.wait(timeout=10)
            result = client.post(url, body, format="json")
            return result.status_code, result.data
        finally:
            connections.close_all()

    def race(self, requests):
        barrier = Barrier(len(requests))
        with ThreadPoolExecutor(max_workers=len(requests)) as pool:
            futures = [
                pool.submit(self.concurrent_post, actor, url, body, barrier)
                for actor, url, body in requests
            ]
            return [future.result(timeout=30) for future in futures]

    def test_competing_final_approvals_write_one_stage_decision_and_audit(self):
        item = self.manager_approved()
        url = f'/api/leaves/{item["id"]}/approve/'
        results = self.race([(self.hr, url, {"reason": "Verified allocation"})] * 2)
        self.assertEqual(sorted(code for code, _ in results), [200, 409], results)
        self.assertEqual(
            LeaveApproval.objects.filter(leave_id=item["id"], stage_index=1).count(), 1
        )
        self.assertEqual(
            OperationsAudit.objects.filter(
                action="leave.approved", resource_id=str(item["id"])
            ).count(),
            2,
        )
        self.assertEqual(LeaveRequest.objects.get(pk=item["id"]).status, "APPROVED")

    def test_concurrent_request_and_nominee_leave_approval_cannot_both_succeed(self):
        first = self.manager_approved()
        body = self.payload()
        body["relief_employee"] = self.backup.payroll_profile.pk
        second_result = self.post(self.reliever, "/api/leaves/", body)
        self.assertEqual(second_result.status_code, 201, second_result.data)
        second = second_result.data
        self.assertEqual(
            self.act(self.backup, second, "handover", decision="accept").status_code,
            200,
        )
        self.assertEqual(self.act(self.manager, second, "approve").status_code, 200)
        results = self.race(
            [
                (
                    self.hr,
                    f'/api/leaves/{item["id"]}/approve/',
                    {"reason": "Final review"},
                )
                for item in (first, second)
            ]
        )
        self.assertEqual(sorted(code for code, _ in results), [200, 400], results)
        self.assertEqual(LeaveRequest.objects.filter(status="APPROVED").count(), 1)
        self.assertEqual(LeaveApproval.objects.filter(stage_index=1).count(), 1)

    def test_concurrent_approvals_cannot_double_book_the_same_relief_employee(self):
        first = self.manager_approved()
        second_result = self.post(self.backup, "/api/leaves/", self.payload())
        self.assertEqual(second_result.status_code, 201, second_result.data)
        second = second_result.data
        self.assertEqual(
            self.act(self.reliever, second, "handover", decision="accept").status_code,
            200,
        )
        self.assertEqual(self.act(self.manager, second, "approve").status_code, 200)
        results = self.race(
            [
                (
                    self.hr,
                    f'/api/leaves/{item["id"]}/approve/',
                    {"reason": "Final review"},
                )
                for item in (first, second)
            ]
        )
        self.assertEqual(sorted(code for code, _ in results), [200, 400], results)
        self.assertEqual(LeaveRequest.objects.filter(status="APPROVED").count(), 1)

    def test_concurrent_overlapping_submissions_create_one_request(self):
        results = self.race([(self.employee, "/api/leaves/", self.payload())] * 2)
        self.assertEqual(sorted(code for code, _ in results), [201, 400], results)
        self.assertEqual(LeaveRequest.objects.count(), 1)

    def test_competing_cancellations_record_one_terminal_transition(self):
        item = self.submit()
        url = f'/api/leaves/{item["id"]}/cancel/'
        results = self.race([(self.employee, url, {"reason": "Plans changed"})] * 2)
        self.assertEqual(sorted(code for code, _ in results), [200, 409], results)
        self.assertEqual(LeaveRequest.objects.get(pk=item["id"]).status, "CANCELLED")
        self.assertEqual(
            OperationsAudit.objects.filter(
                action="leave.cancelled", resource_id=str(item["id"])
            ).count(),
            1,
        )
        self.assertEqual(LeaveApproval.objects.filter(leave_id=item["id"]).count(), 0)

    def test_cancellation_and_final_approval_cannot_both_commit(self):
        item = self.manager_approved()
        results = self.race(
            [
                (
                    self.employee,
                    f'/api/leaves/{item["id"]}/cancel/',
                    {"reason": "Plans changed"},
                ),
                (
                    self.hr,
                    f'/api/leaves/{item["id"]}/approve/',
                    {"reason": "Final review"},
                ),
            ]
        )
        self.assertEqual(sorted(code for code, _ in results), [200, 409], results)
        stored = LeaveRequest.objects.get(pk=item["id"])
        cancelled = stored.status == "CANCELLED"
        self.assertIn(stored.status, ("CANCELLED", "APPROVED"))
        self.assertEqual(
            LeaveApproval.objects.filter(leave=stored, stage_index=1).count(),
            0 if cancelled else 1,
        )
        self.assertEqual(
            OperationsAudit.objects.filter(
                action="leave.cancelled", resource_id=str(stored.pk)
            ).count(),
            1 if cancelled else 0,
        )
        self.assertEqual(stored.timeline.count(), 4)
