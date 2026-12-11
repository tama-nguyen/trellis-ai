"""The worker's own vocabulary. Wire shapes of the result body are produced in :meth:`to_body`."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Self

from trellis_core.json_types import JsonObject, JsonValue


class Outcome(StrEnum):
    READY = "READY"
    FAILED = "FAILED"


class FailureCode(StrEnum):
    """``failureCode`` of the result body (backend contract)."""

    NO_CAPTIONS = "NO_CAPTIONS"
    VIDEO_UNAVAILABLE = "VIDEO_UNAVAILABLE"
    LOGIN_REQUIRED = "LOGIN_REQUIRED"
    LANGUAGE_UNAVAILABLE = "LANGUAGE_UNAVAILABLE"
    UPSTREAM_BLOCKED = "UPSTREAM_BLOCKED"
    UPSTREAM_ERROR = "UPSTREAM_ERROR"


class TrackKind(StrEnum):
    MANUAL = "MANUAL"
    GENERATED = "GENERATED"


@dataclass(frozen=True)
class TranscriptRequest:
    transcript_id: str
    video_id: str
    language: str
    translate_to: str | None
    prefer_hosted: bool = False
    """The requester cannot hear the video itself, so the hosted caption service goes first."""


@dataclass(frozen=True)
class Segment:
    start_ms: int
    end_ms: int
    text: str

    def to_body(self) -> JsonObject:
        return {"startMs": self.start_ms, "endMs": self.end_ms, "text": self.text}


@dataclass(frozen=True)
class VideoInfo:
    title: str
    channel_name: str


@dataclass(frozen=True)
class Captions:
    kind: TrackKind
    source_language: str
    segments: tuple[Segment, ...]
    translation: tuple[Segment, ...] | None


@dataclass(frozen=True)
class TranscriptResult:
    outcome: Outcome
    failure_code: FailureCode | None = None
    video: VideoInfo | None = None
    captions: Captions | None = None

    @classmethod
    def failed(cls, code: FailureCode) -> Self:
        return cls(Outcome.FAILED, failure_code=code)

    def to_body(self) -> JsonObject:
        body: JsonObject = {"outcome": self.outcome.value}
        if self.failure_code is not None:
            body["failureCode"] = self.failure_code.value
        if self.video is not None:
            body["video"] = {"title": self.video.title, "channelName": self.video.channel_name}
        if self.captions is not None:
            body["track"] = {
                "kind": self.captions.kind.value,
                "sourceLanguage": self.captions.source_language,
            }
            body["segments"] = _segments(self.captions.segments)
            if self.captions.translation is not None:
                body["translation"] = _segments(self.captions.translation)
        return body


def _segments(items: tuple[Segment, ...]) -> JsonValue:
    return [item.to_body() for item in items]
