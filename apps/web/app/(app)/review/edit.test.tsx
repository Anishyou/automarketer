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
// A failed query is retried by the app's query client (three times, with back-off) first.
const LONG = { timeout: 12000 };
const tick = (ms = 100) => new Promise((r) => setTimeout(r, ms));
const card = () => screen.getByRole("article");
const inCard = () => within(card());
const showing = (id: string) => expect(card()).toHaveTextContent(`Caption ${id}.`);
const queue = () => within(screen.getByRole("list", { name: "Queue" }));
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

// Opens on 2026-10-23 18:00 London time, version 3, with a photo and a first comment.
const E1 = post("p1", { version: 3 }, { first_comment: "Ask for chilli oil." });
const P2 = post("p2", { starts_at: "2026-10-24T17:30:00Z" });
const RECHECK = flag("recheck_pending", "block", "Checking your changes. Try again in a moment.");
const PATCH = "PATCH /v1/posts/p1";
const ASSETS = "GET /v1/brands/b1/assets";
const assetOut = (id: string, alt: string, source: string, extra: Json = {}) => ({
  id,
  brand_id: "b1",
  parent_id: null,
  variant: "original",
  type: "image",
  source,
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
  derived: [
    {
      id: `${id}t`,
      variant: "thumbnail",
      content_type: "image/webp",
      width: 320,
      height: 400,
      size_bytes: 100,
    },
  ],
  ...extra,
});
const A1 = assetOut("a1", "A bowl of ramen", "uploaded");
const A2 = assetOut("a2", "The counter at night", "crawled");
const A3 = assetOut("a3", "Chef at the pass", "owner");
const FONT = assetOut("f1", "", "uploaded", {
  type: "font",
  name: "Brand.woff2",
  content_type: "font/woff2",
  derived: [],
});

const field = (name: string) => inCard().getByRole("textbox", { name });
const type = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } });
const openEdit = async () => {
  click("Edit");
  return inCard().findByRole("textbox", { name: "Caption" }, SLOW);
};
const save = () => fireEvent.click(inCard().getByRole("button", { name: "Save changes" }));
const closed = () =>
  waitFor(() => expect(inCard().queryByRole("textbox", { name: "Caption" })).toBeNull(), SLOW);
const saved = (p: Json, job_id: string | null = null) => ({ post: p, job_id });
const savesOk = (p: Json = post("p1", { version: 4 })) => {
  routes[PATCH] = () => json(200, saved(p));
};
// The message shows, nothing is sent, and focus is on the first invalid field.
const refused = async (message: string) => {
  expect(await inCard().findByText(message, {}, SLOW)).toBeVisible();
  await waitFor(() => {
    const first = card().querySelector('[aria-invalid="true"]');
    expect(first).not.toBeNull();
    expect(document.activeElement).toBe(first);
  });
  await tick();
  expect(count(PATCH)).toBe(0);
};
const openPicker = async () => {
  fireEvent.click(inCard().getByRole("button", { name: "Change photo" }));
  return screen.findByRole("dialog", { name: "Choose a photo" }, SLOW);
};
const enabledApprove = () =>
  screen
    .queryAllByRole("button", { name: "Approve" })
    .filter(
      (b) => !(b as HTMLButtonElement).disabled && b.getAttribute("aria-disabled") !== "true",
    );

