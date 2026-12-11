"""How a translation can fail, in the ways the pipeline cares about."""

from trellis_core.errors import TransientError
from trellis_video_transcript.translation.model import TranslationFailureCode


class TranslationRefusedError(Exception):
    """Retrying now cannot help (bad key, refused content): report FAILED with ``code``."""

    def __init__(self, code: TranslationFailureCode, reason: str) -> None:
        super().__init__(f"{code.value}: {reason}")
        self.code = code


class ProviderUnavailableError(TransientError):
    """The provider is overloaded, rate limited or unreachable: the pipeline retries with backoff."""
