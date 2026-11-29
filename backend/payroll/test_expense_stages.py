from django.test import TestCase
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient
from .models import Organization, ExpenseClaim, ExpenseLine, ExpenseReimbursement
from .organization_models import OrganizationMembership


class StagedExpenseTests(TestCase):
    def setUp(self):
        self.org=Organization.objects.create(name='Staged expense tenant',kra_pin='P000000077X')
        self.users={}
        for i,role in enumerate(['EMPLOYEE','ACCOUNTANT','FINANCE_MANAGER','GENERAL_MANAGER','DIRECTOR']):
            u=get_user_model().objects.create_user(username='stage'+str(i),role=role,organization=self.org)
            OrganizationMembership.objects.create(organization=self.org,user=u,roles=[role])
            self.users[role]=u
        self.client=APIClient(); self.client.force_authenticate(self.users['EMPLOYEE'])
        r=self.client.post('/api/expenses/',{'purpose':'Approved field work','duty_date':str(timezone.localdate())})
        self.assertEqual(r.status_code,201,r.data)
        self.pk=r.data['id'];self.url=f'/api/expenses/{self.pk}/'
        r=self.client.post(self.url+'lines/',{'category':'transport','amount':'125.50','receipt':SimpleUploadedFile('r.pdf',b'%PDF-1.7\n')})
        self.assertEqual(r.status_code,201,r.data)
        self.assertEqual(self.client.post(self.url+'submit/').status_code,200)

    def act(self,role,decision='approved',**extra):
        self.client.force_authenticate(self.users[role])
        return self.client.post(self.url+'review/',{'decision':decision,**extra})

    def test_four_stages_then_exact_private_reimbursement(self):
        self.assertEqual(self.act('DIRECTOR').status_code,403)
        for role in ['ACCOUNTANT','FINANCE_MANAGER','GENERAL_MANAGER']:
            r=self.act(role);self.assertEqual(r.status_code,200,r.data);self.assertEqual(r.data['status'],'submitted')
        r=self.act('DIRECTOR');self.assertEqual(r.data['status'],'approved')
        self.assertFalse(ExpenseReimbursement.objects.exists())
        self.client.force_authenticate(self.users['ACCOUNTANT'])
        self.assertEqual(self.client.post(self.url+'payment-start/').status_code,200)
        proof=self.client.post(self.url+'documents/',{'kind':'payment','file':SimpleUploadedFile('p.pdf',b'%PDF-1.7\n')})
        self.assertEqual(proof.status_code,201,proof.data)
        payment={'amount':'125.50','method':'bank','paid_on':str(timezone.localdate()),'reference':'LOCAL-TEST','proof':proof.data['id']}
        r=self.client.post(self.url+'reimburse/',payment);self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(self.client.post(self.url+'reimburse/',payment).status_code,400)
        self.assertEqual(ExpenseReimbursement.objects.count(),1)

    def test_return_new_revision_preserves_original_receipt_and_resets_stages(self):
        self.assertEqual(self.act('ACCOUNTANT').status_code,200)
        self.assertEqual(self.act('FINANCE_MANAGER','returned',note='Add supporting purpose').status_code,200)
        self.client.force_authenticate(self.users['EMPLOYEE'])
        self.assertEqual(self.client.patch(self.url,{'purpose':'Clarified field work'}).status_code,200)
        line=ExpenseLine.objects.get(claim_id=self.pk)
        self.assertEqual(self.client.delete(self.url+f'lines/{line.pk}/').status_code,204)
        self.client.post(self.url+'lines/',{'category':'transport','amount':'200.00','receipt':SimpleUploadedFile('new.pdf',b'%PDF-new\n')})
        r=self.client.post(self.url+'submit/');self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(r.data['current_stage'],0);self.assertEqual(r.data['revision'],2)
        revisions=self.client.get(self.url+'revisions/').data
        self.assertEqual(revisions[0]['snapshot']['total'],'125.50')
        receipt=self.client.get(self.url+f"revisions/1/receipts/{revisions[0]['receipts'][0]['id']}/")
        self.assertEqual(receipt.content,b'%PDF-1.7\n')

    def test_repeated_actor_and_inactive_membership_denied(self):
        self.assertEqual(self.act('ACCOUNTANT').status_code,200)
        member=OrganizationMembership.objects.get(user=self.users['ACCOUNTANT'])
        member.roles=['ACCOUNTANT','FINANCE_MANAGER'];member.save()
        self.assertEqual(self.act('ACCOUNTANT').status_code,403)
        member=OrganizationMembership.objects.get(user=self.users['FINANCE_MANAGER'])
        member.active=False;member.save()
        self.assertEqual(self.act('FINANCE_MANAGER').status_code,403)

    def test_choices_approval_centre_and_tenant_proof_isolation(self):
        self.client.force_authenticate(self.users['ACCOUNTANT'])
        self.assertEqual(self.client.get('/api/expenses/choices/').status_code,200)
        r=self.client.get('/api/approval-centre/?bucket=current');self.assertEqual(r.status_code,200,r.data)
        self.assertTrue(any(row['kind']=='expense' and row['id']==self.pk for row in r.data['results']))
        outsider=get_user_model().objects.create_user(username='isolated',organization=Organization.objects.create(name='Isolated',kra_pin='P000000078X'))
        self.client.force_authenticate(outsider)
        self.assertEqual(self.client.get(self.url).status_code,404)


