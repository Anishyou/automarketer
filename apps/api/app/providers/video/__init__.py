"""Video providers (FR-F1): render a SlideshowSpec into an MP4. build_video picks the provider from
Settings.PROVIDERS."""

from app.core.settings import Settings
from app.providers.video.base import VideoProvider
from app.providers.video.fake import FakeVideoProvider
from app.providers.video.ffmpeg import FfmpegSlideshowProvider


def build_video(settings: Settings) -> VideoProvider:
    return FakeVideoProvider() if settings.providers == "fake" else FfmpegSlideshowProvider()
