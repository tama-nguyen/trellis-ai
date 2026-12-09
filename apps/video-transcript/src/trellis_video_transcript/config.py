"""Configuration of the video-transcript worker (the ``[worker]`` section of its config file)."""

from typing import Annotated

from pydantic import Field, SecretStr

from trellis_core.config import ConfigModel

LANGUAGE_PATTERN = r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$"


class VideoTranscriptConfig(ConfigModel):
    proxy_url: SecretStr | None = None
    """Optional HTTP(S) proxy for every call to YouTube (a residential proxy once deployed). It
    usually carries credentials, hence a secret."""
    request_timeout_s: Annotated[float, Field(gt=0, le=120)] = 15.0
    """Per-request timeout for YouTube and oEmbed; the caption library has none of its own."""
    max_segments: Annotated[int, Field(ge=1, le=100_000)] = 5000
    """Longer transcripts are cut here (logged), so one result stays within the backend's limits."""
    default_translate_language: Annotated[str | None, Field(pattern=LANGUAGE_PATTERN)] = None
    """Translation target used only when the event carries no ``translateTo``. Unset = no translation."""
