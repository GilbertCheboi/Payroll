from datetime import date, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Department, EmployeeProfile, LeaveRequest, Organization
from .organization_models import (
    ApprovalDelegation,
    Branch,
    OperationsAudit,
    OrganizationMembership,
    OrganizationPolicy,
    WorkflowDefinition,
)
from .notification_models import Notification


class LeaveFixtures:
    def setUp(self):
        self.org = Organization.objects.create(
            name="Leave organization", kra_pin="P000009921A"
        )
        self.dept = Department.objects.create(
            organization=self.org, name="Operations", code="OPS"
        )
        self.other_dept = Department.objects.create(
            organization=self.org, name="Sales", code="SAL"
        )
        self.employee = self.user("requester", ["EMPLOYEE"], self.dept)
        self.reliever = self.user("reliever", ["EMPLOYEE"], self.dept)
        self.backup = self.user("backup", ["EMPLOYEE"], self.dept)
        self.manager = self.user(
            "manager", ["DEPARTMENT_MANAGER"], self.dept, profile=False
        )
        self.hr = self.user("human-resources", ["HR"], profile=False)
        self.admin = self.user("administrator", ["ADMIN"], profile=False)
        self.profile = self.employee.payroll_profile
        self.start = timezone.localdate() + timedelta(days=30)
        self.end = self.start + timedelta(days=2)
        self.client = APIClient()

    def user(self, name, roles, department=None, profile=True, org=None, branch=None):
        org = org or self.org
        user = get_user_model().objects.create_user(
            username=name, organization=org, role=roles[0]
        )
        OrganizationMembership.objects.create(
            organization=org,
            user=user,
            roles=roles,
            department=department,
            branch=branch,
        )
        if profile:
            EmployeeProfile.objects.create(
                user=user,
                department=department or self.dept,
                employee_id=name,
                joining_date="2025-01-01",
                base_salary=10000,
            )
        return user

    def post(self, actor, path, body):
        self.client.force_authenticate(actor)
        return self.client.post(path, body, format="json")

    def get(self, actor, path):
        self.client.force_authenticate(actor)
        return self.client.get(path)

    def payload(self, **changes):
        return dict(
            leave_type="ANNUAL",
            start_date=self.start.isoformat(),
            end_date=self.end.isoformat(),
            reason="Family time",
            relief_employee=self.reliever.payroll_profile.pk,
            handover_notes="Pending invoices and supplier follow-ups",
            **changes,
        )

    def submit(self, **changes):
        body = self.payload()
        body.update(changes)
        result = self.post(self.employee, "/api/leaves/", body)
        self.assertEqual(result.status_code, 201, result.data)
        return result.data

    def act(self, actor, item, action, **body):
        return self.post(actor, f'/api/leaves/{item["id"]}/{action}/', body)

    def accepted(self, **changes):
        item = self.submit(**changes)
        result = self.act(
            self.reliever,
            item,
            "handover",
            decision="accept",
            reason="Handover understood",
        )
        self.assertEqual(result.status_code, 200, result.data)
        return item

    def manager_approved(self, **changes):
        item = self.accepted(**changes)
        result = self.act(self.manager, item, "approve", reason="Coverage checked")
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["status"], "PENDING")
        return item


