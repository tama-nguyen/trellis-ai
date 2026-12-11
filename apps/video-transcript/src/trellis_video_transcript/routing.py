"""Picks the caption source for a request: the hosted service first for requesters that cannot
hear the video themselves (phones, tablets), YouTube for everyone else and as the fallback.

A desktop requester goes straight to YouTube: when YouTube blocks the worker, that browser can
still use listening mode, so the hosted quota is kept for those who have no such way out.
"""

from enum import StrEnum

from trellis_core.logs import get_logger
from trellis_video_transcript.errors import HostedUnavailableError
from trellis_video_transcript.hosted import SupadataCaptionSource
from trellis_video_transcript.model import Captions, TranscriptRequest
from trellis_video_transcript.youtube import CaptionSource

_log = get_logger(__name__)


class SourceName(StrEnum):
    HOSTED = "supadata"
    YOUTUBE = "youtube"


class PreferredCaptionSource:
    def __init__(self, hosted: SupadataCaptionSource | None, youtube: CaptionSource) -> None:
        self._hosted = hosted
        self._youtube = youtube

    def fetch(self, request: TranscriptRequest) -> Captions:
        hosted = self._hosted
        if request.prefer_hosted and hosted is not None and hosted.is_available:
            try:
                captions = hosted.fetch(request)
            except HostedUnavailableError as exc:
                _log.warning(
                    "hosted captions unavailable, falling back to YouTube",
                    video_id=request.video_id,
                    reason=exc.reason,
                )
            else:
                self._served(request, SourceName.HOSTED, captions)
                return captions
        captions = self._youtube.fetch(request)
        self._served(request, SourceName.YOUTUBE, captions)
        return captions

    @staticmethod
    def _served(request: TranscriptRequest, source: SourceName, captions: Captions) -> None:
        _log.info(
            "captions fetched",
            video_id=request.video_id,
            source=source.value,
            segments=len(captions.segments),
        )