from django.test import TransactionTestCase
from django.db import close_old_connections
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

class ExpenseConcurrencyTests(TransactionTestCase):
    def setUp(self):
        StagedExpenseTests.setUp(self)

    def race(self,path,payload):
        barrier=Barrier(2);user=self.users['ACCOUNTANT']
        def worker():
            close_old_connections()
            try:
                client=APIClient();client.force_authenticate(user);barrier.wait(timeout=10)
                return client.post(self.url+path,payload).status_code
            finally:
                from django.db import connections
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(worker) for _ in range(2)]
            return sorted(f.result(timeout=30) for f in futures)

    def test_competing_stage_decisions_commit_once(self):
        self.assertEqual(self.race('review/',{'decision':'approved'}),[200,403])
        item=ExpenseClaim.objects.get(pk=self.pk)
        self.assertEqual(item.current_stage,1)
        self.assertEqual(item.revisions.get(number=1).approvals.count(),1)

    def test_competing_payment_confirmations_commit_once(self):
        for role in ['ACCOUNTANT','FINANCE_MANAGER','GENERAL_MANAGER','DIRECTOR']:
            self.client.force_authenticate(self.users[role]);self.assertEqual(self.client.post(self.url+'review/',{'decision':'approved'}).status_code,200)
        self.client.force_authenticate(self.users['ACCOUNTANT'])
        proof=self.client.post(self.url+'documents/',{'kind':'payment','file':SimpleUploadedFile('p.pdf',b'%PDF-1.7\n')}).data['id']
        self.assertEqual(self.race('reimburse/',{'amount':'125.50','method':'bank','paid_on':str(timezone.localdate()),'reference':'RACE','proof':proof}),[200,400])
        self.assertEqual(ExpenseReimbursement.objects.filter(claim_id=self.pk).count(),1)

class PayrollReleaseTests(TestCase):
    def setUp(self):
        from datetime import date
        from .models import Department,EmployeeProfile,PayrollRun
        self.org=Organization.objects.create(name='Payroll release tenant',kra_pin='P000000079X')
        self.hr=get_user_model().objects.create_user(username='release-hr',role='HR',organization=self.org)
        self.employee=get_user_model().objects.create_user(username='release-employee',organization=self.org)
        department=Department.objects.create(name='Ops',code='OPS',organization=self.org)
        self.profile=EmployeeProfile.objects.create(user=self.employee,employee_id='RELEASE1',department=department,joining_date=date(2026,1,1),base_salary=50000)
        self.run=PayrollRun.objects.create(organization=self.org,name='Release run',start_date=date(2026,10,1),end_date=date(2026,10,31))
        self.client=APIClient();self.client.force_authenticate(self.hr);self.url=f'/api/payroll-runs/{self.run.pk}/'

    def test_only_explicit_release_notifies_and_processing_is_idempotent(self):
        from .notification_models import Notification
        from .models import PayrollRecord
        self.assertEqual(self.client.post(self.url+'release/',{'reason':'Authorized release'}).status_code,400)
        self.assertFalse(Notification.objects.filter(category='payroll').exists())
        self.assertEqual(self.client.post(self.url+'process/').status_code,200)
        record=PayrollRecord.objects.get(payroll_run=self.run);original=record.net_pay
        self.profile.base_salary=99999;self.profile.save()
        self.assertEqual(self.client.post(self.url+'process/').status_code,200)
        record.refresh_from_db();self.assertEqual(record.net_pay,original)
        self.assertFalse(Notification.objects.filter(category='payroll').exists())
        self.assertEqual(self.client.post(self.url+'release/',{'reason':'Approved release'}).status_code,200)
        self.assertEqual(self.client.post(self.url+'release/',{'reason':'Retry release'}).status_code,200)
        self.assertEqual(Notification.objects.filter(category='payroll',recipient=self.employee).count(),1)
        self.assertEqual(self.client.patch(self.url,{'name':'Tampered history'}).status_code,400)
        self.assertEqual(self.client.delete(self.url).status_code,400)
        self.client.force_authenticate(self.employee)
        self.assertEqual(self.client.post(self.url+'release/',{'reason':'Self release'}).status_code,403)

class ExpenseCancellationTests(TestCase):
    setUp = StagedExpenseTests.setUp
    act = StagedExpenseTests.act
    def test_requester_cancels_reasoned_pending_claim_preserving_revision(self):
        self.assertEqual(self.client.post(self.url+'cancel/',{}).status_code,400)
        self.client.force_authenticate(self.users['ACCOUNTANT'])
        self.assertEqual(self.client.post(self.url+'cancel/',{'reason':'Not needed'}).status_code,403)
        self.client.force_authenticate(self.users['EMPLOYEE'])
        r=self.client.post(self.url+'cancel/',{'reason':'Travel was withdrawn'})
        self.assertEqual(r.status_code,200,r.data);self.assertEqual(r.data['status'],'cancelled')
        self.assertEqual(ExpenseClaim.objects.get(pk=self.pk).revisions.count(),1)
        self.assertEqual(self.client.post(self.url+'submit/').status_code,400)
        self.assertEqual(self.act('ACCOUNTANT').status_code,400)
        self.assertTrue(any(r['id']==self.pk for r in self.client.get('/api/approval-centre/?bucket=completed').data['results']))

    def test_approved_claim_cannot_cancel(self):
        for role in ['ACCOUNTANT','FINANCE_MANAGER','GENERAL_MANAGER','DIRECTOR']:
            self.assertEqual(self.act(role).status_code,200)
        self.client.force_authenticate(self.users['EMPLOYEE'])
        self.assertEqual(self.client.post(self.url+'cancel/',{'reason':'Withdraw'}).status_code,400)

class FinanceScopeRegressionTests(TestCase):
    def test_scoped_accountant_sees_matching_legacy_but_not_foreign_scope(self):
        from datetime import date
        from .models import Department,EmployeeProfile
        org=Organization.objects.create(name='Scope regression',kra_pin='P000000084X')
        dept=Department.objects.create(organization=org,name='Ops',code='OPS')
        other=Department.objects.create(organization=org,name='Other',code='OTHER')
        claimant=get_user_model().objects.create_user(username='legacy-scope-owner',organization=org)
        reviewer=get_user_model().objects.create_user(username='legacy-scope-review',organization=org,role='ACCOUNTANT')
        EmployeeProfile.objects.create(user=claimant,employee_id='LS1',department=dept,joining_date=date(2020,1,1),base_salary=100)
        OrganizationMembership.objects.create(organization=org,user=claimant,roles=['EMPLOYEE'],department=dept)
        member=OrganizationMembership.objects.create(organization=org,user=reviewer,roles=['ACCOUNTANT'],department=dept)
        claim=ExpenseClaim.objects.create(organization=org,employee=claimant,purpose='Prior claim',duty_date=date(2026,1,1),currency='KES',status='submitted')
        client=APIClient();client.force_authenticate(reviewer)
        self.assertEqual(client.get(f'/api/expenses/{claim.pk}/').status_code,200)
        member.department=other;member.save()
        self.assertEqual(client.get(f'/api/expenses/{claim.pk}/').status_code,404)

    def test_legacy_supplied_foreign_proof_denied(self):
        from .expense_workflow_models import ExpenseDocument
        org=Organization.objects.create(name='Proof owner tenant',kra_pin='P000000085X')
        other=Organization.objects.create(name='Foreign proof tenant',kra_pin='P000000086X')
        owner=get_user_model().objects.create_user(username='proof-owner',organization=org)
        reviewer=get_user_model().objects.create_user(username='proof-reviewer',organization=org,role='ACCOUNTANT')
        claim=ExpenseClaim.objects.create(organization=org,employee=owner,purpose='Legacy approved',duty_date=timezone.localdate(),currency='KES',status='approved',approved_amount='10.00')
        foreign=ExpenseClaim.objects.create(organization=other,employee=owner,purpose='Foreign',duty_date=timezone.localdate(),currency='KES')
        doc=ExpenseDocument.objects.create(claim=foreign,kind='payment',uploaded_by=owner,name='proof.pdf',content_type='application/pdf',content=b'%PDF-proof')
        client=APIClient();client.force_authenticate(reviewer)
        r=client.post(f'/api/expenses/{claim.pk}/reimburse/',{'method':'bank','paid_on':str(timezone.localdate()),'reference':'T','proof':doc.pk})
        self.assertEqual(r.status_code,400,r.data);self.assertFalse(ExpenseReimbursement.objects.filter(claim=claim).exists())

