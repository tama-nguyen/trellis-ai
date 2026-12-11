"""Line translation with Claude through the Anthropic Messages API, using a forced tool call."""

from collections.abc import Sequence

import anthropic
from anthropic.types import ToolParam, ToolUseBlock
from pydantic import BaseModel, ConfigDict, SecretStr

from trellis_video_transcript.translation.config import VideoTranslationConfig
from trellis_video_transcript.translation.constants import TOOL_NAME
from trellis_video_transcript.translation.errors import (
    ProviderUnavailableError,
    TranslationRefusedError,
)
from trellis_video_transcript.translation.model import TranslationFailureCode

_SYSTEM = (
    "You translate video subtitles for language learners. Translate every numbered line from the "
    "source language into the target language (both are BCP 47 tags). Keep one translation per "
    "line with the same index: never merge, split, skip or reorder lines, even when a sentence "
    "spans several lines. Be faithful and natural, keep names, numbers and tone, and do not add "
    "notes, romanisation or explanations. Lines under 'Context' are earlier lines of the same "
    "video, given for meaning only: do not translate them. Answer only by calling the tool."
)

_TOOL: ToolParam = {
    "name": TOOL_NAME,
    "description": "Submit the translation of every numbered line.",
    "input_schema": {
        "type": "object",
        "properties": {
            "translations": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "index": {"type": "integer"},
                        "text": {"type": "string"},
                    },
                    "required": ["index", "text"],
                },
            }
        },
        "required": ["translations"],
    },
}


class _Item(BaseModel):
    model_config = ConfigDict(extra="ignore")
    index: int
    text: str


class _Answer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    translations: list[_Item]


class ClaudeTranslator:
    def __init__(self, api_key: SecretStr, config: VideoTranslationConfig) -> None:
        # The SDK's own retries are off: the pipeline owns retries, backoff and the DLQ.
        self._client = anthropic.Anthropic(
            api_key=api_key.get_secret_value(),
            timeout=config.request_timeout_s,
            max_retries=0,
        )
        self._model = config.model
        self._max_tokens = config.max_output_tokens

    def close(self) -> None:
        self._client.close()

    def translate(
        self,
        lines: Sequence[str],
        *,
        context: Sequence[str],
        source_language: str,
        target_language: str,
    ) -> list[str]:
        prompt = _prompt(lines, context, source_language, target_language)
        try:
            message = self._client.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                system=_SYSTEM,
                tools=[_TOOL],
                tool_choice={"type": "tool", "name": TOOL_NAME},
                messages=[{"role": "user", "content": prompt}],
            )
        except (anthropic.RateLimitError, anthropic.InternalServerError) as exc:
            raise ProviderUnavailableError(type(exc).__name__) from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderUnavailableError(type(exc).__name__) from exc
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
            raise TranslationRefusedError(
                TranslationFailureCode.NOT_CONFIGURED, type(exc).__name__
            ) from exc
        except anthropic.APIStatusError as exc:
            raise TranslationRefusedError(
                TranslationFailureCode.UPSTREAM_ERROR, f"status {exc.status_code}"
            ) from exc

        blocks = [block for block in message.content if isinstance(block, ToolUseBlock)]
        if not blocks:
            raise ValueError("the model answered without calling the tool")
        answer = _Answer.model_validate(blocks[0].input)
        by_index = {item.index: item.text for item in answer.translations}
        if sorted(by_index) != list(range(len(lines))):
            raise ValueError("the answer does not have one translation per line")
        return [by_index[index].strip() for index in range(len(lines))]


def _prompt(
    lines: Sequence[str], context: Sequence[str], source_language: str, target_language: str
) -> str:
    parts = [f"Source language: {source_language}", f"Target language: {target_language}"]
    if context:
        parts.append("Context:")
        parts.extend(f"- {line}" for line in context)
    parts.append("Lines:")
    parts.extend(f"{index}. {line}" for index, line in enumerate(lines))
    return "\n".join(parts)
