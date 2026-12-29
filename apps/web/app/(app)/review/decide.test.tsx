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

const P1 = post("p1");
const P2 = post("p2", { starts_at: "2026-10-24T17:30:00Z" });
const P3 = post("p3", { starts_at: "2026-10-25T18:00:00Z" });
const APPROVE = "POST /v1/posts/p1/approve";
const UNDO = "POST /v1/posts/p1/undo";
const REJECT = "POST /v1/posts/p1/reject";
const GOES_OUT = "Goes out Fri 23 Oct, 18:00 on Instagram.";
const toastUndo = () => screen.getAllByRole("button", { name: "Undo" }).find(inToast)!;
const cardUndo = () => screen.getAllByRole("button", { name: "Undo" }).find((b) => !inToast(b))!;
const focusOnHeading = () => waitFor(() => expect(document.activeElement).toBe(heading()), SLOW);
const approvedOk = (p: Json = P1) => {
  routes[APPROVE] = () => json(200, approved(p));
};
const approveFails = (status: number, code: string, message = "m", details: unknown = null) => {
  routes[APPROVE] = () => json(status, err(code, message, details));
};
// The reject dialog and its parts.
const openReject = async () => {
  press("r");
  const dialog = await screen.findByRole("dialog", { name: "Reject this post" }, SLOW);
  const label = within(dialog).getByText("What's wrong?");
  const chips = dialog.querySelector(`[aria-labelledby~="${label.id}"]`) as HTMLElement;
  return { dialog, chips };
};
const chip = (chips: HTMLElement, name: string) => within(chips).getByRole("button", { name });

