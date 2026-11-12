"""The publishing aggregator (FR-H8). build_aggregator gives a client over the FakeAggregator in
fake mode (`client.fake` set) or over the network from the AGGREGATOR_* settings in real mode."""

from app.core.settings import Settings
from app.providers.aggregator.client import (
    AggregatorClient,
    AggregatorError,
    AggregatorInDoubt,
    AggregatorPost,
    facebook_text,
)
from app.providers.aggregator.fake import (
    FAKE_API_KEY,
    FAKE_DOMAIN,
    FAKE_PRIVATE_KEY,
    FAKE_URL,
    FakeAggregator,
)

__all__ = [
    "AggregatorClient",
    "AggregatorError",
    "AggregatorInDoubt",
    "AggregatorPost",
    "build_aggregator",
    "facebook_text",
]


def build_aggregator(settings: Settings) -> AggregatorClient:
    if settings.providers == "fake":
        fake = FakeAggregator()
        client = AggregatorClient(
            FAKE_URL,
            FAKE_API_KEY,
            domain=FAKE_DOMAIN,
            private_key=FAKE_PRIVATE_KEY,
            resolver=fake.resolver,
            transport=fake.transport,
        )
        client.fake = fake
        return client
    # Settings require all four with PROVIDERS=real.
    url, key = settings.aggregator_api_url, settings.aggregator_api_key
    domain, private_key = settings.aggregator_domain, settings.aggregator_private_key
    assert url and key and domain and private_key
    return AggregatorClient(
        url,
        key.get_secret_value(),
        domain=domain,
        private_key=private_key.get_secret_value(),
    )
