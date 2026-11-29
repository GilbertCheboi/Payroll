"""Queue control signals that are not provider failures."""


class DeferredOperationsJob(Exception):
    """Retry after capacity becomes available without consuming a failure attempt."""

    def __init__(self, delay_seconds=1):
        self.delay_seconds = max(1, float(delay_seconds))
        super().__init__("operations_job_deferred")
