/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { Providers } from "@/app/providers";
import AppLayout from "../layout";
// @ts-ignore module is built by this job
import * as PageModule from "./page";

// ---- harness (the same in every review page test file) ----
const nav = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/review",
  useRouter: () => ({ push: nav.push, replace: nav.replace, prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Comp<P> = (props: P) => unknown;
type Json = Record<string, unknown>;
type Call = { method: string; path: string; search: string; body: Json | undefined };
const Page = (PageModule as { default: unknown }).default as Comp<object>;
const QUEUE = "GET /v1/workspaces/w1/review-queue";
const ZONES: Record<string, string> = { b1: "Europe/London", b2: "Pacific/Auckland" };

const json = (status: number, body: unknown) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const err = (code: string, message = "m", details: unknown = null) => ({
  error: { code, message, details, request_id: "r" },
});
const offline = (): Promise<Response> => Promise.reject(new TypeError("Failed to fetch"));
const ME = {
  id: "u1",
  email: "ada@example.com",
  memberships: [{ workspace_id: "w1", workspace_name: "Ada workspace", role: "owner" }],
};
const profile = (name: string) => ({
  version: 1,
  created_at: "2026-10-14T10:00:00Z",
  created_by: "u1",
  note: null,
  job_id: null,
  edited: [],
  fields: {
    name: { value: name, confidence: 0.9, evidence: null },
    colours: { value: ["#1F3A2E"], confidence: 0.9, evidence: null },
  },
});
const flag = (code: string, level = "warn", message = "A note.", match: string | null = null) => ({
  level,
  code,
  message,
  match,
});
const variant = (extra: Json = {}): Json => {
  const v: Json = {
    id: "v1",
    platform: "instagram",
    text: "Tonkotsu tonight.",
    hashtags: ["ramen", "shoreditch"],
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
  };
  const tags = (v.hashtags as string[]).map((h) => `#${h}`).join(" ");
  return { caption: tags ? `${v.text}\n\n${tags}` : v.text, ...v };
};
// A waiting post; its caption reads "Caption {id}." so the current card can be told apart.
const post = (id: string, extra: Json = {}, v: Json = {}): Json => ({
  id,
  brand_id: "b1",
  slot_id: `s-${id}`,
  job_id: null,
  status: "needs_review",
  version: 1,
  pending_job_id: null,
  starts_at: "2026-10-23T17:00:00Z",
  pillar: "Behind the counter",
  idea: `Idea ${id}`,
  why_now: `Why ${id}`,
  comments: [],
  created_at: "2026-10-14T10:00:00Z",
  variants: [variant({ id: `v-${id}`, text: `Caption ${id}.`, ...v })],
  ...extra,
});
const waitingOf = (items: Json[]) =>
  Object.entries(
    items
      .filter((p) => p.status === "needs_review")
      .reduce<Record<string, number>>((m, p) => {
        const b = p.brand_id as string;
        return { ...m, [b]: (m[b] ?? 0) + 1 };
      }, {}),
  ).map(([brand_id, count]) => ({ brand_id, count, timezone: ZONES[brand_id] ?? "UTC" }));
const queuePage = (items: Json[], next: string | null = null, waiting = waitingOf(items)) => ({
  items,
  next_cursor: next,
  waiting,
});
const job = (id: string, status: string) => ({
  id,
  type: "review_check",
  status,
  progress: status === "succeeded" ? 100 : 0,
  attempts: 1,
  max_attempts: 3,
  cancel_requested: false,
  result: status === "succeeded" ? { outcome: "checked" } : null,
  error: null,
  run_after: "2026-10-20T12:00:00Z",
  created_at: "2026-10-20T12:00:00Z",
  updated_at: "2026-10-20T12:00:00Z",
});
const approved = (p: Json) => ({ ...p, status: "approved", version: (p.version as number) + 1 });
const hold = () => {
  let release!: () => void;
  const gate = new Promise<void>((r) => (release = r));
  return { gate, release };
};

let calls: Call[];
let routes: Record<string, (c: Call) => Response | Promise<Response>>;
const count = (key: string) => calls.filter((c) => `${c.method} ${c.path}` === key).length;
const withQueue = (items: Json[], next: string | null = null, waiting = waitingOf(items)) => {
  routes[QUEUE] = () => json(200, queuePage(items, next, waiting));
};

beforeEach(() => {
  nav.replace.mockReset();
  nav.push.mockReset();
  calls = [];
  routes = {
    "GET /v1/me": () => json(200, ME),
    "GET /v1/brands/b1/profile": () => json(200, profile("Nori Kitchen")),
    "GET /v1/brands/b2/profile": () => json(200, profile("Pulse Club")),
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
    if (h) return h(call);
    // Every asset has a signed URL unless a test says otherwise.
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
  pin("2026-10-20T12:00:00Z");
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

// Only Date is faked, so polling and waitFor keep running on real timers.
const pin = (iso: string) => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(iso));
};
const mount = async () => {
  const page =
    Page.constructor.name === "AsyncFunction"
      ? ((await Page({})) as ReactNode)
      : createElement(Page as ComponentType<object>);
  return render(
    <Providers>
      <AppLayout>{page}</AppLayout>
    </Providers>,
  );
};
const SLOW = { timeout: 6000 };
// A failed query is retried by the app's query client (three times, with back-off) first.
const LONG = { timeout: 12000 };
const tick = (ms = 100) => new Promise((r) => setTimeout(r, ms));
const card = () => screen.getByRole("article");
const showing = (id: string) => expect(card()).toHaveTextContent(`Caption ${id}.`);
const h1 = () => screen.getByRole("heading", { level: 1, name: "Review" });
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const click = (name: string | RegExp) => fireEvent.click(button(name));
// Keys go to whatever has focus inside the screen, else the page heading (both inside its root).
const press = (key: string, init: object = {}) => {
  const a = document.activeElement;
  const inside = a && a !== document.body && screen.getByRole("main").contains(a);
  fireEvent.keyDown(inside ? a : h1(), { key, ...init });
};
const ready = async () => {
  await screen.findByRole("article", {}, SLOW);
  await screen.findByRole("button", { name: "Approve" }, SLOW);
};
// ---- end of harness ----

const P1 = post("p1");
const P2 = post("p2", { starts_at: "2026-10-24T17:30:00Z" });
const RECHECK = flag("recheck_pending", "block", "Checking your changes. Try again in a moment.");
const MODERATION = flag("moderation_failed", "block", "We couldn't run the safety check.");
const banner = (text: string) =>
  screen.getByText(text).closest("[data-slot=banner]") as HTMLElement;
const approve = () => screen.getByRole("button", { name: "Approve" });

describe("FR-G1 real review queue", () => {
  test("ac7_a_warn_flag_is_a_warning_banner", async () => {
    const warn = flag("unsupported_claim", "warn", "Check this claim before it goes out.");
    withQueue([post("p1", {}, { review_flags: [warn] })]);
    await mount();
    await ready();
    expect(await screen.findByText("Check this claim before it goes out.", {}, SLOW)).toBeVisible();
    expect(banner("Check this claim before it goes out.")).toHaveAttribute(
      "data-variant",
      "warning",
    );
    expect(approve()).toBeEnabled();
  });

  test("ac7_a_block_flag_is_a_danger_banner_and_approve_sends_nothing", async () => {
    const block = flag("banned_word", "block", "Uses a banned word.", "cheapest");
    withQueue([post("p1", {}, { review_flags: [block] }), P2]);
    routes["POST /v1/posts/p1/approve"] = () => json(200, approved(P1));
    await mount();
    await ready();
    await screen.findByText("Uses a banned word.", {}, SLOW);
    expect(banner("Uses a banned word.")).toHaveAttribute("data-variant", "danger");
    expect(approve()).toBeDisabled();
    press("a");
    fireEvent.click(approve());
    await tick(300);
    expect(count("POST /v1/posts/p1/approve")).toBe(0);
    showing("p1");
  });

  test("ac7_a_banned_word_flag_shows_its_match", async () => {
    const block = flag("banned_word", "block", "Uses a banned word.", "cheapest");
    withQueue([post("p1", {}, { review_flags: [block] })]);
    await mount();
    await ready();
    await screen.findByText("Uses a banned word.", {}, SLOW);
    expect(within(banner("Uses a banned word.")).getByText(/cheapest/)).toBeVisible();
  });

  test("ac7_a_deleted_photo_blocks_approve_and_change_photo_opens_the_picker", async () => {
    withQueue([P1, P2]);
    routes["GET /v1/assets/a1/url"] = () => json(404, err("asset_not_found"));
    routes["GET /v1/brands/b1/assets"] = () => json(200, { items: [], next_cursor: null });
    routes["POST /v1/posts/p1/approve"] = () => json(200, approved(P1));
    await mount();
    await ready();
    expect(await screen.findByText("This photo was deleted", {}, LONG)).toBeVisible();
    expect(screen.getByText("Choose another photo before approving.")).toBeVisible();
    expect(banner("This photo was deleted")).toHaveAttribute("data-variant", "danger");
    expect(approve()).toBeDisabled();
    press("a");
    await tick(300);
    expect(count("POST /v1/posts/p1/approve")).toBe(0);
    const change = within(banner("This photo was deleted")).getByRole("button", {
      name: "Change photo",
    });
    fireEvent.click(change);
    expect(await screen.findByRole("dialog", { name: "Choose a photo" }, SLOW)).toBeVisible();
  }, 20000);

  test("fr_e2_a_deleted_photo_of_a_carousel_blocks_approve_until_it_is_removed", async () => {
    withQueue([post("p1", {}, { slide_ids: ["s1", "s2"] })]);
    routes["GET /v1/assets/s1/url"] = () => json(200, { url: "https://files.test/s1.jpg" });
    routes["GET /v1/assets/s2/url"] = () => json(404, err("asset_not_found"));
    await mount();
    await ready();
    const title = "A photo in this carousel was deleted";
    expect(await screen.findByText(title, {}, LONG)).toBeVisible();
    expect(approve()).toBeDisabled();
    expect(screen.getByRole("group", { name: "Carousel of 2 photos" })).toBeVisible();
    fireEvent.click(within(banner(title)).getByRole("button", { name: "Edit photos" }));
    const more = await screen.findByRole("list", { name: "More photos" }, SLOW);
    expect(within(more).getByText("Deleted")).toBeVisible();
    fireEvent.click(within(more).getByRole("button", { name: "Remove photo 3" }));
    expect(within(more).queryByText("Deleted")).toBeNull();
  }, 20000);

  test("ac7_check_again_sends_one_retry_and_follows_its_job", async () => {
    let done = false;
    const held = hold();
    withQueue([post("p1", {}, { review_flags: [MODERATION] })]);
    const checking = post("p1", { version: 2, pending_job_id: "j9" }, { review_flags: [RECHECK] });
    routes["POST /v1/posts/p1/retry"] = async () => {
      await held.gate;
      return json(200, { post: checking, job_id: "j9" });
    };
    routes["GET /v1/jobs/j9"] = () => json(200, job("j9", done ? "succeeded" : "running"));
    routes["GET /v1/posts/p1"] = () => json(200, post("p1", { version: 3 }));
    await mount();
    await ready();
    await screen.findByText("We couldn't run the safety check.", {}, SLOW);
    const again = within(banner("We couldn't run the safety check.")).getByRole("button", {
      name: "Check again",
    });
    fireEvent.click(again);
    fireEvent.click(again);
    await tick();
    held.release();
    await waitFor(() => expect(count("GET /v1/jobs/j9")).toBeGreaterThan(0), SLOW);
    expect(count("POST /v1/posts/p1/retry")).toBe(1);
    expect(await screen.findByText("Checking your changes", {}, SLOW)).toBeVisible();
    expect(count("GET /v1/posts/p1")).toBe(0);
    done = true; // the next poll finishes the job
    await waitFor(() => expect(count("GET /v1/posts/p1")).toBe(1), SLOW);
    await waitFor(() => expect(screen.queryByText("Checking your changes")).toBeNull(), SLOW);
    expect(screen.queryByText("We couldn't run the safety check.")).toBeNull();
    expect(approve()).toBeEnabled();
  }, 15000);

  test("ac7_nothing_to_retry_refetches_the_post", async () => {
    withQueue([post("p1", {}, { review_flags: [MODERATION] })]);
    routes["POST /v1/posts/p1/retry"] = () => json(409, err("nothing_to_retry"));
    routes["GET /v1/posts/p1"] = () => json(200, post("p1", { version: 2 }));
    await mount();
    await ready();
    await screen.findByText("We couldn't run the safety check.", {}, SLOW);
    click("Check again");
    await waitFor(() => expect(count("GET /v1/posts/p1")).toBe(1), SLOW);
    await waitFor(
      () => expect(screen.queryByText("We couldn't run the safety check.")).toBeNull(),
      SLOW,
    );
    expect(approve()).toBeEnabled();
  });

  test("ac7_a_failed_check_again_toasts_and_keeps_the_banner", async () => {
    withQueue([post("p1", {}, { review_flags: [MODERATION] })]);
    routes["POST /v1/posts/p1/retry"] = offline;
    await mount();
    await ready();
    await screen.findByText("We couldn't run the safety check.", {}, SLOW);
    click("Check again");
    expect(await screen.findByText("Couldn't check again", {}, SLOW)).toBeVisible();
    expect(screen.getByText("Check your connection and try again.")).toBeVisible();
    expect(screen.getByText("We couldn't run the safety check.")).toBeVisible();
    expect(approve()).toBeDisabled();
  });

  test("ac8_a_pending_check_refetches_the_post_only_when_its_job_ends", async () => {
    let done = false;
    const warn = flag("hashtag_count", "warn", "Uses more hashtags than this platform likes.");
    withQueue([post("p1", { pending_job_id: "j1" }, { review_flags: [RECHECK] }), P2]);
    routes["GET /v1/jobs/j1"] = () => json(200, job("j1", done ? "succeeded" : "running"));
    routes["GET /v1/posts/p1"] = () =>
      json(200, post("p1", { version: 2 }, { review_flags: [warn] }));
    await mount();
    await ready();
    expect(await screen.findByText("Checking your changes", {}, SLOW)).toBeVisible();
    expect(screen.getByText("Approve it when the check is done.")).toBeVisible();
    expect(banner("Checking your changes")).toHaveAttribute("data-variant", "info");
    // Two polls while it runs, and no post GET yet.
    await waitFor(() => expect(count("GET /v1/jobs/j1")).toBeGreaterThanOrEqual(2), SLOW);
    expect(count("GET /v1/posts/p1")).toBe(0);
    done = true; // the next poll finishes the job
    expect(
      await screen.findByText("Uses more hashtags than this platform likes.", {}, SLOW),
    ).toBeVisible();
    expect(screen.queryByText("Checking your changes")).toBeNull();
    expect(count("GET /v1/posts/p1")).toBeGreaterThan(0);
  }, 15000);

  test("ac8_a_dead_job_refetches_and_shows_the_failed_check", async () => {
    withQueue([post("p1", { pending_job_id: "j1" }, { review_flags: [RECHECK] })]);
    routes["GET /v1/jobs/j1"] = () => json(200, job("j1", "dead"));
    routes["GET /v1/posts/p1"] = () =>
      json(200, post("p1", { version: 2, pending_job_id: "j1" }, { review_flags: [RECHECK] }));
    await mount();
    await ready();
    expect(await screen.findByText("We couldn't check your changes", {}, SLOW)).toBeVisible();
    expect(count("GET /v1/posts/p1")).toBeGreaterThan(0);
    const b = banner("We couldn't check your changes");
    expect(b).toHaveAttribute("data-variant", "danger");
    expect(within(b).getByRole("button", { name: "Check again" })).toBeVisible();
  });

  test("ac8_a_missing_job_refetches_and_shows_the_failed_check", async () => {
    withQueue([post("p1", { pending_job_id: "j1" }, { review_flags: [RECHECK] })]);
    routes["GET /v1/jobs/j1"] = () => json(404, err("job_not_found"));
    routes["GET /v1/posts/p1"] = () =>
      json(200, post("p1", { version: 2, pending_job_id: "j1" }, { review_flags: [RECHECK] }));
    await mount();
    await ready();
    expect(await screen.findByText("We couldn't check your changes", {}, LONG)).toBeVisible();
    expect(count("GET /v1/posts/p1")).toBeGreaterThan(0);
    expect(
      within(banner("We couldn't check your changes")).getByRole("button", { name: "Check again" }),
    ).toBeVisible();
  }, 20000);

  test("ac8_a_post_that_is_not_current_sends_no_job_get", async () => {
    const later = { starts_at: "2026-10-24T17:30:00Z", pending_job_id: "j2" };
    withQueue([P1, post("p2", later, { review_flags: [RECHECK] })]);
    await mount();
    await ready();
    await tick(1500);
    expect(calls.some((c) => c.path.startsWith("/v1/jobs/"))).toBe(false);
  });
});
