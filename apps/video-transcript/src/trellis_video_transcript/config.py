"""Configuration of the video-transcript worker (the ``[worker]`` section of its config file)."""

from typing import Annotated

from pydantic import Field, SecretStr

from trellis_core.config import ConfigModel
from trellis_video_transcript.constants import MAX_SEGMENTS_LIMIT


class VideoTranscriptConfig(ConfigModel):
    proxy_url: SecretStr | None = None
    """Optional HTTP(S) proxy for every call to YouTube (a residential proxy once deployed). It
    usually carries credentials, hence a secret."""
    request_timeout_s: Annotated[float, Field(gt=0, le=120)] = 15.0
    """Per-request timeout for YouTube and oEmbed; the caption library has none of its own."""
    max_segments: Annotated[int, Field(ge=1, le=MAX_SEGMENTS_LIMIT)] = 5000
    """Longer transcripts are cut here (logged); the cap is the backend's own limit."""
    supadata_job_timeout_s: Annotated[float, Field(gt=0, le=600)] = 90.0
    """How long to wait for an asynchronous hosted-caption job (videos over 20 minutes) before
    falling back to YouTube."""