class ReleasedPayrollRecordTests(TestCase):
    setUp = PayrollReleaseTests.setUp

    def test_released_record_identity_amounts_and_existence_are_preserved(self):
        from .models import PayrollRecord,PayrollRun
        self.assertEqual(self.client.post(self.url+'process/').status_code,200)
        self.assertEqual(self.client.post(self.url+'release/',{'reason':'Authorized'}).status_code,200)
        record=PayrollRecord.objects.get(payroll_run=self.run)
        url=f'/api/payroll-records/{record.pk}/'
        original={field:getattr(record,field) for field in ('basic_salary','gross_pay','net_pay','paye_tax','total_deductions')}
        self.assertEqual(self.client.delete(url).status_code,400)
        self.assertEqual(self.client.patch(url,{'net_pay':'1.00'}).status_code,400)
        self.assertEqual(self.client.patch(url,{'employee_profile':999999}).status_code,400)
        other=PayrollRun.objects.create(organization=self.org,name='Another draft',start_date=self.run.start_date,end_date=self.run.end_date)
        self.assertEqual(self.client.patch(url,{'payroll_run':other.pk}).status_code,400)
        self.assertEqual(self.client.post('/api/payroll-records/',{'payroll_run':self.run.pk,'employee_profile':self.profile.pk}).status_code,400)
        self.profile.base_salary=999999;self.profile.save()
        r=self.client.patch(url,{'paid':True,'payment_date':'2026-11-28'})
        self.assertEqual(r.status_code,200,r.data)
        record.refresh_from_db();self.assertTrue(record.paid)
        for field,value in original.items():self.assertEqual(getattr(record,field),value,field)
        self.assertEqual(self.client.post(self.url+'process/').status_code,200)
        self.assertEqual(PayrollRecord.objects.filter(payroll_run=self.run).count(),1)

    def test_draft_record_cannot_be_rebound_to_processed_run(self):
        from .models import PayrollRecord,PayrollRun
        draft=PayrollRun.objects.create(organization=self.org,name='Manual draft',start_date=self.run.start_date,end_date=self.run.end_date)
        record=PayrollRecord.objects.create(payroll_run=draft,employee_profile=self.profile)
        self.assertEqual(self.client.post(self.url+'process/').status_code,200)
        self.assertEqual(self.client.patch(f'/api/payroll-records/{record.pk}/',{'payroll_run':self.run.pk}).status_code,400)

