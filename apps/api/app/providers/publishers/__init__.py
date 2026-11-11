"""Publishers (FR-H2). build_publishers routes every platform by Settings.PROVIDERS; no platform
has a live publisher until the aggregator (V0-30)."""

from typing import get_args

from app.core.settings import Settings
from app.domain.strategy import Platform
from app.providers.publishers.base import Publisher
from app.providers.publishers.export import ExportPublisher
from app.providers.publishers.fake import FakePublisher
from app.providers.storage.base import Storage


def build_publishers(settings: Settings, storage: Storage) -> dict[Platform, Publisher]:
    publisher = FakePublisher() if settings.providers == "fake" else ExportPublisher(storage)
    return dict.fromkeys(get_args(Platform), publisher)
