from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class MembershipBackfillMigrationTests(TransactionTestCase):
    def test_backfill_preserves_legacy_and_explicit_authority_without_payroll_profiles(self):
        executor = MigrationExecutor(connection)
        previous = [('payroll', '0016_organizationinvitation_organizationpolicy_pushdevice_and_more'), ('users', '0005_alter_user_role')]
        latest = executor.loader.graph.leaf_nodes()
        executor.migrate(previous)
        old_apps = executor.loader.project_state(previous).apps
        User = old_apps.get_model('users', 'User')
        Org = old_apps.get_model('payroll', 'Organization')
        Member = old_apps.get_model('payroll', 'OrganizationMembership')
        Profile = old_apps.get_model('payroll', 'EmployeeProfile')
        first = Org.objects.create(name='Old primary', kra_pin='P000009001A')
        second = Org.objects.create(name='Old joined', kra_pin='P000009002A')
        user = User.objects.create(username='legacy-migration', organization=first, role='ACCOUNTANT')
        user.organizations.add(second)
        owned = Org.objects.create(name='Old owned', kra_pin='P000009003A', created_by=user)
        Member.objects.create(organization=second, user=user, roles=['DIRECTOR'], active=False)
        baseline = Profile.objects.count()
        try:
            executor = MigrationExecutor(connection)
            executor.migrate(latest)
            apps = executor.loader.project_state(latest).apps
            Member = apps.get_model('payroll', 'OrganizationMembership')
            self.assertEqual(Member.objects.get(user_id=user.pk, organization_id=first.pk).roles, ['ACCOUNTANT'])
            explicit = Member.objects.get(user_id=user.pk, organization_id=second.pk)
            self.assertFalse(explicit.active)
            self.assertEqual(explicit.roles, ['DIRECTOR'])
            self.assertTrue(Member.objects.filter(user_id=user.pk, organization_id=owned.pk).exists())
            self.assertEqual(apps.get_model('payroll', 'EmployeeProfile').objects.count(), baseline)
        finally:
            MigrationExecutor(connection).migrate(latest)
