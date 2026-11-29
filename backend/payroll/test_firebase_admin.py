"""Firebase Admin transport contract; no provider requests are made here."""
from unittest.mock import patch

import firebase_admin
from firebase_admin import messaging
from google.auth.credentials import AnonymousCredentials
from django.test import SimpleTestCase, override_settings


@override_settings(FIREBASE_PROJECT_ID='agrieldo-admin-sdk-tests')
class FirebaseAdminTransportTests(SimpleTestCase):
    def tearDown(self):
        for app in list(firebase_admin._apps.values()):
            if app.project_id == 'agrieldo-admin-sdk-tests':
                firebase_admin.delete_app(app)
        super().tearDown()

    def test_worker_uses_admin_sdk_with_private_data_only_and_bounded_transport(self):
        from .notification_service import send_fcm
        credentials = AnonymousCredentials()
        with patch('google.auth.default', return_value=(credentials, 'agrieldo-admin-sdk-tests')), \
             patch('firebase_admin.messaging.send', return_value='projects/test/messages/1') as send, \
             patch('google.auth.transport.requests.AuthorizedSession', side_effect=AssertionError('Use Admin SDK')):
            result = send_fcm('recipient-token', {'notification_id': 'stable-id', 'category': 'system'})
        self.assertEqual(result, 'delivered')
        message = send.call_args.args[0]
        self.assertIsInstance(message, messaging.Message)
        self.assertIsNone(message.notification)
        self.assertEqual(message.data, {'notification_id': 'stable-id', 'category': 'system'})
        app = send.call_args.kwargs['app']
        self.assertEqual(app.project_id, 'agrieldo-admin-sdk-tests')
        self.assertEqual(app.options.get('httpTimeout'), 20)

    def test_sdk_unregistered_token_maps_to_permanent_revocation(self):
        from .notification_service import send_fcm
        credentials = AnonymousCredentials()
        with patch('google.auth.default', return_value=(credentials, 'agrieldo-admin-sdk-tests')), \
             patch('firebase_admin.messaging.send', side_effect=messaging.UnregisteredError('Expired token')), \
             patch('google.auth.transport.requests.AuthorizedSession', side_effect=AssertionError('Use Admin SDK')):
            self.assertEqual(send_fcm('recipient-token', {'notification_id': 'stable-id'}), 'invalid_token')

    def test_transient_provider_failure_propagates_to_durable_retry(self):
        from .notification_service import send_fcm
        credentials = AnonymousCredentials()
        with patch('google.auth.default', return_value=(credentials, 'agrieldo-admin-sdk-tests')), \
             patch('firebase_admin.messaging.send', side_effect=TimeoutError('private provider detail')), \
             patch('google.auth.transport.requests.AuthorizedSession', side_effect=AssertionError('Use Admin SDK')):
            with self.assertRaises(TimeoutError):
                send_fcm('recipient-token', {'notification_id': 'stable-id'})
