from django.test import TestCase
from . import test_workforce_attendance as fixtures
from .models import Organization, WorkSite


class WorkSiteChoicesTests(TestCase):
    setUp = fixtures.WorkforceAttendanceTests.setUp

    def test_employee_choices_are_named_active_tenant_only_without_qr_or_coordinates(self):
        WorkSite.objects.create(organization=self.org, name='Inactive', latitude=0, longitude=0, active=False)
        other = Organization.objects.create(name='Other organization')
        WorkSite.objects.create(organization=other, name='Private other site', latitude=0, longitude=0)
        response = self.client.get('/api/work-sites/choices/')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['results'], [{'id':self.site.pk,'name':'HQ'}])
        self.assertEqual(response.data['count'], 1)

    def test_choices_do_not_grant_site_administration(self):
        for path in ('/api/work-sites/', f'/api/work-sites/{self.site.pk}/code/'):
            self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.post('/api/work-sites/choices/', {}).status_code, 403)

    def test_explicit_foreign_tenant_is_denied(self):
        other = Organization.objects.create(name='Foreign')
        response = self.client.get('/api/work-sites/choices/', HTTP_X_ORGANIZATION_ID=str(other.pk))
        self.assertEqual(response.status_code, 403)


class AttendanceFilterChoicesTests(TestCase):
    setUp = fixtures.WorkforceAttendanceTests.setUp

    def test_employee_sees_only_own_profile_and_scope_names(self):
        from .models import Department, EmployeeProfile
        from django.contrib.auth import get_user_model
        from .organization_models import OrganizationMembership, Branch
        branch = Branch.objects.create(organization=self.org, name='North office', code='N')
        OrganizationMembership.objects.create(organization=self.org, user=self.employee, roles=['EMPLOYEE'], department=self.dept, branch=branch)
        other = get_user_model().objects.create_user(username='hidden-worker', organization=self.org)
        EmployeeProfile.objects.create(user=other, department=self.dept, employee_id='hidden', joining_date='2025-01-01', base_salary=100)
        response = self.client.get('/api/attendance/filter-choices/')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['employees'], [{'id':self.employee.pk,'name':'fieldworker'}])
        self.assertEqual(response.data['departments'], [{'id':self.dept.pk,'name':'Field'}])
        self.assertEqual(response.data['branches'], [{'id':branch.pk,'name':'North office'}])

    def test_scoped_manager_does_not_receive_other_branch_choices(self):
        from .models import EmployeeProfile
        from django.contrib.auth import get_user_model
        from .organization_models import OrganizationMembership, Branch
        branch = Branch.objects.create(organization=self.org, name='North office', code='N')
        hidden = Branch.objects.create(organization=self.org, name='Private south office', code='S')
        OrganizationMembership.objects.create(organization=self.org, user=self.manager, roles=['DEPARTMENT_MANAGER'], department=self.dept, branch=branch)
        OrganizationMembership.objects.create(organization=self.org, user=self.employee, roles=['EMPLOYEE'], department=self.dept, branch=branch)
        other = get_user_model().objects.create_user(username='hidden-worker', organization=self.org)
        EmployeeProfile.objects.create(user=other, department=self.dept, employee_id='hidden', joining_date='2025-01-01', base_salary=100)
        OrganizationMembership.objects.create(organization=self.org, user=other, roles=['EMPLOYEE'], department=self.dept, branch=hidden)
        self.client.force_authenticate(self.manager)
        response = self.client.get('/api/attendance/filter-choices/')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([p['id'] for p in response.data['employees']], [self.employee.pk])
        self.assertEqual(response.data['branches'], [{'id':branch.pk,'name':'North office'}])
