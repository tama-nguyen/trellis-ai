"""Captions from YouTube through ``youtube-transcript-api``.

The library is synchronous and scrapes YouTube's player API; the pipeline runs actions on worker
threads, so a blocking call here never stalls an event loop. What the library raises is mapped to
the two outcomes the worker cares about (see :func:`classify`); the table is measured in
``docs/evidence/TL-7-transcript-spike.md``.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Final, Protocol

import requests
from pydantic import SecretStr
from requests.adapters import HTTPAdapter
from youtube_transcript_api import (
    AgeRestricted,
    CouldNotRetrieveTranscript,
    FetchedTranscript,
    IpBlocked,
    NoTranscriptFound,
    NotTranslatable,
    PoTokenRequired,
    RequestBlocked,
    Transcript,
    TranscriptsDisabled,
    TranslationLanguageNotAvailable,
    VideoUnavailable,
    VideoUnplayable,
    YouTubeTranscriptApi,
)
from youtube_transcript_api._errors import InvalidVideoId
from youtube_transcript_api.proxies import GenericProxyConfig

from trellis_core.logs import get_logger
from trellis_video_transcript.constants import (
    LOGIN_REASON_MARKERS,
    MAX_SEGMENT_TEXT_CHARS,
    MAX_TIMELINE_MS,
    MAX_TOTAL_TEXT_CHARS,
    MS_PER_SECOND,
)
from trellis_video_transcript.errors import CaptionsRefusedError, UpstreamUnavailableError
from trellis_video_transcript.model import (
    Captions,
    FailureCode,
    Segment,
    TrackKind,
    TranscriptRequest,
)

_log = get_logger(__name__)

_BLOCKED: Final = (IpBlocked, RequestBlocked, PoTokenRequired)
_GONE: Final = (VideoUnavailable, InvalidVideoId)
_NO_CAPTIONS: Final = (TranscriptsDisabled, NoTranscriptFound)
_TRANSLATION_REFUSED: Final = (NotTranslatable, TranslationLanguageNotAvailable)


class CaptionSnippet(Protocol):
    """One caption line, timed in seconds; what both caption sources hand to :func:`bound_segments`."""

    @property
    def text(self) -> str: ...

    @property
    def start(self) -> float: ...

    @property
    def duration(self) -> float: ...


class CaptionSource(Protocol):
    def fetch(self, request: TranscriptRequest) -> Captions:
        """Raises :class:`CaptionsRefusedError` (permanent) or :class:`UpstreamUnavailableError` (retry)."""
        ...


class _TimeoutAdapter(HTTPAdapter):
    """The library passes no timeout, so a stalled socket would hang the worker forever."""

    def __init__(self, timeout_s: float) -> None:
        super().__init__()
        self._timeout_s = timeout_s

    def send(
        self,
        request: requests.PreparedRequest,
        stream: bool = False,
        timeout: float | tuple[float, float] | tuple[float, None] | None = None,
        verify: bool | str = True,
        cert: bytes | str | tuple[bytes | str, bytes | str] | None = None,
        proxies: Mapping[str, str] | None = None,
    ) -> requests.Response:
        return super().send(
            request,
            stream=stream,
            timeout=self._timeout_s if timeout is None else timeout,
            verify=verify,
            cert=cert,
            proxies=proxies,
        )


def build_api(proxy_url: SecretStr | None, timeout_s: float) -> YouTubeTranscriptApi:
    session = requests.Session()
    adapter = _TimeoutAdapter(timeout_s)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    proxy = (
        GenericProxyConfig(https_url=proxy_url.get_secret_value())
        if proxy_url is not None
        else None
    )
    return YouTubeTranscriptApi(proxy_config=proxy, http_client=session)


def classify(error: Exception) -> CaptionsRefusedError | UpstreamUnavailableError | None:
    """Maps a library or transport error; ``None`` means it is not a YouTube/transport error."""
    result: CaptionsRefusedError | UpstreamUnavailableError | None = None
    if isinstance(error, AgeRestricted):
        result = CaptionsRefusedError(FailureCode.LOGIN_REQUIRED)
    elif isinstance(error, VideoUnplayable):
        reason = (error.reason or "").lower()
        needs_login = any(marker in reason for marker in LOGIN_REASON_MARKERS)
        result = CaptionsRefusedError(
            FailureCode.LOGIN_REQUIRED if needs_login else FailureCode.VIDEO_UNAVAILABLE
        )
    elif isinstance(error, _GONE):
        result = CaptionsRefusedError(FailureCode.VIDEO_UNAVAILABLE)
    elif isinstance(error, _NO_CAPTIONS):
        result = CaptionsRefusedError(FailureCode.NO_CAPTIONS)
    elif isinstance(error, _BLOCKED):
        result = UpstreamUnavailableError(FailureCode.UPSTREAM_BLOCKED, type(error).__name__)
    elif isinstance(error, CouldNotRetrieveTranscript | requests.RequestException):
        result = UpstreamUnavailableError(FailureCode.UPSTREAM_ERROR, type(error).__name__)
    return result


def base_language(code: str) -> str:
    return code.lower().split("-")[0]


def select_track(tracks: Iterable[Transcript], language: str) -> Transcript:
    """Exact language first, then the same primary language; a manual track beats a generated one."""
    candidates = list(tracks)
    if not candidates:
        raise CaptionsRefusedError(FailureCode.NO_CAPTIONS)
    wanted = language.lower()
    matchers: tuple[Callable[[str], bool], ...] = (
        lambda code: code.lower() == wanted,
        lambda code: base_language(code) == base_language(wanted),
    )
    for matches in matchers:
        found = [track for track in candidates if matches(track.language_code)]
        if found:
            return min(found, key=lambda track: track.is_generated)
    raise CaptionsRefusedError(FailureCode.LANGUAGE_UNAVAILABLE)


class YoutubeCaptionSource:
    def __init__(self, api: YouTubeTranscriptApi, max_segments: int) -> None:
        self._api = api
        self._max_segments = max_segments

    def fetch(self, request: TranscriptRequest) -> Captions:
        try:
            track = select_track(self._api.list(request.video_id), request.language)
            segments = self._segments(request, track.fetch())
        except CaptionsRefusedError:
            raise
        except (CouldNotRetrieveTranscript, requests.RequestException) as exc:
            raise (classify(exc) or exc) from exc
        return Captions(
            kind=TrackKind.GENERATED if track.is_generated else TrackKind.MANUAL,
            source_language=track.language_code,
            segments=segments,
            translation=self._translation(request, track),
        )

    def _translation(
        self, request: TranscriptRequest, track: Transcript
    ) -> tuple[Segment, ...] | None:
        target = request.translate_to
        if target is None or base_language(target) == base_language(track.language_code):
            return None
        available = {item.language_code.lower() for item in track.translation_languages}
        if not track.is_translatable or target.lower() not in available:
            _log.warning("translation not offered for this track", video_id=request.video_id)
            return None
        try:
            translated = bound_segments(track.translate(target).fetch(), self._max_segments)
            return translated.kept or None
        except (*_TRANSLATION_REFUSED, *_BLOCKED, requests.RequestException) as exc:
            # YouTube rate-limits the translation endpoint on its own, long before plain caption
            # fetches (see the spike evidence), and retrying would not bring it back within the
            # backoff window. The source captions are still worth delivering.
            _log.warning(
                "translation skipped", video_id=request.video_id, reason=type(exc).__name__
            )
            return None

    def _segments(
        self, request: TranscriptRequest, fetched: FetchedTranscript
    ) -> tuple[Segment, ...]:
        segments = bound_segments(fetched, self._max_segments)
        if segments.cut:
            _log.warning("transcript truncated", video_id=request.video_id, kept=len(segments.kept))
        if not segments.kept:
            raise CaptionsRefusedError(FailureCode.NO_CAPTIONS)
        return segments.kept


@dataclass(frozen=True)
class BoundedSegments:
    kept: tuple[Segment, ...]
    cut: bool
    """True when segments or text were dropped or shortened to fit the limits."""


def bound_segments(snippets: Iterable[CaptionSnippet], max_segments: int) -> BoundedSegments:
    """Segments that always pass the backend validator: ordered, 0 <= start < end <= 24 h, text of
    1 to 1000 characters, at most ``max_segments`` and 1,000,000 characters in total."""
    items: list[Segment] = []
    cut = False
    for snippet in snippets:
        text = " ".join(snippet.text.split())
        if len(text) > MAX_SEGMENT_TEXT_CHARS:
            text = text[:MAX_SEGMENT_TEXT_CHARS].rstrip()
            cut = True
        start_ms = max(0, round(snippet.start * MS_PER_SECOND))
        if not text or start_ms >= MAX_TIMELINE_MS:
            cut = cut or bool(text)
            continue
        end_ms = min(
            MAX_TIMELINE_MS,
            max(start_ms + 1, round((snippet.start + snippet.duration) * MS_PER_SECOND)),
        )
        items.append(Segment(start_ms, end_ms, text))
    # Overlapping automatic captions are not always delivered in start order.
    items.sort(key=lambda item: item.start_ms)
    kept: list[Segment] = []
    total = 0
    for item in items:
        if len(kept) >= max_segments or total + len(item.text) > MAX_TOTAL_TEXT_CHARS:
            cut = True
            break
        kept.append(item)
        total += len(item.text)
    return BoundedSegments(tuple(kept), cut)
