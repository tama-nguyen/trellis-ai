"""The action: fetch captions once per event, report READY or FAILED, whatever the delivery count."""

from trellis_core.errors import PermanentError
from trellis_core.logs import get_logger
from trellis_events.inbox.base import InboxGuard
from trellis_events.pipeline.model import InboundEvent
from trellis_events.pipeline.settings import PipelineReport
from trellis_video_transcript.errors import CaptionsRefusedError, UpstreamUnavailableError
from trellis_video_transcript.model import (
    FailureCode,
    Outcome,
    TranscriptRequest,
    TranscriptResult,
)
from trellis_video_transcript.oembed import VideoInfoSource
from trellis_video_transcript.payload import VideoTranscriptRequestedV1
from trellis_video_transcript.sink import ResultSink
from trellis_video_transcript.youtube import CaptionSource

_log = get_logger(__name__)


class RecordTranscript[TxT]:
    def __init__(
        self,
        inbox: InboxGuard[TxT],
        captions: CaptionSource,
        video_info: VideoInfoSource,
        sink: ResultSink,
        report: PipelineReport,
        *,
        max_attempts: int,
        default_translate_to: str | None,
    ) -> None:
        self._inbox = inbox
        self._captions = captions
        self._video_info = video_info
        self._sink = sink
        self._report = report
        self._max_attempts = max_attempts
        self._default_translate_to = default_translate_to

    def act(self, event: InboundEvent) -> None:
        payload = event.payload
        if not isinstance(payload, VideoTranscriptRequestedV1):
            raise PermanentError(f"unexpected payload {type(payload).__name__}")
        request = TranscriptRequest(
            transcript_id=payload.transcript_id,
            video_id=payload.video_id,
            language=payload.language,
            translate_to=payload.translate_to or self._default_translate_to,
        )
        envelope = event.envelope
        try:
            with self._inbox.transaction(envelope.event_id, envelope.correlation_id) as tx:
                if tx is None:
                    self._report.increment("duplicates")
                    _log.info("duplicate delivery skipped")
                    return
                result = self._resolve(request)
                self._sink.send(request.transcript_id, result)
                _log.info(
                    "transcript result sent",
                    transcript_id=request.transcript_id,
                    outcome=result.outcome.value,
                    failure_code=result.failure_code.value if result.failure_code else None,
                )
        except PermanentError:
            raise
        except Exception as exc:
            if event.attempt >= self._max_attempts:
                self._report_exhausted(request, exc)
            raise

    def _resolve(self, request: TranscriptRequest) -> TranscriptResult:
        try:
            captions = self._captions.fetch(request)
        except CaptionsRefusedError as refused:
            return TranscriptResult.failed(refused.code)
        return TranscriptResult(
            Outcome.READY, video=self._video_info.lookup(request.video_id), captions=captions
        )

    def _report_exhausted(self, request: TranscriptRequest, error: Exception) -> None:
        """Last attempt failed: tell the backend before the pipeline dead-letters the event.

        Without this the transcript would stay PENDING forever, because a dead-lettered event is
        not seen again until someone replays it.
        """
        code = (
            error.code
            if isinstance(error, UpstreamUnavailableError)
            else FailureCode.UPSTREAM_ERROR
        )
        try:
            self._sink.send(request.transcript_id, TranscriptResult.failed(code))
        except Exception:  # noqa: BLE001 - the original error is the one the DLQ must record
            _log.exception("could not report the failure to the backend", failure_code=code.value)