describe("FR-G1 real review queue", () => {
  test("ac9_approve_sends_base_version_once_and_advances", async () => {
    const p1 = post("p1", { version: 3 });
    const held = hold();
    withQueue([p1, P2, P3]);
    routes[APPROVE] = async () => {
      await held.gate;
      return json(200, approved(p1));
    };
    await mount();
    await ready();
    expect(main().getByText("3 posts waiting for you")).toBeVisible();
    press("a");
    press("a");
    await tick();
    held.release();
    const description = await screen.findByText(GOES_OUT, {}, SLOW);
    expect(description.closest("li")).toHaveTextContent("Approved");
    expect(count(APPROVE)).toBe(1);
    expect(bodies(APPROVE)[0]).toEqual({ base_version: 3 });
    expect(main().getByText("2 posts waiting for you")).toBeVisible();
    await waitFor(() => showing("p2"), SLOW);
    await focusOnHeading();
    expect(within(item("Fri 18:00, Instagram")).getByText("Approved")).toBeInTheDocument();
  });

  test("ac9_a_repeated_keydown_sends_nothing", async () => {
    withQueue([P1, P2]);
    approvedOk();
    await mount();
    await ready();
    press("a", { repeat: true });
    await tick(300);
    expect(count(APPROVE)).toBe(0);
    showing("p1");
  });

  test("ac9_a_past_slot_goes_out_in_the_next_few_minutes", async () => {
    pin("2026-10-23T17:05:00Z");
    withQueue([P1, P2]);
    approvedOk();
    await mount();
    await ready();
    click("Approve");
    expect(await screen.findByText("Goes out soon on Instagram.", {}, SLOW)).toBeVisible();
  });

  test("ac9_toast_undo_sends_one_undo_and_brings_the_post_back", async () => {
    const held = hold();
    withQueue([P1, P2, P3]);
    approvedOk();
    routes[UNDO] = async () => {
      await held.gate;
      return json(200, { post: post("p1", { version: 3 }), job_id: null });
    };
    await mount();
    await ready();
    click("Approve");
    await screen.findByText(GOES_OUT, {}, SLOW);
    await waitFor(() => showing("p2"), SLOW);
    expect(main().getByText("2 posts waiting for you")).toBeVisible();
    const undo = toastUndo();
    fireEvent.click(undo);
    fireEvent.click(undo);
    await tick();
    held.release();
    await waitFor(() => showing("p1"), SLOW);
    expect(count(UNDO)).toBe(1);
    await focusOnHeading();
    expect(main().getByText("3 posts waiting for you")).toBeVisible();
    expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
  });

  test("ac9_k_back_to_a_decided_post_shows_approved_and_its_undo", async () => {
    withQueue([P1, P2]);
    approvedOk();
    routes[UNDO] = () => json(200, { post: post("p1", { version: 3 }), job_id: null });
    await mount();
    await ready();
    click("Approve");
    await waitFor(() => showing("p2"), SLOW);
    press("k");
    await waitFor(() => showing("p1"), SLOW);
    expect(inCard().getAllByText("Approved").length).toBeGreaterThan(0);
    expect(inCard().queryByRole("button", { name: "Approve" })).toBeNull();
    fireEvent.click(cardUndo());
    await waitFor(() => expect(count(UNDO)).toBe(1), SLOW);
  });

  test("ac9_after_the_last_post_the_toast_undo_brings_the_queue_back", async () => {
    withQueue([P1]);
    approvedOk();
    routes[UNDO] = () => json(200, { post: post("p1", { version: 3 }), job_id: null });
    await mount();
    await ready();
    click("Approve");
    expect(
      await main().findByRole("heading", { name: "You're all caught up" }, SLOW),
    ).toBeVisible();
    fireEvent.click(toastUndo());
    await screen.findByRole("article", {}, SLOW);
    await waitFor(() => showing("p1"), SLOW);
    await focusOnHeading();
    expect(main().getByText("1 post waiting for you")).toBeVisible();
  });

  test("ac10_post_blocked_toasts_the_api_message_and_refetches", async () => {
    const block = flag("banned_word", "block", "Uses a banned word.", "cheapest");
    withQueue([P1, P2]);
    approveFails(409, "post_blocked", "Fix the blocking flags before approving.", {
      flags: ["block:banned_word"],
    });
    routes["GET /v1/posts/p1"] = () => json(200, post("p1", {}, { review_flags: [block] }));
    await mount();
    await ready();
    click("Approve");
    expect(
      (await screen.findAllByText("Fix the blocking flags before approving.", {}, SLOW)).length,
    ).toBeGreaterThan(0);
    await waitFor(() => expect(count("GET /v1/posts/p1")).toBe(1), SLOW);
    expect(await screen.findByText("Uses a banned word.", {}, SLOW)).toBeVisible();
    showing("p1");
  });

  test("ac10_post_blocked_with_no_visual_shows_the_deleted_photo", async () => {
    withQueue([P1, P2]);
    approveFails(409, "post_blocked", "Fix the blocking flags before approving.", {
      flags: ["block:no_visual"],
    });
    routes["GET /v1/posts/p1"] = () => json(200, P1);
    await mount();
    await ready();
    click("Approve");
    expect(await screen.findByText("This photo was deleted", {}, SLOW)).toBeVisible();
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
  });

  test("ac10_a_version_conflict_toasts_this_post_changed", async () => {
    withQueue([P1, P2]);
    approveFails(409, "post_version_conflict");
    routes["GET /v1/posts/p1"] = () => json(200, post("p1", { version: 2 }));
    await mount();
    await ready();
    click("Approve");
    expect(await screen.findByText("This post changed", {}, SLOW)).toBeVisible();
    expect(screen.getByText("We loaded the latest version.")).toBeVisible();
    await waitFor(() => expect(count("GET /v1/posts/p1")).toBe(1), SLOW);
    showing("p1");
  });

  test("ac10_not_in_review_shows_the_refetched_status_badge", async () => {
    withQueue([P1, P2]);
    approveFails(409, "post_not_in_review");
    routes["GET /v1/posts/p1"] = () => json(200, post("p1", { status: "publishing", version: 4 }));
    await mount();
    await ready();
    click("Approve");
    expect(await screen.findByText("This post changed", {}, SLOW)).toBeVisible();
    expect((await screen.findAllByText("Publishing", {}, SLOW)).length).toBeGreaterThan(0);
    expect(inCard().queryByRole("button", { name: "Approve" })).toBeNull();
  });

  test("ac10_404_toasts_deleted_and_drops_the_item_without_a_get", async () => {
    withQueue([P1, P2]);
    approveFails(404, "post_not_found");
    await mount();
    await ready();
    click("Approve");
    expect(await screen.findByText("This post was deleted", {}, SLOW)).toBeVisible();
    await waitFor(() => expect(queue().queryByText("Fri 18:00, Instagram")).toBeNull(), SLOW);
    expect(count("GET /v1/posts/p1")).toBe(0);
  });

  test("ac10_403_toasts_you_cant_change_posts", async () => {
    withQueue([P1, P2]);
    approveFails(403, "forbidden");
    await mount();
    await ready();
    click("Approve");
    expect(
      await screen.findByText("You can't change posts in this workspace", {}, SLOW),
    ).toBeVisible();
  });

  test("ac10_a_failed_request_toasts_and_the_post_stays_waiting_and_current", async () => {
    withQueue([P1, P2]);
    routes[APPROVE] = offline;
    await mount();
    await ready();
    click("Approve");
    expect(await screen.findByText("Couldn't approve the post", {}, SLOW)).toBeVisible();
    expect(screen.getByText("Check your connection and try again.")).toBeVisible();
    showing("p1");
    expect(main().getByText("2 posts waiting for you")).toBeVisible();
    expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
  });

  test("ac10_undo_unavailable_toasts", async () => {
    withQueue([P1, P2]);
    approvedOk();
    routes[UNDO] = () => json(409, err("undo_unavailable"));
    await mount();
    await ready();
    click("Approve");
    await screen.findByText(GOES_OUT, {}, SLOW);
    fireEvent.click(toastUndo());
    expect(await screen.findByText("This can no longer be undone.", {}, SLOW)).toBeVisible();
  });
});

