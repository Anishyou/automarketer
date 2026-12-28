/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { Providers } from "@/app/providers";
import AppLayout from "../../layout";
// @ts-ignore module is built by this job
import * as PageModule from "./page";

// ---- harness ----
const nav = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/posts/p1",
  useRouter: () => ({ push: nav.push, replace: nav.replace, prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({ id: "p1" }),
}));

type Comp<P> = (props: P) => unknown;
type Json = Record<string, unknown>;
type Call = { method: string; path: string; search: string; body: Json | undefined };
const Page = (PageModule as { default: unknown }).default as Comp<{
  params: Promise<{ id: string }>;
}>;

const json = (status: number, body: unknown) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const err = (code: string, message = "m", details: unknown = null) => ({
  error: { code, message, details, request_id: "r" },
});
const ME = (role = "owner") => ({
  id: "u1",
  email: "ada@example.com",
  memberships: [{ workspace_id: "w1", workspace_name: "Ada workspace", role }],
});
const PROFILE = {
  version: 1,
  created_at: "2026-10-14T10:00:00Z",
  created_by: "u1",
  note: null,
  job_id: null,
  edited: [],
  fields: {
    name: { value: "Nori Kitchen", confidence: 0.9, evidence: null },
    colours: { value: ["#1F3A2E"], confidence: 0.9, evidence: null },
  },
};
// Auckland is UTC+13 on this date: the slot is Thu 22 Oct in UTC and Fri 23 Oct in the zone.
const ZONE = "Pacific/Auckland";
const STARTS = "2026-10-22T20:00:00Z";
const WENT_OUT = "2026-10-22T20:05:30Z";
const CAPTION: Record<string, string> = {
  instagram: "Tonkotsu tonight on Instagram. #ramen",
  facebook: "Tonkotsu tonight on Facebook, come in.",
  gbp: "Tonkotsu tonight at the counter.",
  linkedin: "Tonkotsu tonight, a note from the team.",
};
const variant = (platform: string, extra: Json = {}): Json => ({
  id: `v-${platform}`,
  platform,
  text: CAPTION[platform],
  hashtags: platform === "instagram" ? ["ramen"] : [],
  caption: CAPTION[platform],
  alt_text: "A bowl of ramen",
  first_comment: null,
  link: null,
  language: "en",
  visual_source: "uploaded",
  asset_id: "a1",
  slide_ids: [],
  ai_generated: false,
  visual_reason: "Your own photo of the dish.",
  review_flags: [],
  ...extra,
});
const post = (extra: Json = {}, platforms = ["instagram", "facebook"]): Json => ({
  id: "p1",
  brand_id: "b1",
  slot_id: "s1",
  job_id: null,
  status: "published",
  version: 3,
  pending_job_id: null,
  starts_at: STARTS,
  pillar: "Menu hero",
  idea: "Tonkotsu, 18 hours in the pot",
  why_now: "First cold week",
  created_at: "2026-10-14T10:00:00Z",
  variants: platforms.map((p) => variant(p)),
  ...extra,
});
const IG_URL = "https://instagram.example/p/abc";
const FB_URL = "https://facebook.example/posts/123";
const attempt = (platform: string, extra: Json = {}): Json => ({
  id: `at-${platform}-${Math.random().toString(36).slice(2, 8)}`,
  platform,
  attempt_no: 1,
  round: 1,
  status: "succeeded",
  idempotency_key: `v-${platform}:1`,
  remote_id: `remote-${platform}`,
  url: platform === "instagram" ? IG_URL : FB_URL,
  export_url: null,
  error: null,
  started_at: "2026-10-22T20:00:10Z",
  finished_at: WENT_OUT,
  unpublished_at: null,
  unpublishable: false,
  ...extra,
});
const failedAttempt = (platform: string, message: string, extra: Json = {}) =>
  attempt(platform, {
    status: "failed",
    remote_id: null,
    url: null,
    error: { code: "rate_limited", message },
    ...extra,
  });
const attempts = (items: Json[], extra: Json = {}) => ({
  status: "published",
  scheduled_for: STARTS,
  publish_at: STARTS,
  published_at: WENT_OUT,
  failure_reason: null,
  items,
  ...extra,
});
const snapshot = (extra: Json = {}): Json => ({
  impressions: null,
  reach: null,
  likes: null,
  comments: null,
  shares: null,
  saves: null,
  clicks: null,
  engagements: null,
  engagement_rate: null,
  ...extra,
});
const mv = (platform: string, latest: Json | null, measured = true): Json => ({
  post_variant_id: `v-${platform}`,
  platform,
  measured,
  published_at: WENT_OUT,
  latest,
  snapshots: latest ? [latest] : [],
});
const metrics = (variants: Json[]) => ({ post_id: "p1", variants });
const clicks = (platforms: { platform: string; links: number; clicks: number }[]) => ({
  post_id: "p1",
  total: platforms.reduce((n, p) => n + p.clicks, 0),
  platforms,
});
const noClicks = clicks([
  { platform: "instagram", links: 0, clicks: 0 },
  { platform: "facebook", links: 0, clicks: 0 },
]);
const hold = () => {
  let release!: () => void;
  const gate = new Promise<void>((r) => (release = r));
  return { gate, release };
};

const POST = "GET /v1/posts/p1";
const ATTEMPTS = "GET /v1/posts/p1/attempts";
const METRICS = "GET /v1/posts/p1/metrics";
const CLICKS = "GET /v1/posts/p1/clicks";
const NOW_ROUTE = "POST /v1/posts/p1/publish-now";

let calls: Call[];
let routes: Record<string, (c: Call) => Response | Promise<Response>>;
const count = (key: string) => calls.filter((c) => `${c.method} ${c.path}` === key).length;
const given = (key: string, status: number, body: unknown) => {
  routes[key] = () => json(status, body);
};
const withData = (p: Json, a: Json, m: Json = metrics([]), c: Json = noClicks) => {
  given(POST, 200, p);
  given(ATTEMPTS, 200, a);
  given(METRICS, 200, m);
  given(CLICKS, 200, c);
};

