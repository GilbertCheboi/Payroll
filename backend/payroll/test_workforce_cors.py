from django.test import SimpleTestCase, override_settings


class WorkforceCORSTests(SimpleTestCase):
    @override_settings(CORS_ALLOWED_ORIGINS=['http://localhost:5175'])
    def test_tenant_header_preflight_is_allowed(self):
        response = self.client.options(
            '/api/accounts/me/', HTTP_ORIGIN='http://localhost:5175',
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='GET',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='authorization,x-organization-id',
        )
        self.assertEqual(response['Access-Control-Allow-Origin'], 'http://localhost:5175')
        self.assertIn('x-organization-id', response['Access-Control-Allow-Headers'].lower())