describe("FR-E8 ask for changes", () => {
  const REWRITE = "POST /v1/posts/p1/regenerate";
  const open = async () => {
    fireEvent.click(screen.getByRole("button", { name: "Ask for changes" }));
    return screen.findByRole("dialog", { name: "Ask for changes" }, SLOW);
  };
  const notes = (dialog: HTMLElement) =>
    within(dialog).getByRole("textbox", { name: "What should change?" });

  test("fr_e8_the_notes_are_sent_and_the_next_post_shows", async () => {
    withQueue([P1, P2]);
    routes[REWRITE] = () =>
      json(200, { ...P1, status: "rejected", version: 2, pending_job_id: "j7" });
    await mount();
    await ready();
    const dialog = await open();
    fireEvent.click(within(dialog).getByRole("button", { name: "Write it again" }));
    expect(await within(dialog).findByText("Tell us what to change.")).toBeVisible();
    expect(count(REWRITE)).toBe(0);
    fireEvent.change(notes(dialog), { target: { value: "Shorter." } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Write it again" }));
    expect(await screen.findByText("Writing it again", {}, SLOW)).toBeVisible();
    expect(bodies(REWRITE)).toEqual([{ base_version: 1, feedback: "Shorter." }]);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(toastUndo()).toBeVisible();
    expect(await screen.findByText("Rewriting", {}, SLOW)).toBeVisible();
  });

  test("fr_e8_a_failure_keeps_the_notes", async () => {
    withQueue([P1]);
    routes[REWRITE] = offline;
    await mount();
    await ready();
    const dialog = await open();
    fireEvent.change(notes(dialog), { target: { value: "Shorter." } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Write it again" }));
    expect(await within(dialog).findByText("Couldn't send your notes", {}, SLOW)).toBeVisible();
    expect(notes(dialog)).toHaveValue("Shorter.");
  });
});

describe("FR-G3 reject with reasons", () => {
  test("ac11_r_opens_the_dialog_with_the_named_chip_group_and_the_first_chip_focused", async () => {
    withQueue([P1, P2]);
    await mount();
    await ready();
    const { dialog, chips } = await openReject();
    expect(chips).not.toBeNull();
    expect(within(dialog).getByText("What's wrong?")).toBeVisible();
    expect(
      within(chips)
        .getAllByRole("button")
        .map((c) => c.textContent?.trim()),
    ).toEqual(["Off brand", "Wrong facts", "Bad image", "Wrong tone", "Other"]);
    await waitFor(() => expect(document.activeElement).toBe(chip(chips, "Off brand")));
    expect(within(dialog).getByRole("textbox", { name: "What should change?" })).toHaveAttribute(
      "maxlength",
      "1000",
    );
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toBeVisible();
    expect(within(dialog).getByRole("button", { name: "Reject post" })).toBeVisible();
  });

  test("ac11_a_reason_is_needed_and_other_needs_a_note", async () => {
    withQueue([P1, P2]);
    routes[REJECT] = () => json(200, { ...P1, status: "rejected", version: 2 });
    await mount();
    await ready();
    const { dialog, chips } = await openReject();
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject post" }));
    const none = await within(dialog).findByText("Pick at least one reason.");
    expect(none.id).not.toBe("");
    expect(dialog.querySelector(`[aria-describedby~="${none.id}"]`)).not.toBeNull();
    await waitFor(() => expect(chips).toContainElement(document.activeElement as HTMLElement));
    fireEvent.click(chip(chips, "Other"));
    const note = within(dialog).getByRole("textbox", { name: "What should change?" });
    fireEvent.change(note, { target: { value: "   " } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject post" }));
    const blank = await within(dialog).findByText("Tell us what to change.");
    expect(blank.id).not.toBe("");
    expect(note.getAttribute("aria-describedby") ?? "").toContain(blank.id);
    await waitFor(() => expect(document.activeElement).toBe(note));
    await tick();
    expect(count(REJECT)).toBe(0);
  });

  test("ac11_off_brand_and_bad_image_send_exactly_those_reasons_once", async () => {
    const held = hold();
    withQueue([P1, P2]);
    routes[REJECT] = async () => {
      await held.gate;
      return json(200, { ...P1, status: "rejected", version: 2, pending_job_id: "j7" });
    };
    await mount();
    await ready();
    const { dialog, chips } = await openReject();
    fireEvent.click(chip(chips, "Off brand"));
    fireEvent.click(chip(chips, "Bad image"));
    const send = within(dialog).getByRole("button", { name: "Reject post" });
    fireEvent.click(send);
    fireEvent.click(send);
    await tick();
    held.release();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull(), SLOW);
    expect(count(REJECT)).toBe(1);
    const body = bodies(REJECT)[0]!;
    expect(body).toEqual({ base_version: 1, reasons: ["off_brand", "bad_image"] });
    expect("note" in body).toBe(false);
  });

  test("ac11_success_closes_toasts_and_advances_without_following_the_job", async () => {
    withQueue([P1, P2]);
    routes[REJECT] = () =>
      json(200, { ...P1, status: "rejected", version: 2, pending_job_id: "j7" });
    await mount();
    await ready();
    const { dialog, chips } = await openReject();
    fireEvent.click(chip(chips, "Off brand"));
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject post" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull(), SLOW);
    const description = await screen.findByText(
      "We'll write a new version for this slot.",
      {},
      SLOW,
    );
    expect(description.closest("li")).toHaveTextContent("Rejected");
    await waitFor(() => showing("p2"), SLOW);
    await focusOnHeading();
    expect(within(item("Fri 18:00, Instagram")).getByText("Rejected")).toBeInTheDocument();
    await tick(1500);
    expect(count("GET /v1/jobs/j7")).toBe(0);
    expect(count("GET /v1/posts/p1")).toBe(0);
  });

  test("ac11_a_500_keeps_the_dialog_and_the_chips", async () => {
    withQueue([P1, P2]);
    routes[REJECT] = () => json(500, err("internal"));
    await mount();
    await ready();
    const { dialog, chips } = await openReject();
    fireEvent.click(chip(chips, "Off brand"));
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject post" }));
    expect(await within(dialog).findByText("Couldn't reject the post", {}, SLOW)).toBeVisible();
    expect(screen.getByRole("dialog", { name: "Reject this post" })).toBeVisible();
    expect(chip(chips, "Off brand")).toHaveAttribute("aria-pressed", "true");
  });

  test("ac11_cancel_sends_nothing_and_returns_focus", async () => {
    withQueue([P1, P2]);
    await mount();
    await ready();
    const reject = screen.getByRole("button", { name: "Reject" });
    reject.focus();
    fireEvent.click(reject);
    const dialog = await screen.findByRole("dialog", { name: "Reject this post" }, SLOW);
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull(), SLOW);
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "Reject" })),
    );
    expect(count(REJECT)).toBe(0);
  });
});
