"""Names this worker shares between its modules."""

from typing import Final

WORKER_NAME: Final = "video-transcript"

OEMBED_URL: Final = "https://www.youtube.com/oembed"
WATCH_URL_TEMPLATE: Final = "https://www.youtube.com/watch?v={video_id}"

MS_PER_SECOND: Final = 1000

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
