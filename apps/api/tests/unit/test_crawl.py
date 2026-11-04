import importlib
import time
import tracemalloc
from typing import Any
from urllib.parse import quote

import pytest

from tests.fixtures.crawl_site import (
    HTML,
    Site,
    default_site,
    html,
    many_pages_site,
    sitemapindex,
    urlset,
)

UA = "AutoMarketerBot/1.0 (+http://localhost:5110)"
MIB2 = 2 * 1024 * 1024


async def run(site: Site, start: str = "https://example.com/", **kwargs: Any) -> Any:
    mod = importlib.import_module("app.services.brand_intake.crawl")
    client = site.client(**kwargs.pop("client_kwargs", {}))
    try:
        return await mod.crawl(client, start, user_agent=UA, **kwargs)
    finally:
        await client.aclose()


def stored(result: Any) -> list[str]:
    return [p.url for p in result.pages]


def page_hosts(site: Site) -> set[str]:
    return {r.host for r in site.requests}


async def raises(site: Site, start: str = "https://example.com/", **kwargs: Any) -> Any:
    with pytest.raises(Exception) as exc:  # noqa: PT011
        await run(site, start, **kwargs)
    return exc.value


async def bounded(site: Site, start: str = "https://example.com/") -> tuple[Any, float, int]:
    """Crawls twice: untraced for the result and wall-clock seconds, then under tracemalloc for
    the peak bytes. Tracing slows Python code several times, so it would distort the time."""
    started = time.monotonic()
    result = await run(site, start)
    elapsed = time.monotonic() - started
    tracemalloc.start()
    try:
        await run(site, start)
        return result, elapsed, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def padded(size: int, href: str = "/hidden-from-big") -> bytes:
    head = html(href)
    return head + b" " * (size - len(head))


