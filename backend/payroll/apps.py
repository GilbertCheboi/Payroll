from django.apps import AppConfig


class PayrollConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'payroll'

    def ready(self):
        from .notification_service import register_job_handler
        from .geocoding import enrich_event
        from .attendance_service import reminder_job
        register_job_handler('geocode', enrich_event)
        register_job_handler('reminder', reminder_job)
