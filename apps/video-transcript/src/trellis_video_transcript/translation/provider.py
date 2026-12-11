"""The seam between the worker and whatever translates text."""

from collections.abc import Sequence
from typing import Protocol


class LineTranslator(Protocol):
    def translate(
        self,
        lines: Sequence[str],
        *,
        context: Sequence[str],
        source_language: str,
        target_language: str,
    ) -> list[str]:
        """One translation per line, in order.

        ``context`` holds the source lines just before ``lines``, for meaning only; they are not
        translated. Raises ``ProviderUnavailableError`` (retry), ``TranslationRefusedError``
        (report and stop) or ``ValueError`` when the answer does not match the lines.
        """
        ...