class PayrollRecordRaceTests(TransactionTestCase):
    setUp = PayrollReleaseTests.setUp

    def test_processing_and_draft_record_deletion_share_parent_lock(self):
        from .models import PayrollRecord
        from django.db import connections
        record=PayrollRecord.objects.create(payroll_run=self.run,employee_profile=self.profile)
        barrier=Barrier(2)
        def worker(delete):
            close_old_connections()
            try:
                client=APIClient();client.force_authenticate(self.hr);barrier.wait(timeout=10)
                response=client.delete(f'/api/payroll-records/{record.pk}/') if delete else client.post(self.url+'process/')
                return response.status_code
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            deletion=pool.submit(worker,True);processing=pool.submit(worker,False)
            self.assertEqual(processing.result(timeout=30),200)
            self.assertIn(deletion.result(timeout=30),(204,400))
        self.assertEqual(PayrollRecord.objects.filter(payroll_run=self.run,employee_profile=self.profile).count(),1)

class ExpenseDashboardTests(TestCase):
    setUp=StagedExpenseTests.setUp
    act=StagedExpenseTests.act

    def test_real_stage_debt_payment_breakdowns_and_turnaround_are_scoped(self):
        from datetime import timedelta
        from .models import Department
        department=Department.objects.create(organization=self.org,name='Field operations',code='FIELD')
        ExpenseClaim.objects.filter(pk=self.pk).update(department=department)
        self.client.force_authenticate(self.users['ACCOUNTANT'])
        data=self.client.get('/api/expenses/dashboard/').data
        self.assertEqual(data['total_expenses'],1);self.assertEqual(data['pending_my_approval'],1)
        self.assertEqual(data['pending_by_stage']['ACCOUNTANT'],1)
        self.assertEqual(data['monthly_expenditure'],[]);self.assertIsNone(data['average_approval_turnaround_seconds'])
        for role in ['ACCOUNTANT','FINANCE_MANAGER','GENERAL_MANAGER','DIRECTOR']:self.assertEqual(self.act(role).status_code,200)
        ExpenseClaim.objects.filter(pk=self.pk).update(submitted_at=timezone.now()-timedelta(hours=2))
        self.client.force_authenticate(self.users['ACCOUNTANT'])
        data=self.client.get('/api/expenses/dashboard/').data
        self.assertEqual(data['outstanding_reimbursement_amount'],'125.50')
        self.assertEqual(data['awaiting_reimbursement'],1);self.assertEqual(data['approval_turnaround_sample_count'],1)
        self.assertAlmostEqual(data['average_approval_turnaround_seconds'],7200,delta=5)
        proof=self.client.post(self.url+'documents/',{'kind':'payment','file':SimpleUploadedFile('p.pdf',b'%PDF-proof')}).data['id']
        payment={'amount':'125.50','method':'bank','paid_on':str(timezone.localdate()),'reference':'DASHBOARD','proof':proof}
        self.assertEqual(self.client.post(self.url+'reimburse/',payment).status_code,200)
        other=Organization.objects.create(name='Invisible expenditure',kra_pin='P000000089X')
        outsider=get_user_model().objects.create_user(username='invisible-spender',organization=other)
        ExpenseClaim.objects.create(organization=other,employee=outsider,purpose='Invisible',duty_date=timezone.localdate(),currency='KES',status='approved',approved_amount='999999')
        data=self.client.get('/api/expenses/dashboard/').data
        self.assertEqual(data['outstanding_reimbursement_amount'],'0.00');self.assertEqual(data['reimbursed_expenses'],1)
        self.assertEqual(data['monthly_expenditure'],[{'month':timezone.localdate().strftime('%Y-%m'),'amount':'125.50'}])
        self.assertEqual(data['expenditure_by_department'],[{'department':department.pk,'department_name':'Field operations','amount':'125.50'}])
        self.assertEqual(data['expenditure_by_category'],[{'category':'transport','amount':'125.50'}])

    def test_historical_currencies_are_never_combined(self):
        old=ExpenseClaim.objects.get(pk=self.pk).currency
        self.org.currency='USD';self.org.save(update_fields=['currency'])
        ExpenseClaim.objects.create(organization=self.org,employee=self.users['EMPLOYEE'],purpose='USD claim',duty_date=timezone.localdate(),currency='USD',status='approved',approved_amount='10.00')
        self.client.force_authenticate(self.users['ACCOUNTANT'])
        current=self.client.get('/api/expenses/dashboard/').data
        self.assertEqual(current['currency'],'USD');self.assertEqual(current['outstanding_reimbursement_amount'],'10.00')
        history=self.client.get('/api/expenses/dashboard/',{'currency':old}).data
        self.assertEqual(history['total_expenses'],1);self.assertEqual(history['outstanding_reimbursement_amount'],'0.00')
        self.assertEqual(set(history['available_currencies']),{old,'USD'})
        self.assertEqual(self.client.get('/api/expenses/dashboard/',{'currency':'invisible'}).status_code,400)

    def test_workflow_matching_combines_category_amount_department_and_branch(self):
        from .organization_models import WorkflowDefinition,Branch
        from .models import Department
        self.assertEqual(self.act('ACCOUNTANT','returned',note='Select scope').status_code,200)
        department=Department.objects.create(organization=self.org,name='Scoped operations',code='SCOPED')
        branch=Branch.objects.create(organization=self.org,name='Field branch',code='FIELD')
        match=WorkflowDefinition.objects.create(organization=self.org,kind='expense',version=3,stages=['ACCOUNTANT','FINANCE_MANAGER','GENERAL_MANAGER','DIRECTOR'],category='transport',amount_min='100',amount_max='200',department=department,branch=branch)
        WorkflowDefinition.objects.create(organization=self.org,kind='expense',version=99,stages=['DIRECTOR'],exception_reason='Unrelated category rule',category='lunch',amount_min='100',amount_max='200',department=department,branch=branch)
        self.client.force_authenticate(self.users['EMPLOYEE'])
        self.assertEqual(self.client.patch(self.url,{'department':department.pk,'branch':branch.pk}).status_code,200)
        r=self.client.post(self.url+'submit/');self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(r.data['workflow_snapshot']['definition_id'],match.pk)
        self.assertEqual(r.data['workflow_snapshot']['version'],3)
        match.stages=['DIRECTOR'];match.version=4;match.save()
        self.assertEqual(self.client.get(self.url).data['workflow_snapshot']['stages'],['ACCOUNTANT','FINANCE_MANAGER','GENERAL_MANAGER','DIRECTOR'])