class WorkforceLeaveTests(LeaveFixtures, TestCase):
    def test_seven_day_notice_uses_policy_zone_and_is_configurable(self):
        policy = OrganizationPolicy.objects.create(
            organization=self.org, time_zone="Pacific/Kiritimati"
        )
        today = timezone.localdate(timezone=ZoneInfo(policy.time_zone))
        body = self.payload()
        body.update(
            start_date=(today + timedelta(days=6)).isoformat(),
            end_date=(today + timedelta(days=6)).isoformat(),
        )
        response = self.post(self.employee, "/api/leaves/", body)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("start_date", response.data)
        policy.planned_leave_notice_days = 6
        policy.save()
        self.assertEqual(
            self.post(self.employee, "/api/leaves/", body).status_code, 201
        )

    def test_default_hierarchy_handover_and_immutable_workflow(self):
        item = self.submit(workflow_kind="legacy", status="APPROVED", current_stage=9)
        self.assertEqual(item["workflow_kind"], "staged")
        self.assertEqual(
            item["workflow_snapshot"]["stages"], ["DEPARTMENT_MANAGER", "HR"]
        )
        self.assertEqual(
            self.act(self.hr, item, "approve", reason="Too early").status_code, 403
        )
        self.assertEqual(
            self.act(self.employee, item, "approve", reason="Self").status_code, 403
        )
        self.assertEqual(
            self.act(self.reliever, item, "handover", decision="accept").status_code,
            200,
        )
        self.assertEqual(
            self.act(
                self.manager, item, "approve", reason="Coverage checked"
            ).status_code,
            200,
        )
        WorkflowDefinition.objects.create(
            organization=self.org,
            kind="leave",
            stages=["ADMIN"],
            exception_reason="Alternate hierarchy",
        )
        final = self.act(self.hr, item, "approve", reason="Entitlement checked")
        self.assertEqual(final.status_code, 200, final.data)
        self.assertEqual(final.data["status"], "APPROVED")
        self.assertEqual(final.data["current_stage"], 2)
        self.assertEqual(
            [row["role"] for row in final.data["approvals"]],
            ["DEPARTMENT_MANAGER", "HR"],
        )
        self.assertEqual(len(final.data["timeline"]), 4)
        self.assertEqual(
            OperationsAudit.objects.filter(
                resource_type="leave", resource_id=str(item["id"])
            ).count(),
            4,
        )
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.reliever, category="leave", action_required=True
            ).exists()
        )
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.employee, category="leave"
            ).exists()
        )

    def test_planned_leave_needs_nominee_and_final_handover_or_independent_waiver(self):
        body = self.payload()
        body.pop("relief_employee")
        self.assertEqual(
            self.post(self.employee, "/api/leaves/", body).status_code, 400
        )
        item = self.submit()
        self.assertEqual(
            self.act(self.manager, item, "approve", reason="Coverage").status_code, 200
        )
        self.assertEqual(
            self.act(self.hr, item, "approve", reason="Final").status_code, 400
        )
        self.assertEqual(
            self.act(
                self.employee, item, "waive-handover", reason="I waive this"
            ).status_code,
            403,
        )
        self.assertEqual(self.act(self.hr, item, "waive-handover").status_code, 400)
        waived = self.act(
            self.hr,
            item,
            "waive-handover",
            reason="Independent temporary coverage arranged",
        )
        self.assertEqual(waived.status_code, 200, waived.data)
        self.assertEqual(
            self.act(self.hr, item, "approve", reason="Final").data["status"],
            "APPROVED",
        )

    def test_sick_short_notice_needs_justification_and_independent_exception(self):
        today = timezone.localdate(timezone=ZoneInfo("Africa/Nairobi")).isoformat()
        body = self.payload()
        body.update(
            leave_type="SICK", notice_category="sick", start_date=today, end_date=today
        )
        self.assertEqual(
            self.post(self.employee, "/api/leaves/", body).status_code, 400
        )
        body.update(
            notice_exception_reason="Urgent medical appointment", relief_employee=None
        )
        submitted = self.post(self.employee, "/api/leaves/", body)
        self.assertEqual(submitted.status_code, 201, submitted.data)
        item = submitted.data
        self.assertEqual(item["notice_exception_status"], "pending")
        self.assertEqual(
            self.act(
                self.employee,
                item,
                "notice-exception",
                decision="approve",
                reason="Self",
            ).status_code,
            403,
        )
        self.assertEqual(
            self.act(self.manager, item, "approve", reason="Reviewed").status_code, 200
        )
        self.assertEqual(
            self.act(self.hr, item, "approve", reason="Final").status_code, 400
        )
        decided = self.act(
            self.hr,
            item,
            "notice-exception",
            decision="approve",
            reason="Justification reviewed",
        )
        self.assertEqual(decided.status_code, 200, decided.data)
        self.assertEqual(
            self.act(self.hr, item, "approve", reason="Final").data["status"],
            "APPROVED",
        )

    def test_relief_decline_renomination_preserves_history_and_permissions(self):
        item = self.submit()
        self.assertEqual(
            self.act(self.backup, item, "handover", decision="accept").status_code, 404
        )
        declined = self.act(
            self.reliever,
            item,
            "handover",
            decision="decline",
            reason="Unavailable for these duties",
        )
        self.assertEqual(declined.status_code, 200, declined.data)
        changed = self.act(
            self.employee,
            item,
            "renominate",
            relief_employee=self.backup.payroll_profile.pk,
            handover_notes="Revised instructions",
        )
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(
            changed.data["handover"]["nominee"], self.backup.payroll_profile.pk
        )
        self.assertEqual(changed.data["handover"]["status"], "pending")
        self.assertEqual(
            self.act(self.reliever, item, "handover", decision="accept").status_code,
            404,
        )
        self.assertEqual(
            self.act(self.backup, item, "handover", decision="accept").status_code, 200
        )
        self.assertEqual(
            len(
                self.get(self.employee, f'/api/leaves/{item["id"]}/').data[
                    "handover_history"
                ]
            ),
            2,
        )

    def test_eligible_search_excludes_self_inactive_other_department_and_approved_absence(
        self,
    ):
        wrong = self.user("sales-worker", ["EMPLOYEE"], self.other_dept)
        inactive = self.user("inactive-worker", ["EMPLOYEE"], self.dept)
        OrganizationMembership.objects.filter(user=inactive).update(active=False)
        LeaveRequest.objects.create(
            organization=self.org,
            employee_profile=self.backup.payroll_profile,
            leave_type="ANNUAL",
            start_date=self.start,
            end_date=self.end,
            reason="Already approved",
            status="APPROVED",
        )
        url = f"/api/leaves/eligible-relievers/?start_date={self.start}&end_date={self.end}"
        result = self.get(self.employee, url)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(
            [r["id"] for r in result.data["results"]],
            [self.reliever.payroll_profile.pk],
        )
        self.assertEqual(
            self.get(self.employee, url + "&search=missing").data["count"], 0
        )
        for profile in [
            self.profile,
            wrong.payroll_profile,
            inactive.payroll_profile,
            self.backup.payroll_profile,
        ]:
            body = self.payload()
            body["relief_employee"] = profile.pk
            self.assertEqual(
                self.post(self.employee, "/api/leaves/", body).status_code, 400
            )

    def test_confirmation_and_final_approval_revalidate_nominee(self):
        item = self.submit()
        OrganizationMembership.objects.filter(user=self.reliever).update(active=False)
        self.assertEqual(
            self.act(self.reliever, item, "handover", decision="accept").status_code,
            403,
        )
        OrganizationMembership.objects.filter(user=self.reliever).update(active=True)
        self.assertEqual(
            self.act(self.reliever, item, "handover", decision="accept").status_code,
            200,
        )
        self.assertEqual(
            self.act(self.manager, item, "approve", reason="Checked").status_code, 200
        )
        LeaveRequest.objects.create(
            organization=self.org,
            employee_profile=self.reliever.payroll_profile,
            leave_type="SICK",
            start_date=self.start,
            end_date=self.end,
            reason="Conflict",
            status="APPROVED",
        )
        result = self.act(self.hr, item, "approve", reason="Final")
        self.assertEqual(result.status_code, 400, result.data)
        self.assertEqual(LeaveRequest.objects.get(pk=item["id"]).status, "PENDING")

    def test_repeated_actor_and_delegated_principal_cannot_approve_twice(self):
        OrganizationMembership.objects.filter(user=self.manager).update(
            roles=["DEPARTMENT_MANAGER", "HR"]
        )
        item = self.manager_approved()
        self.assertEqual(
            self.act(self.manager, item, "approve", reason="Second stage").status_code,
            403,
        )
        delegate = self.user("delegate", ["HR"], profile=False)
        principal_member = OrganizationMembership.objects.get(user=self.manager)
        delegation = ApprovalDelegation.objects.create(
            organization=self.org,
            principal=principal_member,
            delegate=OrganizationMembership.objects.get(user=delegate),
            role="HR",
            starts_at=timezone.now() - timedelta(hours=1),
            ends_at=timezone.now() + timedelta(days=1),
            department=self.dept,
        )
        response = self.act(
            delegate, item, "approve", reason="Delegated", delegation=delegation.pk
        )
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(
            self.act(self.hr, item, "approve", reason="Independent").status_code, 200
        )

    def test_workflow_rule_specificity_snapshot_and_delegation_expiry_scope(self):
        WorkflowDefinition.objects.create(
            organization=self.org,
            kind="leave",
            stages=["HR"],
            exception_reason="Fallback",
        )
        rule = WorkflowDefinition.objects.create(
            organization=self.org,
            kind="leave",
            category="ANNUAL",
            department=self.dept,
            stages=["DEPARTMENT_MANAGER", "HR"],
            version=3,
        )
        item = self.accepted()
        self.assertEqual(item["workflow_snapshot"]["definition_id"], rule.pk)
        self.assertEqual(item["workflow_snapshot"]["version"], 3)
        delegate = self.user(
            "manager-delegate", ["DEPARTMENT_MANAGER"], self.dept, profile=False
        )
        delegation = ApprovalDelegation.objects.create(
            organization=self.org,
            principal=OrganizationMembership.objects.get(user=self.manager),
            delegate=OrganizationMembership.objects.get(user=delegate),
            role="DEPARTMENT_MANAGER",
            starts_at=timezone.now() - timedelta(days=2),
            ends_at=timezone.now() - timedelta(days=1),
            department=self.dept,
        )
        self.assertEqual(
            self.act(
                delegate, item, "approve", reason="Expired", delegation=delegation.pk
            ).status_code,
            403,
        )
        delegation.ends_at = timezone.now() + timedelta(days=1)
        delegation.save()
        OrganizationMembership.objects.filter(user=delegate).update(
            department=self.other_dept
        )
        self.assertEqual(
            self.act(
                delegate,
                item,
                "approve",
                reason="Wrong scope",
                delegation=delegation.pk,
            ).status_code,
            404,
        )
        OrganizationMembership.objects.filter(user=delegate).update(
            department=self.dept
        )
        result = self.act(
            delegate, item, "approve", reason="In scope", delegation=delegation.pk
        )
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["approvals"][0]["principal"], self.manager.pk)

    def test_tenant_and_department_scoping_and_inactive_role_override(self):
        item = self.submit()
        sales_manager = self.user(
            "sales-manager", ["DEPARTMENT_MANAGER"], self.other_dept, profile=False
        )
        self.assertEqual(
            self.get(sales_manager, f'/api/leaves/{item["id"]}/').status_code, 404
        )
        self.assertEqual(
            self.act(
                sales_manager, item, "approve", reason="Cross department"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.get(self.backup, f'/api/leaves/{item["id"]}/').status_code, 404
        )
        other_org = Organization.objects.create(name="Other", kra_pin="P000009922A")
        outsider = self.user("outsider", ["HR"], profile=False, org=other_org)
        self.assertEqual(
            self.act(
                outsider, item, "approve", reason="Cross organization"
            ).status_code,
            404,
        )
        OrganizationMembership.objects.filter(user=self.hr).update(roles=["EMPLOYEE"])
        self.assertEqual(
            self.get(self.hr, f'/api/leaves/{item["id"]}/').status_code, 404
        )
        OrganizationMembership.objects.filter(user=self.manager).update(active=False)
        self.assertEqual(self.get(self.manager, "/api/leaves/").status_code, 403)

    def test_allocations_are_explicit_and_usage_splits_calendar_years(self):
        self.start = date(timezone.localdate().year + 1, 12, 30)
        self.end = date(self.start.year + 1, 1, 2)
        balances = self.get(
            self.employee, f"/api/leaves/balances/?year={self.start.year}"
        ).data
        annual = next(
            row for row in balances["results"] if row["leave_type"] == "ANNUAL"
        )
        self.assertEqual(annual["configuration"], "unconfigured")
        self.assertIsNone(annual["allocated"])
        self.assertIsNone(annual["remaining"])
        payload = dict(
            employee_profile=self.profile.pk,
            leave_type="ANNUAL",
            year=self.start.year,
            days=12,
            reason="Contract allocation",
        )
        self.assertEqual(
            self.post(self.employee, "/api/leave-entitlements/", payload).status_code,
            403,
        )
        allocation = self.post(self.hr, "/api/leave-entitlements/", payload)
        self.assertEqual(allocation.status_code, 201, allocation.data)
        item = self.manager_approved()
        self.assertEqual(
            self.act(
                self.hr, item, "approve", reason="Allocation reviewed"
            ).status_code,
            200,
        )
        balances = self.get(
            self.employee, f"/api/leaves/balances/?year={self.start.year}"
        ).data
        annual = next(
            row for row in balances["results"] if row["leave_type"] == "ANNUAL"
        )
        self.assertEqual(
            (annual["allocated"], annual["used"], annual["remaining"]), (12, 2, 10)
        )
        next_year = self.get(
            self.employee, f"/api/leaves/balances/?year={self.start.year + 1}"
        ).data
        annual = next(
            row for row in next_year["results"] if row["leave_type"] == "ANNUAL"
        )
        self.assertEqual(annual["used"], 2)
        self.assertIsNone(annual["remaining"])

    def test_dashboard_calendar_relief_and_overlap_use_scoped_real_records(self):
        item = self.manager_approved()
        self.assertEqual(
            self.act(self.hr, item, "approve", reason="Final").status_code, 200
        )
        body = self.payload()
        body["relief_employee"] = self.backup.payroll_profile.pk
        other = self.post(self.reliever, "/api/leaves/", body)
        self.assertEqual(other.status_code, 201, other.data)
        dashboard = self.get(self.manager, "/api/leaves/dashboard/").data
        self.assertEqual(dashboard["approved"], 1)
        self.assertEqual(dashboard["pending"], 1)
        self.assertEqual(dashboard["upcoming"], 1)
        self.assertEqual(dashboard["currently_on_leave"], 0)
        self.assertEqual(len(dashboard["overlaps"]), 1)
        self.assertEqual(
            self.get(self.reliever, "/api/leaves/dashboard/").data[
                "relief_assignments"
            ],
            1,
        )
        calendar = self.get(
            self.manager,
            f"/api/leaves/calendar/?start_date={self.start}&end_date={self.end}",
        )
        self.assertEqual([r["id"] for r in calendar.data["results"]], [item["id"]])

    def test_rejection_reason_required_and_terminal_transition_is_immutable(self):
        item = self.submit()
        self.assertEqual(self.act(self.manager, item, "reject").status_code, 400)
        result = self.act(self.manager, item, "reject", reason="Insufficient coverage")
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["status"], "REJECTED")
        self.assertEqual(
            self.act(self.manager, item, "approve", reason="Retry").status_code, 409
        )
        self.assertEqual(
            self.act(
                self.employee,
                item,
                "renominate",
                relief_employee=self.backup.payroll_profile.pk,
            ).status_code,
            409,
        )

    def test_audits_record_state_before_and_after_each_transition(self):
        item = self.submit()
        submitted = OperationsAudit.objects.get(
            action="leave.submitted", resource_id=str(item["id"])
        )
        self.assertEqual(submitted.before, {})
        self.assertEqual(submitted.after["handover_status"], "pending")
        self.assertEqual(submitted.after["current_stage"], 0)
        self.act(self.reliever, item, "handover", decision="accept")
        handover = OperationsAudit.objects.get(
            action="leave.handover_accepted", resource_id=str(item["id"])
        )
        self.assertEqual(handover.before["handover_status"], "pending")
        self.assertEqual(handover.after["handover_status"], "accepted")
        self.act(self.manager, item, "approve", reason="Checked")
        stage = OperationsAudit.objects.get(
            action="leave.approved", resource_id=str(item["id"])
        )
        self.assertEqual(stage.before["current_stage"], 0)
        self.assertEqual(stage.after["current_stage"], 1)

    def test_changed_requester_branch_prevents_approval_under_old_workflow_scope(self):
        branch = Branch.objects.create(organization=self.org, name="West", code="WEST")
        item = self.manager_approved()
        OrganizationMembership.objects.filter(user=self.employee).update(branch=branch)
        final = self.act(self.hr, item, "approve", reason="Final")
        self.assertEqual(final.status_code, 400, final.data)
        self.assertEqual(LeaveRequest.objects.get(pk=item["id"]).status, "PENDING")

    def test_notice_rejection_records_reason_and_blocks_final(self):
        item = self.submit(
            notice_category="urgent",
            notice_exception_reason="Emergency family duty",
            relief_employee=None,
        )
        rejected = self.act(
            self.hr,
            item,
            "notice-exception",
            decision="reject",
            reason="Exception not supported",
        )
        self.assertEqual(rejected.status_code, 200, rejected.data)
        self.assertEqual(rejected.data["status"], "REJECTED")
        self.assertEqual(rejected.data["notice_exception_status"], "rejected")
        self.assertEqual(
            rejected.data["notice_review_reason"], "Exception not supported"
        )
        self.assertEqual(self.act(self.manager, item, "approve").status_code, 409)

    def test_zero_notice_and_exact_seven_calendar_days(self):
        today = timezone.localdate(timezone=ZoneInfo("Africa/Nairobi"))
        self.start = today + timedelta(days=7)
        self.end = self.start
        self.submit()
        OrganizationPolicy.objects.create(
            organization=self.org, planned_leave_notice_days=0
        )
        item = self.submit(start_date=today.isoformat(), end_date=today.isoformat())
        self.assertEqual(item["workflow_snapshot"]["notice_days"], 0)

    def test_overlapping_resubmission_is_rejected_without_duplicate_evidence(self):
        self.submit()
        response = self.post(self.employee, "/api/leaves/", self.payload())
        self.assertEqual(response.status_code, 400)
        self.assertEqual(LeaveRequest.objects.count(), 1)
        self.assertEqual(
            OperationsAudit.objects.filter(action="leave.submitted").count(), 1
        )

    def test_approved_requester_overlap_is_revalidated_before_final(self):
        item = self.manager_approved()
        LeaveRequest.objects.create(
            organization=self.org,
            employee_profile=self.profile,
            leave_type="SICK",
            start_date=self.start,
            end_date=self.end,
            status="APPROVED",
            reason="Historical import",
        )
        final = self.act(self.hr, item, "approve", reason="Final")
        self.assertEqual(final.status_code, 400, final.data)
        self.assertEqual(LeaveRequest.objects.get(pk=item["id"]).approvals.count(), 1)

    def test_allocation_updates_require_reason_and_preserve_identity_scope(self):
        allocation = self.post(
            self.hr,
            "/api/leave-entitlements/",
            dict(
                employee_profile=self.profile.pk,
                leave_type="ANNUAL",
                year=self.start.year,
                days=10,
                reason="Agreed allocation",
            ),
        )
        self.assertEqual(allocation.status_code, 201, allocation.data)
        url = f'/api/leave-entitlements/{allocation.data["id"]}/'
        self.client.force_authenticate(self.hr)
        self.assertEqual(
            self.client.patch(url, {"days": 15}, format="json").status_code, 400
        )
        updated = self.client.patch(
            url, {"days": 15, "reason": "Contract adjustment"}, format="json"
        )
        self.assertEqual(updated.status_code, 200, updated.data)
        self.assertEqual(updated.data["days"], 15)
        audit = OperationsAudit.objects.filter(
            action="leave.allocation_updated"
        ).latest("pk")
        self.assertEqual(audit.before["days"], 10)
        self.assertEqual(audit.after["days"], 15)
        self.assertEqual(self.get(self.backup, url).status_code, 404)
        self.assertEqual(
            self.get(
                self.backup, f"/api/leaves/balances/?employee_profile={self.profile.pk}"
            ).status_code,
            404,
        )

    def test_inactive_delegation_principal_and_requester_principal_are_denied(self):
        item = self.accepted()
        actor_member = OrganizationMembership.objects.get(user=self.manager)
        principal = self.user(
            "principal-manager", ["DEPARTMENT_MANAGER"], self.dept, profile=False
        )
        principal_member = OrganizationMembership.objects.get(user=principal)
        delegation = ApprovalDelegation.objects.create(
            organization=self.org,
            principal=principal_member,
            delegate=actor_member,
            role="DEPARTMENT_MANAGER",
            starts_at=timezone.now() - timedelta(hours=1),
            ends_at=timezone.now() + timedelta(hours=1),
        )
        principal_member.active = False
        principal_member.save()
        self.assertEqual(
            self.act(
                self.manager, item, "approve", delegation=delegation.pk
            ).status_code,
            403,
        )
        requester_member = OrganizationMembership.objects.get(user=self.employee)
        requester_member.roles = ["EMPLOYEE", "DEPARTMENT_MANAGER"]
        requester_member.save()
        delegation.principal = requester_member
        delegation.save()
        self.assertEqual(
            self.act(
                self.manager, item, "approve", delegation=delegation.pk
            ).status_code,
            403,
        )

    def test_protected_exception_cannot_bypass_hr_even_with_custom_final_role(self):
        WorkflowDefinition.objects.create(
            organization=self.org,
            kind="leave",
            stages=["DEPARTMENT_MANAGER"],
            exception_reason="Configured shorter hierarchy",
        )
        item = self.submit(
            leave_type="MATERNITY",
            notice_category="protected",
            notice_exception_reason="Protected leave request",
            relief_employee=None,
        )
        self.assertEqual(self.act(self.manager, item, "approve").status_code, 400)
        self.assertEqual(
            self.act(
                self.hr,
                item,
                "notice-exception",
                decision="approve",
                reason="Independent exception review",
            ).status_code,
            200,
        )
        self.assertEqual(
            self.act(self.manager, item, "approve").data["status"], "APPROVED"
        )

    def test_scoped_hr_and_manager_cannot_read_another_branch(self):
        west = Branch.objects.create(organization=self.org, name="West", code="WEST")
        east = Branch.objects.create(organization=self.org, name="East", code="EAST")
        OrganizationMembership.objects.filter(user=self.employee).update(branch=west)
        OrganizationMembership.objects.filter(user=self.hr).update(branch=east)
        item = self.submit()
        self.assertEqual(
            self.get(self.hr, f'/api/leaves/{item["id"]}/').status_code, 404
        )
        self.assertEqual(
            self.act(
                self.hr, item, "waive-handover", reason="Wrong branch"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.get(
                self.hr, f"/api/leaves/balances/?employee_profile={self.profile.pk}"
            ).status_code,
            404,
        )

    def test_employee_choices_show_only_own_or_scoped_profiles_without_salary(self):
        sales = self.user("sales-choice", ["EMPLOYEE"], self.other_dept)
        west = Branch.objects.create(organization=self.org, name="West", code="WEST")
        east = Branch.objects.create(organization=self.org, name="East", code="EAST")
        OrganizationMembership.objects.filter(user=self.employee).update(branch=west)
        OrganizationMembership.objects.filter(user=self.reliever).update(branch=west)
        OrganizationMembership.objects.filter(user=self.backup).update(branch=east)
        OrganizationMembership.objects.filter(user=self.manager).update(branch=west)
        own = self.get(self.employee, "/api/leaves/employee-choices/")
        self.assertEqual(own.status_code, 200, getattr(own, "data", None))
        self.assertEqual([row["id"] for row in own.data["results"]], [self.profile.pk])
        self.assertEqual(
            set(own.data["results"][0]),
            {
                "id",
                "user",
                "employee_id",
                "employee_name",
                "department",
                "department_name",
            },
        )
        self.assertEqual(own.data["results"][0]["user"], self.employee.pk)
        managed = self.get(self.manager, "/api/leaves/employee-choices/")
        self.assertEqual(managed.status_code, 200, managed.data)
        self.assertEqual(
            {row["id"] for row in managed.data["results"]},
            {self.profile.pk, self.reliever.payroll_profile.pk},
        )
        searched = self.get(
            self.manager, "/api/leaves/employee-choices/?search=requester"
        )
        self.assertEqual(
            [row["id"] for row in searched.data["results"]], [self.profile.pk]
        )
        self.assertEqual(
            self.get(
                self.manager,
                f"/api/leaves/employee-choices/?department={self.other_dept.pk}",
            ).data["count"],
            0,
        )
        self.assertEqual(
            self.get(self.hr, "/api/leaves/employee-choices/").data["count"], 4
        )
        other_org = Organization.objects.create(
            name="Other choice tenant", kra_pin="P000009924A"
        )
        other_dept = Department.objects.create(
            organization=other_org, name="Other", code="OTHER"
        )
        outsider = self.user(
            "other-choice", ["HR"], department=other_dept, org=other_org
        )
        outside = self.get(outsider, "/api/leaves/employee-choices/")
        self.assertEqual(
            [row["id"] for row in outside.data["results"]],
            [outsider.payroll_profile.pk],
        )
        OrganizationMembership.objects.filter(user=self.manager).update(active=False)
        self.assertEqual(
            self.get(self.manager, "/api/leaves/employee-choices/").status_code, 403
        )

    def test_balance_lookup_conceals_existing_out_of_scope_and_nonexistent_profiles(
        self,
    ):
        west = Branch.objects.create(organization=self.org, name="West", code="WEST")
        east = Branch.objects.create(organization=self.org, name="East", code="EAST")
        OrganizationMembership.objects.filter(user=self.employee).update(branch=west)
        OrganizationMembership.objects.filter(user=self.hr).update(
            department=self.dept, branch=east
        )
        OrganizationMembership.objects.filter(user=self.manager).update(
            department=self.other_dept
        )
        other_org = Organization.objects.create(
            name="Other balances", kra_pin="P000009925A"
        )
        other_dept = Department.objects.create(
            organization=other_org, name="Other", code="OTH"
        )
        outsider = self.user("other-balances", ["EMPLOYEE"], other_dept, org=other_org)
        for actor in (self.backup, self.hr, self.manager, outsider):
            with self.subTest(actor=actor.username):
                hidden = self.get(
                    actor, f"/api/leaves/balances/?employee_profile={self.profile.pk}"
                )
                missing = self.get(
                    actor, "/api/leaves/balances/?employee_profile=2147483647"
                )
                self.assertEqual(hidden.status_code, 404, hidden.data)
                self.assertEqual(missing.status_code, 404, missing.data)
                self.assertEqual(hidden.data, missing.data)
        self.assertEqual(
            self.get(self.employee, "/api/leaves/balances/").status_code, 200
        )
        OrganizationMembership.objects.filter(user=self.hr).update(branch=west)
        self.assertEqual(
            self.get(
                self.hr, f"/api/leaves/balances/?employee_profile={self.profile.pk}"
            ).status_code,
            200,
        )
        OrganizationMembership.objects.filter(user=self.manager).update(
            department=self.dept
        )
        self.assertEqual(
            self.get(
                self.manager,
                f"/api/leaves/balances/?employee_profile={self.profile.pk}",
            ).status_code,
            200,
        )

    def assert_cancel_after_scope_change(self, change_department):
        west = Branch.objects.create(organization=self.org, name="West", code="WEST")
        east = Branch.objects.create(organization=self.org, name="East", code="EAST")
        OrganizationMembership.objects.filter(
            user__in=[self.employee, self.manager, self.hr]
        ).update(branch=west)
        OrganizationMembership.objects.filter(user=self.hr).update(department=self.dept)
        item = self.manager_approved()
        original = self.get(self.employee, f'/api/leaves/{item["id"]}/').data
        target_department = self.other_dept if change_department else self.dept
        target_branch = west if change_department else east
        EmployeeProfile.objects.filter(pk=self.profile.pk).update(
            department=target_department
        )
        OrganizationMembership.objects.filter(user=self.employee).update(
            department=target_department, branch=target_branch
        )
        next_hr = self.user(
            "new-scope-hr",
            ["HR"],
            target_department,
            profile=False,
            branch=target_branch,
        )
        next_relief = self.user(
            "new-scope-relief", ["EMPLOYEE"], target_department, branch=target_branch
        )
        self.assertEqual(
            self.get(self.hr, f'/api/leaves/{item["id"]}/').status_code, 404
        )
        self.assertEqual(
            self.act(
                next_hr, item, "reject", reason="Wrong snapshot scope"
            ).status_code,
            403,
        )
        body = self.payload()
        body.update(
            start_date=(self.start + timedelta(days=1)).isoformat(),
            end_date=(self.end + timedelta(days=1)).isoformat(),
            relief_employee=next_relief.payroll_profile.pk,
        )
        self.assertEqual(
            self.post(self.employee, "/api/leaves/", body).status_code, 400
        )
        own = self.get(self.employee, f'/api/leaves/{item["id"]}/').data
        self.assertIn("cancel", own["available_actions"])
        cancelled = self.act(
            self.employee,
            item,
            "cancel",
            reason="Replace request after employment scope changed",
        )
        self.assertEqual(cancelled.status_code, 200, getattr(cancelled, "data", None))
        self.assertEqual(cancelled.data["status"], "CANCELLED")
        self.assertEqual(cancelled.data["approvals"], original["approvals"])
        self.assertEqual(
            cancelled.data["handover_history"], original["handover_history"]
        )
        self.assertEqual(
            cancelled.data["workflow_snapshot"], original["workflow_snapshot"]
        )
        self.assertEqual(cancelled.data["timeline"][:-1], original["timeline"])
        self.assertEqual(cancelled.data["available_actions"], [])
        self.assertIsNone(cancelled.data["reviewed_by_name"])
        event = cancelled.data["timeline"][-1]
        self.assertEqual(event["action"], "cancelled")
        self.assertEqual(event["actor"], self.employee.pk)
        audit = OperationsAudit.objects.get(
            action="leave.cancelled", resource_id=str(item["id"])
        )
        self.assertEqual(audit.before["status"], "PENDING")
        self.assertEqual(audit.after["status"], "CANCELLED")
        self.assertEqual(audit.reason, "Replace request after employment scope changed")
        notices = Notification.objects.filter(
            event_key=f'leave:{item["id"]}:event:{event["id"]}'
        )
        self.assertEqual(
            set(notices.values_list("recipient_id", flat=True)),
            {self.employee.pk, self.reliever.pk},
        )
        self.assertFalse(notices.filter(action_required=True).exists())
        self.assertEqual(
            self.act(next_hr, item, "approve", reason="Old request").status_code, 409
        )
        self.assertEqual(
            self.get(self.employee, "/api/leaves/dashboard/").data["cancelled"], 1
        )
        self.assertEqual(
            self.get(self.reliever, "/api/leaves/dashboard/").data[
                "relief_assignments"
            ],
            0,
        )
        self.assertEqual(
            self.get(self.employee, "/api/leaves/?status=CANCELLED").data["count"], 1
        )
        resubmitted = self.post(self.employee, "/api/leaves/", body)
        self.assertEqual(resubmitted.status_code, 201, resubmitted.data)
        self.assertEqual(
            resubmitted.data["workflow_snapshot"]["department_id"], target_department.pk
        )
        self.assertEqual(
            resubmitted.data["workflow_snapshot"]["branch_id"], target_branch.pk
        )
        self.assertEqual(resubmitted.data["current_stage"], 0)
        self.assertEqual(resubmitted.data["approvals"], [])
        self.assertEqual(resubmitted.data["handover"]["status"], "pending")

    def test_requester_can_cancel_and_resubmit_after_department_change(self):
        self.assert_cancel_after_scope_change(change_department=True)

    def test_requester_can_cancel_and_resubmit_after_branch_change(self):
        self.assert_cancel_after_scope_change(change_department=False)

    def test_only_active_requester_can_cancel_staged_pending_leave(self):
        item = self.submit()
        for actor in (self.hr, self.manager, self.admin, self.reliever):
            with self.subTest(actor=actor.username):
                response = self.act(actor, item, "cancel", reason="Not my request")
                self.assertEqual(response.status_code, 403)
        self.assertEqual(
            self.act(self.backup, item, "cancel", reason="Hidden request").status_code,
            404,
        )
        other_org = Organization.objects.create(
            name="Other cancellation", kra_pin="P000009926A"
        )
        outsider = self.user("cancel-outsider", ["HR"], profile=False, org=other_org)
        self.assertEqual(
            self.act(outsider, item, "cancel", reason="Other tenant").status_code, 404
        )
        self.assertEqual(self.act(self.employee, item, "cancel").status_code, 400)
        OrganizationMembership.objects.filter(user=self.employee).update(active=False)
        self.assertEqual(
            self.act(
                self.employee, item, "cancel", reason="Inactive requester"
            ).status_code,
            403,
        )
        OrganizationMembership.objects.filter(user=self.employee).update(active=True)
        self.assertEqual(
            self.act(self.employee, item, "cancel", reason="Plans changed").status_code,
            200,
        )
        self.assertEqual(
            self.act(
                self.employee, item, "cancel", reason="Repeated cancellation"
            ).status_code,
            409,
        )
        self.assertEqual(
            self.act(self.reliever, item, "handover", decision="accept").status_code,
            409,
        )
        self.assertEqual(LeaveRequest.objects.get(pk=item["id"]).approvals.count(), 0)
        self.assertEqual(
            OperationsAudit.objects.filter(action="leave.cancelled").count(), 1
        )

    def test_cancellation_cannot_change_approved_rejected_or_legacy_requests(self):
        approved = self.manager_approved()
        self.assertEqual(
            self.act(self.hr, approved, "approve", reason="Final").status_code, 200
        )
        self.assertEqual(
            self.act(self.employee, approved, "cancel", reason="Too late").status_code,
            409,
        )
        self.start += timedelta(days=10)
        self.end += timedelta(days=10)
        rejected = self.submit()
        self.assertEqual(
            self.act(self.manager, rejected, "reject", reason="Coverage").status_code,
            200,
        )
        self.assertEqual(
            self.act(
                self.employee, rejected, "cancel", reason="Already rejected"
            ).status_code,
            409,
        )
        legacy = LeaveRequest.objects.create(
            organization=self.org,
            employee_profile=self.profile,
            leave_type="ANNUAL",
            start_date=self.start,
            end_date=self.end,
            reason="Historical pending request",
        )
        self.assertEqual(
            self.act(
                self.employee, {"id": legacy.pk}, "cancel", reason="No new workflow"
            ).status_code,
            400,
        )
        self.assertEqual(
            OperationsAudit.objects.filter(action="leave.cancelled").count(), 0
        )

    def test_leave_policy_is_minimal_current_tenant_readable_by_employee(self):
        OrganizationPolicy.objects.create(
            organization=self.org,
            planned_leave_notice_days=11,
            time_zone="Pacific/Kiritimati",
        )
        response = self.get(self.employee, "/api/leaves/policy/")
        self.assertEqual(response.status_code, 200, getattr(response, "data", None))
        self.assertEqual(
            response.data,
            {
                "planned_leave_notice_days": 11,
                "time_zone": "Pacific/Kiritimati",
                "today": timezone.localdate(
                    timezone=ZoneInfo("Pacific/Kiritimati")
                ).isoformat(),
            },
        )
        self.assertEqual(
            self.post(
                self.employee, "/api/leaves/policy/", {"planned_leave_notice_days": 0}
            ).status_code,
            405,
        )
        other_org = Organization.objects.create(
            name="Other policy", kra_pin="P000009927A"
        )
        outsider = self.user("other-policy", ["HR"], profile=False, org=other_org)
        other = self.get(outsider, "/api/leaves/policy/")
        self.assertEqual(other.data["planned_leave_notice_days"], 7)
        self.assertEqual(other.data["time_zone"], "Africa/Nairobi")
        self.assertEqual(
            self.client.get(
                "/api/leaves/policy/", HTTP_X_ORGANIZATION_ID=str(self.org.pk)
            ).status_code,
            403,
        )
        OrganizationMembership.objects.filter(user=self.employee).update(active=False)
        self.assertEqual(
            self.get(self.employee, "/api/leaves/policy/").status_code, 403
        )
