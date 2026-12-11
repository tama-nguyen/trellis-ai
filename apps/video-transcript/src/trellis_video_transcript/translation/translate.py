"""Translates a whole transcript in batches, keeping the timeline one line for one segment."""

from collections.abc import Sequence

from trellis_core.logs import get_logger
from trellis_video_transcript.constants import MAX_SEGMENT_TEXT_CHARS, MAX_TOTAL_TEXT_CHARS
from trellis_video_transcript.translation.constants import CONTEXT_LINES, MAX_SPLIT_DEPTH
from trellis_video_transcript.translation.errors import TranslationRefusedError
from trellis_video_transcript.translation.model import TimedLine, TranslationFailureCode
from trellis_video_transcript.translation.provider import LineTranslator

_log = get_logger(__name__)


def translate_lines(
    translator: LineTranslator,
    lines: Sequence[TimedLine],
    *,
    source_language: str,
    target_language: str,
    batch_size: int,
) -> tuple[TimedLine, ...]:
    texts = [line.text for line in lines]
    translated: list[str] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        context = texts[max(0, start - CONTEXT_LINES) : start]
        translated.extend(
            _translate_batch(translator, batch, context, source_language, target_language, 0)
        )
    out = tuple(
        TimedLine(line.start_ms, line.end_ms, text[:MAX_SEGMENT_TEXT_CHARS])
        for line, text in zip(lines, translated, strict=True)
    )
    if sum(len(line.text) for line in out) > MAX_TOTAL_TEXT_CHARS:
        raise TranslationRefusedError(
            TranslationFailureCode.OUTPUT_INVALID, "translation exceeds the backend's size limit"
        )
    return out


def _translate_batch(
    translator: LineTranslator,
    batch: Sequence[str],
    context: Sequence[str],
    source_language: str,
    target_language: str,
    depth: int,
) -> list[str]:
    try:
        return translator.translate(
            batch, context=context, source_language=source_language, target_language=target_language
        )
    except ValueError as mismatch:
        # A model sometimes merges two short lines; smaller batches almost always come back whole.
        if depth >= MAX_SPLIT_DEPTH or len(batch) == 1:
            raise TranslationRefusedError(
                TranslationFailureCode.OUTPUT_INVALID, str(mismatch)
            ) from mismatch
        _log.warning("translation batch did not match its lines, splitting", size=len(batch))
        middle = len(batch) // 2
        head = _translate_batch(
            translator, batch[:middle], context, source_language, target_language, depth + 1
        )
        tail_context = [*context, *batch[:middle]][-CONTEXT_LINES:]
        tail = _translate_batch(
            translator, batch[middle:], tail_context, source_language, target_language, depth + 1
        )
        return head + tail
