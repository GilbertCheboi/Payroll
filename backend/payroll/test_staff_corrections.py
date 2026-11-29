from datetime import date, timedelta
from django.utils import timezone
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from .models import Organization, Department, EmployeeProfile, LeaveRequest

User = get_user_model()

class StaffCorrectionsTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Corrections', kra_pin='A123456789B')
        self.other = Organization.objects.create(name='Other', kra_pin='A123456780B')
        self.dept = Department.objects.create(name='Operations', code='OPS', organization=self.org)
        self.admin = User.objects.create_user(username='admin', role='ADMIN', organization=self.org)
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def payload(self, role='HR', suffix='1'):
        return {'username': 'staff'+suffix, 'phone_number': '071234567'+suffix,
                'password': 'Safe-Staff-Password!938', 'role': role,
                'payroll_profile': {'employee_id': 'EMP'+suffix, 'kra_pin': 'A123456789B',
                    'department': self.dept.pk, 'joining_date': '2026-01-01', 'base_salary': '50000'}}

    def test_admin_creates_privileged_staff_with_payroll_profiles(self):
        for role, suffix in [('HR','1'), ('ACCOUNTANT','2')]:
            r=self.client.post('/api/employees/', self.payload(role,suffix), format='json')
            self.assertEqual(r.status_code,201,r.data)
            user=User.objects.get(pk=r.data['id'])
            self.assertEqual(user.role,role)
            self.assertTrue(EmployeeProfile.objects.filter(user=user).exists())
        rows=self.client.get('/api/employees/').data['results']
        self.assertEqual({r['role'] for r in rows},{'HR','ACCOUNTANT'})

    def test_hr_cannot_assign_privileges_or_take_over_accountant(self):
        hr=User.objects.create_user(username='hr',role='HR',organization=self.org)
        accountant=User.objects.create_user(username='acct',role='ACCOUNTANT',organization=self.org)
        self.client.force_authenticate(hr)
        r=self.client.post('/api/employees/',self.payload(),format='json')
        self.assertEqual(r.status_code,403,r.data)
        r=self.client.patch(f'/api/employees/{accountant.pk}/',{'password':'Takeover-Password!123'},format='json')
        self.assertEqual(r.status_code,403,r.data)

    def test_existing_accountant_can_be_given_payroll_profile_without_duplicate(self):
        user=User.objects.create_user(username='existing',role='ACCOUNTANT',organization=self.org)
        r=self.client.patch(f'/api/employees/{user.pk}/',{'payroll_profile':self.payload()['payroll_profile']},format='json')
        self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(User.objects.filter(username='existing').count(),1)
        self.assertTrue(EmployeeProfile.objects.filter(user=user).exists())

    def test_staff_cannot_see_other_organization(self):
        user=User.objects.create_user(username='otherstaff',role='HR',organization=self.other)
        self.assertEqual(self.client.get(f'/api/employees/{user.pk}/').status_code,404)

    def test_hr_can_request_personal_leave_but_not_approve_own_request(self):
        hr = User.objects.create_user(username='hrleave', role='HR', organization=self.org)
        EmployeeProfile.objects.create(
            user=hr, employee_id='HR-L', department=self.dept,
            joining_date=date(2026, 1, 1), base_salary=50000,
        )
        reliever = User.objects.create_user(username='hr-relief', role='EMPLOYEE', organization=self.org)
        relief_profile = EmployeeProfile.objects.create(
            user=reliever, employee_id='HR-RELIEF', department=self.dept,
            joining_date=date(2026, 1, 1), base_salary=50000,
        )
        start = timezone.localdate() + timedelta(days=30)
        self.client.force_authenticate(hr)
        result = self.client.post('/api/leaves/', {
            'leave_type': 'ANNUAL', 'start_date': start.isoformat(),
            'end_date': (start + timedelta(days=1)).isoformat(), 'reason': 'Personal',
            'relief_employee': relief_profile.pk, 'handover_notes': 'Coverage plan',
        }, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        denied = self.client.post(f"/api/leaves/{result.data['id']}/approve/", {}, format='json')
        self.assertEqual(denied.status_code, 403, denied.data)

    def test_departments_remain_after_creating_more_and_duplicate_code_is_clear(self):
        for name,code in [('Finance','FIN'),('Human resources','HR')]:
            r=self.client.post('/api/departments/',{'name':name,'code':code},format='json')
            self.assertEqual(r.status_code,201,r.data)
        r=self.client.get('/api/departments/')
        self.assertEqual({d['code'] for d in r.data['results']},{'OPS','FIN','HR'})
        r=self.client.post('/api/departments/',{'name':'Duplicate','code':'FIN'},format='json')
        self.assertEqual(r.status_code,400,r.data)
        self.assertIn('code',r.data)

    def test_manager_roster_includes_privileged_staff_and_employee_sees_only_self(self):
        for role in ['HR','ACCOUNTANT','EMPLOYEE']:
            user=User.objects.create_user(username=role.lower(),role=role,organization=self.org)
            EmployeeProfile.objects.create(user=user,employee_id=role,department=self.dept,
                joining_date=date(2026,1,1),base_salary=50000)
        r=self.client.get('/api/attendance/?search=accountant')
        self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(r.data['roster']['count'],1)
        self.assertEqual(r.data['roster']['results'][0]['employee_name'],'accountant')
        self.client.force_authenticate(User.objects.get(username='employee'))
        r=self.client.get('/api/attendance/')
        self.assertNotIn('roster',r.data)
        self.assertIn('history',r.data)

    def test_employee_cannot_list_or_read_another_staff_payroll(self):
        employee=User.objects.create_user(username='ordinary',role='EMPLOYEE',organization=self.org)
        target=User.objects.create_user(username='targethr',role='HR',organization=self.org)
        self.client.force_authenticate(employee)
        self.assertEqual(self.client.get('/api/employees/').status_code,403)
        self.assertEqual(self.client.get(f'/api/employees/{target.pk}/').status_code,403)
        self.assertEqual(self.client.get('/api/employees/me/').status_code,200)

    def test_impossible_attendance_date_is_a_validation_error(self):
        r=self.client.get('/api/attendance/?date=2026-02-30')
        self.assertEqual(r.status_code,400,r.data)
        self.assertIn('date',r.data)
