"""Short links (FR-I7): the pure parts of app.services.links (`rewritable`, `published_length`,
`BOT_UA_TOKENS`). The target URL, the slug, the UA classes and the referrer host are asserted end
to end in tests/integration/test_publishing.py and tests/integration/test_links.py."""

import importlib
from collections.abc import Iterator
from typing import Any

import pytest

from app.core.settings import get_settings

ORIGIN = "http://localhost:5110"  # the default link origin: a short URL is 35 characters

TARGET_INPUTS = [
    "https://ex.com/menu?a=1&utm_source=x#top",
    "https://ex.com/p?a=&flag&b=a%2Bb+c&a=2&UTM_SOURCE=k&utm_medium=x#f",
    "https://ex.com",
    "https://ex.com/a\x7fb",
    "https://café.example/menü",
    "https://ex.com:8443/x",
    "HTTPS://EX.COM/A",
]
NOT_REWRITABLE = [
    "https://[link",
    "https://ex.com:99999/",
    "https:///p",
    "https://u:p@ex.com/",
    "https://a..b/",
    "https://other.example/l/abcdefghijk",
]


def links() -> Any:
    return importlib.import_module("app.services.links")


def compose(platform: str, text: str, hashtags: list[str]) -> str:
    out: str = importlib.import_module("app.services.post_generation").compose(
        platform, text, hashtags
    )
    return out


