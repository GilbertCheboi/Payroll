from datetime import date
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class LeaveWorkflowMigrationTests(TransactionTestCase):
    def test_existing_leave_decisions_remain_explicit_legacy_without_fabricated_workflow(
        self,
    ):
        executor = MigrationExecutor(connection)
        previous = [
            ("payroll", "0018_attendanceevent_attendancereview_and_more"),
            ("users", "0005_alter_user_role"),
        ]
        latest = executor.loader.graph.leaf_nodes()
        executor.migrate(previous)
        old = executor.loader.project_state(previous).apps
        try:
            org = old.get_model("payroll", "Organization").objects.create(
                name="Legacy leave", kra_pin="P000009923A"
            )
            dept = old.get_model("payroll", "Department").objects.create(
                organization=org, name="Operations", code="OPS"
            )
            user = old.get_model("users", "User").objects.create(
                username="legacy-leave", organization=org
            )
            reviewer = old.get_model("users", "User").objects.create(
                username="legacy-hr", organization=org, role="HR"
            )
            profile = old.get_model("payroll", "EmployeeProfile").objects.create(
                user=user,
                department=dept,
                employee_id="legacy-leave",
                joining_date=date(2020, 1, 1),
                base_salary=10000,
            )
            reviewed_at = timezone.now()
            originals = []
            for state in ("PENDING", "APPROVED", "REJECTED"):
                item = old.get_model("payroll", "LeaveRequest").objects.create(
                    organization=org,
                    employee_profile=profile,
                    leave_type="ANNUAL",
                    start_date=date(2024, 12, 25),
                    end_date=date(2024, 12, 31),
                    reason="Original reason",
                    status=state,
                    review_note="Original decision",
                    reviewed_by=reviewer,
                    reviewed_at=reviewed_at,
                )
                originals.append(
                    dict(
                        old.get_model("payroll", "LeaveRequest")
                        .objects.filter(pk=item.pk)
                        .values()
                        .get()
                    )
                )
            executor = MigrationExecutor(connection)
            executor.migrate(latest)
            new = executor.loader.project_state(latest).apps
            for original in originals:
                retained = new.get_model("payroll", "LeaveRequest").objects.get(
                    pk=original["id"]
                )
                for field, value in original.items():
                    self.assertEqual(getattr(retained, field), value, field)
                self.assertEqual(retained.workflow_kind, "legacy")
                self.assertEqual(retained.workflow_snapshot, {})
                self.assertIsNone(retained.handover_waived_by_id)
            for name in (
                "LeaveHandover",
                "LeaveApproval",
                "LeaveTransition",
                "LeaveEntitlement",
            ):
                self.assertEqual(new.get_model("payroll", name).objects.count(), 0)
        finally:
            MigrationExecutor(connection).migrate(latest)
