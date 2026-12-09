"""Delivery of the result to the backend through the generated SDK resource."""

from typing import Protocol

from trellis_sdk.generated import models
from trellis_sdk.generated.resources import VideoTranscriptResource
from trellis_video_transcript.model import TranscriptResult


class ResultSink(Protocol):
    def send(self, transcript_id: str, result: TranscriptResult) -> None:
        """Idempotent on the backend: a result for a finished transcript is accepted, not applied."""
        ...


class SdkResultSink:
    def __init__(self, resource: VideoTranscriptResource) -> None:
        self._resource = resource

    def send(self, transcript_id: str, result: TranscriptResult) -> None:
        # Validating through the generated model keeps the body in step with the OpenAPI contract.
        body = models.RecordTranscriptResultRequest.model_validate(result.to_body())
        self._resource.record_result(transcript_id, body)
