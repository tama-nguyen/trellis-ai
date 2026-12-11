"""Configuration of the video-translation worker (the ``[worker]`` section of its config file)."""

from typing import Annotated

from pydantic import Field

from trellis_core.config import ConfigModel
from trellis_video_transcript.translation.constants import (
    DEFAULT_BATCH_SIZE,
    DEFAULT_MAX_OUTPUT_TOKENS,
    DEFAULT_MODEL,
    MAX_BATCH_SIZE,
)


class VideoTranslationConfig(ConfigModel):
    model: str = DEFAULT_MODEL
    """Anthropic model id. The API key comes from ``TRELLIS_ANTHROPIC_API_KEY``, never from here."""
    batch_size: Annotated[int, Field(ge=1, le=MAX_BATCH_SIZE)] = DEFAULT_BATCH_SIZE
    """Transcript lines translated per provider call."""
    max_output_tokens: Annotated[int, Field(ge=256, le=64_000)] = DEFAULT_MAX_OUTPUT_TOKENS
    request_timeout_s: Annotated[float, Field(gt=0, le=600)] = 120.0
    """Per-call timeout of the provider; a timeout is retried by the pipeline."""
