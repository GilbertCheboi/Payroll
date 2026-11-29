from uuid import uuid4
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class AttendanceEvidenceMigrationTests(TransactionTestCase):
    def test_additive_evidence_migration_preserves_original_shifts_without_invented_location(
        self,
    ):
        executor = MigrationExecutor(connection)
        previous = [
            ("payroll", "0017_backfill_organization_memberships"),
            ("users", "0005_alter_user_role"),
        ]
        latest = executor.loader.graph.leaf_nodes()
        executor.migrate(previous)
        old = executor.loader.project_state(previous).apps
        org = old.get_model("payroll", "Organization").objects.create(
            name="Legacy attendance", kra_pin="P000009980A"
        )
        user = old.get_model("users", "User").objects.create(
            username="legacy-attendance", organization=org
        )
        site = old.get_model("payroll", "WorkSite").objects.create(
            organization=org, name="Legacy site", latitude=-1.4, longitude=36.9
        )
        recorded = timezone.now()
        request = uuid4()
        shift = old.get_model("payroll", "AttendanceShift").objects.create(
            organization=org,
            employee=user,
            check_in_site=site,
            check_in_at=recorded,
            check_in_request=request,
        )
        try:
            executor = MigrationExecutor(connection)
            executor.migrate(latest)
            apps = executor.loader.project_state(latest).apps
            retained = apps.get_model("payroll", "AttendanceShift").objects.get(
                pk=shift.pk
            )
            self.assertEqual(retained.check_in_at, recorded)
            self.assertEqual(retained.check_in_request, request)
            self.assertEqual(retained.check_in_site_id, site.pk)
            self.assertEqual(
                apps.get_model("payroll", "AttendanceEvent").objects.count(), 0
            )
            self.assertEqual(
                apps.get_model("payroll", "AttendanceReview").objects.count(), 0
            )
        finally:
            MigrationExecutor(connection).migrate(latest)
