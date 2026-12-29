/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { Providers } from "@/app/providers";
import AppLayout from "../../../layout";
// @ts-ignore module is built by this job
import * as PageModule from "./page";

// ---- harness ----
const nav = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/brands/b1/analytics",
  useRouter: () => ({ push: nav.push, replace: nav.replace, prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({ id: "b1" }),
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
const ME = {
  id: "u1",
  email: "ada@example.com",
  memberships: [{ workspace_id: "w1", workspace_name: "Ada workspace", role: "owner" }],
};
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
// The server's clock is 2026-11-12 (its default window ends on the 13th, exclusive); the
// browser's clock is pinned a day ahead, so a request built from it would be out of range.
const DEFAULT_FROM = "2026-10-16";
const DEFAULT_TO = "2026-11-13";
const WINDOWS = {
  "28": { from: DEFAULT_FROM, to: DEFAULT_TO, prev: ["2026-09-18", DEFAULT_FROM] },
  "7": { from: "2026-11-06", to: DEFAULT_TO, prev: ["2026-10-30", "2026-11-06"] },
  "90": { from: "2026-08-15", to: DEFAULT_TO, prev: ["2026-05-17", "2026-08-15"] },
};
const overview = (from: string, to: string, extra: Json = {}): Json => ({
  brand_id: "b1",
  timezone: "Europe/London",
  from,
  to,
  posts_published: 0,
  impressions: 0,
  reach: 0,
  engagements: 0,
  engagement_rate: null,
  link_clicks: 0,
  ...extra,
});
const NOW = overview(DEFAULT_FROM, DEFAULT_TO, {
  posts_published: 3,
  impressions: 2000,
  reach: 1000,
  engagements: 50,
  engagement_rate: 0.05,
  link_clicks: 40,
});
const BEFORE = (from: string, to: string) =>
  overview(from, to, {
    posts_published: 2,
    reach: 800,
    engagement_rate: 0.04,
    link_clicks: 20,
  });
const post = { id: "p1", brand_id: "b1", status: "published" };
const hold = () => {
  let release!: () => void;
  const gate = new Promise<void>((r) => (release = r));
  return { gate, release };
};

const OVERVIEW = "/v1/brands/b1/analytics/overview";
const BREAKDOWN = "/v1/brands/b1/analytics/breakdown";
const TOP = "/v1/brands/b1/analytics/top-posts";
const CSV = "/v1/brands/b1/analytics/posts.csv";
const numbers = (extra: Json = {}): Json => ({
  posts: 0,
  reach: null,
  engagements: null,
  saves: null,
  engagement_rate: null,
  ...extra,
});
// Two days with numbers in every window; menu posts and 6pm do best, no format stands out.
const breakdown = (from: string, to: string): Json => ({
  brand_id: "b1",
  timezone: "Europe/London",
  from,
  to,
  platform: null,
  best_pillar: "Menu hero",
  best_format: null,
  best_hour: 18,
  pillars: [{ value: "Menu hero", rated_posts: 4, ...numbers({ engagement_rate: 0.052 }) }],
  formats: [{ value: "image", rated_posts: 4, ...numbers({ engagement_rate: 0.052 }) }],
  hours: [{ value: 18, rated_posts: 3, ...numbers({ engagement_rate: 0.06 }) }],
  days: [
    { date: from, ...numbers({ posts: 1, reach: from === DEFAULT_FROM ? 600 : 500 }) },
    { date: "2026-11-03", ...numbers({ posts: 1, reach: from === DEFAULT_FROM ? 400 : 300 }) },
  ],
});
const topPost = (extra: Json = {}): Json => ({
  post_id: "p1",
  platform: "gbp",
  published_at: "2026-11-02T18:00:00Z",
  url: null,
  text: "Tonkotsu tonight",
  image_url: "https://media.test/ramen.jpg",
  alt_text: "A bowl of ramen",
  pillar: "Menu hero",
  format: "carousel",
  idea: "18 hours in the pot",
  image_prompt: "Ramen, side light",
  reach: 1234,
  engagements: 60,
  saves: null,
  engagement_rate: 0.0486,
  link_clicks: 7,
  cost_usd: 0.04,
  ...extra,
});
let calls: Call[];
let routes: Record<string, (c: Call) => Response | Promise<Response>>;
// What each overview window answers, keyed by "from|to" ("" for no window).
let windows: Record<string, (c: Call) => Response | Promise<Response>>;
let published: unknown[];
let exported: unknown[];

const window_ = (from: string, to: string) => `${from}|${to}`;
const asked = () =>
  calls
    .filter((c) => c.method === "GET" && c.path === OVERVIEW)
    .map((c) => {
      const q = new URLSearchParams(c.search);
      return q.has("from") || q.has("to") ? `${q.get("from")}|${q.get("to")}` : "";
    });
const settle28 = () => {
  windows[""] = () => json(200, NOW);
  windows[window_(...(WINDOWS["28"].prev as [string, string]))] = () =>
    json(200, BEFORE(WINDOWS["28"].prev[0], WINDOWS["28"].prev[1]));
};

beforeEach(() => {
  nav.replace.mockReset();
  nav.push.mockReset();
  calls = [];
  published = [post];
  exported = [];
  windows = {};
  settle28();
  routes = {
    "GET /v1/me": () => json(200, ME),
    "GET /v1/brands/b1/profile": () => json(200, PROFILE),
    "GET /v1/brands/b1/calendar": () =>
      json(200, { brand_id: "b1", timezone: "Europe/London", slots: [] }),
    "GET /v1/brands/b1/social-accounts": () =>
      json(200, {
        items: [
          { platform: "instagram", status: "connected", handle: "@nori", connected_at: null },
          { platform: "facebook", status: "connected", handle: "Nori", connected_at: null },
          { platform: "gbp", status: "connected", handle: "Nori", connected_at: null },
        ],
      }),
    "GET /v1/brands/b1/posts": (c) => {
      const status = new URLSearchParams(c.search).get("status");
      return json(200, {
        items: status === "published" ? published : status === "exported" ? exported : [],
        next_cursor: null,
      });
    },
    [`GET ${BREAKDOWN}`]: (c) => {
      const q = new URLSearchParams(c.search);
      return json(200, breakdown(q.get("from")!, q.get("to")!));
    },
    [`GET ${TOP}`]: () => json(200, { items: [topPost()] }),
    [`GET ${OVERVIEW}`]: (c) => {
      const q = new URLSearchParams(c.search);
      const key = q.has("from") || q.has("to") ? window_(q.get("from")!, q.get("to")!) : "";
      const h = windows[key];
      return h
        ? h(c)
        : json(200, overview(q.get("from") ?? DEFAULT_FROM, q.get("to") ?? DEFAULT_TO, {}));
    },
  };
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
    return h ? h(call) : json(404, err("not_found"));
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
  // Only Date is faked, so waitFor and the query client keep running on real timers.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-11-13T12:00:00Z"));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const mount = async () => {
  const props = { params: Promise.resolve({ id: "b1" }) };
  const page =
    Page.constructor.name === "AsyncFunction"
      ? ((await Page(props)) as ReactNode)
      : createElement(Page as ComponentType<typeof props>, props);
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
const tile = (label: string) => main().getByText(label).parentElement!;
const tiles = async () => {
  await screen.findByText("Posts published", {}, SLOW);
};
const chip = (name: string) => main().getByRole("radio", { name });

describe("FR-I2 minimal overview", () => {
  test("ac23_the_first_request_has_no_window_and_the_previous_window_comes_from_the_servers_dates", async () => {
    expect((PageModule as { metadata?: { title?: unknown } }).metadata?.title).toBe(
      "Analytics · AutoMarketer",
    );
    await mount();
    await tiles();
    expect(asked()[0]).toBe("");
    await waitFor(() => expect(asked()).toContain(window_("2026-09-18", "2026-10-16")), SLOW);
    // The 28-day current window is the default response itself.
    expect(asked()).toEqual(["", window_("2026-09-18", "2026-10-16")]);
  });

  test("ac23_the_tiles_show_the_values_and_the_change_against_the_previous_window", async () => {
    await mount();
    await tiles();
    expect(screen.getByRole("heading", { level: 1, name: "Analytics" })).toBeInTheDocument();
    expect(main().getByText("Last 28 days")).toBeInTheDocument();
    expect(
      main()
        .getAllByRole("link", { name: "Analytics" })
        .some((a) => a.getAttribute("aria-current") === "page"),
    ).toBe(true);
    await waitFor(() => expect(tile("Reach")).toHaveTextContent("1,000"), SLOW);
    expect(tile("Posts published")).toHaveTextContent("3");
    expect(tile("Reach")).toHaveTextContent("Up 25%");
    expect(tile("Engagement rate")).toHaveTextContent("5.0%");
    expect(tile("Engagement rate")).toHaveTextContent("Up 1.0 points");
    expect(tile("Link clicks")).toHaveTextContent("40");
    expect(tile("Link clicks")).toHaveTextContent("Up 100%");
    expect(main().queryByText("Followers gained")).not.toBeInTheDocument();
  });

  test.each(["7", "90"] as const)("ac23_choosing_%s_days_asks_for_its_windows", async (n) => {
    const w = WINDOWS[n];
    await mount();
    await tiles();
    await waitFor(() => expect(asked()).toHaveLength(2), SLOW);
    fireEvent.click(chip(`${n} days`));
    await waitFor(() => {
      expect(asked()).toContain(window_(w.from, w.to));
      expect(asked()).toContain(window_(w.prev[0], w.prev[1]));
    }, SLOW);
    expect(main().getByText(`Last ${n} days`)).toBeInTheDocument();
  });

  test("ac23_deselecting_the_active_chip_keeps_the_period", async () => {
    await mount();
    await tiles();
    expect(chip("28 days")).toHaveAttribute("aria-checked", "true");
    fireEvent.click(chip("28 days"));
    await tick(300);
    expect(chip("28 days")).toHaveAttribute("aria-checked", "true");
    expect(main().getByText("Last 28 days")).toBeInTheDocument();
    expect(asked()).toHaveLength(2);
  });

  test("ac24_null_reach_reads_a_dash_with_no_earlier_numbers", async () => {
    windows[""] = () =>
      json(200, {
        ...NOW,
        posts_published: 2,
        reach: null,
        engagements: null,
        engagement_rate: null,
      });
    windows[window_("2026-09-18", "2026-10-16")] = () =>
      json(200, { ...BEFORE("2026-09-18", "2026-10-16"), reach: null });
    await mount();
    await tiles();
    await waitFor(() => expect(tile("Reach")).toHaveTextContent("—"), SLOW);
    expect(tile("Reach")).toHaveTextContent("No data");
    expect(tile("Reach")).toHaveTextContent("No earlier numbers");
    expect(tile("Posts published")).toHaveTextContent("2");
  });

  test("ac24_a_real_zero_reads_zero_and_a_null_rate_reads_a_dash", async () => {
    windows[""] = () => json(200, { ...NOW, reach: 0, engagements: 0, engagement_rate: null });
    await mount();
    await tiles();
    await waitFor(() => expect(tile("Reach")).toHaveTextContent("0"), SLOW);
    expect(tile("Reach")).not.toHaveTextContent("—");
    expect(tile("Engagement rate")).toHaveTextContent("—");
  });

  test("ac24_a_previous_window_422_reads_no_earlier_numbers_everywhere_with_no_banner", async () => {
    windows[window_("2026-09-18", "2026-10-16")] = () => json(422, err("invalid_range"));
    await mount();
    await tiles();
    await waitFor(() => expect(main().getAllByText("No earlier numbers")).toHaveLength(6), LONG);
    expect(screen.queryByText("Couldn't load the numbers")).not.toBeInTheDocument();
    expect(tile("Reach")).toHaveTextContent("1,000");
  });

  test("ac24_tiles_are_skeletons_until_both_windows_settle", async () => {
    const gate = hold();
    windows[window_("2026-09-18", "2026-10-16")] = async () => {
      await gate.gate;
      return json(200, BEFORE("2026-09-18", "2026-10-16"));
    };
    await mount();
    await waitFor(() => expect(asked()).toHaveLength(2), SLOW);
    await tick(300);
    expect(screen.queryByText("Posts published")).not.toBeInTheDocument();
    expect(screen.getByRole("main").querySelector('[aria-busy="true"]')).not.toBeNull();
    gate.release();
    await tiles();
    expect(tile("Reach")).toHaveTextContent("Up 25%");
  });

  test("ac24_a_period_change_keeps_the_old_tiles_under_aria_busy", async () => {
    await mount();
    await tiles();
    await waitFor(() => expect(tile("Reach")).toHaveTextContent("1,000"), SLOW);
    const gate = hold();
    const w = WINDOWS["7"];
    windows[window_(w.from, w.to)] = async () => {
      await gate.gate;
      return json(200, overview(w.from, w.to, { posts_published: 1, reach: 10 }));
    };
    fireEvent.click(chip("7 days"));
    await waitFor(() => expect(asked()).toContain(window_(w.from, w.to)), SLOW);
    expect(tile("Reach")).toHaveTextContent("1,000");
    expect(tile("Reach").closest('[aria-busy="true"]')).not.toBeNull();
    gate.release();
    await waitFor(() => expect(tile("Reach")).toHaveTextContent("10"), SLOW);
    expect(tile("Reach").closest('[aria-busy="true"]')).toBeNull();
  });

  test("ac25_with_no_published_or_exported_posts_the_empty_state_shows", async () => {
    published = [];
    exported = [];
    // Round 2: the overview agrees (nothing went live), as it would with no such posts.
    windows[""] = () => json(200, overview(DEFAULT_FROM, DEFAULT_TO));
    await mount();
    expect(await screen.findByText("No numbers yet", {}, SLOW)).toBeInTheDocument();
    expect(main().getByText(/first learnings arrive the Monday after/)).toBeInTheDocument();
    expect(main().getByRole("link", { name: "Open the calendar" })).toHaveAttribute(
      "href",
      "/brands/b1/calendar",
    );
    const statuses = calls
      .filter((c) => c.path === "/v1/brands/b1/posts")
      .map((c) => new URLSearchParams(c.search))
      .map((q) => `${q.get("status")}:${q.get("limit")}`);
    expect(statuses.sort()).toEqual(["exported:1", "published:1"]);
  });

  test("ac25_exported_posts_alone_keep_the_tiles_and_chips", async () => {
    published = [];
    exported = [{ ...post, status: "exported" }];
    await mount();
    await tiles();
    expect(main().queryByText("No numbers yet")).not.toBeInTheDocument();
    expect(chip("7 days")).toBeInTheDocument();
  });

  test("ac25_published_posts_with_zeros_in_the_7_day_window_still_show_the_chips", async () => {
    await mount();
    await tiles();
    fireEvent.click(chip("7 days"));
    const w = WINDOWS["7"];
    await waitFor(() => expect(asked()).toContain(window_(w.from, w.to)), SLOW);
    await waitFor(() => expect(tile("Posts published")).toHaveTextContent("0"), SLOW);
    expect(chip("7 days")).toBeInTheDocument();
    expect(chip("28 days")).toBeInTheDocument();
    expect(main().queryByText("No numbers yet")).not.toBeInTheDocument();
  });

  test("ac25_a_disconnected_account_shows_the_reconnect_banner", async () => {
    routes["GET /v1/brands/b1/social-accounts"] = () =>
      json(200, {
        items: [
          { platform: "instagram", status: "connected", handle: "@nori", connected_at: null },
          { platform: "facebook", status: "disconnected", handle: "Nori", connected_at: null },
          { platform: "gbp", status: "not_connected", handle: null, connected_at: null },
        ],
      });
    await mount();
    await tiles();
    const link = await screen.findByRole("link", { name: "Reconnect" }, SLOW);
    expect(link).toHaveAttribute("href", "/settings/social-accounts?brand=b1");
    const note = link.closest('[data-slot="banner"]')!;
    expect(note).toHaveAttribute("data-variant", "warning");
    expect(note).toHaveTextContent("Facebook");
    expect(note).not.toHaveTextContent("Google Business");
    expect(note).not.toHaveTextContent("Instagram");
  });

  test("ac25_a_failing_current_window_shows_the_banner_and_try_again", async () => {
    let broken = true;
    windows[""] = () => (broken ? json(500, err("internal_error")) : json(200, NOW));
    await mount();
    expect(await screen.findByText("Couldn't load the numbers", {}, LONG)).toBeInTheDocument();
    expect(screen.getByText("Check your connection and try again.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Analytics" })).toBeInTheDocument();
    broken = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await tiles();
    expect(tile("Reach")).toHaveTextContent("1,000");
  });

  test("ac25_a_failed_post_live_on_one_platform_keeps_the_tiles", async () => {
    // Its status is failed, so neither list has it, but the overview counts its live variant.
    published = [];
    exported = [];
    await mount();
    await tiles();
    expect(tile("Reach")).toHaveTextContent("1,000");
    expect(main().queryByText("No numbers yet")).not.toBeInTheDocument();
  });

  test("ac25_try_again_that_works_moves_focus_to_the_h1", async () => {
    let broken = true;
    windows[""] = () => (broken ? json(500, err("internal_error")) : json(200, NOW));
    await mount();
    expect(await screen.findByText("Couldn't load the numbers", {}, LONG)).toBeInTheDocument();
    broken = false;
    const button = screen.getByRole("button", { name: "Try again" });
    button.focus();
    fireEvent.click(button);
    await tiles();
    await waitFor(
      () =>
        expect(document.activeElement).toBe(
          screen.getByRole("heading", { level: 1, name: "Analytics" }),
        ),
      SLOW,
    );
  });
});

describe("FR-I2 FR-I3 FR-I6 dashboard", () => {
  const searches = (path: string) =>
    calls.filter((c) => c.path === path).map((c) => new URLSearchParams(c.search));

  test("fr_i2_the_trend_and_what_works_best", async () => {
    await mount();
    await tiles();
    expect(
      main().getByText(
        "Posts from these 2 days reached 1,000 people so far, up 25% on the 2 days before. The best day was 16 Oct, with 600.",
      ),
    ).toBeInTheDocument();
    expect(main().getByRole("table", { name: "Reach by publish day" })).toBeInTheDocument();
    const best = within(await screen.findByRole("region", { name: "What works best" }, SLOW));
    expect(best.getByText("Menu hero").parentElement).toHaveTextContent(
      "5.2% engagement over 4 posts.",
    );
    expect(best.getByText("6pm")).toBeInTheDocument();
    expect(best.getByText("Best format").parentElement).toHaveTextContent(
      "Not clear yetNeeds 3 measured posts each for two formats.",
    );
    // Always 90 days, on every platform.
    expect(searches(BREAKDOWN).some((q) => q.get("from") === "2026-08-15")).toBe(true);
  });

  test("fr_i3_top_posts_link_to_the_post_and_show_what_they_were_made_from", async () => {
    routes[`GET ${TOP}`] = () =>
      json(200, { items: [topPost(), topPost({ post_id: "p2", text: "Two", image_url: null })] });
    await mount();
    await tiles();
    const top = within(main().getByRole("region", { name: "Top posts" }));
    const [first, second] = top.getAllByRole("listitem");
    expect(within(first).getByRole("link", { name: "Tonkotsu tonight" })).toHaveAttribute(
      "href",
      "/posts/p1",
    );
    expect(within(first).getByRole("img")).toHaveAttribute("src", "https://media.test/ramen.jpg");
    expect(within(first).getByText("Reached").parentElement).toHaveTextContent("1,234");
    expect(within(first).getByText("Engagement").parentElement).toHaveTextContent("4.9%");
    expect(within(first).getByText("Saves").parentElement).toHaveTextContent("—");
    expect(within(first).getByText("18 hours in the pot")).toBeInTheDocument();
    expect(within(first).getByText("Ramen, side light")).toBeInTheDocument();
    expect(within(second).queryByRole("img")).not.toBeInTheDocument();
  });

  test("fr_i2_the_platform_filter_reaches_every_number_but_the_best", async () => {
    await mount();
    await tiles();
    fireEvent.click(await main().findByRole("combobox", { name: "Platform" }));
    fireEvent.click(screen.getByRole("option", { name: "Google Business" }));
    // The old numbers are marked until the new ones are here.
    expect(main().getByRole("region", { name: "Top posts" })).toHaveAttribute("aria-busy", "true");
    await waitFor(
      () => expect(main().getByText("Last 28 days on Google Business")).toBeInTheDocument(),
      SLOW,
    );
    await waitFor(() => {
      for (const path of [OVERVIEW, BREAKDOWN, TOP])
        expect(searches(path).some((q) => q.get("platform") === "gbp")).toBe(true);
    }, SLOW);
    expect(
      searches(BREAKDOWN).filter((q) => q.get("from") === "2026-08-15" && q.has("platform")),
    ).toEqual([]);
  });

  test("fr_i6_export_csv_downloads_the_shown_window", async () => {
    let file = "";
    let ok = false;
    routes[`GET ${CSV}`] = () => (ok ? new Response("a,b") : json(500, err("internal_error")));
    vi.stubGlobal(
      "URL",
      Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => {} }),
    );
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      file = this.download;
    });
    await mount();
    await tiles();
    const button = main().getByRole("button", { name: "Export CSV" });
    fireEvent.click(button);
    expect(await screen.findByText("Couldn't export the posts", {}, SLOW)).toBeInTheDocument();
    expect(file).toBe("");
    ok = true;
    fireEvent.click(button);
    expect(await screen.findByText("CSV exported", {}, SLOW)).toBeInTheDocument();
    expect(file).toBe("posts-2026-10-16-to-2026-11-12.csv");
    click.mockRestore();
  });

  test("fr_i2_a_breakdown_that_cant_be_read_offers_try_again", async () => {
    const works = routes[`GET ${BREAKDOWN}`];
    routes[`GET ${BREAKDOWN}`] = () => json(404, err("not_found"));
    await mount();
    expect(await screen.findByText("Couldn't load the numbers", {}, LONG)).toBeInTheDocument();
    routes[`GET ${BREAKDOWN}`] = works;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await tiles();
    expect(main().getByRole("region", { name: "Top posts" })).toBeInTheDocument();
  });
});
