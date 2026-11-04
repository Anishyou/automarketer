import importlib
import io
import json
import struct
import time
import tracemalloc
from collections.abc import Callable
from typing import Any

import pytest
from PIL import Image, ImageFile

from tests.fixtures.crawl_site import Site

UA = "AutoMarketerBot/1.0 (+http://localhost:5110)"
PAGE = "https://example.com/menu/"
MIB2 = 2 * 1024 * 1024


def mod() -> Any:
    return importlib.import_module("app.services.brand_intake.extract")


def future() -> float:
    return time.monotonic() + 60


async def ex(body: str | bytes, url: str = PAGE, *, deadline: float | None = None) -> Any:
    data = body.encode() if isinstance(body, str) else body
    return await mod().extract_page(
        url, "text/html; charset=utf-8", data, deadline=deadline or future()
    )


def ld(*blocks: str) -> str:
    return "".join(f'<script type="application/ld+json">{b}</script>' for b in blocks)


def png(colour: Any, size: tuple[int, int] = (16, 16), mode: str = "RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, colour).save(buf, "PNG")
    return buf.getvalue()


def transparent_square() -> bytes:
    img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    img.paste((0x1A, 0x73, 0xE8, 255), (8, 8, 24, 24))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def dump(extraction: Any) -> Any:
    return extraction.model_dump(mode="json")


async def bounded(body: bytes) -> tuple[Any, float, int]:
    """Untraced run for the result and seconds, then a tracemalloc run for the peak bytes."""
    started = time.monotonic()
    result = await ex(body)
    elapsed = time.monotonic() - started
    tracemalloc.start()
    try:
        await ex(body)
        return result, elapsed, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


async def colours(site: Site, body: str, *, robots: dict[str, Any] | None = None) -> list[Any]:
    home = await ex(body, "https://example.com/")
    client = site.client()
    try:
        out = await mod().brand_colours(
            client,
            home,
            user_agent=UA,
            robots={} if robots is None else robots,
            deadline=future(),
        )
    finally:
        await client.aclose()
    return [(c.hex, c.source, c.url) for c in out]


def image_requests(site: Site) -> list[str]:
    return [r.path for r in site.requests if r.path != "/robots.txt"]


def depth(v: Any) -> int:
    if isinstance(v, dict):
        return 1 + max((depth(x) for x in v.values()), default=0)
    if isinstance(v, list):
        return 1 + max((depth(x) for x in v), default=0)
    return 0


HOSTILE: list[tuple[str, bytes, Callable[[Any], bool]]] = [
    ("h1", b"<h1>x" * (MIB2 // 5), lambda e: len(e.headings) <= 50),
    ("ld", b'<script type="application/ld+json">' + b"[" * MIB2, lambda e: e.json_ld == []),
    ("img_alt", b'<img alt="' + b"a" * MIB2, lambda e: len(e.images) <= 1),
    (
        "tel",
        b"".join(b'<a href="tel:+%09d">' % i for i in range(MIB2 // 25)),
        lambda e: len(e.phones) <= 10,
    ),
    (
        "og",
        b"".join(b'<meta property="og:k%d" content="v">' % i for i in range(MIB2 // 40)),
        lambda e: len(e.og) <= 50,
    ),
    (
        "img_src",
        b"".join(b'<img src="/%d.png">' % i for i in range(MIB2 // 20)),
        lambda e: len(e.images) <= 50,
    ),
]


class TestFR_B3:
    async def test_fr_b3_1_metadata(self) -> None:
        e = await ex(
            '<html lang=" de-CH "><head><svg><title>icon</title></svg><title>Nori</title>'
            '<meta name="description" content="Ramen bar">'
            '<meta property="og:title" content="Nori ramen">'
            '<meta property="og:image" content="/hero.jpg">'
            '<meta name="twitter:card" content="summary"></head><body></body></html>'
        )
        assert e.language == "de-CH"
        assert e.title == "Nori"
        assert e.description == "Ramen bar"
        assert e.og == {"og:title": "Nori ramen", "og:image": "/hero.jpg"}
        assert e.twitter == {"twitter:card": "summary"}

    async def test_fr_b3_2_json_ld_blocks(self) -> None:
        big = '{"name": "' + "a" * (64 * 1024) + '"}'
        assert len(big) > 64 * 1024
        e = await ex(
            ld(
                '{"@graph": [{"@type": "Organization"}, {"@type": "Restaurant"}]}',
                '[{"@type": "Product"}, {"@type": "Event"}]',
                "{not json",
                big,
            )
        )
        assert [n["@type"] for n in e.json_ld] == ["Organization", "Restaurant", "Product", "Event"]

    async def test_fr_b3_2_at_most_10_blocks(self) -> None:
        e = await ex(ld(*(f'{{"@type": "T{i}"}}' for i in range(11))))
        assert [n["@type"] for n in e.json_ld] == [f"T{i}" for i in range(10)]

    async def test_fr_b3_3_values_are_storable(self) -> None:
        deep = '{"a":' * 50 + "1" + "}" * 50
        block = (
            '{"@type": "Organization", "name": "a\\u0000b", "bad": "\\ud800", '
            f'"n": NaN, "i": Infinity, "big": 1e999, "deep": {deep}, "ok": 1}}'
        )
        e = await ex(ld(block))
        text = json.dumps(dump(e), allow_nan=False)
        assert "\\u0000" not in text
        assert "\\ud800" not in text.lower()
        assert e.json_ld[0]["name"] == "ab"
        assert depth(e.json_ld[0]) <= 10

    async def test_fr_b3_4_main_text_and_headings(self) -> None:
        page = (
            "<html><body><header>Brand header</header><nav><h2>Menu nav</h2>Nav text</nav>"
            "<script>var x = 1;</script>{main}<footer>Foot</footer></body></html>"
        )
        main = "<main><h1>Our   ramen</h1><p>First  para</p><p>Second para</p></main>"
        e = await ex(page.replace("{main}", main))
        assert [(h.level, h.text) for h in e.headings] == [(2, "Menu nav"), (1, "Our ramen")]
        assert e.text == "Our ramen\nFirst para\nSecond para"
        rest = await ex(page.replace("{main}", "<div>Body one</div><p>Body two</p>"))
        assert rest.text == "Body one\nBody two"

    async def test_fr_b3_4_text_is_capped_without_truncating_flag(self) -> None:
        e = await ex("<body><p>" + "a" * 100_000 + "</p></body>")
        assert len(e.text) == 20_000
        assert e.truncated is False

    async def test_fr_b3_5_images(self) -> None:
        many = "".join(f'<img src="m{i}.jpg">' for i in range(60))
        e = await ex(
            '<img src="a.jpg" alt="Ramen" width="800" height="600">'
            '<img src="b.jpg" width="100%">'
            '<img src="data:image/png;base64,AAAA"><img src="javascript:alert(1)">'
            '<img src="a.jpg">' + many
        )
        first, second = e.images[0], e.images[1]
        assert (first.url, first.alt, first.width, first.height) == (
            "https://example.com/menu/a.jpg",
            "Ramen",
            800,
            600,
        )
        assert (second.url, second.alt, second.width) == (
            "https://example.com/menu/b.jpg",
            None,
            None,
        )
        assert [i.url for i in e.images].count("https://example.com/menu/a.jpg") == 1
        assert not any(i.url.startswith(("data:", "javascript:")) for i in e.images)
        assert len(e.images) == 50

    async def test_fr_b3_5_src_grown_past_2048_by_resolving_is_dropped(self) -> None:
        long_page = "https://example.com/" + "p" * 2000 + "/"
        e = await ex('<img src="' + "q" * 100 + '.jpg"><img src="ok.jpg">', long_page)
        assert [i.url for i in e.images] == [long_page + "ok.jpg"]

    async def test_fr_b3_6_logo_candidates_ranked(self) -> None:
        e = await ex(
            '<head><meta property="og:image" content="/icon.png">'
            '<link rel="shortcut icon" href="/icon.png">'
            '<link rel="apple-touch-icon" href="/apple.png"></head>'
            '<body><img class="site-logo" src="/img-logo.png">'
            + ld('{"@type": "Organization", "logo": {"@type": "ImageObject", "url": "/ld.png"}}')
            + "</body>",
            "https://example.com/",
        )
        assert [(c.url, c.source) for c in e.logo_candidates] == [
            ("https://example.com/ld.png", "json_ld"),
            ("https://example.com/img-logo.png", "img"),
            ("https://example.com/apple.png", "apple_touch_icon"),
            ("https://example.com/icon.png", "icon"),
        ]

    async def test_fr_b3_6_og_image_is_last(self) -> None:
        e = await ex(
            '<meta property="og:image" content="/og.png"><link rel="icon" href="/i.png">',
            "https://example.com/",
        )
        assert [c.source for c in e.logo_candidates] == ["icon", "og_image"]

    async def test_fr_b3_7_social_links(self) -> None:
        e = await ex(
            '<a href="https://www.instagram.com/nori/">i</a>'
            '<a href="https://twitter.com/nori">t</a><a href="https://x.com/nori">x</a>'
            '<a href="https://www.facebook.com/sharer/sharer.php?u=1">s</a>'
            '<a href="https://facebook.com/">f</a>'
            '<a href="https://evil-facebook.com.example.org/nori">e</a>'
            + ld('{"sameAs": ["https://www.linkedin.com/company/nori"]}')
        )
        assert [(s.platform, s.url) for s in e.social_links] == [
            ("instagram", "https://www.instagram.com/nori/"),
            ("x", "https://twitter.com/nori"),
            ("x", "https://x.com/nori"),
            ("linkedin", "https://www.linkedin.com/company/nori"),
        ]

    async def test_fr_b3_8_contact_and_hours(self) -> None:
        node = {
            "@type": "Restaurant",
            "telephone": "+44 161 496 0000",
            "email": "info@nori.example",
            "address": {
                "@type": "PostalAddress",
                "streetAddress": "1 High St",
                "addressLocality": "Leeds",
                "postalCode": "LS1",
                "addressCountry": {"name": "UK"},
            },
            "openingHours": "Mo-Fr 09:00-17:00",
            "openingHoursSpecification": [
                {
                    "dayOfWeek": ["https://schema.org/Saturday", "Sunday"],
                    "opens": "10:00",
                    "closes": "14:00",
                }
            ],
        }
        e = await ex(
            '<a href="tel:+44%2020%207946%200958">c</a><a href="tel:12">s</a>'
            '<a href="mailto:hi@nori.example?subject=x">m</a>'
            "<address>Nori,   1 High St</address>" + ld(json.dumps(node))
        )
        assert e.phones == ["+44 20 7946 0958", "+44 161 496 0000"]
        assert e.emails == ["hi@nori.example", "info@nori.example"]
        assert "Nori, 1 High St" in e.addresses
        assert any(a.endswith("UK") and "Leeds" in a for a in e.addresses)
        assert e.opening_hours == ["Mo-Fr 09:00-17:00", "Saturday,Sunday 10:00-14:00"]

    @pytest.mark.parametrize(("name", "body", "check"), HOSTILE, ids=[h[0] for h in HOSTILE])
    async def test_fr_b3_9_hostile_pages_are_bounded(
        self, name: str, body: bytes, check: Callable[[Any], bool]
    ) -> None:
        e, elapsed, peak = await bounded(body[:MIB2])
        assert elapsed < 5
        assert peak < 32 * 1024 * 1024
        assert check(e)
        if name != "ld":
            assert e.truncated is True
        json.dumps(dump(e), allow_nan=False)

    async def test_fr_b3_10_deadline_in_the_past(self) -> None:
        e = await ex("<title>Nori</title><h1>Hi</h1><img src='/a.png'>", deadline=1.0)
        assert e.truncated is True
        assert e.title is None
        assert e.headings == []
        assert e.images == []
        assert e.text == ""

    async def test_fr_b3_11_logo_then_hero_colours(self) -> None:
        site = Site()
        site.add("/logo.png", transparent_square(), content_type="image/png")
        site.add("/hero.png", png((255, 0, 0)), content_type="image/png")
        out = await colours(
            site,
            '<meta property="og:image" content="/hero.png"><img src="/logo.png" alt="Nori logo">',
        )
        assert out == [
            ("#1a73e8", "logo", "https://example.com/logo.png"),
            ("#ff0000", "hero", "https://example.com/hero.png"),
        ]
        assert {r.headers["user-agent"] for r in site.requests} == {UA}

    async def test_fr_b3_11_most_frequent_colour_first(self) -> None:
        img = Image.new("RGB", (16, 16), (255, 0, 0))
        img.paste((0, 0, 255), (0, 0, 16, 4))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        site = Site().add("/logo.png", buf.getvalue(), content_type="image/png")
        out = await colours(site, '<img src="/logo.png" alt="logo">')
        hexes = [h for h, _, _ in out]
        assert hexes.index("#ff0000") < hexes.index("#0000ff")

    @pytest.mark.parametrize("kind", ["svg", "html", "404", "truncated", "pixel_cap"])
    async def test_fr_b3_12_unsafe_logo_yields_no_colour(self, kind: str) -> None:
        site = Site()
        good = png((1, 2, 3))
        if kind == "svg":
            site.add("/logo.png", b"<svg/>", content_type="image/svg+xml")
        elif kind == "html":
            site.add("/logo.png", b"<html></html>", content_type="text/html")
        elif kind == "404":
            site.add("/logo.png", good, status=404, content_type="image/png")
        elif kind == "truncated":
            site.add("/logo.png", good[:30], content_type="image/png")
        else:
            site.add("/logo.png", png(0, (5000, 5000), "1"), content_type="image/png")
        started = time.monotonic()
        out = await colours(site, '<img src="/logo.png" alt="logo">')
        assert out == []
        assert time.monotonic() - started < 1

    async def test_fr_b3_12_oversized_ico_frame_is_never_decoded(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Pillow's ICO reader decodes the embedded frame inside Image.open, before the pixel cap.
        loads: list[tuple[int, int]] = []
        load = ImageFile.ImageFile.load

        def spy(img: Any) -> Any:
            loads.append(img.size)
            return load(img)

        monkeypatch.setattr(ImageFile.ImageFile, "load", spy)
        frame = png(0, (5000, 5000), "1")
        entry = struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(frame), 22)
        ico = struct.pack("<HHH", 0, 1, 1) + entry + frame
        site = Site().add("/favicon.ico", ico, content_type="image/x-icon")
        out = await colours(site, '<link rel="icon" href="/favicon.ico">')
        assert out == []
        assert loads == []

    async def test_fr_b3_12_at_most_three_image_requests(self) -> None:
        site = Site()
        imgs = "".join(f'<img class="logo" src="/l{i}.png">' for i in range(6))
        await colours(site, '<meta property="og:image" content="/hero.png">' + imgs)
        assert len(image_requests(site)) <= 3

    async def test_fr_b3_12_no_fetch_after_the_deadline(self) -> None:
        site = Site().add("/logo.png", png((1, 2, 3)), content_type="image/png")
        home = await ex('<img src="/logo.png" alt="logo">', "https://example.com/")
        client = site.client()
        try:
            out = await mod().brand_colours(
                client, home, user_agent=UA, robots={}, deadline=time.monotonic() - 1
            )
        finally:
            await client.aclose()
        assert out == []
        assert image_requests(site) == []


class TestNFR_C2:
    async def test_nfr_c2_13_disallowed_image_is_skipped_and_next_candidate_tried(self) -> None:
        site = Site().robots("User-agent: *\nDisallow: /logo.png")
        site.add("/logo.png", png((255, 0, 0)), content_type="image/png")
        site.add("/logo2.png", png((0, 0, 255)), content_type="image/png")
        out = await colours(
            site, '<img src="/logo.png" alt="logo"><img src="/logo2.png" alt="logo">'
        )
        assert "/logo.png" not in site.paths()
        assert [h for h, _, _ in out] == ["#0000ff"]

    async def test_nfr_c2_13_new_origin_reads_its_robots_once(self) -> None:
        site = Site()
        site.add("/logo.png", png((255, 0, 0)), host="cdn.example.net", content_type="image/png")
        out = await colours(site, '<img src="https://cdn.example.net/logo.png" alt="logo">')
        cdn = site.paths("cdn.example.net")
        assert cdn.count("/robots.txt") == 1
        assert cdn.index("/robots.txt") < cdn.index("/logo.png")  # a 404 robots allows
        assert [h for h, _, _ in out] == ["#ff0000"]

    async def test_nfr_c2_13_cdn_robots_disallow_blocks_the_image(self) -> None:
        site = Site().robots("User-agent: *\nDisallow: /", host="cdn.example.net")
        site.add("/logo.png", png((255, 0, 0)), host="cdn.example.net", content_type="image/png")
        out = await colours(site, '<img src="https://cdn.example.net/logo.png" alt="logo">')
        assert out == []
        assert "/logo.png" not in site.paths("cdn.example.net")

    async def test_nfr_c2_13_crawl_result_exposes_robots(self) -> None:
        crawl = importlib.import_module("app.services.brand_intake.crawl")
        site = Site().add("/", b"<html></html>")
        client = site.client()
        try:
            result = await crawl.crawl(client, "https://example.com/", user_agent=UA)
        finally:
            await client.aclose()
        assert "https://example.com" in result.robots