beforeEach(() => {
  nav.replace.mockReset();
  nav.push.mockReset();
  calls = [];
  routes = {
    "GET /v1/me": () => json(200, ME()),
    "GET /v1/brands/b1/profile": () => json(200, PROFILE),
    "GET /v1/brands/b1/calendar": () => json(200, { brand_id: "b1", timezone: ZONE, slots: [] }),
  };
  withData(
    post(),
    attempts([attempt("instagram"), attempt("facebook")]),
    metrics([mv("instagram", null), mv("facebook", null)]),
  );
  vi.stubGlobal("fetch", async (input: Request | string, init?: RequestInit) => {
    const req = input instanceof Request ? input : new Request(input, init);
    const url = new URL(req.url);
    const text = req.method === "GET" ? "" : await req.clone().text();
    const call = {
      method: req.method,
      path: url.pathname,
      search: url.search,
      body: text ? (JSON.parse(text) as Json) : undefined,
    };
    calls.push(call);
    const h = routes[`${req.method} ${url.pathname}`];
    if (h) return h(call);
    const asset = /^\/v1\/assets\/([^/]+)\/url$/.exec(url.pathname);
    if (asset && req.method === "GET")
      return json(200, {
        url: `https://files.test/${asset[1]}.jpg`,
        expires_at: "2026-10-21T00:00:00Z",
      });
    return json(404, err("not_found"));
  });
  window.matchMedia = ((q: string) => ({
    matches: q === "(min-width: 1024px)",
    media: q,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.setPointerCapture ??= () => {};
  Element.prototype.releasePointerCapture ??= () => {};
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const mount = async () => {
  const page =
    Page.constructor.name === "AsyncFunction"
      ? ((await Page({ params: Promise.resolve({ id: "p1" }) })) as ReactNode)
      : createElement(Page as ComponentType<{ params: Promise<{ id: string }> }>, {
          params: Promise.resolve({ id: "p1" }),
        });
  return render(
    <Providers>
      <AppLayout>{page}</AppLayout>
    </Providers>,
  );
};
const SLOW = { timeout: 6000 };
// A failed query may be retried by the app's query client (three times, with back-off) first.
const LONG = { timeout: 12000 };
const tick = (ms = 150) => new Promise((r) => setTimeout(r, ms));
const main = () => within(screen.getByRole("main"));
const h1 = () => screen.findByRole("heading", { level: 1, name: /^Post for / }, SLOW);
const loaded = async () => {
  await h1();
  return main();
};
const section = (name: string) =>
  screen.getByRole("heading", { level: 2, name }).closest("section")!;
const results = () => screen.getByRole("region", { name: "Results" });
const tile = (label: string) => within(results()).getByText(label).parentElement!;
const hrefs = () =>
  Array.from(document.querySelectorAll("main a[href]")).map((a) => a.getAttribute("href"));
// A disabled button cannot be focused, so its tooltip sits on a wrapping span.
async function tooltipOn(button: HTMLElement) {
  const wrapper = button.parentElement!;
  fireEvent.focus(wrapper);
  fireEvent.pointerMove(wrapper);
  return (await screen.findByRole("tooltip")).textContent;
}
const banner = (title: RegExp | string) =>
  screen
    .getAllByRole("alert")
    .find((a) =>
      typeof title === "string" ? a.textContent?.includes(title) : title.test(a.textContent ?? ""),
    )!;

describe("FR-H6 real post detail", () => {
  test("ac11_published_post_shows_title_in_the_brand_zone_tabs_time_and_one_safe_link", async () => {
    expect((PageModule as { metadata?: { title?: unknown } }).metadata?.title).toBe(
      "Post · AutoMarketer",
    );
    await mount();
    const m = await loaded();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Post for Fri 23 Oct");
    expect(m.getAllByText("Published").length).toBeGreaterThan(0);
    expect(m.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Instagram", "Facebook"]);
    // The caption as the API gives it, not composed again with the hashtags.
    expect(m.getByText(CAPTION.instagram)).toBeInTheDocument();
    fireEvent.mouseDown(m.getByRole("tab", { name: "Facebook" }));
    expect(await m.findByText(CAPTION.facebook)).toBeInTheDocument();
    const went = m.getByText("Went out").parentElement!;
    expect(went).toHaveTextContent("Fri 23 Oct, 09:05");
    const link = document.querySelector(`main a[href="${IG_URL}"]`)!;
    expect(document.querySelectorAll(`main a[href="${IG_URL}"]`)).toHaveLength(1);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noreferrer");
    expect(link).toHaveTextContent("View on Instagram");
    expect(link).toHaveTextContent("(opens in a new tab)");
    expect(
      m.getByText(
        "To take it down, delete it in the Instagram app. Instagram doesn't let us remove posts.",
      ),
    ).toBeInTheDocument();
  });

  test("ac11_an_unsafe_url_renders_no_link_and_the_no_link_sentence", async () => {
    given(
      ATTEMPTS,
      200,
      attempts([attempt("instagram", { url: "javascript:alert(1)" }), attempt("facebook")]),
    );
    await mount();
    const m = await loaded();
    expect(hrefs().some((h) => h?.startsWith("javascript:"))).toBe(false);
    expect(
      m.getByText("Live on Instagram. We don't have a link for it. Find it in the Instagram app."),
    ).toBeInTheDocument();
    expect(hrefs()).toContain(FB_URL);
  });

  test("ac12_attempts_render_in_api_order_with_their_badges_and_messages", async () => {
    given(POST, 200, post({ status: "publishing" }, ["instagram", "facebook", "gbp", "linkedin"]));
    given(
      ATTEMPTS,
      200,
      attempts(
        [
          attempt("instagram"),
          failedAttempt("facebook", "Facebook is slow, try later."),
          attempt("gbp", { status: "publishing", remote_id: null, url: null, finished_at: null }),
          attempt("linkedin", {
            status: "unknown",
            remote_id: null,
            url: null,
            finished_at: null,
          }),
        ],
        { status: "publishing" },
      ),
    );
    await mount();
    await loaded();
    const rows = within(section("Publish attempts")).getAllByRole("listitem");
    expect(rows).toHaveLength(4);
    const want: [string, string][] = [
      ["Instagram", "Published"],
      ["Facebook", "Failed"],
      ["Google Business", "Sending"],
      ["LinkedIn", "Not confirmed"],
    ];
    want.forEach(([name, badge], i) => {
      expect(rows[i]).toHaveTextContent(name);
      expect(rows[i]).toHaveTextContent(badge);
    });
    expect(rows[1]).toHaveTextContent("Facebook is slow, try later.");
    expect(rows[0]).toHaveTextContent("Fri 23 Oct, 09:00");
    // One round: no round label.
    expect(section("Publish attempts")).not.toHaveTextContent("Round");
  });

  test("ac12_two_rounds_show_round_labels_and_keep_the_earlier_failure", async () => {
    given(
      ATTEMPTS,
      200,
      attempts([
        failedAttempt("facebook", "First try failed."),
        attempt("facebook", { attempt_no: 2, round: 2 }),
      ]),
    );
    await mount();
    await loaded();
    const rows = within(section("Publish attempts")).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("Round 1");
    expect(rows[0]).toHaveTextContent("Failed");
    expect(rows[0]).toHaveTextContent("First try failed.");
    expect(rows[1]).toHaveTextContent("Round 2");
    expect(rows[1]).toHaveTextContent("Published");
  });

  test("ac12_no_attempts_say_when_the_first_try_is", async () => {
    given(POST, 200, post({ status: "scheduled" }));
    given(ATTEMPTS, 200, attempts([], { status: "scheduled", published_at: null }));
    await mount();
    const m = await loaded();
    expect(m.getByText("None yet. The first try is Fri 23 Oct, 09:00.")).toBeInTheDocument();
    expect(m.getByText("Goes out").parentElement).toHaveTextContent("Fri 23 Oct, 09:00");
  });

  test("ac13_failed_post_banner_names_the_last_failed_attempts_platform", async () => {
    given(POST, 200, post({ status: "failed" }));
    given(
      ATTEMPTS,
      200,
      attempts(
        [failedAttempt("facebook", "Facebook said no."), failedAttempt("instagram", "IG no.")],
        {
          status: "failed",
          published_at: null,
          failure_reason: "Instagram says the token expired.",
        },
      ),
    );
    await mount();
    const m = await loaded();
    const b = banner("Couldn't publish to Instagram");
    expect(b).toHaveTextContent("Instagram says the token expired.");
    expect(within(b).getByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(within(b).queryByRole("link", { name: "Reconnect" })).not.toBeInTheDocument();
    expect(m.getByText("Was due").parentElement).toHaveTextContent("Fri 23 Oct, 09:00");
  });

  test("ac13_account_disconnected_adds_a_reconnect_link_to_the_brands_settings", async () => {
    given(POST, 200, post({ status: "failed" }));
    given(
      ATTEMPTS,
      200,
      attempts(
        [
          failedAttempt("instagram", "Reconnect Instagram.", {
            error: { code: "account_disconnected", message: "Reconnect Instagram." },
          }),
        ],
        { status: "failed", published_at: null, failure_reason: "Reconnect Instagram." },
      ),
    );
    await mount();
    await loaded();
    const link = within(banner("Couldn't publish to Instagram")).getByRole("link", {
      name: "Reconnect",
    });
    expect(link).toHaveAttribute("href", "/settings/social-accounts?brand=b1");
  });

  test("ac13_a_failed_post_without_variants_has_no_retry_and_says_nothing_is_written", async () => {
    given(POST, 200, post({ status: "failed", variants: [] }));
    given(
      ATTEMPTS,
      200,
      attempts([], {
        status: "failed",
        published_at: null,
        failure_reason: "The post has nothing to publish.",
      }),
    );
    await mount();
    const m = await loaded();
    const b = banner("Couldn't publish");
    expect(b).toHaveTextContent("The post has nothing to publish.");
    expect(within(b).queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
    expect(m.getByText("Nothing is written for this post yet.")).toBeInTheDocument();
    expect(m.queryByRole("tab")).not.toBeInTheDocument();
  });

  test("ac13_a_draft_without_variants_has_no_tabs_and_no_where_row", async () => {
    given(POST, 200, post({ status: "draft", variants: [] }));
    given(ATTEMPTS, 200, attempts([], { status: "draft", publish_at: null, published_at: null }));
    await mount();
    const m = await loaded();
    expect(m.getByText("Nothing is written for this post yet.")).toBeInTheDocument();
    expect(m.queryByRole("tab")).not.toBeInTheDocument();
    expect(m.queryByText("Where")).not.toBeInTheDocument();
  });

  // ---- Retry (publish-now) ----
  const failedPost = () => {
    let status = "failed";
    routes[POST] = () => json(200, post({ status }));
    routes[ATTEMPTS] = () =>
      json(
        200,
        attempts(
          status === "failed" ? [failedAttempt("instagram", "Boom.")] : [attempt("instagram")],
          {
            status,
            published_at: status === "published" ? WENT_OUT : null,
            failure_reason: status === "failed" ? "Boom." : null,
          },
        ),
      );
    return (s: string) => (status = s);
  };
  const retryButton = async () => {
    await loaded();
    return within(banner("Couldn't publish to")).getByRole("button", { name: "Retry" });
  };

  test("ac14_a_double_click_sends_one_publish_now_with_an_empty_body", async () => {
    failedPost();
    const gate = hold();
    routes[NOW_ROUTE] = async () => {
      await gate.gate;
      return json(200, { status: "scheduled", publish_at: STARTS });
    };
    await mount();
    const retry = await retryButton();
    fireEvent.click(retry);
    fireEvent.click(retry);
    await waitFor(() => expect(count(NOW_ROUTE)).toBe(1));
    expect(retry).toHaveAttribute("aria-busy", "true");
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({});
    gate.release();
    await tick(300);
    expect(count(NOW_ROUTE)).toBe(1);
  });

  test("ac14_a_200_toasts_refetches_polls_until_it_settles_and_focuses_the_h1", async () => {
    const setStatus = failedPost();
    routes[NOW_ROUTE] = () => {
      setStatus("scheduled");
      return json(200, { status: "scheduled", publish_at: STARTS });
    };
    await mount();
    const retry = await retryButton();
    const posts0 = count(POST);
    const attempts0 = count(ATTEMPTS);
    fireEvent.click(retry);
    expect(await screen.findByText("Publishing again", {}, SLOW)).toBeInTheDocument();
    expect(
      screen.getByText("It goes out soon. The time on this page is the latest."),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(count(POST)).toBeGreaterThan(posts0);
      expect(count(ATTEMPTS)).toBeGreaterThan(attempts0);
    }, SLOW);
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument(), SLOW);
    expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 }));
    // Polls every 2 s while scheduled, then stops once it has settled.
    const polled = count(POST);
    await waitFor(() => expect(count(POST)).toBeGreaterThan(polled), SLOW);
    setStatus("published");
    // The title's Badge: the attempts list already shows "Published" while it is scheduled.
    await waitFor(
      () =>
        expect(screen.getByRole("heading", { level: 1 }).parentElement).toHaveTextContent(
          "Published",
        ),
      SLOW,
    );
    await tick(300);
    const settled = count(POST);
    await tick(2600);
    expect(count(POST)).toBe(settled);
  });

  test("ac14_outcome_unknown_opens_a_dialog_and_publish_again_confirms", async () => {
    failedPost();
    const bodies: unknown[] = [];
    routes[NOW_ROUTE] = (c) => {
      bodies.push(c.body);
      return bodies.length === 1
        ? json(409, err("outcome_unknown", "We can't tell.", { platforms: ["facebook"] }))
        : json(200, { status: "publishing", publish_at: STARTS });
    };
    await mount();
    fireEvent.click(await retryButton());
    const dialog = await screen.findByRole("alertdialog", {}, SLOW);
    expect(within(dialog).getByText("Check Facebook first")).toBeInTheDocument();
    expect(
      within(dialog).getByText(
        "We can't tell whether this post went out on Facebook. Look for it in the Facebook app. If it's there, don't publish again.",
      ),
    ).toBeInTheDocument();
    expect(document.activeElement).toBe(within(dialog).getByRole("button", { name: "Cancel" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Publish again" }));
    await waitFor(() => expect(bodies).toHaveLength(2), SLOW);
    expect(bodies).toEqual([{}, { confirm_unknown: true }]);
  });

  test("ac14_cancel_in_the_unknown_outcome_dialog_sends_nothing_more", async () => {
    failedPost();
    routes[NOW_ROUTE] = () =>
      json(409, err("outcome_unknown", "We can't tell.", { platforms: ["facebook"] }));
    await mount();
    fireEvent.click(await retryButton());
    const dialog = await screen.findByRole("alertdialog", {}, SLOW);
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    expect(count(NOW_ROUTE)).toBe(1);
  });

  test("ac14_403_toasts_you_cant_publish_posts", async () => {
    failedPost();
    routes[NOW_ROUTE] = () => json(403, err("forbidden"));
    await mount();
    fireEvent.click(await retryButton());
    expect(await screen.findByText("You can't publish posts", {}, SLOW)).toBeInTheDocument();
    expect(screen.getByText("Ask an owner, admin or editor to publish.")).toBeInTheDocument();
  });

  test("ac14_500_toasts_couldnt_retry_and_focus_stays_on_retry", async () => {
    failedPost();
    routes[NOW_ROUTE] = () => json(500, err("internal_error"));
    await mount();
    const retry = await retryButton();
    retry.focus();
    fireEvent.click(retry);
    expect(await screen.findByText("Couldn't retry", {}, SLOW)).toBeInTheDocument();
    expect(screen.getByText("Check your connection and try again.")).toBeInTheDocument();
    await waitFor(() => expect(retry).not.toHaveAttribute("aria-busy", "true"));
    expect(document.activeElement).toBe(retry);
  });

  test("ac14_another_409_toasts_this_post_changed_and_refetches", async () => {
    failedPost();
    routes[NOW_ROUTE] = () => json(409, err("post_not_publishable", "x", { status: "published" }));
    await mount();
    const retry = await retryButton();
    const posts0 = count(POST);
    fireEvent.click(retry);
    expect(await screen.findByText("This post changed", {}, SLOW)).toBeInTheDocument();
    expect(screen.getByText("We've loaded its latest state.")).toBeInTheDocument();
    await waitFor(() => expect(count(POST)).toBeGreaterThan(posts0), SLOW);
  });

  test("ac14_a_viewer_gets_a_disabled_retry_with_its_reason", async () => {
    failedPost();
    routes["GET /v1/me"] = () => json(200, ME("viewer"));
    await mount();
    const retry = await retryButton();
    expect(retry).toBeDisabled();
    expect(await tooltipOn(retry)).toContain("Ask an owner, admin or editor to publish.");
    fireEvent.click(retry);
    expect(count(NOW_ROUTE)).toBe(0);
  });

  test("ac15_an_exported_post_offers_the_download_and_asks_for_no_numbers", async () => {
    const zip = "https://files.test/export-ig.zip";
    given(POST, 200, post({ status: "exported" }, ["instagram"]));
    given(
      ATTEMPTS,
      200,
      attempts([attempt("instagram", { url: null, remote_id: null, export_url: zip })], {
        status: "exported",
      }),
    );
    await mount();
    const m = await loaded();
    expect(m.getAllByText("Exported").length).toBeGreaterThan(0);
    expect(
      m
        .getAllByText("Exported")
        .some((e) => e.parentElement?.textContent?.includes("Fri 23 Oct, 09:05")),
    ).toBe(true);
    const link = m.getByRole("link", { name: "Download the Instagram export" });
    expect(link).toHaveAttribute("href", zip);
    expect(within(section("Publish attempts")).getByText("Exported")).toBeInTheDocument();
    await tick(400);
    expect(count(METRICS)).toBe(0);
    expect(count(CLICKS)).toBe(0);
    expect(screen.queryByRole("region", { name: "Results" })).not.toBeInTheDocument();
  });

  test("ac15_a_mixed_exported_post_shows_the_live_link_the_export_and_results", async () => {
    const zip = "https://files.test/export-fb.zip";
    given(POST, 200, post({ status: "exported" }));
    given(
      ATTEMPTS,
      200,
      attempts(
        [
          attempt("instagram"),
          attempt("facebook", { url: null, remote_id: null, export_url: zip }),
        ],
        {
          status: "exported",
        },
      ),
    );
    given(
      METRICS,
      200,
      metrics([mv("instagram", snapshot({ reach: 10, likes: 2 })), mv("facebook", null, false)]),
    );
    await mount();
    const m = await loaded();
    expect(hrefs()).toContain(IG_URL);
    expect(m.getByRole("link", { name: "Download the Facebook export" })).toHaveAttribute(
      "href",
      zip,
    );
    expect(await screen.findByRole("region", { name: "Results" }, SLOW)).toBeInTheDocument();
  });

  test("ac15_a_failed_post_with_one_live_variant_shows_its_link_and_results", async () => {
    given(POST, 200, post({ status: "failed" }));
    given(
      ATTEMPTS,
      200,
      attempts([attempt("instagram"), failedAttempt("facebook", "Facebook said no.")], {
        status: "failed",
        failure_reason: "Facebook said no.",
      }),
    );
    given(
      METRICS,
      200,
      metrics([mv("instagram", snapshot({ reach: 10, likes: 2 })), mv("facebook", null, false)]),
    );
    await mount();
    await loaded();
    expect(hrefs()).toContain(IG_URL);
    expect(await screen.findByRole("region", { name: "Results" }, SLOW)).toBeInTheDocument();
  });

  test("ac16_while_loading_a_busy_container_inside_main_says_loading", async () => {
    const gate = hold();
    routes[POST] = async () => {
      await gate.gate;
      return json(200, post());
    };
    await mount();
    await waitFor(() => {
      const busy = screen.getByRole("main").querySelector('[aria-busy="true"]');
      expect(busy).not.toBeNull();
      expect(busy).toHaveTextContent("Loading");
    }, SLOW);
    // Nothing needing the post's brand is asked for before the post arrives.
    expect(calls.filter((c) => c.path.startsWith("/v1/brands")).map((c) => c.path)).toEqual([]);
    gate.release();
    await loaded();
    const bad = calls.filter((c) => /\/\/|undefined|null|placeholder/.test(c.path));
    expect(bad).toEqual([]);
  });

  test("ac16_a_404_says_the_post_cant_be_found_and_links_to_review", async () => {
    given(POST, 404, err("post_not_found"));
    await mount();
    expect(await screen.findByText("We can't find this post.", {}, LONG)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Post" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to review" })).toHaveAttribute("href", "/review");
  });

  test.each([
    ["the post", POST],
    ["the calendar zone", "GET /v1/brands/b1/calendar"],
  ])("ac16_a_500_on_%s_shows_the_banner_and_try_again_focuses_the_h1", async (_name, key) => {
    const ok = routes[key];
    let broken = true;
    routes[key] = (c) => (broken ? json(500, err("internal_error")) : ok(c));
    await mount();
    expect(await screen.findByText("Couldn't load this post", {}, LONG)).toBeInTheDocument();
    expect(screen.getByText("Check your connection and try again.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Post" })).toBeInTheDocument();
    broken = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await h1();
    await waitFor(
      () => expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 })),
      SLOW,
    );
  });

  test("ac16_an_attempts_only_failure_keeps_the_tabs_and_offers_try_again", async () => {
    given(ATTEMPTS, 500, err("internal_error"));
    await mount();
    const m = await loaded();
    expect(await m.findByText(/Couldn't load the attempts/, {}, LONG)).toBeInTheDocument();
    expect(m.getAllByRole("tab")).toHaveLength(2);
    expect(
      within(section("Publish attempts")).getByRole("button", { name: "Try again" }),
    ).toBeInTheDocument();
    expect(m.queryByText("Went out")).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Results" })).not.toBeInTheDocument();
  });
});

describe("FR-I3 post results", () => {
  const live = (...v: Json[]) => {
    given(METRICS, 200, metrics(v));
  };

  test("ac17_reach_and_likes_are_summed_over_measured_variants", async () => {
    live(
      mv("instagram", snapshot({ reach: 1200, likes: 80 })),
      mv("facebook", snapshot({ reach: 300, likes: 20 })),
    );
    await mount();
    await loaded();
    await screen.findByRole("region", { name: "Results" }, SLOW);
    await waitFor(() => expect(tile("Reach")).toHaveTextContent("1,500"), SLOW);
    expect(tile("Likes")).toHaveTextContent("100");
  });

  test("ac17_a_null_like_count_is_skipped_and_all_null_reads_dash", async () => {
    live(
      mv("instagram", snapshot({ reach: 5, likes: null })),
      mv("facebook", snapshot({ reach: 5, likes: 20 })),
    );
    await mount();
    await loaded();
    await waitFor(() => expect(tile("Likes")).toHaveTextContent("20"), SLOW);
    cleanup();
    live(
      mv("instagram", snapshot({ reach: 5, likes: null })),
      mv("facebook", snapshot({ reach: 5, likes: null })),
    );
    await mount();
    await loaded();
    await waitFor(() => expect(tile("Likes")).toHaveTextContent("—"), SLOW);
    expect(tile("Likes")).toHaveTextContent("No data");
  });

  test("ac17_numbers_so_far_names_the_platforms_that_have_numbers", async () => {
    live(mv("instagram", snapshot({ reach: 100, likes: 4 })), mv("facebook", null));
    await mount();
    await loaded();
    expect(
      await within(await screen.findByRole("region", { name: "Results" }, SLOW)).findByText(
        "Numbers so far for Instagram.",
        {},
        SLOW,
      ),
    ).toBeInTheDocument();
  });

  test("ac17_pending_reads_show_skeletons_and_never_no_numbers_before_both_settle", async () => {
    const m = hold();
    const c = hold();
    routes[METRICS] = async () => {
      await m.gate;
      return json(200, metrics([mv("instagram", null), mv("facebook", null)]));
    };
    routes[CLICKS] = async () => {
      await c.gate;
      return json(200, noClicks);
    };
    await mount();
    await loaded();
    const region = await screen.findByRole("region", { name: "Results" }, SLOW);
    expect(region.querySelector('[aria-busy="true"]')).not.toBeNull();
    expect(within(region).getByText("Loading")).toBeInTheDocument();
    m.release();
    await tick(400);
    expect(screen.queryByText(/No numbers yet/)).not.toBeInTheDocument();
    c.release();
    expect(
      await screen.findByText("No numbers yet. They arrive within a day of posting.", {}, SLOW),
    ).toBeInTheDocument();
  });

  test("ac17_a_metrics_500_shows_the_message_and_try_again_refetches_only_metrics", async () => {
    let broken = true;
    routes[METRICS] = () =>
      broken
        ? json(500, err("internal_error"))
        : json(
            200,
            metrics([mv("instagram", snapshot({ reach: 7, likes: 1 })), mv("facebook", null)]),
          );
    await mount();
    await loaded();
    expect(await screen.findByText(/Couldn't load the numbers/, {}, LONG)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    const metrics0 = count(METRICS);
    const clicks0 = count(CLICKS);
    broken = false;
    fireEvent.click(within(results()).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(tile("Reach")).toHaveTextContent("7"), SLOW);
    expect(count(METRICS)).toBe(metrics0 + 1);
    expect(count(CLICKS)).toBe(clicks0);
  });
});

describe("FR-I7 post clicks", () => {
  const noSnapshots = () =>
    given(METRICS, 200, metrics([mv("instagram", null), mv("facebook", null)]));

  test("ac18_one_tracked_link_shows_clicks_without_no_numbers_yet", async () => {
    noSnapshots();
    given(CLICKS, 200, clicks([{ platform: "facebook", links: 1, clicks: 1 }]));
    await mount();
    await loaded();
    await screen.findByRole("region", { name: "Results" }, SLOW);
    await waitFor(() => expect(tile("Clicks")).toHaveTextContent("1"), SLOW);
    expect(screen.queryByText(/No numbers yet/)).not.toBeInTheDocument();
  });

  test("ac18_only_one_platform_with_links_has_no_per_platform_caption", async () => {
    noSnapshots();
    given(
      CLICKS,
      200,
      clicks([
        { platform: "instagram", links: 0, clicks: 0 },
        { platform: "facebook", links: 1, clicks: 2 },
      ]),
    );
    await mount();
    await loaded();
    await waitFor(() => expect(tile("Clicks")).toHaveTextContent("2"), SLOW);
    expect(within(results()).queryByText(/Clicks:/)).not.toBeInTheDocument();
  });

  test("ac18_two_platforms_with_links_list_their_clicks_in_api_order", async () => {
    noSnapshots();
    given(
      CLICKS,
      200,
      clicks([
        { platform: "instagram", links: 1, clicks: 3 },
        { platform: "facebook", links: 1, clicks: 2 },
      ]),
    );
    await mount();
    await loaded();
    expect(
      await within(await screen.findByRole("region", { name: "Results" }, SLOW)).findByText(
        "Clicks: Instagram 3, Facebook 2",
        {},
        SLOW,
      ),
    ).toBeInTheDocument();
    expect(tile("Clicks")).toHaveTextContent("5");
  });

  test("ac18_a_tracked_link_with_no_clicks_still_shows_a_zero_tile", async () => {
    noSnapshots();
    given(CLICKS, 200, clicks([{ platform: "instagram", links: 1, clicks: 0 }]));
    await mount();
    await loaded();
    await waitFor(() => expect(tile("Clicks")).toHaveTextContent("0"), SLOW);
  });

  test("ac18_no_tracked_links_and_no_snapshot_shows_no_numbers_yet_and_no_clicks_tile", async () => {
    noSnapshots();
    given(CLICKS, 200, noClicks);
    await mount();
    await loaded();
    expect(
      await screen.findByText("No numbers yet. They arrive within a day of posting.", {}, SLOW),
    ).toBeInTheDocument();
    expect(within(results()).queryByText("Clicks")).not.toBeInTheDocument();
  });
});

describe("Round 2 fixes", () => {
  const failedPost = () => {
    given(POST, 200, post({ status: "failed" }));
    given(
      ATTEMPTS,
      200,
      attempts([failedAttempt("instagram", "Boom.")], {
        status: "failed",
        published_at: null,
        failure_reason: "Boom.",
      }),
    );
  };
  const retryButton = async () => {
    await loaded();
    return within(banner("Couldn't publish to")).getByRole("button", { name: "Retry" });
  };
  const unknownDialog = async (platforms = ["facebook"]) => {
    failedPost();
    routes[NOW_ROUTE] = () => json(409, err("outcome_unknown", "We can't tell.", { platforms }));
    await mount();
    const retry = await retryButton();
    retry.focus();
    fireEvent.click(retry);
    return { retry, dialog: await screen.findByRole("alertdialog", {}, SLOW) };
  };

  test("ac14_the_attempts_keep_polling_on_their_own_status_after_the_post_settles", async () => {
    failedPost();
    let sent = false;
    let attemptsSince = 0;
    routes[NOW_ROUTE] = () => {
      sent = true;
      return json(200, { status: "scheduled", publish_at: STARTS });
    };
    // The post read already says published; the attempts read lags one answer behind.
    routes[POST] = () => json(200, post({ status: sent ? "published" : "failed" }));
    routes[ATTEMPTS] = () => {
      if (!sent)
        return json(
          200,
          attempts([failedAttempt("instagram", "Boom.")], {
            status: "failed",
            published_at: null,
            failure_reason: "Boom.",
          }),
        );
      attemptsSince += 1;
      return attemptsSince === 1
        ? json(200, attempts([], { status: "scheduled", published_at: null }))
        : json(200, attempts([attempt("instagram")]));
    };
    await mount();
    fireEvent.click(await retryButton());
    await waitFor(() => expect(attemptsSince).toBeGreaterThan(0), SLOW);
    expect(await screen.findByText("Went out", {}, SLOW)).toBeInTheDocument();
    expect(hrefs()).toContain(IG_URL);
  });

  test("ac14_cancel_in_the_unknown_outcome_dialog_returns_focus_to_retry", async () => {
    const { retry, dialog } = await unknownDialog();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    await waitFor(() => expect(document.activeElement).toBe(retry), SLOW);
  });

  test("ac14_escape_in_the_unknown_outcome_dialog_returns_focus_to_retry", async () => {
    const { retry, dialog } = await unknownDialog();
    fireEvent.keyDown(dialog, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    await waitFor(() => expect(document.activeElement).toBe(retry), SLOW);
  });

  test("ac14_the_unknown_outcome_dialog_says_apps_for_two_platforms", async () => {
    const { dialog } = await unknownDialog(["instagram", "facebook"]);
    expect(
      within(dialog).getByText(
        "We can't tell whether this post went out on Instagram and Facebook. Look for it in the Instagram and Facebook apps. If it's there, don't publish again.",
      ),
    ).toBeInTheDocument();
  });

  test("ac16_a_failed_refetch_keeps_the_loaded_post", async () => {
    failedPost();
    routes[NOW_ROUTE] = () => json(409, err("post_not_publishable", "x", { status: "failed" }));
    await mount();
    const retry = await retryButton();
    const posts0 = count(POST);
    given(POST, 403, err("forbidden"));
    fireEvent.click(retry);
    expect(await screen.findByText("This post changed", {}, SLOW)).toBeInTheDocument();
    await waitFor(() => expect(count(POST)).toBeGreaterThan(posts0), SLOW);
    await tick(300);
    expect(screen.queryByText("Couldn't load this post")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Post for Fri 23 Oct");
    expect(main().getAllByRole("tab")).toHaveLength(2);
  });

  test("ac12_a_photo_url_that_fails_for_another_reason_is_not_shown_as_no_photo", async () => {
    routes["GET /v1/assets/a1/url"] = () => json(403, err("forbidden"));
    await mount();
    await loaded();
    await waitFor(() => expect(count("GET /v1/assets/a1/url")).toBeGreaterThan(0), SLOW);
    await tick(300);
    expect(main().queryByText("No photo")).not.toBeInTheDocument();
  });

  test("ac12_a_deleted_photo_404_is_shown_as_no_photo", async () => {
    routes["GET /v1/assets/a1/url"] = () => json(404, err("asset_not_found"));
    await mount();
    await loaded();
    expect(await main().findByText("No photo", {}, SLOW)).toBeInTheDocument();
  });

  test("ac12_stacked_live_and_export_links_are_44px_tall_below_lg", async () => {
    await mount();
    await loaded();
    const links = [IG_URL, FB_URL].map((u) => document.querySelector(`main a[href="${u}"]`)!);
    for (const l of links) expect(l).toHaveClass("min-h-11", "lg:min-h-0");
  });

  test("ac12_a_skipped_post_was_due_and_promises_no_first_try", async () => {
    given(POST, 200, post({ status: "skipped" }));
    given(ATTEMPTS, 200, attempts([], { status: "skipped", publish_at: null, published_at: null }));
    await mount();
    const m = await loaded();
    expect(await m.findByText("Was due", {}, SLOW)).toBeInTheDocument();
    expect(within(section("Publish attempts")).getByText("None yet.")).toBeInTheDocument();
    expect(m.queryByText(/The first try is/)).not.toBeInTheDocument();
  });
});

describe("FR-H6 real post detail remove", () => {
  const UNPUBLISH = "POST /v1/posts/p1/unpublish";
  // 14:30 UTC on 23 Oct is 03:30 on Sat 24 Oct in Auckland: the zone's date differs from UTC's.
  const REMOVED_AT = "2026-10-23T14:30:00Z";
  const REMOVED_LINE = "Removed from Facebook on Sat 24 Oct, 03:30.";
  const removable = (platform = "facebook", extra: Json = {}) =>
    attempt(platform, { unpublishable: true, ...extra });
  const removed = (platform = "facebook") =>
    attempt(platform, { unpublishable: false, unpublished_at: REMOVED_AT });
  const facebookOnly = (items: Json[] = [removable()]) => {
    withData(post({}, ["facebook"]), attempts(items), metrics([mv("facebook", null)]), noClicks);
  };
  const removeButton = async (name: string | RegExp = /^Remove from/) => {
    const m = await loaded();
    return m.getByRole("button", { name });
  };
  const confirmRemoval = async (button: HTMLElement) => {
    button.focus();
    fireEvent.click(button);
    const dialog = await screen.findByRole("alertdialog", {}, SLOW);
    fireEvent.click(within(dialog).getByRole("button", { name: /^Remove from/ }));
    return dialog;
  };
  // The attempts read answers `unpublishable` until the unpublish route has been called.
  const removalFlow = (
    answer: () => Response | Promise<Response> = () =>
      json(200, { platform: "facebook", unpublished_at: REMOVED_AT }),
  ) => {
    let done = false;
    routes[ATTEMPTS] = () => json(200, attempts([done ? removed() : removable()]));
    routes[UNPUBLISH] = async () => {
      const response = await answer();
      if (response.status === 200) done = true;
      return response;
    };
  };

  test("ac25_remove_shares_a_row_with_the_link_and_opens_the_dialog", async () => {
    facebookOnly();
    await mount();
    const button = await removeButton("Remove from Facebook");
    const link = document.querySelector(`main a[href="${FB_URL}"]`)!;
    const row = link.closest(".flex-wrap")!;
    for (const c of ["flex", "flex-wrap", "items-center", "gap-x-3", "gap-y-1"])
      expect(row.classList.contains(c)).toBe(true);
    expect(row.contains(button)).toBe(true);
    fireEvent.click(button);
    const dialog = await screen.findByRole("alertdialog", {}, SLOW);
    expect(within(dialog).getByText("Remove this post from Facebook?")).toBeInTheDocument();
    expect(
      within(dialog).getByText("We delete it on Facebook. You can't undo this."),
    ).toBeInTheDocument();
    expect(
      within(dialog)
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual(["Cancel", "Remove from Facebook"]);
    expect(count(UNPUBLISH)).toBe(0);
  });

  test("ac25_cancel_and_escape_close_the_dialog_with_focus_back_on_remove", async () => {
    facebookOnly();
    await mount();
    const button = await removeButton();
    button.focus();
    fireEvent.click(button);
    let dialog = await screen.findByRole("alertdialog", {}, SLOW);
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    await waitFor(() => expect(document.activeElement).toBe(button), SLOW);
    fireEvent.click(button);
    dialog = await screen.findByRole("alertdialog", {}, SLOW);
    fireEvent.keyDown(dialog, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    await waitFor(() => expect(document.activeElement).toBe(button), SLOW);
    expect(count(UNPUBLISH)).toBe(0);
  });

  test("ac25_confirming_removes_it_toasts_refetches_focuses_the_h1_and_shows_the_removal", async () => {
    facebookOnly();
    removalFlow();
    await mount();
    const button = await removeButton();
    const attempts0 = count(ATTEMPTS);
    await confirmRemoval(button);
    expect(await screen.findByText("Removed from Facebook", {}, SLOW)).toBeInTheDocument();
    await waitFor(() => expect(count(ATTEMPTS)).toBeGreaterThan(attempts0), SLOW);
    const sent = calls.filter((c) => `${c.method} ${c.path}` === UNPUBLISH);
    expect(sent).toHaveLength(1);
    expect(sent[0].body).toEqual({ platform: "facebook" });
    await waitFor(
      () => expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 })),
      SLOW,
    );
    const m = main();
    expect(await m.findByText(REMOVED_LINE, {}, SLOW)).toBeInTheDocument();
    expect(m.getByText("Removed", { selector: "dt" })).toBeInTheDocument();
    expect(m.queryByText("Live post")).not.toBeInTheDocument();
    expect(m.queryByRole("button", { name: /^Remove from/ })).not.toBeInTheDocument();
    expect(document.querySelector(`main a[href="${FB_URL}"]`)).toBeNull();
    const history = within(section("Publish attempts"));
    expect(history.getByText("Removed")).toBeInTheDocument();
    expect(history.queryByText("Published")).not.toBeInTheDocument();
    expect(
      within(results()).getByText("No numbers were collected before it was removed."),
    ).toBeInTheDocument();
    expect(m.queryByText(/To take it down/)).not.toBeInTheDocument();
  });

  test("ac25_a_failed_refetch_after_the_200_keeps_the_removal_on_the_page", async () => {
    facebookOnly();
    let done = false;
    routes[ATTEMPTS] = () =>
      done ? json(500, err("internal_error")) : json(200, attempts([removable()]));
    routes[UNPUBLISH] = () => {
      done = true;
      return json(200, { platform: "facebook", unpublished_at: REMOVED_AT });
    };
    await mount();
    const button = await removeButton();
    const attempts0 = count(ATTEMPTS);
    await confirmRemoval(button);
    await waitFor(() => expect(count(ATTEMPTS)).toBeGreaterThan(attempts0), LONG);
    const m = main();
    expect(await m.findByText(REMOVED_LINE, {}, LONG)).toBeInTheDocument();
    expect(m.queryByRole("button", { name: /^Remove from/ })).not.toBeInTheDocument();
  });

  test("ac25_a_removable_gbp_attempt_posts_gbp", async () => {
    withData(post({}, ["gbp"]), attempts([removable("gbp")]), metrics([mv("gbp", null)]), noClicks);
    routes[UNPUBLISH] = () => json(200, { platform: "gbp", unpublished_at: REMOVED_AT });
    await mount();
    await confirmRemoval(await removeButton(/^Remove from Google/));
    await waitFor(() => expect(count(UNPUBLISH)).toBe(1), SLOW);
    expect(calls.find((c) => c.path === "/v1/posts/p1/unpublish")!.body).toEqual({
      platform: "gbp",
    });
  });

  // AC 26
  const fails = async (answer: () => Response, title: string, description?: string) => {
    facebookOnly();
    routes[UNPUBLISH] = answer;
    await mount();
    const button = await removeButton();
    const attempts0 = count(ATTEMPTS);
    await confirmRemoval(button);
    expect(await screen.findByText(title, {}, SLOW)).toBeInTheDocument();
    if (description) expect(screen.getByText(description)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    await waitFor(() => expect(button).toBeEnabled(), SLOW);
    expect(button).not.toHaveAttribute("aria-busy", "true");
    await waitFor(() => expect(document.activeElement).toBe(button), SLOW);
    expect(count(UNPUBLISH)).toBe(1);
    return attempts0;
  };

  test("ac26_403_toasts_you_cant_remove_posts", async () => {
    await fails(() => json(403, err("forbidden")), "You can't remove posts");
  });

  test("ac26_409_publish_busy_toasts_this_post_is_being_published_without_a_refetch", async () => {
    const attempts0 = await fails(
      () => json(409, err("publish_busy", "Busy.")),
      "This post is being published",
      "Try again in a minute.",
    );
    await tick(300);
    expect(count(ATTEMPTS)).toBe(attempts0);
  });

  test("ac26_502_toasts_couldnt_remove_it_with_the_api_message", async () => {
    await fails(
      () =>
        json(502, err("aggregator_unavailable", "Our publishing partner could not be reached.")),
      "Couldn't remove it",
      "Our publishing partner could not be reached.",
    );
  });

  test("ac26_a_network_failure_toasts_check_your_connection", async () => {
    await fails(
      () => {
        throw new TypeError("offline");
      },
      "Couldn't remove it",
      "Check your connection and try again.",
    );
  });

  test("ac26_409_not_unpublishable_refetches_and_the_button_goes_when_it_says_so", async () => {
    facebookOnly();
    let gone = false;
    routes[ATTEMPTS] = () =>
      json(200, attempts([gone ? attempt("facebook", { unpublishable: false }) : removable()]));
    routes[UNPUBLISH] = () => {
      gone = true;
      return json(409, err("not_unpublishable", "We can't remove this post from Facebook."));
    };
    await mount();
    const button = await removeButton();
    const attempts0 = count(ATTEMPTS);
    await confirmRemoval(button);
    expect(await screen.findByText("Couldn't remove it", {}, SLOW)).toBeInTheDocument();
    await waitFor(() => expect(count(ATTEMPTS)).toBeGreaterThan(attempts0), SLOW);
    await waitFor(
      () => expect(main().queryByRole("button", { name: /^Remove from/ })).not.toBeInTheDocument(),
      SLOW,
    );
    expect(main().getByText("To take it down, delete it in the Facebook app.")).toBeInTheDocument();
    await waitFor(
      () => expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 })),
      SLOW,
    );
  });

  test.each([
    ["409", 409],
    ["502", 502],
  ])("ac26_%s_account_disconnected_offers_a_reconnect_action", async (_name, status) => {
    facebookOnly();
    routes[UNPUBLISH] = () =>
      json(status, err("account_disconnected", "Facebook is no longer connected."));
    await mount();
    await confirmRemoval(await removeButton());
    expect(await screen.findByText("Couldn't remove it", {}, SLOW)).toBeInTheDocument();
    expect(screen.getByText("Facebook is no longer connected.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Reconnect" }));
    const to = "/settings/social-accounts?brand=b1";
    await waitFor(
      () =>
        expect([...nav.push.mock.calls, ...nav.replace.mock.calls].map((c) => c[0])).toContain(to),
      SLOW,
    );
  });

  test("ac26_a_viewer_sees_the_button_disabled_with_its_reason", async () => {
    facebookOnly();
    routes["GET /v1/me"] = () => json(200, ME("viewer"));
    await mount();
    const button = await removeButton();
    expect(button).toBeDisabled();
    expect(await tooltipOn(button)).toContain("Ask an owner, admin or editor to remove posts.");
    fireEvent.click(button);
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(count(UNPUBLISH)).toBe(0);
  });

  test("ac26_an_instagram_only_live_post_says_instagram_cant_be_removed_and_has_no_button", async () => {
    withData(
      post({}, ["instagram"]),
      attempts([attempt("instagram")]),
      metrics([mv("instagram", null)]),
      noClicks,
    );
    await mount();
    const m = await loaded();
    expect(
      m.getByText(
        "To take it down, delete it in the Instagram app. Instagram doesn't let us remove posts.",
      ),
    ).toBeInTheDocument();
    expect(m.queryByRole("button", { name: /^Remove from/ })).not.toBeInTheDocument();
  });

  test("ac26_a_live_facebook_attempt_that_is_not_unpublishable_has_no_doesnt_let_us_suffix", async () => {
    facebookOnly([attempt("facebook", { unpublishable: false })]);
    await mount();
    const m = await loaded();
    expect(m.getByText("To take it down, delete it in the Facebook app.")).toBeInTheDocument();
    expect(m.queryByText(/doesn't let us remove posts/)).not.toBeInTheDocument();
    expect(m.queryByRole("button", { name: /^Remove from/ })).not.toBeInTheDocument();
  });
});

describe("FR-F1 video on the post page", () => {
  const videoPost = () =>
    post(
      {
        status: "needs_review",
        variants: [variant("instagram", { asset_id: "v1", video: true, poster_asset_id: "pp1" })],
      },
      ["instagram"],
    );
  const signs = (id: string, url: string) => {
    routes[`GET /v1/assets/${id}/url`] = () =>
      json(200, { url, expires_at: "2026-10-21T00:00:00Z" });
  };
  const theVideo = () => document.querySelector("main video");

  test("ac17_a_video_variant_plays_the_signed_mp4_with_its_poster_and_no_img_has_the_mp4", async () => {
    withData(videoPost(), attempts([]), metrics([]));
    signs("v1", "https://files.test/v.mp4");
    signs("pp1", "https://files.test/p.jpg");
    await mount();
    await loaded();
    await waitFor(() => expect(theVideo()).not.toBeNull(), SLOW);
    expect(theVideo()).toHaveAttribute("src", "https://files.test/v.mp4");
    await waitFor(
      () => expect(theVideo()).toHaveAttribute("poster", "https://files.test/p.jpg"),
      SLOW,
    );
    const srcs = Array.from(document.querySelectorAll("img")).map((i) => i.getAttribute("src"));
    expect(srcs).not.toContain("https://files.test/v.mp4");
  });

  test("ac17_a_missing_video_shows_no_photo_and_no_video", async () => {
    withData(videoPost(), attempts([]), metrics([]));
    routes["GET /v1/assets/v1/url"] = () => json(404, err("asset_not_found"));
    signs("pp1", "https://files.test/p.jpg");
    await mount();
    await loaded();
    expect(await screen.findByText("No photo", {}, LONG)).toBeVisible();
    expect(theVideo()).toBeNull();
  }, 20000);
});

describe("FR-G3 FR-F8 a rewrite or a video that never arrived", () => {
  const RETRY = "POST /v1/posts/p1/retry";
  const JOB = (id: string) => `GET /v1/jobs/${id}`;
  const job = (id: string, status: string) => given(JOB(id), 200, { id, status });
  const waitsFor = (id: string | null, status = "rejected") =>
    withData(post({ status, pending_job_id: id }), attempts([], { status, published_at: null }));
  const TITLE = "Couldn't write a new version";

  test("ac4_a_dead_rewrite_offers_try_again_then_follows_the_new_job_to_the_new_version", async () => {
    waitsFor("j1");
    job("j1", "dead");
    job("j2", "running");
    routes[RETRY] = () => {
      const next = post({ status: "rejected", pending_job_id: "j2" });
      given(POST, 200, next);
      return json(200, { post: next, job_id: "j2" });
    };
    await mount();
    await loaded();
    expect(await screen.findByText(TITLE, {}, SLOW)).toBeInTheDocument();
    fireEvent.click(within(banner(TITLE)).getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("A new version is being written", {}, SLOW)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
    expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 }));
    expect(count(RETRY)).toBe(1);
    given(POST, 200, post({ status: "needs_review", version: 4 }));
    job("j2", "succeeded");
    expect(await main().findByRole("link", { name: "Review" }, SLOW)).toBeInTheDocument();
    expect(screen.queryByText("A new version is being written")).not.toBeInTheDocument();
    expect(screen.queryByText(TITLE)).not.toBeInTheDocument();
  }, 20000);

  test("ac4_a_waiting_job_says_so_without_a_button", async () => {
    waitsFor("j1", "generating");
    job("j1", "queued");
    await mount();
    await loaded();
    expect(await screen.findByText("The video is being made", {}, SLOW)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
  });

  test("ac4_a_purged_job_and_a_post_without_one_offer_try_again", async () => {
    waitsFor("gone", "generating");
    await mount();
    await loaded();
    expect(await screen.findByText("Couldn't make the video", {}, LONG)).toBeInTheDocument();
    cleanup();
    waitsFor(null);
    await mount();
    await loaded();
    expect(await screen.findByText(TITLE, {}, SLOW)).toBeInTheDocument();
  }, 30000);

  test("ac4_a_version_that_landed_with_the_job_shows_no_banner", async () => {
    waitsFor("j1");
    routes[JOB("j1")] = () => {
      given(POST, 200, post({ status: "needs_review" }));
      return json(200, { id: "j1", status: "succeeded" });
    };
    await mount();
    await loaded();
    expect(await main().findByRole("link", { name: "Review" }, SLOW)).toBeInTheDocument();
    expect(screen.queryByText(TITLE)).not.toBeInTheDocument();
  });

  test("ac4_a_viewer_gets_no_button", async () => {
    waitsFor("j1");
    job("j1", "dead");
    routes["GET /v1/me"] = () => json(200, ME("viewer"));
    await mount();
    await loaded();
    expect(await screen.findByText(TITLE, {}, SLOW)).toBeInTheDocument();
    expect(banner(TITLE)).toHaveTextContent("Ask an owner, admin or editor to try again.");
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
  });

  test("ac4_a_failed_retry_keeps_the_banner_and_a_409_loads_the_latest_state", async () => {
    waitsFor("j1");
    job("j1", "dead");
    given(RETRY, 500, err("internal_error", "Something went wrong."));
    await mount();
    await loaded();
    const button = () => within(banner(TITLE)).getByRole("button", { name: "Try again" });
    await screen.findByText(TITLE, {}, SLOW);
    fireEvent.click(button());
    expect(await screen.findByText("Couldn't retry", {}, SLOW)).toBeInTheDocument();
    await waitFor(() => expect(document.activeElement).toBe(button()), SLOW);
    given(RETRY, 409, err("nothing_to_retry"));
    given(POST, 200, post({ status: "needs_review" }));
    fireEvent.click(button());
    expect(await screen.findByText("This post changed", {}, SLOW)).toBeInTheDocument();
    expect(screen.queryByText(TITLE)).not.toBeInTheDocument();
  }, 20000);
});