describe("FR-G2 edit panel and asset swap", () => {
  test("ac13_e_opens_every_field_of_the_variant", async () => {
    withQueue([E1, P2]);
    await mount();
    await ready();
    press("e");
    const caption = await inCard().findByRole("textbox", { name: "Caption" }, SLOW);
    expect(caption).toHaveValue("Caption p1.");
    expect(field("Hashtags")).toHaveValue("#ramen #shoreditch");
    expect(field("First comment")).toHaveValue("Ask for chilli oil.");
    expect(inCard().getByRole("button", { name: "Change photo" })).toBeVisible();
    expect(field("Photo description")).toHaveValue("A bowl of ramen");
    const when = inCard().getByRole("group", { name: "Goes out" });
    expect(within(when).getByLabelText("Date")).toHaveValue("2026-10-23");
    expect(within(when).getByLabelText("Time")).toHaveValue("18:00");
    expect(within(when).getByText(/London time/)).toBeVisible();
    expect(enabledApprove()).toHaveLength(0);
  });

  test("ac13_first_comment_is_instagram_only_and_google_business_has_no_hashtags", async () => {
    withQueue([
      post("f1", {}, { platform: "facebook" }),
      post("g1", { starts_at: "2026-10-24T17:30:00Z" }, { platform: "gbp", hashtags: [] }),
    ]);
    await mount();
    await ready();
    await openEdit();
    expect(field("Hashtags")).toBeVisible();
    expect(inCard().queryByRole("textbox", { name: "First comment" })).toBeNull();
    fireEvent.click(inCard().getByRole("button", { name: "Cancel" }));
    await closed();
    fireEvent.click(queue().getByText("Sat 18:30, Google Business"));
    await waitFor(() => showing("g1"), SLOW);
    await openEdit();
    expect(inCard().queryByRole("textbox", { name: "Hashtags" })).toBeNull();
    expect(inCard().queryByRole("textbox", { name: "First comment" })).toBeNull();
  });

  test("ac13_changing_only_the_hashtags_sends_only_them", async () => {
    withQueue([E1, P2]);
    savesOk();
    await mount();
    await ready();
    await openEdit();
    type(field("Hashtags"), "#ramen, #tonight");
    save();
    await waitFor(() => expect(count(PATCH)).toBe(1), SLOW);
    expect(bodies(PATCH)[0]).toEqual({
      base_version: 3,
      variants: [{ platform: "instagram", hashtags: ["ramen", "tonight"] }],
    });
  });

  test("ac13_nothing_changed_sends_nothing_and_focus_returns_to_edit", async () => {
    withQueue([E1, P2]);
    savesOk();
    await mount();
    await ready();
    await openEdit();
    save();
    await closed();
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "Edit" })),
    );
    await openEdit();
    fireEvent.click(inCard().getByRole("button", { name: "Cancel" }));
    await closed();
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "Edit" })),
    );
    await tick();
    expect(count(PATCH)).toBe(0);
  });

  test("ac13_escape_closes_an_unchanged_form_and_asks_before_discarding_changes", async () => {
    withQueue([E1, P2]);
    await mount();
    await ready();
    let caption = await openEdit();
    fireEvent.keyDown(caption, { key: "Escape" });
    await closed();
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "Edit" })),
    );
    caption = await openEdit();
    type(caption, "Changed words.");
    fireEvent.keyDown(caption, { key: "Escape" });
    const ask = await screen.findByRole("alertdialog", { name: "Discard your changes?" }, SLOW);
    await waitFor(() =>
      expect(document.activeElement).toBe(within(ask).getByRole("button", { name: "Cancel" })),
    );
    expect(within(ask).getByRole("button", { name: "Discard changes" })).toBeVisible();
  });

  test("ac14_base_version_is_the_version_the_form_opened_on", async () => {
    let done = false;
    withQueue([post("p1", { version: 3, pending_job_id: "j1" }, { review_flags: [RECHECK] })]);
    routes["GET /v1/jobs/j1"] = () => json(200, job("j1", done ? "succeeded" : "running"));
    routes["GET /v1/posts/p1"] = () =>
      json(200, post("p1", { version: 4 }, { text: "Server words.", hashtags: ["other"] }));
    savesOk(post("p1", { version: 5 }, { text: "New words." }));
    await mount();
    await ready();
    await openEdit();
    expect(field("Caption")).toHaveValue("Caption p1.");
    done = true; // the next poll finishes the job and the post is fetched at version 4
    await waitFor(() => expect(count("GET /v1/posts/p1")).toBeGreaterThan(0), SLOW);
    await tick(300);
    expect(field("Caption")).toHaveValue("Caption p1.");
    expect(field("Hashtags")).toHaveValue("#ramen #shoreditch");
    type(field("Caption"), "New words.");
    save();
    await waitFor(() => expect(count(PATCH)).toBe(1), SLOW);
    expect(bodies(PATCH)[0]!.base_version).toBe(3);
  }, 15000);

  test("ac15_a_blank_caption_is_refused", async () => {
    withQueue([E1]);
    await mount();
    await ready();
    type(await openEdit(), "   ");
    save();
    await refused("Write a caption.");
    expect(document.activeElement).toBe(field("Caption"));
  });

  test("ac15_the_composed_caption_counts_code_points_against_the_limit", async () => {
    withQueue([E1]);
    savesOk();
    await mount();
    await ready();
    const caption = await openEdit();
    // Text, a blank line, then "#ramen #shoreditch" (18): 2181 + 2 + 18 = 2201.
    type(caption, "😀".repeat(2181));
    save();
    await refused("Keep it under 2200 characters. It's 2201 now.");
    // "👨‍👩‍👧" is five code points: 437 × 5 + 20 = 2205.
    type(caption, "👨‍👩‍👧".repeat(437));
    save();
    await refused("Keep it under 2200 characters. It's 2205 now.");
    type(caption, "😀".repeat(2180)); // exactly 2200
    save();
    await waitFor(() => expect(count(PATCH)).toBe(1), SLOW);
  });

  test("ac15_more_than_5_hashtags_are_refused_on_instagram", async () => {
    withQueue([E1]);
    await mount();
    await ready();
    await openEdit();
    type(field("Hashtags"), Array.from({ length: 6 }, (_, i) => `#tag${i}`).join(" "));
    save();
    await refused("Use up to 5 hashtags.");
    expect(document.activeElement).toBe(field("Hashtags"));
  });

  test("ac15_a_repeated_hashtag_is_refused_whatever_its_case", async () => {
    withQueue([E1]);
    await mount();
    await ready();
    await openEdit();
    type(field("Hashtags"), "#Ramen #ramen");
    save();
    await refused("Use each hashtag once.");
  });

  test("ac15_a_hashtag_over_30_code_points_is_refused_and_16_emoji_are_not", async () => {
    withQueue([E1]);
    savesOk();
    await mount();
    await ready();
    await openEdit();
    type(field("Hashtags"), `#${"a".repeat(31)}`);
    save();
    await refused("Each hashtag can be up to 30 characters.");
    type(field("Hashtags"), `#${"😀".repeat(16)}`);
    save();
    await waitFor(() => expect(count(PATCH)).toBe(1), SLOW);
    expect(bodies(PATCH)[0]!.variants).toEqual([
      { platform: "instagram", hashtags: ["😀".repeat(16)] },
    ]);
  });

  test("ac15_a_hashtag_containing_a_hash_is_refused", async () => {
    withQueue([E1]);
    await mount();
    await ready();
    await openEdit();
    type(field("Hashtags"), "ra#men");
    save();
    await refused("Hashtags can't contain # or spaces.");
  });

  test("ac15_a_changed_time_in_the_past_is_refused", async () => {
    withQueue([E1]);
    await mount();
    await ready();
    await openEdit();
    type(inCard().getByLabelText("Date"), "2026-10-19");
    save();
    await refused("Pick a time in the future, at most 366 days ahead.");
  });

  test("ac15_a_post_with_no_photo_sends_no_alt_text_and_has_no_photo_description", async () => {
    withQueue([
      post("p1", { version: 3 }, { visual_source: "none", asset_id: null, alt_text: "" }),
    ]);
    savesOk();
    await mount();
    await ready();
    const caption = await openEdit();
    expect(inCard().queryByRole("textbox", { name: "Photo description" })).toBeNull();
    type(caption, "New words.");
    save();
    await waitFor(() => expect(count(PATCH)).toBe(1), SLOW);
    expect(bodies(PATCH)[0]).toEqual({
      base_version: 3,
      variants: [{ platform: "instagram", text: "New words." }],
    });
  });

  test("ac15_a_past_slot_caption_edit_sends_no_starts_at", async () => {
    pin("2026-10-24T12:00:00Z");
    withQueue([E1]);
    savesOk();
    await mount();
    await ready();
    type(await openEdit(), "New words.");
    save();
    await waitFor(() => expect(count(PATCH)).toBe(1), SLOW);
    expect(bodies(PATCH)[0]).toEqual({
      base_version: 3,
      variants: [{ platform: "instagram", text: "New words." }],
    });
  });

  test("ac15_first_comment_and_photo_description_carry_their_max_lengths", async () => {
    withQueue([E1]);
    await mount();
    await ready();
    await openEdit();
    expect(field("First comment")).toHaveAttribute("maxlength", "500");
    expect(field("Photo description")).toHaveAttribute("maxlength", "250");
  });

  test("ac16_caption_too_long_is_shown_under_caption", async () => {
    withQueue([E1]);
    routes[PATCH] = () => json(422, err("caption_too_long", "m", { limit: 2200, length: 2301 }));
    await mount();
    await ready();
    type(await openEdit(), "Longer words.");
    save();
    expect(
      await inCard().findByText("Keep it under 2200 characters. It's 2301 now.", {}, SLOW),
    ).toBeVisible();
    expect(field("Caption")).toHaveAttribute("aria-invalid", "true");
  });

  test("ac16_an_unknown_422_asks_to_check_the_values", async () => {
    withQueue([E1]);
    routes[PATCH] = () => json(422, err("variant_not_found"));
    await mount();
    await ready();
    type(await openEdit(), "Longer words.");
    save();
    expect(await inCard().findByText("Check the values and try again.", {}, SLOW)).toBeVisible();
    expect(inCard().getByText("Couldn't save changes")).toBeVisible();
    expect(screen.queryByText(/Check your connection/)).toBeNull();
    expect(field("Caption")).toHaveValue("Longer words.");
  });

  test("ac16_a_version_conflict_keeps_the_typed_values", async () => {
    withQueue([E1]);
    routes[PATCH] = () => json(409, err("post_version_conflict"));
    await mount();
    await ready();
    type(await openEdit(), "Typed words.");
    save();
    expect(await inCard().findByText("Someone changed this post", {}, SLOW)).toBeVisible();
    expect(inCard().getByText("Cancel to load their version, then edit again.")).toBeVisible();
    expect(field("Caption")).toHaveValue("Typed words.");
  });

  test("ac16_not_in_review_closes_the_form_and_loads_the_post", async () => {
    withQueue([E1, P2]);
    routes[PATCH] = () => json(409, err("post_not_in_review"));
    routes["GET /v1/posts/p1"] = () => json(200, post("p1", { status: "approved", version: 4 }));
    await mount();
    await ready();
    type(await openEdit(), "Typed words.");
    save();
    expect(await screen.findByText("This post changed", {}, SLOW)).toBeVisible();
    await closed();
    await waitFor(() => expect(count("GET /v1/posts/p1")).toBe(1), SLOW);
  });

  test("ac16_404_toasts_this_post_was_deleted", async () => {
    withQueue([E1, P2]);
    routes[PATCH] = () => json(404, err("post_not_found"));
    await mount();
    await ready();
    type(await openEdit(), "Typed words.");
    save();
    expect(await screen.findByText("This post was deleted", {}, SLOW)).toBeVisible();
  });

  test("ac16_a_save_with_a_job_closes_the_form_and_shows_the_check", async () => {
    withQueue([E1, P2]);
    const checking = post(
      "p1",
      { version: 4, pending_job_id: "j5" },
      { text: "Typed words.", review_flags: [RECHECK] },
    );
    routes[PATCH] = () => json(200, saved(checking, "j5"));
    routes["GET /v1/jobs/j5"] = () => json(200, job("j5", "running"));
    await mount();
    await ready();
    type(await openEdit(), "Typed words.");
    save();
    expect(await screen.findByText("Changes saved", {}, SLOW)).toBeVisible();
    expect(
      screen.getByText("We're checking them. Approve it when the check is done."),
    ).toBeVisible();
    await closed();
    expect(await screen.findByText("Checking your changes", {}, SLOW)).toBeVisible();
  });

  test("ac16_a_time_only_change_sends_starts_at_and_leaves_approve_enabled", async () => {
    withQueue([E1, P2]);
    savesOk(post("p1", { version: 4, starts_at: "2026-10-23T18:00:00Z" }));
    await mount();
    await ready();
    await openEdit();
    type(inCard().getByLabelText("Time"), "19:00");
    save();
    await waitFor(() => expect(count(PATCH)).toBe(1), SLOW);
    // 19:00 in London on 23 October (BST) is 18:00 UTC.
    expect(bodies(PATCH)[0]).toEqual({ base_version: 3, starts_at: "2026-10-23T18:00:00.000Z" });
    expect(await screen.findByText("Changes saved", {}, SLOW)).toBeVisible();
    expect(
      screen.queryByText("We're checking them. Approve it when the check is done."),
    ).toBeNull();
    await closed();
    expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
    await tick(300);
    expect(calls.some((c) => c.path.startsWith("/v1/jobs/"))).toBe(false);
  });

  test("ac17_the_picker_lists_image_assets_marks_the_current_one_and_shows_more", async () => {
    withQueue([E1]);
    routes[ASSETS] = (c) =>
      new URLSearchParams(c.search).get("cursor") === "a2"
        ? json(200, { items: [A3], next_cursor: null })
        : json(200, { items: [A1, A2, FONT], next_cursor: "a2" });
    await mount();
    await ready();
    await openEdit();
    const sheet = await openPicker();
    const current = await within(sheet).findByRole(
      "button",
      { name: /^A bowl of ramen, Uploaded/ },
      SLOW,
    );
    expect(current.closest('[aria-current="true"]')).not.toBeNull();
    expect(within(sheet).getByText("Current")).toBeVisible();
    const other = within(sheet).getByRole("button", {
      name: "The counter at night, From the website",
    });
    expect(other.closest('[aria-current="true"]')).toBeNull();
    expect(within(sheet).queryByRole("button", { name: /^Brand/ })).toBeNull();
    const first = calls.find((c) => `${c.method} ${c.path}` === ASSETS)!;
    expect(new URLSearchParams(first.search).get("limit")).toBe("100");
    fireEvent.click(within(sheet).getByRole("button", { name: "Show more photos" }));
    await waitFor(
      () =>
        expect(
          calls.some(
            (c) =>
              `${c.method} ${c.path}` === ASSETS &&
              new URLSearchParams(c.search).get("cursor") === "a2",
          ),
        ).toBe(true),
      SLOW,
    );
    const added = await within(sheet).findByRole(
      "button",
      { name: "Chef at the pass, From the owner" },
      SLOW,
    );
    await waitFor(() => expect(document.activeElement).toBe(added));
    expect(within(sheet).queryByRole("button", { name: "Show more photos" })).toBeNull();
  });

  test("ac17_choosing_a_photo_closes_the_sheet_and_saves_its_id_and_alt", async () => {
    withQueue([E1]);
    routes[ASSETS] = () => json(200, { items: [A1, A2], next_cursor: null });
    savesOk();
    await mount();
    await ready();
    await openEdit();
    const sheet = await openPicker();
    fireEvent.click(
      await within(sheet).findByRole(
        "button",
        { name: "The counter at night, From the website" },
        SLOW,
      ),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull(), SLOW);
    await waitFor(() =>
      expect(document.activeElement).toBe(inCard().getByRole("button", { name: "Change photo" })),
    );
    await waitFor(() => expect(count("GET /v1/assets/a2/url")).toBeGreaterThan(0), SLOW);
    const fig = screen.getByRole("figure", { name: "Instagram preview" });
    await waitFor(() =>
      expect(within(fig).getByRole("img")).toHaveAttribute("src", "https://files.test/a2.jpg"),
    );
    expect(field("Photo description")).toHaveValue("The counter at night");
    save();
    await waitFor(() => expect(count(PATCH)).toBe(1), SLOW);
    expect(bodies(PATCH)[0]!.variants).toEqual([
      { platform: "instagram", asset_id: "a2", alt_text: "The counter at night" },
    ]);
  });

  test("ac17_keeping_the_old_alt_on_a_new_photo_still_sends_it", async () => {
    withQueue([E1]);
    routes[ASSETS] = () => json(200, { items: [A1, A2], next_cursor: null });
    savesOk();
    await mount();
    await ready();
    await openEdit();
    const sheet = await openPicker();
    fireEvent.click(
      await within(sheet).findByRole(
        "button",
        { name: "The counter at night, From the website" },
        SLOW,
      ),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull(), SLOW);
    type(field("Photo description"), "A bowl of ramen");
    save();
    await waitFor(() => expect(count(PATCH)).toBe(1), SLOW);
    expect(bodies(PATCH)[0]!.variants).toEqual([
      { platform: "instagram", asset_id: "a2", alt_text: "A bowl of ramen" },
    ]);
  });

  test("fr_e2_photos_added_and_removed_make_the_carousel_that_is_saved", async () => {
    withQueue([post("p1", { version: 3 }, { slide_ids: ["s1"] })]);
    for (const id of ["s1"])
      routes[`GET /v1/assets/${id}/url`] = () => json(200, { url: `https://files.test/${id}.jpg` });
    routes[ASSETS] = () => json(200, { items: [A1, A2], next_cursor: null });
    savesOk();
    await mount();
    await ready();
    await openEdit();
    expect(inCard().getByText("A carousel of 2 photos. It can have up to 5.")).toBeInTheDocument();
    const add = async (name: string) => {
      fireEvent.click(inCard().getByRole("button", { name: "Add a photo" }));
      const sheet = await screen.findByRole("dialog", { name: "Choose a photo" }, SLOW);
      fireEvent.click(await within(sheet).findByRole("button", { name }, SLOW));
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull(), SLOW);
    };
    await add("The counter at night, From the website");
    await waitFor(() =>
      expect(document.activeElement).toBe(inCard().getByRole("button", { name: "Add a photo" })),
    );
    expect(screen.getByRole("group", { name: "Carousel of 3 photos" })).toBeInTheDocument();
    // The one it already has can't go in twice.
    await add("The counter at night, From the website");
    expect(inCard().getByText("Each photo can be in the post once.")).toBeInTheDocument();
    fireEvent.click(inCard().getByRole("button", { name: "Remove photo 2" }));
    expect(screen.getByRole("group", { name: "Carousel of 2 photos" })).toBeInTheDocument();
    save();
    await waitFor(() => expect(count(PATCH)).toBe(1), SLOW);
    expect(bodies(PATCH)[0]!.variants).toEqual([{ platform: "instagram", slide_ids: ["a2"] }]);
  });

  const alternative = (id: string, extra: Json): Json => ({
    id,
    job_id: "j5",
    platform: "instagram",
    kind: "caption",
    text: null,
    hashtags: null,
    first_comment: null,
    asset_id: null,
    alt_text: null,
    ai_generated: false,
    chosen_at: null,
    created_at: "2026-10-20T12:00:00Z",
    ...extra,
  });
  const OTHERS = "/v1/posts/p1/alternatives";

  test("fr_e6_a_chosen_caption_fills_the_form_and_is_saved_like_an_edit", async () => {
    withQueue([E1]);
    routes[`POST ${OTHERS}`] = () => json(202, { post_id: "p1", job_id: "j5" });
    routes["GET /v1/jobs/j5"] = () => json(200, job("j5", "succeeded"));
    routes[`GET ${OTHERS}`] = () =>
      json(200, {
        items: [
          alternative("n1", { text: "One.", hashtags: ["ramen"], first_comment: "Come by." }),
          alternative("n2", { text: "Two.", hashtags: ["ramen", "soho"] }),
          alternative("old", { text: "From an earlier ask.", hashtags: [], job_id: "j4" }),
        ],
      });
    savesOk();
    await mount();
    await ready();
    const caption = await openEdit();
    fireEvent.click(inCard().getByRole("button", { name: "Write 3 other captions" }));
    const list = await inCard().findByRole("list", { name: "Other captions" }, SLOW);
    expect(bodies(`POST ${OTHERS}`)).toEqual([{ platform: "instagram", kind: "caption" }]);
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    expect(count(PATCH)).toBe(0);
    fireEvent.click(within(list).getByRole("button", { name: "Use caption 1" }));
    expect(caption).toHaveValue("One.");
    expect(within(list).getByRole("button", { name: "Use caption 1" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    save();
    await waitFor(() => expect(count(PATCH)).toBe(1), SLOW);
    expect(bodies(PATCH)[0]!.variants).toEqual([
      { platform: "instagram", text: "One.", hashtags: ["ramen"], first_comment: "Come by." },
    ]);
  });

  test("fr_e6_a_chosen_photo_brings_its_description", async () => {
    withQueue([E1]);
    routes[`POST ${OTHERS}`] = () => json(202, { post_id: "p1", job_id: "j5" });
    routes["GET /v1/jobs/j5"] = () => json(200, job("j5", "succeeded"));
    routes[`GET ${OTHERS}`] = () =>
      json(200, {
        items: [
          alternative("n1", {
            kind: "image",
            asset_id: "g1",
            alt_text: "Steam over a bowl",
            ai_generated: true,
          }),
        ],
      });
    routes["GET /v1/assets/g1/url"] = () => json(200, { url: "https://files.test/g1.jpg" });
    savesOk();
    await mount();
    await ready();
    await openEdit();
    fireEvent.click(inCard().getByRole("button", { name: "Show 3 other photos" }));
    const list = await inCard().findByRole("list", { name: "Other photos" }, SLOW);
    expect(await within(list).findByRole("img", { name: "Steam over a bowl" }, SLOW)).toBeVisible();
    expect(within(list).getByText("AI image")).toBeVisible();
    fireEvent.click(within(list).getByRole("button", { name: "Use photo 1" }));
    expect(field("Photo description")).toHaveValue("Steam over a bowl");
    save();
    await waitFor(() => expect(count(PATCH)).toBe(1), SLOW);
    expect(bodies(PATCH)[0]!.variants).toEqual([
      { platform: "instagram", asset_id: "g1", alt_text: "Steam over a bowl" },
    ]);
  });

  test.each([
    ["none", "succeeded", "There are no other photos to show. Add some in Assets."],
    ["a failed job", "dead", "Couldn't find others. Try again."],
  ])("fr_e6_%s_is_said_and_the_form_stays", async (_, status, message) => {
    withQueue([E1]);
    routes[`POST ${OTHERS}`] = () => json(202, { post_id: "p1", job_id: "j5" });
    routes["GET /v1/jobs/j5"] = () => json(200, job("j5", status));
    routes[`GET ${OTHERS}`] = () => json(200, { items: [] });
    await mount();
    await ready();
    await openEdit();
    fireEvent.click(inCard().getByRole("button", { name: "Show 3 other photos" }));
    expect(await inCard().findByText(message, {}, SLOW)).toBeVisible();
    expect(field("Caption")).toBeVisible();
  });

  test("ac17_escape_in_the_sheet_closes_only_the_sheet", async () => {
    withQueue([E1]);
    routes[ASSETS] = () => json(200, { items: [A1, A2], next_cursor: null });
    await mount();
    await ready();
    type(await openEdit(), "Typed words.");
    const sheet = await openPicker();
    await within(sheet).findByRole(
      "button",
      { name: "The counter at night, From the website" },
      SLOW,
    );
    fireEvent.keyDown(sheet, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull(), SLOW);
    await tick();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(field("Caption")).toHaveValue("Typed words.");
  });

  test("ac17_no_photos_links_to_the_assets", async () => {
    withQueue([E1]);
    routes[ASSETS] = () => json(200, { items: [], next_cursor: null });
    await mount();
    await ready();
    await openEdit();
    const sheet = await openPicker();
    expect(
      await within(sheet).findByText("No photos yet. Add some in Assets.", {}, SLOW),
    ).toBeVisible();
    expect(within(sheet).getByRole("link", { name: "Go to assets" })).toHaveAttribute(
      "href",
      "/brands/b1/assets",
    );
  });

  test("ac17_a_failed_load_offers_try_again", async () => {
    withQueue([E1]);
    routes[ASSETS] = () => json(500, err("internal"));
    await mount();
    await ready();
    await openEdit();
    const sheet = await openPicker();
    expect(await within(sheet).findByText("Couldn't load your photos", {}, LONG)).toBeVisible();
    expect(within(sheet).getByRole("button", { name: "Try again" })).toBeVisible();
  }, 20000);
});
