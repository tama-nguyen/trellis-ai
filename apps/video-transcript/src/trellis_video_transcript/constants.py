"""Names this worker shares between its modules."""

from typing import Final

WORKER_NAME: Final = "video-transcript"

OEMBED_URL: Final = "https://www.youtube.com/oembed"
WATCH_URL_TEMPLATE: Final = "https://www.youtube.com/watch?v={video_id}"

MS_PER_SECOND: Final = 1000

# Hosted caption service (Supadata, https://docs.supadata.ai/get-transcript).
SUPADATA_TRANSCRIPT_URL: Final = "https://api.supadata.ai/v1/transcript"
SUPADATA_JOB_URL_TEMPLATE: Final = "https://api.supadata.ai/v1/transcript/{job_id}"
SUPADATA_KEY_HEADER: Final = "x-api-key"
# "native" returns existing captions only; "generate" would spend credits on AI speech-to-text.
SUPADATA_MODE: Final = "native"
# The docs recommend polling an asynchronous job (videos over 20 minutes) about once a second.
SUPADATA_POLL_INTERVAL_S: Final = 1.0

# Substrings of VideoUnplayable.reason that mean "an account is needed" rather than "gone".
LOGIN_REASON_MARKERS: Final = ("sign in", "log in", "login", "age")

# Limits of the backend's result validator (RecordTranscriptResultValidator); a READY body that
# exceeds one is rejected with 422, so the worker stays inside them.
MAX_SEGMENTS_LIMIT: Final = 10_000
MAX_SEGMENT_TEXT_CHARS: Final = 1_000
MAX_TOTAL_TEXT_CHARS: Final = 1_000_000
MAX_TIMELINE_MS: Final = 24 * 60 * 60 * 1000
MAX_TITLE_CHARS: Final = 500
MAX_CHANNEL_CHARS: Final = 300
