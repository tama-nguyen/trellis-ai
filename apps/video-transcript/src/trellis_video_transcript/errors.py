"""How a fetch can fail, in the two ways the pipeline cares about."""

from trellis_core.errors import TransientError
from trellis_video_transcript.model import FailureCode


class CaptionsRefusedError(Exception):
    """Retrying cannot help: report FAILED with ``code`` and treat the event as done."""

    def __init__(self, code: FailureCode) -> None:
        super().__init__(code.value)
        self.code = code


class UpstreamUnavailableError(TransientError):
    """YouTube blocked or failed us: raise so the pipeline retries with backoff.

    ``code`` is what the backend is told if the retries run out.
    """

    def __init__(self, code: FailureCode, reason: str) -> None:
        super().__init__(f"{code.value}: {reason}")
        self.code = code


class HostedUnavailableError(Exception):
    """The hosted caption service cannot answer now (quota, key, outage): use the next source.

    Not a :class:`TransientError` on purpose: the fallback is immediate, not a pipeline retry.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason
