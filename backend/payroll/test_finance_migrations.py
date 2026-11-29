from datetime import date
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class FinanceMigrationTests(TransactionTestCase):
    def test_prior_paid_expenses_and_processed_payroll_are_preserved_unreleased(self):
        executor=MigrationExecutor(connection);latest=executor.loader.graph.leaf_nodes()
        previous=[('payroll','0020_leave_cancellation'),('users','0005_alter_user_role')]
        executor.migrate(previous);old=executor.loader.project_state(previous).apps
        try:
            org=old.get_model('payroll','Organization').objects.create(name='Finance migration',kra_pin='P000000081X')
            user=old.get_model('users','User').objects.create(username='legacy-finance',organization=org)
            claim=old.get_model('payroll','ExpenseClaim').objects.create(organization=org,employee=user,purpose='Original paid travel',duty_date=date(2026,1,1),currency='KES',status='reimbursed',approved_amount='42.50')
            line=old.get_model('payroll','ExpenseLine').objects.create(claim=claim,category='transport',amount='42.50',receipt_name='original.pdf',receipt_type='application/pdf',receipt=b'%PDF-original')
            payment=old.get_model('payroll','ExpenseReimbursement').objects.create(claim=claim,accountant=user,amount='42.50',method='bank',paid_on=date(2026,1,2),reference='ORIGINAL')
            run=old.get_model('payroll','PayrollRun').objects.create(organization=org,name='Existing processed',start_date=date(2026,1,1),end_date=date(2026,1,31),status='PROCESSED')
            executor=MigrationExecutor(connection);executor.migrate(latest);new=executor.loader.project_state(latest).apps
            retained=new.get_model('payroll','ExpenseClaim').objects.get(pk=claim.pk)
            self.assertEqual(retained.status,'reimbursed');self.assertEqual(retained.workflow_kind,'legacy');self.assertEqual(retained.workflow_snapshot,{})
            self.assertEqual(str(retained.approved_amount),'42.50');self.assertIsNone(retained.reference)
            self.assertEqual(bytes(new.get_model('payroll','ExpenseLine').objects.get(pk=line.pk).receipt),b'%PDF-original')
            self.assertEqual(new.get_model('payroll','ExpenseReimbursement').objects.get(pk=payment.pk).reference,'ORIGINAL')
            self.assertIsNone(new.get_model('payroll','PayrollRun').objects.get(pk=run.pk).released_at)
            self.assertEqual(new.get_model('payroll','ExpenseRevision').objects.count(),0)
        finally: MigrationExecutor(connection).migrate(latest)
