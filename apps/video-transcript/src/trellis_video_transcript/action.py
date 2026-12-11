"""The action: fetch captions once per event, report READY or FAILED, whatever the delivery count."""

from trellis_core.errors import PermanentError
from trellis_core.logs import get_logger
from trellis_events.generated.video_transcript_requested_v1 import VideoTranscriptRequestedV1
from trellis_events.inbox.base import InboxGuard
from trellis_events.pipeline.model import InboundEvent
from trellis_events.pipeline.settings import PipelineReport
from trellis_sdk.errors import BadRequestError, UnprocessableError
from trellis_video_transcript.errors import CaptionsRefusedError, UpstreamUnavailableError
from trellis_video_transcript.model import (
    FailureCode,
    Outcome,
    TranscriptRequest,
    TranscriptResult,
)
from trellis_video_transcript.oembed import VideoInfoSource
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
    ) -> None:
        self._inbox = inbox
        self._captions = captions
        self._video_info = video_info
        self._sink = sink
        self._report = report
        self._max_attempts = max_attempts

    def act(self, event: InboundEvent) -> None:
        payload = event.payload
        if not isinstance(payload, VideoTranscriptRequestedV1):
            raise PermanentError(f"unexpected payload {type(payload).__name__}")
        request = TranscriptRequest(
            transcript_id=payload.transcript_id,
            video_id=payload.video_id,
            language=payload.language,
            translate_to=payload.translate_to,
            prefer_hosted=bool(payload.prefer_hosted_captions),
        )
        envelope = event.envelope
        try:
            with self._inbox.transaction(envelope.event_id, envelope.correlation_id) as tx:
                if tx is None:
                    self._report.increment("duplicates")
                    _log.info("duplicate delivery skipped")
                    return
                result = self._resolve(request)
                self._deliver(request, result)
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

    def _deliver(self, request: TranscriptRequest, result: TranscriptResult) -> None:
        try:
            self._sink.send(request.transcript_id, result)
        except (BadRequestError, UnprocessableError):
            # The backend rejected the body itself: retrying the same body cannot help, and the
            # event goes to the DLQ where nothing would settle the row. A body-free FAILED does.
            if result.outcome is Outcome.READY:
                _log.error("result rejected by the backend, reporting FAILED instead")
                self._report_failed(request, FailureCode.UPSTREAM_ERROR)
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
        self._report_failed(request, code)

    def _report_failed(self, request: TranscriptRequest, code: FailureCode) -> None:
        try:
            self._sink.send(request.transcript_id, TranscriptResult.failed(code))
        except Exception:  # noqa: BLE001 - the original error is the one the DLQ must record
            _log.exception("could not report the failure to the backend", failure_code=code.value)
