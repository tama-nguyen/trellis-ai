"""Plugin entry point (``trellis.workers`` -> ``video-transcript``)."""

from collections.abc import Callable

from pydantic import SecretStr

from trellis_core.json_types import JsonObject
from trellis_core.plugins import SupportStatus, plugin
from trellis_events.inbox.base import InboxGuard
from trellis_events.inbox.memory import InMemoryInboxGuard
from trellis_events.worker import WorkerContext, WorkerDefinition, WorkerParts
from trellis_sdk.client import TrellisClient
from trellis_video_transcript.action import RecordTranscript
from trellis_video_transcript.config import VideoTranscriptConfig
from trellis_video_transcript.constants import EVENT_TYPE, EVENT_VERSION, WORKER_NAME
from trellis_video_transcript.oembed import OEmbedVideoInfo
from trellis_video_transcript.payload import VideoTranscriptRequestedV1
from trellis_video_transcript.sink import HttpResultSink
from trellis_video_transcript.youtube import YoutubeCaptionSource, build_api


@plugin(
    name=WORKER_NAME,
    description="Fetches YouTube captions (and a translation) for a requested video and reports them to the backend.",
    config=VideoTranscriptConfig,
    status=SupportStatus.INCUBATING,
    capabilities=frozenset({"inbox", "backend-client"}),
)
class VideoTranscriptWorker(WorkerDefinition):
    def build(self, worker_config: JsonObject, ctx: WorkerContext) -> WorkerParts:
        config = VideoTranscriptConfig.model_validate(worker_config)
        # TEMPORARY: see payload.py. Skipped once the generated model is in the default registry.
        if not ctx.payloads.knows(EVENT_TYPE):
            ctx.payloads.register(EVENT_TYPE, EVENT_VERSION, VideoTranscriptRequestedV1)
        # Fails fast with a ConfigurationError (exit 78) when the backend credentials are missing.
        client = TrellisClient.from_env()
        video_info = OEmbedVideoInfo(config.request_timeout_s, config.proxy_url)
        captions = YoutubeCaptionSource(
            build_api(config.proxy_url, config.request_timeout_s), config.max_segments
        )

        def close() -> None:
            video_info.close()
            client.close()

        if ctx.database_url is not None:
            return self._postgres(
                ctx.database_url, ctx, config, captions, video_info, client, close
            )
        inbox = InMemoryInboxGuard(ctx.settings.consumer_name)
        return WorkerParts(
            event_types=frozenset({EVENT_TYPE}),
            action=self._action(inbox, ctx, config, captions, video_info, client),
            close=close,
        )

    @staticmethod
    def _action[TxT](
        inbox: InboxGuard[TxT],
        ctx: WorkerContext,
        config: VideoTranscriptConfig,
        captions: YoutubeCaptionSource,
        video_info: OEmbedVideoInfo,
        client: TrellisClient,
    ) -> RecordTranscript[TxT]:
        return RecordTranscript(
            inbox,
            captions,
            video_info,
            HttpResultSink(client.http),
            ctx.report,
            max_attempts=ctx.settings.retry.max_attempts,
            default_translate_to=config.default_translate_language,
        )

    @staticmethod
    def _postgres(
        dsn: SecretStr,
        ctx: WorkerContext,
        config: VideoTranscriptConfig,
        captions: YoutubeCaptionSource,
        video_info: OEmbedVideoInfo,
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
            action=VideoTranscriptWorker._action(inbox, ctx, config, captions, video_info, client),
            ready=inbox.check,
            close=close,
        )
