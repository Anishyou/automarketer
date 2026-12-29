/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { Providers } from "@/app/providers";
import AppLayout from "../layout";
import { Toaster } from "@/components/ui/toast";
import { ApiReview } from "./api-review";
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
const approved = (p: Json) => ({ ...p, status: "approved", version: (p.version as number) + 1 });
const hold = () => {
  let release!: () => void;
  const gate = new Promise<void>((r) => (release = r));
  return { gate, release };
};

let calls: Call[];
let routes: Record<string, (c: Call) => Response | Promise<Response>>;
const count = (key: string) => calls.filter((c) => `${c.method} ${c.path}` === key).length;
const bodies = (key: string) =>
  calls.filter((c) => `${c.method} ${c.path}` === key).map((c) => c.body);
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
const tick = (ms = 100) => new Promise((r) => setTimeout(r, ms));
const main = () => within(screen.getByRole("main"));
const card = () => screen.getByRole("article");
const inCard = () => within(card());
const heading = () => card().querySelector("h2");
const showing = (id: string) => expect(card()).toHaveTextContent(`Caption ${id}.`);
const queue = () => within(screen.getByRole("list", { name: "Queue" }));
const item = (text: string) => queue().getByText(text).closest("li") as HTMLElement;
const h1 = () => screen.getByRole("heading", { level: 1, name: "Review" });
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const click = (name: string | RegExp) => fireEvent.click(button(name));
const inToast = (el: Element) => el.closest('[role="region"]') !== null;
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

// Round 2 review findings, each on the real route.
const P1 = post("p1");
const P2 = post("p2", { starts_at: "2026-10-24T17:30:00Z" });
const P3 = post("p3", { starts_at: "2026-10-25T18:00:00Z" });
// Pulse Club (Pacific/Auckland): Fri 23 Oct 18:00 there is 05:00 UTC.
const Q1 = post("q1", { brand_id: "b2", starts_at: "2026-10-23T05:00:00Z" });
const RECHECK = flag("recheck_pending", "block", "Checking your changes. Try again in a moment.");
const MODERATION = flag("moderation_failed", "block", "We couldn't run the safety check.");
const BANNED = flag("banned_word", "block", "Uses a banned word.", "cheapest");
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
const asset = (id: string, alt: string, extra: Json = {}) => ({
  id,
  brand_id: "b1",
  parent_id: null,
  variant: "original",
  type: "image",
  source: "uploaded",
  name: `${id}.jpg`,
  content_type: "image/jpeg",
  size_bytes: 1000,
  width: 1080,
  height: 1350,
  colours: [],
  focal: null,
  tags: [],
  alt_text: alt,
  origin_url: null,
  rights_confirmed_at: null,
  rights_confirmed_by: null,
  created_by: "u1",
  created_at: "2026-10-01T10:00:00Z",
  updated_at: "2026-10-01T10:00:00Z",
  derived: [],
  ...extra,
});
const brandOf = (c: Call) => new URLSearchParams(c.search).get("brand_id");
const cursorOf = (c: Call) => new URLSearchParams(c.search).get("cursor");
const filterTo = (name: string) =>
  fireEvent.click(
    within(screen.getByRole("group", { name: "Brand" })).getByRole("button", { name }),
  );
const toastUndo = () => screen.getAllByRole("button", { name: "Undo" }).find(inToast)!;
const live = () => document.querySelector("p.sr-only[aria-live]")!;
const banner = (text: string) =>
  screen.getByText(text).closest("[data-slot=banner]") as HTMLElement;
const openEdit = async () => {
  click("Edit");
  return inCard().findByRole("textbox", { name: "Caption" }, SLOW);
};
const type = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } });
const save = () => fireEvent.click(inCard().getByRole("button", { name: "Save changes" }));

