"""FakeVideoProvider: placeholder bytes with real metadata. Never runs ffmpeg."""

from app.providers.video.base import (
    FPS,
    SIZES,
    RenderControl,
    RenderedVideo,
    SlideshowSpec,
    VideoProvider,
)


class FakeVideoProvider(VideoProvider):
    async def render(self, spec: SlideshowSpec, control: RenderControl) -> RenderedVideo:
        await control.set_progress(100)
        width, height = SIZES[spec.aspect]
        return RenderedVideo(b"fake-mp4", width, height, spec.expected_duration_s, FPS, "h264")
