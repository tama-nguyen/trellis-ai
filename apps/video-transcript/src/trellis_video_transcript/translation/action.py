"""The action: translate a transcript once per event and report READY or FAILED."""

from trellis_core.errors import PermanentError
from trellis_core.logs import get_logger
from trellis_events.generated.video_transcript_translation_requested_v1 import (
    VideoTranscriptTranslationRequestedV1,
)
from trellis_events.inbox.base import InboxGuard
from trellis_events.pipeline.model import InboundEvent
from trellis_events.pipeline.settings import PipelineReport
from trellis_sdk.errors import BadRequestError, UnprocessableError
from trellis_video_transcript.translation.errors import TranslationRefusedError
from trellis_video_transcript.translation.model import (
    TranslationFailureCode,
    TranslationJob,
    TranslationOutcome,
    TranslationResult,
)
from trellis_video_transcript.translation.provider import LineTranslator
from trellis_video_transcript.translation.sink import TranscriptLines, TranslationSink
from trellis_video_transcript.translation.translate import translate_lines

_log = get_logger(__name__)


class TranslateTranscript[TxT]:
    def __init__(
        self,
        inbox: InboxGuard[TxT],
        transcripts: TranscriptLines,
        translator: LineTranslator | None,
        sink: TranslationSink,
        report: PipelineReport,
        *,
        batch_size: int,
        max_attempts: int,
    ) -> None:
        self._inbox = inbox
        self._transcripts = transcripts
        self._translator = translator
        self._sink = sink
        self._report = report
        self._batch_size = batch_size
        self._max_attempts = max_attempts

    def act(self, event: InboundEvent) -> None:
        payload = event.payload
        if not isinstance(payload, VideoTranscriptTranslationRequestedV1):
            raise PermanentError(f"unexpected payload {type(payload).__name__}")
        job = TranslationJob(
            transcript_id=payload.transcript_id,
            source_language=payload.source_language,
            target_language=payload.target_language,
        )
        envelope = event.envelope
        try:
            with self._inbox.transaction(envelope.event_id, envelope.correlation_id) as tx:
                if tx is None:
                    self._report.increment("duplicates")
                    _log.info("duplicate delivery skipped")
                    return
                result = self._resolve(job)
                if result is None:
                    _log.warning("transcript is not ready, nothing to translate")
                    return
                self._deliver(job, result)
                _log.info(
                    "translation result sent",
                    transcript_id=job.transcript_id,
                    target_language=job.target_language,
                    outcome=result.outcome.value,
                    failure_code=result.failure_code.value if result.failure_code else None,
                )
        except PermanentError:
            raise
        except Exception:
            if event.attempt >= self._max_attempts:
                # Without this the request would stay PENDING until the backend's pending timeout.
                self._report_failed(job, TranslationFailureCode.UPSTREAM_ERROR)
            raise

    def _resolve(self, job: TranslationJob) -> TranslationResult | None:
        if self._translator is None:
            return TranslationResult.failed(TranslationFailureCode.NOT_CONFIGURED)
        lines = self._transcripts.lines(job.transcript_id)
        if lines is None:
            return None
        try:
            translated = translate_lines(
                self._translator,
                lines,
                source_language=job.source_language,
                target_language=job.target_language,
                batch_size=self._batch_size,
            )
        except TranslationRefusedError as refused:
            _log.error("translation refused", failure_code=refused.code.value, reason=str(refused))
            return TranslationResult.failed(refused.code)
        return TranslationResult(TranslationOutcome.READY, lines=translated)

    def _deliver(self, job: TranslationJob, result: TranslationResult) -> None:
        try:
            self._sink.send(job.transcript_id, job.target_language, result)
        except (BadRequestError, UnprocessableError):
            # The backend rejected the body: the same body cannot pass on a retry, so settle the
            # request as failed instead of leaving it to the DLQ.
            if result.outcome is TranslationOutcome.READY:
                _log.error("translation rejected by the backend, reporting FAILED instead")
                self._report_failed(job, TranslationFailureCode.OUTPUT_INVALID)
            raise

    def _report_failed(self, job: TranslationJob, code: TranslationFailureCode) -> None:
        try:
            self._sink.send(job.transcript_id, job.target_language, TranslationResult.failed(code))
        except Exception:  # noqa: BLE001 - the original error is the one the DLQ must record
            _log.exception("could not report the failure to the backend", failure_code=code.value)
