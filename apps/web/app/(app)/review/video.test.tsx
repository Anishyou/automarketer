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
const inCard = () => within(card());
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const ready = async () => {
  await screen.findByRole("article", {}, SLOW);
  await screen.findByRole("button", { name: "Approve" }, SLOW);
};
const hold = () => {
  let release!: () => void;
  const gate = new Promise<void>((r) => (release = r));
  return { gate, release };
};
// ---- end of harness ----

const V = "https://files.test/v.mp4";
const P = "https://files.test/p.jpg";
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
const videoPost = (id = "p1", extra: Json = {}) =>
  post(id, extra, { asset_id: "v1", video: true, poster_asset_id: "pp1" });
const signs = (id: string, url: string) => {
  routes[`GET /v1/assets/${id}/url`] = () => json(200, { url, expires_at: "2026-10-21T00:00:00Z" });
};
const gone = (id: string) => {
  routes[`GET /v1/assets/${id}/url`] = () => json(404, err("asset_not_found"));
};
const videoOf = () => card().querySelector("video");
const imgs = (root: ParentNode = document) => Array.from(root.querySelectorAll("img"));
const srcs = (root: ParentNode = document) => imgs(root).map((i) => i.getAttribute("src"));
const queueList = () => screen.getByRole("list", { name: "Queue" });
const VIDEO_LINE = "This post is a video. Choosing a photo replaces the video.";

describe("FR-G1 video posts in the review queue", () => {
  beforeEach(() => {
    signs("v1", V);
    signs("pp1", P);
  });

  test("ac14_the_card_plays_the_video_with_its_poster_and_the_thumbnail_is_the_poster", async () => {
    withQueue([videoPost()]);
    await mount();
    await ready();
    await waitFor(() => expect(videoOf()).not.toBeNull(), SLOW);
    const video = videoOf()!;
    expect(video).toHaveAttribute("src", V);
    await waitFor(() => expect(video).toHaveAttribute("poster", P), SLOW);
    await waitFor(() => expect(srcs(queueList())).toContain(P), SLOW);
    expect(srcs()).not.toContain(V);
  });

  test("ac14_while_the_video_url_is_pending_the_card_has_no_video_and_no_img_with_it", async () => {
    const wait = hold();
    withQueue([videoPost()]);
    routes["GET /v1/assets/v1/url"] = async () => {
      await wait.gate;
      return json(200, { url: V, expires_at: "2026-10-21T00:00:00Z" });
    };
    await mount();
    await ready();
    await waitFor(() => expect(count("GET /v1/assets/v1/url")).toBeGreaterThan(0), SLOW);
    await tick(300);
    expect(videoOf()).toBeNull();
    expect(srcs().some((s) => /v1|\.mp4/.test(s ?? ""))).toBe(false);
    wait.release();
    await waitFor(() => expect(videoOf()).not.toBeNull(), SLOW);
  });

  test("ac15_the_edit_form_shows_the_poster_the_video_line_and_the_video_description", async () => {
    withQueue([videoPost()]);
    await mount();
    await ready();
    fireEvent.click(button("Edit"));
    const alt = await inCard().findByRole("textbox", { name: "Video description" }, SLOW);
    expect(alt).toHaveValue("A bowl of ramen");
    expect(inCard().queryByRole("textbox", { name: "Photo description" })).toBeNull();
    expect(inCard().getByText("Read out to people who can't see the video.")).toBeVisible();
    expect(inCard().getByText(VIDEO_LINE)).toBeVisible();
    expect(inCard().getByRole("button", { name: "Change photo" })).toHaveAccessibleDescription(
      VIDEO_LINE,
    );
    await waitFor(() => expect(srcs(card())).toContain(P), SLOW);
    expect(srcs()).not.toContain(V);
    expect(videoOf()).toHaveAttribute("src", V);
  });

  test("ac15_choosing_a_photo_returns_the_preview_the_form_and_its_copy_to_the_photo", async () => {
    withQueue([videoPost()]);
    routes[ASSETS] = () => json(200, { items: [A1, A2], next_cursor: null });
    await mount();
    await ready();
    fireEvent.click(button("Edit"));
    await inCard().findByRole("textbox", { name: "Video description" }, SLOW);
    fireEvent.click(inCard().getByRole("button", { name: "Change photo" }));
    const sheet = await screen.findByRole("dialog", { name: "Choose a photo" }, SLOW);
    fireEvent.click(
      await within(sheet).findByRole(
        "button",
        { name: "The counter at night, From the website" },
        SLOW,
      ),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull(), SLOW);
    const fig = screen.getByRole("figure", { name: "Instagram preview" });
    await waitFor(
      () =>
        expect(within(fig).getByRole("img")).toHaveAttribute("src", "https://files.test/a2.jpg"),
      SLOW,
    );
    expect(videoOf()).toBeNull();
    await waitFor(
      () =>
        expect(
          srcs(card()).filter((s) => s === "https://files.test/a2.jpg").length,
        ).toBeGreaterThan(1),
      SLOW,
    );
    expect(srcs(card())).not.toContain(P);
    expect(inCard().getByRole("textbox", { name: "Photo description" })).toHaveValue(
      "The counter at night",
    );
    expect(inCard().queryByRole("textbox", { name: "Video description" })).toBeNull();
    expect(inCard().queryByText(VIDEO_LINE)).toBeNull();
  });

  test("ac16_a_missing_poster_drops_the_poster_and_never_blocks_approve", async () => {
    withQueue([videoPost()]);
    gone("pp1");
    await mount();
    await ready();
    await waitFor(() => expect(videoOf()).not.toBeNull(), SLOW);
    await waitFor(() => expect(count("GET /v1/assets/pp1/url")).toBeGreaterThan(0), SLOW);
    await tick(500);
    expect(videoOf()).not.toHaveAttribute("poster");
    await waitFor(
      () => expect(queueList().querySelector("svg.lucide-image-off")).not.toBeNull(),
      LONG,
    );
    expect(screen.queryByText("This photo was deleted")).toBeNull();
    expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
  }, 20000);

  test("ac16_a_missing_video_shows_no_photo_and_the_deleted_banner_and_blocks_approve", async () => {
    withQueue([videoPost()]);
    gone("v1");
    routes[ASSETS] = () => json(200, { items: [], next_cursor: null });
    await mount();
    await ready();
    expect(await screen.findByText("This photo was deleted", {}, LONG)).toBeVisible();
    expect(inCard().getByText("No photo")).toBeVisible();
    expect(videoOf()).toBeNull();
    await waitFor(() => expect(srcs(queueList())).toContain(P), SLOW); // the thumbnail is the poster
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
  }, 20000);
});
