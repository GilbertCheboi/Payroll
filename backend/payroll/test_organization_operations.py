from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from .models import Organization


class OrganizationFoundationTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='One', kra_pin='P000008101A')
        self.other = Organization.objects.create(name='Two', kra_pin='P000008102A')
        self.user = get_user_model().objects.create_user(username='global-admin', role='ADMIN', organization=self.org)
        self.user.organizations.add(self.other)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_membership_role_overrides_legacy_admin_on_sensitive_routes(self):
        from .organization_models import OrganizationMembership
        OrganizationMembership.objects.create(user=self.user, organization=self.org, roles=['EMPLOYEE'])
        response = self.client.post('/api/departments/', {'name': 'Forbidden', 'code': 'no'}, format='json')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get('/api/billing/').status_code, 403)

    def test_invalid_explicit_organization_is_rejected(self):
        self.assertEqual(self.client.get('/api/accounts/me/', HTTP_X_ORGANIZATION_ID='999999').status_code, 403)

    def test_profile_cannot_mutate_authority(self):
        response = self.client.patch('/api/accounts/me/', {'roles': ['ADMIN']}, format='json')
        self.assertIn(response.status_code, (400, 403))

    def test_roles_are_tenant_scoped_and_inactive_denied(self):
        from .organization_models import OrganizationMembership
        OrganizationMembership.objects.create(user=self.user, organization=self.org, roles=['EMPLOYEE'])
        OrganizationMembership.objects.create(user=self.user, organization=self.other, roles=['DIRECTOR'])
        data = self.client.get('/api/accounts/me/', HTTP_X_ORGANIZATION_ID=str(self.other.pk))
        self.assertEqual(data.data['org_roles'], ['DIRECTOR'])
        OrganizationMembership.objects.filter(user=self.user, organization=self.other).update(active=False)
        self.assertEqual(self.client.get('/api/accounts/me/', HTTP_X_ORGANIZATION_ID=str(self.other.pk)).status_code, 403)

    def test_admin_policy_defaults_and_change_requires_reason(self):
        response = self.client.get('/api/organization/policies/')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data['geofence_enabled'])
        self.assertEqual(response.data['planned_leave_notice_days'], 7)
        self.assertEqual(self.client.patch('/api/organization/policies/', {'geofence_enabled': True}, format='json').status_code, 400)
        self.assertEqual(self.client.patch('/api/organization/policies/', {'geofence_enabled': True, 'reason': 'Adopted policy'}, format='json').status_code, 200)

    def test_admin_can_create_non_payroll_director(self):
        director = get_user_model().objects.create_user(username='director')
        response = self.client.post('/api/organization-memberships/', {'user': director.pk, 'roles': ['DIRECTOR'], 'reason': 'Appointed director'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertFalse(hasattr(director, 'payroll_profile'))

    def test_legacy_admin_cannot_create_accounts_with_employee_membership(self):
        from .organization_models import OrganizationMembership
        OrganizationMembership.objects.create(user=self.user, organization=self.org, roles=['EMPLOYEE'])
        response = self.client.post('/api/accounts/', {'username': 'escalated', 'role': 'ADMIN'}, format='json')
        self.assertEqual(response.status_code, 403)

    def test_membership_only_director_has_tenant_and_account_roles(self):
        from .organization_models import OrganizationMembership
        director = get_user_model().objects.create_user(username='membership-only')
        OrganizationMembership.objects.create(user=director, organization=self.org, roles=['DIRECTOR'])
        self.client.force_authenticate(director)
        response = self.client.get('/api/accounts/me/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['org_roles'], ['DIRECTOR'])
        self.assertEqual(response.data['organizations'][0]['id'], self.org.pk)
        self.assertFalse(hasattr(director, 'payroll_profile'))

    def test_duplicate_membership_and_branch_are_validation_errors(self):
        from .organization_models import OrganizationMembership
        OrganizationMembership.objects.create(user=self.user, organization=self.org, roles=['ADMIN'])
        response = self.client.post('/api/organization-memberships/', {'user': self.user.pk, 'roles': ['ADMIN'], 'reason': 'Duplicate'}, format='json')
        self.assertEqual(response.status_code, 400)
        payload = {'name': 'Main', 'code': 'A', 'reason': 'New branch'}
        self.assertEqual(self.client.post('/api/branches/', payload, format='json').status_code, 201)
        self.assertEqual(self.client.post('/api/branches/', payload, format='json').status_code, 400)

    def test_cross_tenant_member_links_and_invalid_roles_rejected(self):
        from .organization_models import Branch
        foreign = Branch.objects.create(organization=self.other, name='Other', code='O')
        target = get_user_model().objects.create_user(username='new-member')
        payload = {'user': target.pk, 'roles': ['DIRECTOR'], 'branch': foreign.pk, 'reason': 'Appoint'}
        self.assertEqual(self.client.post('/api/organization-memberships/', payload, format='json').status_code, 400)
        payload.update(branch=None, roles=['INVALID'])
        self.assertEqual(self.client.post('/api/organization-memberships/', payload, format='json').status_code, 400)

    def test_workflow_defaults_and_exception_reason(self):
        response = self.client.post('/api/workflow-definitions/', {'kind': 'expense', 'reason': 'Adopt workflow'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['stages'], ['ACCOUNTANT', 'FINANCE_MANAGER', 'GENERAL_MANAGER', 'DIRECTOR'])
        url = f"/api/workflow-definitions/{response.data['id']}/"
        self.assertEqual(self.client.patch(url, {'stages': ['DIRECTOR'], 'reason': 'Change'}, format='json').status_code, 400)
        response = self.client.patch(url, {'stages': ['DIRECTOR'], 'exception_reason': 'Small organization', 'reason': 'Change'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['version'], 2)

    def test_invitation_hashed_expiring_and_single_use(self):
        from datetime import timedelta
        from django.utils import timezone
        from .organization_models import OrganizationInvitation
        invited = get_user_model().objects.create_user(username='invited', email='invited@example.test')
        response = self.client.post('/api/invitations/', {'email': invited.email, 'roles': ['DIRECTOR'], 'expires_at': (timezone.now()+timedelta(days=2)).isoformat(), 'reason': 'New director'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        token = response.data['acceptance_token']
        self.assertNotEqual(OrganizationInvitation.objects.get().token_hash, token)
        self.client.force_authenticate(invited)
        self.assertEqual(self.client.post('/api/invitations/accept/', {'token': token}, format='json').status_code, 200)
        self.assertEqual(self.client.post('/api/invitations/accept/', {'token': token}, format='json').status_code, 400)

    def test_hr_cannot_mutate_scoped_admin_with_legacy_employee_role(self):
        from .organization_models import OrganizationMembership
        OrganizationMembership.objects.create(user=self.user, organization=self.org, roles=['HR'])
        target = get_user_model().objects.create_user(username='protected-admin', organization=self.org, role='EMPLOYEE')
        OrganizationMembership.objects.create(user=target, organization=self.org, roles=['ADMIN'])
        self.assertEqual(self.client.patch(f'/api/accounts/{target.pk}/', {'password': 'valid-Password984!'}, format='json').status_code, 404)
        self.assertEqual(self.client.delete(f'/api/accounts/{target.pk}/').status_code, 404)

    def test_downgraded_admin_has_no_tenant_financial_authority(self):
        from .organization_models import OrganizationMembership
        OrganizationMembership.objects.create(user=self.user, organization=self.org, roles=['ADMIN'])
        OrganizationMembership.objects.create(user=self.user, organization=self.other, roles=['EMPLOYEE'])
        headers = {'HTTP_X_ORGANIZATION_ID': str(self.other.pk)}
        self.assertEqual(self.client.get('/api/payroll-runs/', **headers).status_code, 403)
        self.assertEqual(self.client.post('/api/payroll-runs/', {}, format='json', **headers).status_code, 403)
        self.assertEqual(self.client.get('/api/reports/financial/', **headers).status_code, 403)
        self.assertEqual(self.client.get('/api/dashboard/summary/', **headers).data['role'], 'employee')

    def test_hr_cannot_mutate_privileged_members_through_employee_route(self):
        from .organization_models import OrganizationMembership
        OrganizationMembership.objects.create(user=self.user, organization=self.org, roles=['HR'])
        target = get_user_model().objects.create_user(username='protected-director', organization=self.org, role='EMPLOYEE')
        OrganizationMembership.objects.create(user=target, organization=self.org, roles=['DIRECTOR'])
        self.assertEqual(self.client.patch(f'/api/employees/{target.pk}/', {'password': 'valid-Password984!'}, format='json').status_code, 403)
        self.assertEqual(self.client.delete(f'/api/employees/{target.pk}/').status_code, 403)
        ordinary = get_user_model().objects.create_user(username='ordinary-worker', organization=self.org, role='EMPLOYEE')
        self.assertEqual(self.client.patch(f'/api/employees/{ordinary.pk}/', {'role': 'ACCOUNTANT'}, format='json').status_code, 403)

    def test_active_tenant_admin_cannot_mutate_other_selected_object(self):
        from .organization_models import OrganizationMembership
        OrganizationMembership.objects.create(user=self.user, organization=self.org, roles=['ADMIN'])
        OrganizationMembership.objects.create(user=self.user, organization=self.other, roles=['EMPLOYEE'])
        response = self.client.patch(f'/api/organization/{self.other.pk}/', {'name': 'Unauthorized'}, format='json', HTTP_X_ORGANIZATION_ID=str(self.org.pk))
        self.assertEqual(response.status_code, 404)
        self.other.refresh_from_db()
        self.assertEqual(self.other.name, 'Two')

    def test_workflow_update_revalidates_locked_current_bounds(self):
        from unittest.mock import patch
        from .organization_models import WorkflowDefinition
        from .organization_views import WorkflowViewSet, WorkflowSerializer
        workflow = WorkflowDefinition.objects.create(organization=self.org, kind='expense', stages=['ACCOUNTANT', 'FINANCE_MANAGER', 'GENERAL_MANAGER', 'DIRECTOR'], amount_min=0, amount_max=100)
        # Simulate the first writer committing after the second writer validated.
        original_validate = WorkflowSerializer.validate
        calls = []
        def validate(serializer, attrs):
            result = original_validate(serializer, attrs)
            calls.append(True)
            if len(calls) == 1:
                WorkflowDefinition.objects.filter(pk=workflow.pk).update(amount_min=80)
            return result
        with patch.object(WorkflowSerializer, 'validate', validate):
            response = self.client.patch(f'/api/workflow-definitions/{workflow.pk}/', {'amount_max': '50', 'reason': 'Bounds change'}, format='json')
        self.assertEqual(response.status_code, 400)
        workflow.refresh_from_db()
        self.assertLessEqual(workflow.amount_min, workflow.amount_max)
