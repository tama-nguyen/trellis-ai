"""Delivery of the result to the backend.

``HttpResultSink`` goes through ``TrellisHttpClient.request`` because the OpenAPI-generated SDK does
not yet expose ``PUT /api/video-transcripts/{id}/result``. Once the generated resource exists, only
:meth:`HttpResultSink.send` changes (call the generated method with the same body); the worker
depends on :class:`ResultSink` alone.
"""

from typing import Protocol
from urllib.parse import quote

from trellis_sdk.http import TrellisHttpClient
from trellis_video_transcript.constants import RESULT_PATH_TEMPLATE
from trellis_video_transcript.model import TranscriptResult


class ResultSink(Protocol):
    def send(self, transcript_id: str, result: TranscriptResult) -> None:
        """Idempotent on the backend: a result for a finished transcript is accepted, not applied."""
        ...


class HttpResultSink:
    def __init__(self, http: TrellisHttpClient) -> None:
        self._http = http

    def send(self, transcript_id: str, result: TranscriptResult) -> None:
        path = RESULT_PATH_TEMPLATE.format(transcript_id=quote(transcript_id, safe=""))
        self._http.request("PUT", path, json=result.to_body())
