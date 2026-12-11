"""Plugin entry point (``trellis.workers`` -> ``video-translation``)."""

from collections.abc import Callable

from pydantic import SecretStr

from trellis_core.env_vars import get_settings
from trellis_core.json_types import JsonObject
from trellis_core.logs import get_logger
from trellis_core.plugins import SupportStatus, plugin
from trellis_events.generated.video_transcript_translation_requested_v1 import EVENT_TYPE
from trellis_events.inbox.base import InboxGuard
from trellis_events.inbox.memory import InMemoryInboxGuard
from trellis_events.worker import WorkerContext, WorkerDefinition, WorkerParts
from trellis_sdk.client import TrellisClient
from trellis_video_transcript.translation.action import TranslateTranscript
from trellis_video_transcript.translation.claude import ClaudeTranslator
from trellis_video_transcript.translation.config import VideoTranslationConfig
from trellis_video_transcript.translation.constants import WORKER_NAME
from trellis_video_transcript.translation.sink import SdkTranscriptLines, SdkTranslationSink

_log = get_logger(__name__)


@plugin(
    name=WORKER_NAME,
    description="Translates a ready transcript on the server (Claude) for browsers without an on-device translator.",
    config=VideoTranslationConfig,
    status=SupportStatus.INCUBATING,
    capabilities=frozenset({"inbox", "backend-client"}),
)
class VideoTranslationWorker(WorkerDefinition):
    def build(self, worker_config: JsonObject, ctx: WorkerContext) -> WorkerParts:
        config = VideoTranslationConfig.model_validate(worker_config)
        # Fails fast with a ConfigurationError (exit 78) when the backend credentials are missing.
        client = TrellisClient.from_env()
        api_key = get_settings().anthropic_api_key
        translator = None if api_key is None else ClaudeTranslator(api_key, config)
        if translator is None:
            # Still runs, so requests settle as NOT_CONFIGURED instead of waiting for a timeout.
            _log.warning(
                "TRELLIS_ANTHROPIC_API_KEY is not set: translations will report NOT_CONFIGURED"
            )

        def close() -> None:
            if translator is not None:
                translator.close()
            client.close()

        if ctx.database_url is not None:
            return self._postgres(ctx.database_url, ctx, config, translator, client, close)
        inbox = InMemoryInboxGuard(ctx.settings.consumer_name)
        return WorkerParts(
            event_types=frozenset({EVENT_TYPE}),
            action=self._action(inbox, ctx, config, translator, client),
            close=close,
        )

    @staticmethod
    def _action[TxT](
        inbox: InboxGuard[TxT],
        ctx: WorkerContext,
        config: VideoTranslationConfig,
        translator: ClaudeTranslator | None,
        client: TrellisClient,
    ) -> TranslateTranscript[TxT]:
        return TranslateTranscript(
            inbox,
            SdkTranscriptLines(client.video_transcript),
            translator,
            SdkTranslationSink(client.video_transcript),
            ctx.report,
            batch_size=config.batch_size,
            max_attempts=ctx.settings.retry.max_attempts,
        )

    @staticmethod
    def _postgres(
        dsn: SecretStr,
        ctx: WorkerContext,
        config: VideoTranslationConfig,
        translator: ClaudeTranslator | None,
        client: TrellisClient,
        close_clients: Callable[[], None],
    ) -> WorkerParts:
        # Imported lazily: psycopg is only installed with the postgres extra.
        from trellis_events.inbox.postgres import PostgresInboxGuard

        inbox = PostgresInboxGuard.connect(dsn, ctx.settings.consumer_name)

        def close() -> None:
            inbox.close()
            close_clients()

        return WorkerParts(
            event_types=frozenset({EVENT_TYPE}),
            action=VideoTranslationWorker._action(inbox, ctx, config, translator, client),
            ready=inbox.check,
            close=close,
        )
