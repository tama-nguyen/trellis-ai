"""Names and limits the translation worker shares between its modules."""

from typing import Final

WORKER_NAME: Final = "video-translation"

# Claude Haiku: the cheapest current model that still translates CJK subtitles into Vietnamese with
# the sentence context intact. A deployment can pick another with the worker's ``model`` setting.
DEFAULT_MODEL: Final = "claude-haiku-5-5"

# Lines per provider call: small enough that the answer stays well under max_output_tokens, large
# enough that one 10-minute video is a handful of calls.
DEFAULT_BATCH_SIZE: Final = 40
MAX_BATCH_SIZE: Final = 200
# Source lines before a batch, sent as context only so pronouns and topics carry across batches.
CONTEXT_LINES: Final = 4
DEFAULT_MAX_OUTPUT_TOKENS: Final = 8192
# A batch whose answer cannot be matched line for line is split in halves, this many times, before
# the request is reported OUTPUT_INVALID.
MAX_SPLIT_DEPTH: Final = 3

TOOL_NAME: Final = "submit_translations"
