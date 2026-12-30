class JobAgentError(RuntimeError):
    """User-facing failure with a safe message."""


class ValidationError(JobAgentError):
    """Bad input (e.g. unreadable resume, invalid status transition)."""


class NotFoundError(JobAgentError):
    """Requested record does not exist."""
