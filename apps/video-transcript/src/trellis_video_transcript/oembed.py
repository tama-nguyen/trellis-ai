"""Title and channel through YouTube's public oEmbed endpoint (no API key, no quota)."""

from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError

from trellis_core.logs import get_logger
from trellis_video_transcript.constants import (
    MAX_CHANNEL_CHARS,
    MAX_TITLE_CHARS,
    OEMBED_URL,
    WATCH_URL_TEMPLATE,
)
from trellis_video_transcript.model import VideoInfo

_log = get_logger(__name__)


class VideoInfoSource(Protocol):
    def lookup(self, video_id: str) -> VideoInfo | None:
        """``None`` when the metadata cannot be had; it is optional in the result."""
        ...


class _OEmbed(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str
    author_name: str


class OEmbedVideoInfo:
    def __init__(self, timeout_s: float, proxy_url: SecretStr | None) -> None:
        self._client = httpx.Client(
            timeout=timeout_s,
            proxy=proxy_url.get_secret_value() if proxy_url is not None else None,
        )

    def close(self) -> None:
        self._client.close()

    def lookup(self, video_id: str) -> VideoInfo | None:
        params = {"url": WATCH_URL_TEMPLATE.format(video_id=video_id), "format": "json"}
        try:
            response = self._client.get(OEMBED_URL, params=params)
            response.raise_for_status()
            parsed = _OEmbed.model_validate_json(response.content)
        except (httpx.HTTPError, ValidationError) as exc:
            # Not embeddable or removed videos answer 401/404; the transcript is still useful.
            _log.warning("video metadata unavailable", video_id=video_id, reason=type(exc).__name__)
            return None
        return VideoInfo(
            title=parsed.title[:MAX_TITLE_CHARS],
            channel_name=parsed.author_name[:MAX_CHANNEL_CHARS],
        )