@pytest.fixture(autouse=True)
def default_origin(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv("APP_LINK_DOMAIN", raising=False)
    monkeypatch.setenv("PUBLIC_API_URL", ORIGIN)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class TestFR_I7:
    @pytest.mark.parametrize("url", TARGET_INPUTS)
    def test_fr_i7_1_target_inputs_are_rewritable(self, url: str) -> None:
        assert links().rewritable(url) is True

    @pytest.mark.parametrize("url", NOT_REWRITABLE)
    def test_fr_i7_2_rewritable_is_false(self, url: str) -> None:
        assert links().rewritable(url) is False

    @pytest.mark.parametrize(
        ("url", "want"),
        [
            ("ftp://ex.com/x", False),
            ("mailto:a@ex.com", False),
            ("http://localhost:5110/l/abcdefghijk", False),  # an existing short link, any host
            ("https://go.example.com/l/abc-def_ghi", False),
            ("https://ex.com/l/abcdefghij", True),  # 10 characters: not a short link
            ("https://ex.com/l/abcdefghijk/x", True),  # the path must match in full
            ("https://ex.com/x/l/abcdefghijk", True),
            ("http://a.co", True),
        ],
    )
    def test_fr_i7_2_rewritable_edges(self, url: str, want: bool) -> None:
        assert links().rewritable(url) is want

    def test_fr_i7_2_short_link_shape_ignores_the_current_domain(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("APP_LINK_DOMAIN", "https://go.example.com")
        get_settings.cache_clear()
        assert links().rewritable("http://localhost:5110/l/abcdefghijk") is False
        assert links().rewritable("https://go.example.com/l/abcdefghijk") is False

    def test_fr_i7_4_published_length_counts_every_rewritable_occurrence(self) -> None:
        text = (
            "See http://a.co. And http://a.co! Not https://[link,"
            " nor https://other.example/l/abcdefghijk, nor www.ex.com."
        )
        tags = ["ramen"]
        # Two occurrences of http://a.co (11 characters, the "." and "!" stripped) become
        # 35-character short URLs; the others stay as written.
        want = len(compose("instagram", text, tags)) - 2 * 11 + 2 * (len(ORIGIN) + 14)
        assert links().published_length("instagram", text, tags) == want

    def test_fr_i7_4_published_length_without_links_is_the_caption_length(self) -> None:
        text = "Tonkotsu ramen, 18 hours in the pot."
        assert links().published_length("facebook", text, ["ramen"]) == len(
            compose("facebook", text, ["ramen"])
        )

    def test_fr_i7_4_published_length_ignores_urls_in_hashtags(self) -> None:
        tags = ["ramen", "https://ex.com"]
        text = "No links here."
        assert links().published_length("linkedin", text, tags) == len(
            compose("linkedin", text, tags)
        )

    @pytest.mark.parametrize(
        ("platform", "in_text"),
        [("facebook", True), ("linkedin", True), ("gbp", False), ("instagram", False)],
    )
    def test_fr_h8_published_length_counts_a_link_that_is_sent_in_the_text(
        self, platform: str, in_text: bool
    ) -> None:
        plain = links().published_length(platform, "Soup", ["ramen"])
        got = links().published_length(platform, "Soup", ["ramen"], "https://ex.com/a-long-path")
        assert got - plain == (2 + len(ORIGIN) + 14 if in_text else 0)
        assert links().published_length(platform, "Soup", ["ramen"], "") == plain

    def test_fr_i7_4_published_length_uses_the_current_origin(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("APP_LINK_DOMAIN", "https://go.example.com")
        get_settings.cache_clear()
        text = "Book at https://ex.com/book?x=1 today."
        want = len(text) - len("https://ex.com/book?x=1") + len("https://go.example.com") + 14
        assert links().published_length("gbp", text, []) == want

    def test_fr_i7_8_bot_tokens_are_an_in_repo_tuple(self) -> None:
        tokens = links().BOT_UA_TOKENS
        assert isinstance(tokens, tuple)
        required = {
            "bot",
            "crawl",
            "spider",
            "slurp",
            "facebookexternalhit",
            "facebookcatalog",
            "embedly",
            "preview",
            "whatsapp",
            "curl",
            "wget",
            "python",
            "httpx",
            "aiohttp",
            "go-http-client",
            "java/",
            "okhttp",
            "libwww",
            "scrapy",
            "headlesschrome",
            "lighthouse",
            "node-fetch",
            "axios",
        }
        assert required <= set(tokens)


class TestFR_I7Round2:
    @pytest.mark.parametrize(
        ("text", "url"),
        [
            # Non-ASCII punctuation, symbols and separators end a URL: the text after it stays.
            ("メニューはこちらhttps://ex.com/menu。ご予約を", "https://ex.com/menu"),
            ("Book at https://ex.com/book—it's quick", "https://ex.com/book"),
            ("Our menu: “https://ex.com/menu”", "https://ex.com/menu"),
            ("See https://ex.com/menu… more", "https://ex.com/menu"),
            ("Ramen https://ex.com/menu🍜 tonight", "https://ex.com/menu"),
            # Balanced parentheses and an apostrophe in the path belong to the URL.
            (
                "Read https://en.wikipedia.org/wiki/Foo_(bar) today",
                "https://en.wikipedia.org/wiki/Foo_(bar)",
            ),
            ("(see https://ex.com/a).", "https://ex.com/a"),
            ("Go https://a.co/it's-here now", "https://a.co/it's-here"),
            ("Visit 'https://ex.com/a'!", "https://ex.com/a"),
            ("Menü https://café.example/menü today", "https://café.example/menü"),
        ],
    )
    def test_fr_i7_2_a_url_ends_where_the_text_resumes(self, text: str, url: str) -> None:
        want = len(text) - len(url) + len(ORIGIN) + 14
        assert links().published_length("facebook", text, []) == want

    @pytest.mark.parametrize(
        "url", ["https://straße.de/x", "https://faß.de", "https://ας.gr/", "https://a\u200db.de/"]
    )
    def test_fr_i7_2_idna_2003_deviation_hosts_are_not_rewritable(self, url: str) -> None:
        # The stdlib codec maps ß to ss and ς to σ: another registered domain than the one written.
        assert links().rewritable(url) is False


STAND_IN = ORIGIN + "/l/" + "x" * 11  # what as_sent writes for every URL rewrite would shorten
KEPT_SHORT = "http://localhost:5110/l/abcdefghijk"


class TestFR_H8:
    # AC 13a: hard-coded expectations, independent of rewrite and published_length.
    @pytest.mark.parametrize(
        ("text", "want"),
        [
            (
                "メニューはこちらhttps://ex.com/menu。ご予約を",
                f"メニューはこちら{STAND_IN}。ご予約を",
            ),
            ("Book at https://ex.com/book—it's quick", f"Book at {STAND_IN}—it's quick"),
            ("Our menu: “https://ex.com/menu”", f"Our menu: “{STAND_IN}”"),
            ("See https://ex.com/menu… more", f"See {STAND_IN}… more"),
            ("Ramen https://ex.com/menu🍜 tonight", f"Ramen {STAND_IN}🍜 tonight"),
            (
                "Read https://en.wikipedia.org/wiki/Foo_(bar) today",
                f"Read {STAND_IN} today",
            ),
            ("(see https://ex.com/a).", f"(see {STAND_IN})."),
            ("Two https://a.co/x, then https://b.co/y!", f"Two {STAND_IN}, then {STAND_IN}!"),
            (f"Already {KEPT_SHORT} here", f"Already {KEPT_SHORT} here"),
            ("Mail https://u:p@ex.com/ now", "Mail https://u:p@ex.com/ now"),
            ("No links, just words.", "No links, just words."),
        ],
    )
    def test_fr_h8_review_13a_text(self, text: str, want: str) -> None:
        assert links().as_sent(text, None, None) == (want, None, None)

    @pytest.mark.parametrize(
        ("comment", "want"),
        [
            ("Menu: https://ex.com/menu!", f"Menu: {STAND_IN}!"),
            ("Ask for chilli oil", "Ask for chilli oil"),
            ("Mail https://u:p@ex.com/ now", "Mail https://u:p@ex.com/ now"),
            (None, None),
        ],
    )
    def test_fr_h8_review_13a_first_comment(self, comment: str | None, want: str | None) -> None:
        assert links().as_sent("Plain text", comment, None) == ("Plain text", want, None)

    @pytest.mark.parametrize(
        ("link", "want"),
        [
            ("https://ex.com/menu?a=1&utm_source=x", STAND_IN),
            ("https://u:p@ex.com/", "https://u:p@ex.com/"),
            (KEPT_SHORT, KEPT_SHORT),
            ("not a url", "not a url"),
            (None, None),
        ],
    )
    def test_fr_h8_review_13a_link(self, link: str | None, want: str | None) -> None:
        assert links().as_sent("Plain text", None, link) == ("Plain text", None, want)

    def test_fr_h8_review_13a_uses_the_current_origin(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("APP_LINK_DOMAIN", "https://go.example.com")
        get_settings.cache_clear()
        want = "https://go.example.com/l/" + "x" * 11
        assert links().as_sent(
            "Go https://ex.com/a now", "https://ex.com/b", "https://ex.com/c"
        ) == (
            f"Go {want} now",
            want,
            want,
        )
