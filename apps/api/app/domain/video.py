"""A slideshow video's script (FR-F3): what every scene shows and says. Stored as the rendered
asset's `prompt_used`, so a video always comes with the script it was made from."""

import uuid

from pydantic import BaseModel


class VideoScene(BaseModel):
    asset_id: uuid.UUID
    caption: str | None = None  # the text on the screen
    voice_over: str | None = None  # for a voice-over (FR-F4); not in the video yet


class VideoScript(BaseModel):
    template: str
    scenes: list[VideoScene]
