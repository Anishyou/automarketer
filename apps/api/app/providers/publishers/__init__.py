"""Publishers (FR-H2, FR-H8). build_publishers routes Instagram, Facebook and Google Business
Profile through one AggregatorPublisher in both modes (over the FakeAggregator in fake mode); it
exports what it can't send. LinkedIn always exports (the aggregator covers it in V1)."""

from app.core.security import secret_box
from app.core.settings import Settings
from app.domain.strategy import Platform
from app.providers.aggregator import AggregatorClient, build_aggregator
from app.providers.publishers.aggregator import AggregatorPublisher
from app.providers.publishers.base import Publisher
from app.providers.publishers.export import ExportPublisher
from app.providers.storage.base import Storage


def build_publishers(
    settings: Settings, storage: Storage, client: AggregatorClient | None = None
) -> dict[Platform, Publisher]:
    """`client`: an existing AggregatorClient (the API's `app.state.aggregator`), else a new one."""
    export = ExportPublisher(storage)
    client = client or build_aggregator(settings)
    aggregator = AggregatorPublisher(
        client, secret_box(settings), storage, ExportPublisher(storage)
    )
    return {"instagram": aggregator, "facebook": aggregator, "gbp": aggregator, "linkedin": export}
