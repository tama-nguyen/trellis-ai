"""Names this worker shares between its modules."""

from typing import Final

WORKER_NAME: Final = "video-transcript"
EVENT_TYPE: Final = "video.transcript.requested"
EVENT_VERSION: Final = 1

OEMBED_URL: Final = "https://www.youtube.com/oembed"
WATCH_URL_TEMPLATE: Final = "https://www.youtube.com/watch?v={video_id}"
RESULT_PATH_TEMPLATE: Final = "/api/video-transcripts/{transcript_id}/result"

MS_PER_SECOND: Final = 1000

# Substrings of VideoUnplayable.reason that mean "an account is needed" rather than "gone".
LOGIN_REASON_MARKERS: Final = ("sign in", "log in", "login", "age")