class ApprovalCentreFilterTests(TestCase):
    setUp=StagedExpenseTests.setUp
    def test_kind_search_are_applied_only_to_authorized_requests(self):
        self.client.force_authenticate(self.users['ACCOUNTANT'])
        self.users['EMPLOYEE'].first_name='Visible';self.users['EMPLOYEE'].last_name='Traveller';self.users['EMPLOYEE'].save()
        base='/api/approval-centre/'
        r=self.client.get(base,{'bucket':'current','kind':'expense','search':'visible traveller'})
        self.assertEqual(r.status_code,200,r.data);self.assertEqual(r.data['count'],1)
        self.assertEqual(r.data['results'][0]['id'],self.pk)
        self.assertEqual(self.client.get(base,{'kind':'leave','search':'visible'}).data['count'],0)
        self.assertEqual(self.client.get(base,{'kind':'unexpected'}).status_code,400)
        other=Organization.objects.create(name='Secret tenant',kra_pin='P000000090X')
        outsider=get_user_model().objects.create_user(username='hidden-traveller',organization=other)
        ExpenseClaim.objects.create(organization=other,employee=outsider,purpose='Hidden confidential claim',currency='KES',duty_date=timezone.localdate(),status='submitted')
        self.assertEqual(self.client.get(base,{'search':'hidden'}).data['count'],0)
        self.assertEqual(self.client.get(base,{'search':'Approved field work'}).data['count'],1)

    def test_admin_creates_account_without_payroll_or_approver_roles(self):
        from .models import EmployeeProfile
        from .organization_access import roles_for
        admin=get_user_model().objects.create_user(username='account-creator',organization=self.org,role='ADMIN')
        self.client.force_authenticate(admin)
        r=self.client.post('/api/accounts/',{'username':'new-account-only','first_name':'New','last_name':'Approver','email':'approver@example.test','phone_number':None,'password':'A-Strong-Example-2026!','role':'EMPLOYEE'},format='json')
        self.assertEqual(r.status_code,201,r.data)
        account=get_user_model().objects.get(pk=r.data['id'])
        self.assertFalse(EmployeeProfile.objects.filter(user=account).exists())
        self.assertEqual(roles_for(account,self.org),{'EMPLOYEE'})
        self.assertNotIn('password',r.data)
