"""Payload of ``video.transcript.requested`` v1.

TEMPORARY: the backend has not committed ``contracts/events/video.transcript.requested`` yet, so
there is no generated model in ``trellis_events.generated``. This mirrors the agreed contract so
the worker can run; delete this module and import the generated model in ``worker.py`` and
``action.py`` when the contract is mirrored into ``contracts-snapshot/``.
"""

from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

LANGUAGE_PATTERN = r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$"


class VideoTranscriptRequestedV1(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    transcript_id: Annotated[str, Field(alias="transcriptId", pattern=r"^[1-9][0-9]{0,18}$")]
    video_id: Annotated[str, Field(alias="videoId", pattern=r"^[A-Za-z0-9_-]{11}$")]
    language: Annotated[str, Field(pattern=LANGUAGE_PATTERN)]
    translate_to: Annotated[str | None, Field(alias="translateTo", pattern=LANGUAGE_PATTERN)] = None
    requested_at: Annotated[AwareDatetime, Field(alias="requestedAt")]