describe("FR-G1 review queue, round 2", () => {
  test("ac19_a_filtered_brand_with_nothing_left_offers_all_brands", async () => {
    let decided = false;
    routes[QUEUE] = (c) =>
      brandOf(c) === "b2"
        ? json(200, queuePage([Q1], null, waitingOf([P1, P2, Q1])))
        : json(200, queuePage(decided ? [P1, P2] : [Q1, P1, P2]));
    routes["POST /v1/posts/q1/approve"] = () => ((decided = true), json(200, approved(Q1)));
    await mount();
    await ready();
    filterTo("Pulse Club");
    await waitFor(() => showing("q1"), SLOW);
    click("Approve");
    const done = await screen.findByRole(
      "heading",
      { name: "Nothing waiting for Pulse Club." },
      SLOW,
    );
    await waitFor(() => expect(document.activeElement).toBe(done));
    expect(screen.queryByText("You're all caught up")).toBeNull();
    click("Show all brands");
    await waitFor(() => showing("p1"), SLOW);
  });

  test("ac7_a_flag_on_two_platforms_shows_once_and_one_on_some_names_them", async () => {
    const claim = flag("unsupported_claim", "warn", "Check this claim.", "Book the 7pm sitting");
    withQueue([
      post("p1", {
        variants: [
          variant({ id: "v1", review_flags: [BANNED, claim] }),
          variant({ id: "v2", platform: "facebook", review_flags: [BANNED] }),
        ],
      }),
    ]);
    await mount();
    await ready();
    await screen.findByText("Uses a banned word.", {}, SLOW);
    expect(screen.getAllByText("Uses a banned word.")).toHaveLength(1);
    expect(banner("Check this claim.")).toHaveTextContent("On Instagram. “Book the 7pm sitting”");
    expect(banner("Uses a banned word.")).not.toHaveTextContent("On ");
  });

  test("ac7_flag_changes_are_announced_once_each_and_a_cleared_check_too", async () => {
    let done = false;
    withQueue([post("p1", {}, { review_flags: [MODERATION] })]);
    const checking = post("p1", { version: 2, pending_job_id: "j9" }, { review_flags: [RECHECK] });
    routes["POST /v1/posts/p1/retry"] = () => json(200, { post: checking, job_id: "j9" });
    routes["GET /v1/jobs/j9"] = () => json(200, job("j9", done ? "succeeded" : "running"));
    routes["GET /v1/posts/p1"] = () => json(200, post("p1", { version: 3 }));
    await mount();
    await ready();
    await screen.findByText("We couldn't run the safety check.", {}, SLOW);
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await waitFor(() => expect(live()).toHaveTextContent("Flags changed. Checking your changes."));
    expect(live().textContent).not.toContain("..");
    done = true;
    await waitFor(() => expect(live()).toHaveTextContent("No flags left."), SLOW);
  }, 15000);

  test("ac9_after_approve_the_next_card_scrolls_to_its_top_and_its_heading_has_focus", async () => {
    withQueue([P1, P2]);
    routes["POST /v1/posts/p1/approve"] = () => json(200, approved(P1));
    await mount();
    await ready();
    click("Approve");
    await waitFor(() => showing("p2"), SLOW);
    await waitFor(() => expect(document.activeElement).toBe(heading()), SLOW);
    const scrolled = vi.mocked(Element.prototype.scrollIntoView);
    expect(scrolled.mock.contexts).toContain(card());
    expect(scrolled).toHaveBeenCalledWith({ block: "start" });
  });

  test("ac9_a_decided_card_shows_its_status_once", async () => {
    withQueue([P1, P2]);
    routes["POST /v1/posts/p1/approve"] = () => json(200, approved(P1));
    await mount();
    await ready();
    click("Approve");
    await waitFor(() => showing("p2"), SLOW);
    press("k");
    await waitFor(() => showing("p1"), SLOW);
    expect(inCard().getAllByText("Approved")).toHaveLength(1);
  });

  test("ac9_an_approve_that_answers_after_the_filter_changed_still_toasts_with_undo", async () => {
    const held = hold();
    routes[QUEUE] = (c) =>
      brandOf(c) === "b2"
        ? json(200, queuePage([Q1], null, waitingOf([P1, Q1])))
        : json(200, queuePage([P1, Q1]));
    routes["POST /v1/posts/p1/approve"] = async () => {
      await held.gate;
      return json(200, approved(P1));
    };
    await mount();
    await ready();
    await waitFor(() => showing("p1"), SLOW);
    click("Approve");
    filterTo("Pulse Club");
    await waitFor(() => showing("q1"), SLOW);
    held.release();
    expect(
      await screen.findByText("Goes out Fri 23 Oct, 18:00 on Instagram.", {}, SLOW),
    ).toBeVisible();
    expect(toastUndo()).toBeVisible();
    showing("q1");
  });

  test("ac9_a_toast_undo_after_the_filter_changed_brings_the_post_back_into_the_list", async () => {
    routes[QUEUE] = (c) =>
      brandOf(c) === "b1"
        ? json(200, queuePage([P2], null, waitingOf([P2, Q1])))
        : json(200, queuePage([P1, P2, Q1]));
    routes["POST /v1/posts/p1/approve"] = () => json(200, approved(P1));
    routes["POST /v1/posts/p1/undo"] = () =>
      json(200, { post: post("p1", { version: 3 }), job_id: null });
    await mount();
    await ready();
    await waitFor(() => showing("p1"), SLOW);
    click("Approve");
    await screen.findByText("Goes out Fri 23 Oct, 18:00 on Instagram.", {}, SLOW);
    filterTo("Nori Kitchen");
    await waitFor(() => showing("p2"), SLOW);
    expect(main().getByText("1 post waiting for you")).toBeVisible();
    fireEvent.click(toastUndo());
    await waitFor(() => showing("p1"), SLOW);
    expect(main().getByText("2 posts waiting for you")).toBeVisible();
    await waitFor(() => expect(document.activeElement).toBe(heading()), SLOW);
  });

  test("ac18_a_decision_made_while_show_more_loads_is_kept", async () => {
    const held = hold();
    routes[QUEUE] = async (c) => {
      if (cursorOf(c) !== "p2")
        return json(200, queuePage([P1, P2], "p2", waitingOf([P1, P2, P3])));
      await held.gate;
      return json(200, queuePage([P3], null, waitingOf([P2, P3])));
    };
    routes["POST /v1/posts/p1/approve"] = () => json(200, approved(P1));
    await mount();
    await ready();
    fireEvent.click(await screen.findByRole("button", { name: "Show more posts" }, SLOW));
    click("Approve");
    await screen.findByText("Goes out Fri 23 Oct, 18:00 on Instagram.", {}, SLOW);
    held.release();
    await queue().findByText("Sun 18:00, Instagram", {}, SLOW);
    expect(within(item("Fri 18:00, Instagram")).getByText("Approved")).toBeInTheDocument();
    expect(main().getByText("2 posts waiting for you")).toBeVisible();
  });

  test("ac18_moving_the_pages_last_post_later_does_not_skip_the_posts_between", async () => {
    routes[QUEUE] = (c) =>
      cursorOf(c) === null
        ? json(200, queuePage([P1, P2], "p2", waitingOf([P1, P2, P3])))
        : json(200, queuePage([P3], null, waitingOf([P1, P2, P3])));
    routes["PATCH /v1/posts/p2"] = () =>
      json(200, {
        post: post("p2", { version: 2, starts_at: "2026-11-30T18:00:00Z" }),
        job_id: null,
      });
    await mount();
    await ready();
    press("j");
    await waitFor(() => showing("p2"), SLOW);
    await openEdit();
    type(
      within(inCard().getByRole("group", { name: "Goes out" })).getByLabelText("Date"),
      "2026-11-30",
    );
    save();
    await screen.findByText("Changes saved", {}, SLOW);
    fireEvent.click(screen.getByRole("button", { name: "Show more posts" }));
    await waitFor(
      () =>
        expect(calls.filter((c) => c.path.endsWith("/review-queue")).map(cursorOf)).toContain("p1"),
      SLOW,
    );
    expect(calls.filter((c) => c.path.endsWith("/review-queue")).map(cursorOf)).not.toContain("p2");
  });

  test("ac4_a_brand_that_left_waiting_after_show_more_keeps_its_zone_and_comes_back_on_undo", async () => {
    routes[QUEUE] = (c) =>
      cursorOf(c) === "p2"
        ? json(200, queuePage([P3], null, waitingOf([P2, P3])))
        : json(200, queuePage([Q1, P2], "p2", waitingOf([Q1, P2, P3])));
    routes["POST /v1/posts/q1/approve"] = () => json(200, approved(Q1));
    routes["POST /v1/posts/q1/undo"] = () =>
      json(200, {
        post: post("q1", { brand_id: "b2", starts_at: Q1.starts_at, version: 3 }),
        job_id: null,
      });
    await mount();
    await ready();
    click("Approve");
    await waitFor(() => showing("p2"), SLOW);
    fireEvent.click(screen.getByRole("button", { name: "Show more posts" }));
    await queue().findByText("Sun 18:00, Instagram", {}, SLOW);
    expect(queue().getByText("Fri 18:00, Instagram")).toBeInTheDocument();
    expect(queue().queryByText("Fri 05:00, Instagram")).toBeNull();
    fireEvent.click(toastUndo());
    await waitFor(() => showing("q1"), SLOW);
    expect(main().getByText("3 posts waiting for you")).toBeVisible();
    expect(
      within(screen.getByRole("group", { name: "Brand" })).getByRole("button", {
        name: "Pulse Club",
      }),
    ).toBeVisible();
  });

  test("ac15_leaving_an_edit_with_changes_asks_first", async () => {
    withQueue([P1, P2]);
    await mount();
    await ready();
    const caption = await openEdit();
    type(caption, "A new caption.");
    fireEvent.click(queue().getByText("Sat 18:30, Instagram"));
    const ask = await screen.findByRole("alertdialog", { name: "Discard your changes?" }, SLOW);
    fireEvent.click(within(ask).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(inCard().getByRole("textbox", { name: "Caption" })).toHaveValue("A new caption.");
    filterTo("Nori Kitchen");
    const again = await screen.findByRole("alertdialog", { name: "Discard your changes?" }, SLOW);
    fireEvent.click(within(again).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    fireEvent.click(queue().getByText("Sat 18:30, Instagram"));
    const last = await screen.findByRole("alertdialog", { name: "Discard your changes?" }, SLOW);
    fireEvent.click(within(last).getByRole("button", { name: "Discard changes" }));
    await waitFor(() => showing("p2"), SLOW);
    expect(inCard().queryByRole("textbox", { name: "Caption" })).toBeNull();
  });

  test("ac9_r_and_e_do_nothing_while_that_posts_approve_is_on_the_way", async () => {
    const held = hold();
    withQueue([P1, P2]);
    routes["POST /v1/posts/p1/approve"] = async () => {
      await held.gate;
      return json(200, approved(P1));
    };
    await mount();
    await ready();
    press("a");
    await tick();
    press("r");
    press("e");
    await tick(300);
    expect(screen.queryByRole("dialog", { name: "Reject this post" })).toBeNull();
    expect(inCard().queryByRole("textbox", { name: "Caption" })).toBeNull();
    held.release();
    await waitFor(() => showing("p2"), SLOW);
    expect(count("POST /v1/posts/p2/reject")).toBe(0);
    expect(bodies("POST /v1/posts/p1/approve")).toEqual([{ base_version: 1 }]);
  });

  test("ac12_shortcuts_work_with_focus_on_the_page_and_a_vanished_control_moves_focus_to_the_card", async () => {
    withQueue([post("p1", {}, { review_flags: [MODERATION] }), P2]);
    const checking = post("p1", { version: 2, pending_job_id: "j9" }, { review_flags: [RECHECK] });
    routes["POST /v1/posts/p1/retry"] = () => json(200, { post: checking, job_id: "j9" });
    routes["GET /v1/jobs/j9"] = () => json(200, job("j9", "running"));
    await mount();
    await ready();
    const again = await screen.findByRole("button", { name: "Check again" }, SLOW);
    again.focus();
    fireEvent.click(again);
    await screen.findByText("Checking your changes", {}, SLOW);
    await waitFor(() => expect(document.activeElement).toBe(heading()), SLOW);
    (document.activeElement as HTMLElement).blur();
    expect(document.activeElement).toBe(document.body);
    fireEvent.keyDown(document.body, { key: "j" });
    await waitFor(() => showing("p2"), SLOW);
  });

  test("ac17_the_check_that_failed_last_is_not_the_one_focused", async () => {
    withQueue([P1]);
    await mount();
    await ready();
    const caption = await openEdit();
    type(caption, "");
    save();
    await waitFor(() => expect(document.activeElement).toBe(caption), SLOW);
    type(caption, "Back again.");
    const tags = inCard().getByRole("textbox", { name: "Hashtags" });
    type(tags, Array.from({ length: 16 }, (_, i) => `#t${i}`).join(" "));
    save();
    expect(await inCard().findByText("Use up to 5 hashtags.", {}, SLOW)).toBeVisible();
    await waitFor(() => expect(document.activeElement).toBe(tags));
  });

  test("ac17_a_photo_description_over_250_characters_is_refused", async () => {
    withQueue([P1]);
    routes["PATCH /v1/posts/p1"] = () => json(200, { post: P1, job_id: null });
    await mount();
    await ready();
    await openEdit();
    type(inCard().getByRole("textbox", { name: "Photo description" }), "a".repeat(251));
    save();
    expect(
      await inCard().findByText("Keep it under 250 characters. It's 251 now.", {}, SLOW),
    ).toBeVisible();
    expect(count("PATCH /v1/posts/p1")).toBe(0);
  });

  test("ac6_the_ai_image_badge_stays_while_editing", async () => {
    withQueue([post("p1", {}, { visual_source: "generated", ai_generated: true })]);
    await mount();
    await ready();
    await openEdit();
    const fig = await screen.findByRole("figure", { name: "Instagram preview" }, SLOW);
    expect(within(fig).getByText("AI image")).toBeVisible();
  });

  test("ac17_the_current_photo_is_described_and_no_photos_waits_for_the_last_page", async () => {
    routes["GET /v1/brands/b1/assets"] = (c) =>
      cursorOf(c) === "a1"
        ? json(200, { items: [asset("a1", "A bowl of ramen")], next_cursor: null })
        : json(200, {
            items: [
              asset("f1", "", { type: "font", name: "Brand.woff2", content_type: "font/woff2" }),
            ],
            next_cursor: "a1",
          });
    withQueue([P1]);
    await mount();
    await ready();
    await openEdit();
    fireEvent.click(inCard().getByRole("button", { name: "Change photo" }));
    const sheet = await screen.findByRole("dialog", { name: "Choose a photo" }, SLOW);
    const more = await within(sheet).findByRole("button", { name: "Show more photos" }, SLOW);
    expect(within(sheet).queryByText("No photos yet. Add some in Assets.")).toBeNull();
    fireEvent.click(more);
    const tile = await within(sheet).findByRole("button", { name: /^A bowl of ramen/ }, SLOW);
    expect(tile).toHaveAccessibleDescription("Current");
  });

  test("ac10_a_check_whose_post_fails_to_load_is_loaded_again", async () => {
    let loads = 0;
    withQueue([post("p1", { pending_job_id: "j1" }, { review_flags: [RECHECK] })]);
    routes["GET /v1/jobs/j1"] = () => json(200, job("j1", "succeeded"));
    routes["GET /v1/posts/p1"] = () =>
      ++loads === 1 ? offline() : json(200, post("p1", { version: 2 }));
    await mount();
    await screen.findByRole("article", {}, SLOW);
    await waitFor(() => expect(loads).toBe(2), SLOW);
    await waitFor(
      () => expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled(),
      SLOW,
    );
    expect(screen.queryByText("We couldn't check your changes")).toBeNull();
  });

  test("ac4_a_failed_profile_reads_brand_without_waiting_for_retries", async () => {
    withQueue([P1]);
    routes["GET /v1/brands/b1/profile"] = () => json(500, err("internal_error"));
    await mount();
    await screen.findByRole("article", {}, SLOW);
    expect(
      await within(card()).findByRole("heading", { name: "Brand" }, { timeout: 2500 }),
    ).toBeVisible();
  });

  test("ac1_signed_in_without_a_workspace_says_so", async () => {
    routes["GET /v1/me"] = () => json(200, { ...ME, memberships: [] });
    render(
      <Providers>
        <Toaster>
          <ApiReview />
        </Toaster>
      </Providers>,
    );
    expect(await screen.findByText("You're not in a workspace yet", {}, SLOW)).toBeVisible();
    expect(screen.queryByText("Loading")).toBeNull();
  });
});
