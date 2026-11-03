import importlib

import pytest

CASES = [(1, 10), (2, 20), (3, 40), (20, 3600)]


class TestFR_K1:
    @pytest.mark.parametrize(("attempt", "seconds"), CASES)
    def test_fr_k1_5_backoff_doubles_from_ten_seconds_and_caps_at_an_hour(
        self, attempt: int, seconds: int
    ) -> None:
        backoff_seconds = importlib.import_module("app.workers.queue").backoff_seconds
        assert backoff_seconds(attempt) == seconds
