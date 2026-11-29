from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from .models import Organization


class NotificationTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Notices', kra_pin='P000008201A')
        self.user = get_user_model().objects.create_user(username='reader', organization=self.org)
        self.other = get_user_model().objects.create_user(username='other', organization=self.org)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_notification_deduplicates_and_recipient_controls_read(self):
        from .notification_service import notify
        from .notification_models import Notification, OperationsJob
        n = notify(self.org, self.user, 'event-1', 'system', 'Title', 'Body', 'thing', '1')
        self.assertEqual(n.pk, notify(self.org, self.user, 'event-1', 'system', 'Title', 'Body', 'thing', '1').pk)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(OperationsJob.objects.count(), 1)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.post(f'/api/notifications/{n.pk}/read/').status_code, 404)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get('/api/notifications/unread-count/').data['count'], 1)
        self.assertEqual(self.client.post(f'/api/notifications/{n.pk}/read/').status_code, 200)
        self.assertEqual(self.client.get('/api/notifications/unread-count/').data['count'], 0)

    def test_reowned_token_never_receives_old_recipient_notification(self):
        from unittest.mock import patch
        from .notification_service import notify, register_device, process_one
        from .notification_models import OperationsJob
        register_device(self.user, 'private-token', 'android')
        notify(self.org, self.user, 'old-event', 'system', 'Title', 'Body', 'thing', '1')
        register_device(self.other, 'private-token', 'android')
        with patch('payroll.notification_service.firebase_readiness', return_value=(True, 'configured')), patch('payroll.notification_service.send_fcm') as send:
            self.assertTrue(process_one())
            send.assert_not_called()
        self.assertEqual(OperationsJob.objects.get().status, 'complete')

    def test_provider_failure_preserves_notification_and_sanitizes_error(self):
        from unittest.mock import patch
        from .notification_service import notify, register_device, process_one
        from .notification_models import Notification, OperationsJob
        register_device(self.user, 'private-token', 'android')
        notify(self.org, self.user, 'failed-event', 'system', 'Title', 'Body', 'thing', '1')
        with patch('payroll.notification_service.firebase_readiness', return_value=(True, 'configured')), patch('payroll.notification_service.send_fcm', side_effect=RuntimeError('private-token secret')):
            process_one()
        job = OperationsJob.objects.get()
        self.assertEqual(job.status, 'pending')
        self.assertEqual(job.result, 'delivery_unavailable')
        self.assertEqual(job.attempts, 1)
        self.assertEqual(Notification.objects.count(), 1)

    def test_invalid_token_deactivated_and_push_preferences_respected(self):
        from unittest.mock import patch
        from .notification_service import notify, register_device, process_one
        from .notification_models import NotificationPreference
        device = register_device(self.user, 'private-token', 'android')
        notify(self.org, self.user, 'invalid-event', 'system', 'Title', 'Body', 'thing', '1')
        with patch('payroll.notification_service.firebase_readiness', return_value=(True, 'configured')), patch('payroll.notification_service.send_fcm', return_value='invalid_token'):
            process_one()
        device.refresh_from_db()
        self.assertFalse(device.active)
        NotificationPreference.objects.create(organization=self.org, user=self.user, category='system', push_enabled=False)
        notify(self.org, self.user, 'disabled-event', 'system', 'Title', 'Body', 'thing', '1')
        with patch('payroll.notification_service.send_fcm') as send:
            process_one()
            send.assert_not_called()

    def test_push_api_never_returns_tokens_and_other_user_cannot_revoke(self):
        response = self.client.post('/api/push-devices/', {'token': 'sensitive-token', 'platform': 'android'}, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertNotIn('sensitive-token', str(response.data))
        device_id = response.data['id']
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.delete(f'/api/push-devices/{device_id}/').status_code, 404)

    def test_preference_category_collision_is_validation_error(self):
        first = self.client.post('/api/notification-preferences/', {'category': 'system'}, format='json')
        self.client.post('/api/notification-preferences/', {'category': 'leave'}, format='json')
        response = self.client.patch(f"/api/notification-preferences/{first.data['id']}/", {'category': 'leave'}, format='json')
        self.assertEqual(response.status_code, 400)


from django.db import connection, close_old_connections, connections
from django.test import TransactionTestCase
from django.utils import timezone
from datetime import timedelta
from unittest import skipUnless
from concurrent.futures import ThreadPoolExecutor


class OperationsLeaseTests(TransactionTestCase):
    def test_expired_lease_recovered_and_attempts_bounded(self):
        from .notification_service import enqueue_job, claim_job, process_one, register_job_handler
        from .notification_models import OperationsJob
        job = enqueue_job('test-recovery', 'lease-test', {})
        claimed = claim_job()
        self.assertEqual(claimed.pk, job.pk)
        self.assertIsNone(claim_job())
        OperationsJob.objects.filter(pk=job.pk).update(leased_until=timezone.now()-timedelta(seconds=1), attempts=7)
        register_job_handler('test-recovery', lambda payload: (_ for _ in ()).throw(RuntimeError('secret')))
        process_one()
        job.refresh_from_db()
        self.assertEqual(job.status, 'failed')
        self.assertEqual(job.attempts, 8)

    @skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL skip_locked')
    def test_concurrent_claimers_never_claim_same_job(self):
        from .notification_service import enqueue_job, claim_job
        for index in range(8):
            enqueue_job('test-concurrent', str(index), {})
        def claim(_):
            close_old_connections()
            try:
                job = claim_job()
                return job.pk if job else None
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(claim, range(8)))
        self.assertNotIn(None, ids)
        self.assertEqual(len(set(ids)), 8)


from django.test import SimpleTestCase, override_settings
from unittest.mock import patch, Mock


class FirebaseConfigurationTests(SimpleTestCase):
    @override_settings(FIREBASE_PROJECT_ID='declared-project')
    def test_missing_credentials_is_honestly_unconfigured(self):
        from .notification_service import firebase_readiness
        with patch('google.auth.default', side_effect=RuntimeError('no credentials')):
            self.assertEqual(firebase_readiness(), (False, 'credentials_unavailable'))

    @override_settings(FIREBASE_PROJECT_ID='declared-project')
    def test_credential_project_mismatch_not_ready_and_never_sends(self):
        from .notification_service import firebase_readiness, send_fcm
        credentials = Mock(project_id='different-project')
        with patch('google.auth.default', return_value=(credentials, 'different-project')), patch('google.auth.transport.requests.AuthorizedSession') as session:
            self.assertEqual(firebase_readiness(), (False, 'project_mismatch'))
            with self.assertRaises(ValueError):
                send_fcm('private-token', {'notification_id': 'stable-id'})
            session.assert_not_called()

    @override_settings(FIREBASE_PROJECT_ID='declared-project')
    def test_transport_bounded_timeout_and_invalid_token_classification(self):
        import firebase_admin
        from firebase_admin import messaging
        from google.auth.credentials import AnonymousCredentials
        from .notification_service import send_fcm
        credentials = AnonymousCredentials()
        with patch('google.auth.default', return_value=(credentials, 'declared-project')), \
             patch('firebase_admin.messaging.send', side_effect=messaging.UnregisteredError('Expired')) as send:
            self.assertEqual(send_fcm('private-token', {'notification_id': 'stable-id'}), 'invalid_token')
            app = send.call_args.kwargs['app']
            self.assertEqual(app.options.get('httpTimeout'), 20)
            self.assertIsNone(send.call_args.args[0].notification)
            firebase_admin.delete_app(app)
