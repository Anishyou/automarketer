"""FakeVideoProvider: placeholder bytes with real metadata. Never runs ffmpeg."""

from app.providers.video.base import (
    FPS,
    SIZES,
    RenderControl,
    RenderedVideo,
    SlideshowSpec,
    VideoProvider,
)

# An ISO-BMFF ftyp box first, so the asset sniff reads the bytes as an MP4.
FAKE_MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2fake-mp4"


class FakeVideoProvider(VideoProvider):
    async def render(self, spec: SlideshowSpec, control: RenderControl) -> RenderedVideo:
        await control.set_progress(100)
        width, height = SIZES[spec.aspect]
        return RenderedVideo(FAKE_MP4, width, height, spec.expected_duration_s, FPS, "h264")
