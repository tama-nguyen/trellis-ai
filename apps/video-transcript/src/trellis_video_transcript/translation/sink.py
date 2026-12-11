"""Reading the transcript and delivering the translation through the generated SDK resource."""

from typing import Protocol

from trellis_sdk.generated.models.video_transcript import RecordTranslationResultRequest, Status4
from trellis_sdk.generated.resources.video_transcript import VideoTranscriptResource
from trellis_video_transcript.translation.model import TimedLine, TranslationResult


class TranscriptLines(Protocol):
    def lines(self, transcript_id: str) -> tuple[TimedLine, ...] | None:
        """The transcript's segments, or None when it is not ready."""
        ...


class TranslationSink(Protocol):
    def send(self, transcript_id: str, target_language: str, result: TranslationResult) -> None:
        """Idempotent on the backend: an answer for a settled request is accepted, not applied."""
        ...


class SdkTranscriptLines:
    def __init__(self, resource: VideoTranscriptResource) -> None:
        self._resource = resource

    def lines(self, transcript_id: str) -> tuple[TimedLine, ...] | None:
        view = self._resource.get_transcript(transcript_id)
        if view.status is not Status4.READY:
            return None
        return tuple(TimedLine(s.start_ms, s.end_ms, s.text) for s in view.segments)


class SdkTranslationSink:
    def __init__(self, resource: VideoTranscriptResource) -> None:
        self._resource = resource

    def send(self, transcript_id: str, target_language: str, result: TranslationResult) -> None:
        # Validating through the generated model keeps the body in step with the OpenAPI contract.
        body = RecordTranslationResultRequest.model_validate(result.to_body())
        self._resource.record_translation_result(transcript_id, target_language, body)
