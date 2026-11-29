from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from .notification_models import OperationsJob
from .notification_service import enqueue_job, process_one, register_job_handler
from .operations_exceptions import DeferredOperationsJob


class OperationsDeferralTests(TestCase):
    def test_throttled_job_keeps_failure_budget_and_can_later_complete(self):
        def throttled(payload):
            raise DeferredOperationsJob(3)

        register_job_handler('test-deferred', throttled)
        job = enqueue_job('test-deferred', 'contention', {})
        OperationsJob.objects.filter(pk=job.pk).update(attempts=7)
        before = timezone.now()
        self.assertTrue(process_one())
        job.refresh_from_db()
        self.assertEqual(job.status, 'pending')
        self.assertEqual(job.attempts, 7)
        self.assertGreaterEqual(job.available_at, before + timedelta(seconds=3))
        self.assertIsNone(job.lease_token)
        self.assertIsNone(job.leased_until)
        self.assertEqual(job.result, 'deferred')

        register_job_handler('test-deferred', lambda payload: 'processed')
        OperationsJob.objects.filter(pk=job.pk).update(available_at=timezone.now())
        self.assertTrue(process_one())
        job.refresh_from_db()
        self.assertEqual(job.status, 'complete')
        self.assertEqual(job.attempts, 8)