class TestFR_B1:
    async def test_fr_b1_4_bfs_order_homepage_links_sitemap_then_deeper(self) -> None:
        site = Site()
        site.add_html("/", "/about", "/menu")
        site.add_html("/about", "/deep/a")
        site.add_html("/menu", "/deep/b")
        for p in ("/blog/1", "/deep/a", "/deep/b"):
            site.add_html(p)
        site.add("/sitemap.xml", urlset("https://example.com/blog/1", "https://example.com/about"))
        result = await run(site)
        assert stored(result) == [
            "https://example.com/" + p for p in ("", "about", "menu", "blog/1", "deep/a", "deep/b")
        ]
        assert result.stopped == "done"

    async def test_fr_b1_4_page_only_the_sitemap_lists_is_stored(self) -> None:
        site = default_site()
        site.add_html("/only-in-sitemap")
        site.add("/sitemap.xml", urlset("https://example.com/only-in-sitemap"))
        assert "https://example.com/only-in-sitemap" in stored(await run(site))

    async def test_fr_b1_4_robots_sitemap_line_replaces_the_default(self) -> None:
        site = Site().add_html("/", "/about")
        site.add_html("/about")
        site.add_html("/mapped")
        site.add_html("/default-only")
        site.robots("Sitemap: https://example.com/map.xml\n")
        site.add("/map.xml", urlset("https://example.com/mapped"))
        site.add("/sitemap.xml", urlset("https://example.com/default-only"))
        result = await run(site)
        assert "/sitemap.xml" not in site.paths()
        assert "/map.xml" in site.paths()
        assert stored(result)[-1] == "https://example.com/mapped"
        assert "https://example.com/default-only" not in stored(result)

    async def test_fr_b1_4_sitemapindex_is_followed_one_level_and_off_site_is_dropped(self) -> None:
        site = Site().add_html("/", "/about")
        for p in ("/about", "/blog/1", "/blog/2"):
            site.add_html(p)
        site.robots("Sitemap: https://example.com/map.xml\n")
        site.add(
            "/map.xml", sitemapindex("https://example.com/s1.xml", "https://example.com/s2.xml")
        )
        site.add("/s1.xml", urlset("https://example.com/blog/1", "https://other.com/evil"))
        site.add("/s2.xml", urlset("https://example.com/blog/2"))
        result = await run(site)
        assert stored(result) == [
            "https://example.com/" + p for p in ("", "about", "blog/1", "blog/2")
        ]
        assert "other.com" not in page_hosts(site)

    async def test_fr_b1_5_default_crawl_makes_exactly_15_page_requests(self) -> None:
        site = many_pages_site(30)
        result = await run(site)
        assert len(site.page_requests()) == 15
        assert result.fetched == 15
        assert result.stopped == "page_limit"

    async def test_fr_b1_5_max_pages_3_makes_3_requests(self) -> None:
        site = many_pages_site(30)
        result = await run(site, max_pages=3)
        assert len(site.page_requests()) == 3
        assert result.stopped == "page_limit"

    async def test_fr_b1_6_subdomains_are_followed_other_sites_are_not(self) -> None:
        site = Site().add_html(
            "/",
            "https://www.example.com/a",
            "https://shop.example.com/b",
            "https://other.com/c",
            "https://example.co.uk/d",
        )
        site.add_html("/a", host="www.example.com")
        site.add_html("/b", host="shop.example.com")
        result = await run(site)
        assert page_hosts(site) == {"example.com", "www.example.com", "shop.example.com"}
        assert len(result.pages) == 3

    async def test_fr_b1_6_multi_part_public_suffix(self) -> None:
        site = Site().add_html(
            "/", "https://shop.nori.co.uk/a", "https://other.co.uk/b", host="www.nori.co.uk"
        )
        site.add_html("/a", host="shop.nori.co.uk")
        result = await run(site, "https://www.nori.co.uk/")
        assert page_hosts(site) == {"www.nori.co.uk", "shop.nori.co.uk"}
        assert len(result.pages) == 2

    async def test_fr_b1_6_same_site_link_that_redirects_off_site_is_not_stored(self) -> None:
        site = Site().add_html("/", "/go")
        site.add("/go", status=302, location="https://other.com/landing")
        site.add_html("/landing", host="other.com")
        result = await run(site)
        assert stored(result) == ["https://example.com/"]
        assert result.skipped["off_site"] == 1

    async def test_fr_b1_6_fragments_are_stripped_before_deduplicating(self) -> None:
        site = Site().add_html("/", "/about#a", "/about#b", "/about")
        site.add_html("/about")
        result = await run(site)
        assert stored(result) == ["https://example.com/", "https://example.com/about"]
        assert site.paths().count("/about") == 1

    async def test_fr_b1_8_page_over_2_mib_is_skipped_exactly_2_mib_is_stored(self) -> None:
        site = Site().add_html("/", "/big", "/exact")
        site.add("/big", padded(MIB2 + 1))
        site.add("/exact", padded(MIB2, "/from-exact"))
        result = await run(site)
        assert stored(result) == ["https://example.com/", "https://example.com/exact"]
        assert result.skipped["too_large"] == 1
        assert "/hidden-from-big" not in site.paths()

    async def test_fr_b1_9_only_html_pages_are_stored_and_followed(self) -> None:
        site = Site().add_html("/", "/pdf", "/img", "/txt", "/missing", "/ok1", "/ok2")
        site.add("/pdf", html("/hidden-pdf"), content_type="application/pdf")
        site.add("/img", html("/hidden-img"), content_type="image/png")
        site.add("/txt", html("/hidden-txt"), content_type="text/plain")
        site.add("/missing", html("/hidden-missing"), status=404)
        site.add("/ok1", html("/from-ok1"), content_type="text/html; charset=utf-8")
        site.add("/ok2", html("/from-ok2"), content_type="application/xhtml+xml")
        site.add_html("/from-ok1")
        site.add_html("/from-ok2")
        result = await run(site)
        assert stored(result) == [
            "https://example.com/" + p for p in ("", "ok1", "ok2", "from-ok1", "from-ok2")
        ]
        assert not [p for p in site.paths() if p.startswith("/hidden-")]
        assert result.skipped.get("not_html", 0) + result.skipped.get("http_status", 0) == 4

    async def test_fr_b1_10_slow_page_is_skipped_and_later_pages_are_fetched(self) -> None:
        site = Site().add_html("/", "/slow", "/after")
        site.add("/slow", html(), delay=0.5)
        site.add_html("/after")
        result = await run(site, client_kwargs={"timeout": 0.2})
        assert result.skipped["fetch_error"] == 1
        assert stored(result) == ["https://example.com/", "https://example.com/after"]

    async def test_fr_b1_10_time_limit_stops_new_fetches(self) -> None:
        site = many_pages_site(30)
        for i in range(1, 31):
            site.add(f"/p{i}", html(), delay=0.1)
        started = time.monotonic()
        result = await run(site, max_seconds=0.3)
        assert result.stopped == "time_limit"
        assert 0 < len(site.page_requests()) < 15
        assert all(r.at <= started + 0.3 + 0.05 for r in site.requests)

    async def test_fr_b1_11_unresolvable_host_raises_dns_error_naming_host_only(self) -> None:
        site = Site()
        site.unresolvable.add("nowhere.test")
        exc = await raises(site, "https://nowhere.test/secret/path")
        assert exc.code == "dns_error"
        assert "nowhere.test" in exc.message
        assert "secret" not in exc.message

    async def test_fr_b1_11_homepage_timeout_raises_timeout(self) -> None:
        site = Site().add("/secret", html(), delay=0.5)
        exc = await raises(site, "https://example.com/secret", client_kwargs={"timeout": 0.2})
        assert exc.code == "timeout"
        assert "example.com" in exc.message

    @pytest.mark.parametrize("kind", ["500", "pdf"])
    async def test_fr_b1_11_bad_homepage_raises_homepage_unavailable(self, kind: str) -> None:
        site = Site()
        if kind == "500":
            site.add("/secret", html(), status=500)
        else:
            site.add("/secret", html(), content_type="application/pdf")
        exc = await raises(site, "https://example.com/secret")
        assert exc.code == "homepage_unavailable"
        assert exc.status == 502
        assert exc.message == (
            "Cannot crawl 'example.com': the home page did not return an HTML page"
        )

    async def test_fr_b1_result_keeps_fetch_order_and_page_fields(self) -> None:
        result = await run(default_site())
        first = result.pages[0]
        assert (first.url, first.status_code) == ("https://example.com/", 200)
        assert first.content_type == HTML
        assert first.content == default_site().pages[("example.com", "/")].body
        assert result.fetched == len(result.pages)

    async def test_fr_b1_on_page_is_awaited_before_each_fetch_after_the_first(self) -> None:
        seen: list[int] = []

        async def on_page(n: int) -> None:
            seen.append(n)

        await run(default_site(), on_page=on_page)
        assert seen[0] == 1
        assert seen == list(range(1, len(seen) + 1))
        assert len(seen) >= 2

    async def test_fr_b1_5_hostile_link_page_stays_bounded_in_memory_and_time(self) -> None:
        # ~150K unique `?N` links, each resolving to a ~2,000-char URL on a ~1,980-char base.
        base = "/" + "p" * 1959
        site = Site().add(base, b"".join(b"<a href=?%d>" % i for i in range(150_000))[:MIB2])
        result, elapsed, peak = await bounded(site, "https://example.com" + base)
        assert peak < 32 * 1024 * 1024
        assert elapsed < 5
        assert result.stopped == "page_limit"
        assert result.fetched == 15  # bounded() crawls twice, so count from the result

    @pytest.mark.parametrize(
        "body",
        [b"<a " + b"x=1 " * (MIB2 // 4), b"<a " * (MIB2 // 3), b"<" * MIB2, b"<b>" * (MIB2 // 3)],
        ids=["one_open_tag_with_attrs", "open_a_tags", "bare_lt", "tag_dense"],
    )
    async def test_fr_b1_5_unclosed_tag_page_stays_bounded(self, body: bytes) -> None:
        base = "/" + "p" * 1959
        site = Site().add(base, body[:MIB2])
        result, elapsed, peak = await bounded(site, "https://example.com" + base)
        assert peak < 32 * 1024 * 1024
        # Untraced, the capped page takes under 1 s even under coverage; uncapped takes 4-5 s.
        assert elapsed < 3
        assert stored(result) == ["https://example.com" + base]

    async def test_fr_b1_4_hostile_sitemaps_stay_bounded(self) -> None:
        # Three 2 MiB urlsets of relative `?N` entries on a ~1,950-char path.
        base = "/" + "s" * 1950
        locs = b"".join(b"<loc>?%d</loc>" % i for i in range(110_000))
        urlset_body = b"<?xml version='1.0'?><urlset>" + locs + b"</urlset>"
        assert len(urlset_body) <= MIB2
        site = Site().add_html("/")
        site.robots("".join(f"Sitemap: https://example.com{base}/{i}.xml\n" for i in (1, 2, 3)))
        for i in (1, 2, 3):
            site.add(f"{base}/{i}.xml", urlset_body, content_type="application/xml")
        result, elapsed, peak = await bounded(site)
        assert peak < 32 * 1024 * 1024
        assert elapsed < 5
        assert result.stopped == "page_limit"

    @pytest.mark.parametrize(
        "body",
        [
            b"<urlset><url>" + b"<x/>" * (MIB2 // 4 - 10) + b"</url></urlset>",
            b"<urlset " + b"".join(b' a%d=""' % i for i in range(180_000)) + b"/>",
        ],
        ids=["many_children", "many_root_attributes"],
    )
    async def test_fr_b1_4_sitemap_elements_are_not_kept(self, body: bytes) -> None:
        # Kept elements (children until </url>, root attributes) peaked at 42 and 56 MiB.
        assert len(body) <= MIB2
        site = Site().add_html("/")
        site.add("/sitemap.xml", body, content_type="application/xml")
        result, elapsed, peak = await bounded(site)
        assert peak < 32 * 1024 * 1024
        assert elapsed < 5
        assert stored(result) == ["https://example.com/"]

    @pytest.mark.parametrize(("size", "read"), [(150_000, True), (MIB2 - 70_000, False)])
    async def test_fr_b1_4_entries_after_a_long_comment(self, size: int, read: bool) -> None:
        tail = b"--><url><loc>https://example.com/mapped</loc></url></urlset>"
        head = b"<?xml version='1.0'?><urlset><!--"
        # 150,000 bytes: the comment ends in a last chunk shorter than what expat has buffered,
        # so expat defers it until the document is closed. Past MAX_XML_TOKEN the sitemap is
        # skipped.
        body = head + b"c" * (size - len(head) - len(tail)) + tail
        site = Site().add_html("/")
        site.add_html("/mapped")
        site.add("/sitemap.xml", body, content_type="application/xml")
        mapped = ["https://example.com/mapped"] if read else []
        assert stored(await run(site)) == ["https://example.com/", *mapped]

    async def test_fr_b1_9_nul_in_the_page_charset_falls_back_to_utf8(self) -> None:
        site = Site().add("/", html("/about"), content_type="text/html; charset*=us-ascii''utf%00x")
        site.add_html("/about")
        assert stored(await run(site)) == ["https://example.com/", "https://example.com/about"]

    @pytest.mark.parametrize("charset", ["punycode", "idna", "rot13", "no-such-codec"])
    async def test_fr_b1_9_page_charset_is_limited_to_web_text_encodings(
        self, charset: str
    ) -> None:
        # punycode decoding is quadratic: a 2 MiB `a-999…` page would take about 15 minutes.
        body = html("/about") + b"a-" + b"9" * (MIB2 - 200)  # the last "-" starts the digits
        site = Site().add("/", body[:MIB2], content_type=f"text/html; charset={charset}")
        site.add_html("/about")
        result, elapsed, _ = await bounded(site)
        assert elapsed < 5
        assert stored(result) == ["https://example.com/", "https://example.com/about"]

    async def test_fr_b1_6_distinct_origins_per_crawl_are_capped(self) -> None:
        hosts = [f"s{i}.example.com" for i in range(1, 7)]
        site = Site().add_html("/", *(f"https://{h}/a" for h in hosts))
        for h in hosts:
            site.add_html("/a", host=h)
        result = await run(site)
        assert len(page_hosts(site)) == 5  # the start origin plus 4
        assert result.skipped["origin_limit"] == 2
        assert len(result.pages) == 5

    async def test_fr_b1_6_home_page_redirect_target_is_robots_checked(self) -> None:
        site = Site().add("/", status=302, location="https://www.example.com/")
        site.add_html("/", host="www.example.com")
        site.robots("User-agent: *\nDisallow: /\n", host="www.example.com")
        exc = await raises(site)
        assert exc.code == "robots_disallowed"

    async def test_fr_b1_6_redirect_into_a_disallowed_path_is_not_stored(self) -> None:
        site = Site().add_html("/", "/go")
        site.add("/go", status=302, location="/private/x")
        site.add_html("/private/x", "/from-private")
        site.robots("User-agent: *\nDisallow: /private\n")
        result = await run(site)
        assert stored(result) == ["https://example.com/"]
        assert result.skipped["robots"] == 1
        assert "/from-private" not in site.paths()

    async def test_fr_b1_6_redirect_to_a_stored_page_counts_as_duplicate(self) -> None:
        site = Site().add_html("/", "/a", "/b")
        site.add_html("/a")
        site.add("/b", status=302, location="/a")
        result = await run(site)
        assert stored(result) == ["https://example.com/", "https://example.com/a"]
        assert result.skipped["duplicate"] == 1

    async def test_fr_b1_4_sitemaps_stop_at_one_index_level_and_three_documents(self) -> None:
        site = Site().add_html("/")
        site.robots("Sitemap: https://example.com/map.xml\n")
        site.add(
            "/map.xml",
            sitemapindex(*(f"https://example.com/s{i}.xml" for i in (1, 2, 3))),
        )
        site.add("/s1.xml", sitemapindex("https://example.com/nested.xml"))
        site.add("/nested.xml", urlset("https://example.com/blog/n"))
        site.add("/s2.xml", urlset("https://example.com/blog/2"))
        site.add("/s3.xml", urlset("https://example.com/blog/3"))
        for p in ("/blog/n", "/blog/2", "/blog/3"):
            site.add_html(p)
        result = await run(site)
        assert [p for p in site.paths() if p.endswith(".xml")] == ["/map.xml", "/s1.xml", "/s2.xml"]
        assert stored(result) == ["https://example.com/", "https://example.com/blog/2"]


class TestNFR_C2:
    @pytest.mark.parametrize("agent", ["AutoMarketerBot", "*"])
    async def test_nfr_c2_7_disallowed_path_is_never_requested(self, agent: str) -> None:
        site = Site().add_html("/", "/private/a", "/private", "/public")
        site.add_html("/public")
        site.add_html("/private/a")
        site.robots(f"User-agent: {agent}\nDisallow: /private\n")
        result = await run(site)
        assert not [p for p in site.paths() if p.startswith("/private")]
        assert result.skipped["robots"] >= 1
        assert "https://example.com/public" in stored(result)

    async def test_nfr_c2_7_group_for_another_bot_blocks_nothing(self) -> None:
        site = Site().add_html("/", "/private/a")
        site.add_html("/private/a")
        site.robots("User-agent: OtherBot\nDisallow: /\n")
        assert "https://example.com/private/a" in stored(await run(site))

    async def test_nfr_c2_7_404_robots_allows_everything(self) -> None:
        site = Site().add_html("/", "/private/a")
        site.add_html("/private/a")
        site.robots("", status=404)
        assert "https://example.com/private/a" in stored(await run(site))

    @pytest.mark.parametrize(
        ("text", "status"), [("User-agent: *\nDisallow: /\n", 200), ("down", 503)]
    )
    async def test_nfr_c2_7_disallow_all_and_5xx_fail_with_robots_disallowed(
        self, text: str, status: int
    ) -> None:
        site = Site().add_html("/", "/a").robots(text, status=status)
        exc = await raises(site, "https://example.com/secret")
        assert exc.code == "robots_disallowed"
        assert exc.status == 422
        assert exc.message == ("Cannot crawl 'example.com': its robots.txt does not allow it")
        assert site.paths() == ["/robots.txt"]

    @pytest.mark.parametrize(
        ("rules", "blocked", "allowed"),
        [
            ("User-agent: *\nAllow: /\nDisallow: /admin\n", "/admin", "/ok"),
            ("User-agent: *\nDisallow: /*?sort=\n", "/shop?sort=1", "/shop"),
            ("User-agent: *\nDisallow: /*.pdf$\n", "/a.pdf", "/a.pdf?x=1"),
            ("User-agent: *\nDisallow: /shop\nAllow: /shop/public\n", "/shop/x", "/shop/public/x"),
            (
                "User-agent: *\nDisallow: /\n\nUser-agent: AutoMarketerBot\nDisallow: /private\n",
                "/private/a",
                "/public",
            ),
            ("User-agent: *\nDisallow: /caf%C3%A9\n", "/caf%c3%a9", "/menu"),
            ("User-agent: *\nDisallow: /café\n", "/caf%C3%A9", "/menu"),
        ],
        ids=[
            "longest_match_wins",
            "wildcard",
            "end_anchor",
            "allow_beats_shorter_disallow",
            "own_group_beats_star",
            "percent_encoded_rule",
            "utf8_rule",
        ],
    )
    async def test_nfr_c2_7_rules_match_as_rfc_9309_says(
        self, rules: str, blocked: str, allowed: str
    ) -> None:
        site = Site().add_html("/", blocked, allowed)
        site.add_html(quote(blocked, safe="/?=%"))
        site.add_html(allowed)
        site.robots(rules)
        result = await run(site)
        assert quote(blocked, safe="/?=%") not in site.paths()
        assert allowed in site.paths()
        assert result.skipped["robots"] == 1

    def test_nfr_c2_7_hostile_wildcard_rules_stay_fast(self) -> None:
        robots = importlib.import_module("app.services.brand_intake.robots")
        rule = "Disallow: /" + "*a" * 1000 + "b\n"
        parsed = robots.Robots("User-agent: *\n" + rule * 200, "AutoMarketerBot")
        started = time.monotonic()
        assert parsed.allowed("https://example.com/" + "a" * 2000)
        assert time.monotonic() - started < 1

    def test_nfr_c2_7_hostile_robots_parses_in_bounded_time_and_memory(self) -> None:
        robots = importlib.import_module("app.services.brand_intake.robots")
        agents = "".join(f"User-agent: a{i}\n" for i in range(10_000))
        rules = "".join(f"Disallow: /x{i}\n" for i in range(10_000))
        text = agents + "User-agent: *\n" + rules  # about 300 KB, one group naming 10,001 agents
        started = time.monotonic()  # untraced: tracemalloc slows Python code several times
        parsed = robots.Robots(text, "AutoMarketerBot")
        assert not parsed.allowed("https://example.com/x9999")
        assert parsed.allowed("https://example.com/y")
        elapsed = time.monotonic() - started
        tracemalloc.start()
        try:
            robots.Robots(text, "AutoMarketerBot").allowed("https://example.com/x9999")
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        assert elapsed < 1
        assert peak < 16 * 1024 * 1024

    async def test_nfr_c2_7_deadline_holds_when_every_url_is_robots_blocked(self) -> None:
        links = [f"/x{'a' * 200}{i}" for i in range(1_000)]
        site = Site().add("/", html(*links))
        # Every link is blocked, and each check runs a near-cap file of wildcard rules (~30 ms),
        # so without a deadline check the loop would take about 30 s.
        site.robots("User-agent: *\nDisallow: /x\n" + ("Disallow: /" + "*a" * 50 + "b\n") * 4_000)
        started = time.monotonic()
        result = await run(site, max_seconds=1.0)
        assert result.stopped == "time_limit"
        assert time.monotonic() - started < 2.5
        assert 0 < result.skipped["robots"] < len(links)
        # The links fill the queue budget, so no sitemap is fetched; no page after "/" is either.
        assert site.paths() == ["/robots.txt", "/"]

    @pytest.mark.parametrize(
        ("agent", "applies"),
        [("AutoMarketerBot/1.0", True), ("automarketerbot", True), ("AutoMarketerBotX", False)],
    )
    async def test_nfr_c2_7_user_agent_line_matches_our_product_token(
        self, agent: str, applies: bool
    ) -> None:
        site = Site().add_html("/", "/private/a", "/public")
        site.add_html("/private/a")
        site.add_html("/public")
        site.robots(f"User-agent: *\nAllow: /\n\nUser-agent: {agent}\nDisallow: /private\n")
        await run(site)
        assert ("/private/a" in site.paths()) is not applies

    async def test_nfr_c2_7_utf8_bom_does_not_hide_the_first_group(self) -> None:
        site = Site().add_html("/", "/private/a", "/public")
        site.add_html("/private/a")
        site.add_html("/public")
        site.robots("﻿User-agent: *\nDisallow: /private\n")  # encoded with the EF BB BF BOM
        result = await run(site)
        assert "/private/a" not in site.paths()
        assert result.skipped["robots"] == 1

    async def test_nfr_c2_7_5xx_or_unreachable_robots_on_another_host_blocks_it(self) -> None:
        site = Site().add_html(
            "/", "https://shop.example.com/a", "https://blog.example.com/b", "/about"
        )
        site.add_html("/about")
        site.add_html("/a", host="shop.example.com")
        site.add_html("/b", host="blog.example.com")
        site.robots("down", host="shop.example.com", status=503)
        site.unresolvable.add("blog.example.com")
        result = await run(site)
        assert site.paths("shop.example.com") == ["/robots.txt"]
        assert site.paths("blog.example.com") == []
        assert result.skipped["robots"] == 2
        assert stored(result) == ["https://example.com/", "https://example.com/about"]

    async def test_nfr_c2_7_robots_is_requested_once_per_host(self) -> None:
        site = Site().add_html(
            "/",
            "https://shop.example.com/a",
            "https://shop.example.com/b",
            "/about",
            "/menu",
        )
        site.add_html("/a", host="shop.example.com")
        site.add_html("/b", host="shop.example.com")
        site.add_html("/about")
        site.add_html("/menu")
        await run(site)
        robots = [r.host for r in site.requests if r.path == "/robots.txt"]
        assert sorted(robots) == ["example.com", "shop.example.com"]

    async def test_nfr_c2_12_every_request_carries_the_user_agent(self) -> None:
        site = default_site()
        site.robots("Sitemap: https://example.com/sitemap.xml\n")
        await run(site)
        assert {"/robots.txt", "/sitemap.xml", "/"} <= set(site.paths())
        assert {r.headers["user-agent"] for r in site.requests} == {UA}

    @pytest.mark.parametrize("kind", ["bomb", "external"])
    async def test_nfr_c2_13_hostile_sitemap_xml_is_ignored(self, kind: str) -> None:
        if kind == "bomb":
            lols = "".join(
                f'<!ENTITY l{i} "{f"&l{i - 1};" * 10}">' if i else '<!ENTITY l0 "lol">'
                for i in range(10)
            )
            xml = (
                f"<?xml version='1.0'?><!DOCTYPE urlset [{lols}]>"
                "<urlset><url><loc>&l9;</loc></url></urlset>"
            )
        else:
            xml = (
                '<?xml version="1.0"?><!DOCTYPE urlset [<!ENTITY x SYSTEM "http://other.com/x">]>'
                "<urlset><url><loc>&x;</loc></url></urlset>"
            )
        site = Site().add_html("/", "/about")
        site.add_html("/about")
        site.add("/sitemap.xml", xml.encode(), content_type="application/xml")
        started = time.monotonic()
        result = await run(site)
        assert time.monotonic() - started < 2
        assert stored(result) == ["https://example.com/", "https://example.com/about"]
        assert "other.com" not in page_hosts(site)

    @pytest.mark.parametrize("kind", ["attlist_default", "entity_in_loc"])
    async def test_nfr_c2_13_sitemap_dtd_cannot_amplify_memory(self, kind: str) -> None:
        if kind == "attlist_default":
            # Every <x/> gets its own copy of the 20,000-character default value.
            head = f'<!DOCTYPE urlset [<!ATTLIST x a CDATA "{"d" * 20_000}">]><urlset>'.encode()
            body = head + b"<x/>" * ((MIB2 - len(head) - 9) // 4) + b"</urlset>"
        else:
            # 8,000 references to a 20,000-character entity; the comments keep expat's
            # amplification ratio under its limit.
            head = f'<!DOCTYPE urlset [<!ENTITY e "{"e" * 20_000}">]><urlset>'.encode()
            tail = b"<url><loc>" + b"&e;" * 8000 + b"</loc></url></urlset>"
            body = head + b"<!---->" * ((MIB2 - len(head) - len(tail)) // 7) + tail
        assert len(body) <= MIB2
        site = Site().add_html("/", "/about")
        site.add_html("/about")
        site.add("/sitemap.xml", body, content_type="application/xml")
        result, elapsed, peak = await bounded(site)
        assert peak < 32 * 1024 * 1024
        assert elapsed < 5
        assert stored(result) == ["https://example.com/", "https://example.com/about"]
        assert "/sitemap.xml" in site.paths()
