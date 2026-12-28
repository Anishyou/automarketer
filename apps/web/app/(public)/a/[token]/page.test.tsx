/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { StrictMode, createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
import * as LayoutModule from "../../layout";

vi.mock("next/navigation", () => ({
  usePathname: () => "/a/tok",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Comp<P> = (props: P) => unknown;
type TokenProps = { params: Promise<{ token: string }> };
const Page = PageModule.default as unknown as Comp<TokenProps>;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;

async function node<P extends object>(C: Comp<P>, props: P): Promise<ReactNode> {
  if (C.constructor.name === "AsyncFunction") return (await C(props)) as ReactNode;
  return createElement(C as ComponentType<P>, props);
}

// The in-flight tap is shared per token for the page's lifetime: every test uses its own token.
let serial = 0;
let token = "";
const path = () => `/v1/approval-links/${token}`;
const mount = async () => {
  token = `tok${++serial}x${Date.now()}`;
  return render(
    createElement(
      StrictMode,
      null,
      await node(Layout, {
        children: await node(Page, { params: Promise.resolve({ token }) }),
      }),
    ),
  );
};

const BRAND = { id: "brand-nori", name: "Nori Kitchen" };
const POST = {
  caption: "Tonkotsu ramen, 18 hours in the pot.",
  hashtags: ["ramen", "tonkotsu"],
  starts_at: "2026-10-23T17:00:00Z", // Fri 23 Oct, 18:00 in London
  platforms: ["instagram", "facebook"],
  photo_url: "https://cdn.example.test/ramen.jpg",
  more_photos: [],
  photo_alt: "A bowl of tonkotsu ramen",
};
const out = (state: string, extra: Record<string, unknown> = {}) => ({
  state,
  reason: null,
  decision: null,
  at: null,
  by: null,
  undo_until: null,
  current_version: 2,
  changes: [],
  brand: BRAND,
  timezone: "Europe/London",
  post: POST,
  ...extra,
});
const APPROVED = out("approved", {
  at: "2026-10-21T07:00:00Z",
  undo_until: "2026-10-21T07:10:00Z", // 08:10 in London
});
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const fail = (status: number, code: string, message: string, details: unknown = {}) =>
  json(status, { error: { code, message, details, request_id: "r" } });

type Sent = { method: string; path: string; body: string };
const sent: Sent[] = [];
let route: (sent: Sent) => Response | Promise<Response>;
let visibility: DocumentVisibilityState = "visible";

beforeEach(() => {
  sent.length = 0;
  visibility = "visible";
  route = () => json(200, APPROVED);
  Object.defineProperty(document, "visibilityState", {
    configurable: true,
    get: () => visibility,
  });
  vi.stubGlobal("fetch", async (input: Request | string, init?: RequestInit) => {
    const req = input instanceof Request ? input : new Request(input, init);
    const one = {
      method: req.method,
      path: new URL(req.url).pathname,
      body: await req.clone().text(),
    };
    sent.push(one);
    return route(one);
  });
  window.matchMedia = ((q: string) => ({
    matches: false,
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
  Element.prototype.scrollIntoView ??= () => {};
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const h1 = (name: string | RegExp) => screen.findByRole("heading", { level: 1, name });
const settle = () => act(() => new Promise((r) => setTimeout(r, 50)));
const bodyOf = (s: Sent) => (s.body ? JSON.parse(s.body) : null);

describe("FR-G7 approval landing page", () => {
  test("fr_e2_a_carousel_shows_all_its_photos", async () => {
    const more_photos = [
      { url: "https://cdn.example.test/gyoza.jpg", alt: "Gyoza" },
      { url: "https://cdn.example.test/sake.jpg", alt: "The sake shelf" },
    ];
    route = () => json(200, out("approved", { post: { ...POST, more_photos } }));
    await mount();
    await h1("Post approved");
    for (const p of more_photos)
      expect(screen.getByRole("img", { name: p.alt })).toHaveAttribute("src", p.url);
    expect(screen.getByText("Carousel of 3 photos")).toBeInTheDocument();
  });

  test("fr_g7_20_one_tap_sends_one_post_without_a_body_in_strict_mode", async () => {
    await mount();
    expect(await h1("Post approved")).toBeInTheDocument();
    expect(screen.getByText("Goes out Fri 23 Oct, 18:00 on Instagram, Facebook.")).toBeVisible();
    expect(screen.getByText("Changed your mind? You can undo this until 08:10.")).toBeVisible();
    expect(screen.getByRole("img", { name: "A bowl of tonkotsu ramen" })).toHaveAttribute(
      "src",
      POST.photo_url,
    );
    await settle();
    expect(sent).toEqual([{ method: "POST", path: path(), body: "" }]);
    window.dispatchEvent(new Event("focus"));
    document.dispatchEvent(new Event("visibilitychange"));
    await settle();
    expect(sent).toHaveLength(1);
  });

  test("fr_g7_20_a_hidden_page_waits_until_it_is_visible", async () => {
    visibility = "hidden";
    await mount();
    await settle();
    expect(sent).toEqual([]);
    visibility = "visible";
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(await h1("Post approved")).toBeInTheDocument();
    await settle();
    expect(sent).toHaveLength(1);
  });

  test("fr_g7_20_undo_then_approve_sends_the_undo_responses_version", async () => {
    route = (s) => {
      if (s.path.endsWith("/undo")) return json(200, out("undone", { current_version: 3 }));
      if (s.body) return json(200, { ...APPROVED, current_version: 4 });
      return json(200, APPROVED);
    };
    await mount();
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    expect(await h1("Undone")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Skip" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(await h1("Post approved")).toBeInTheDocument();
    expect(sent.map((s) => `${s.method} ${s.path}`)).toEqual([
      `POST ${path()}`,
      `POST ${path()}/undo`,
      `POST ${path()}`,
    ]);
    expect(bodyOf(sent[2])).toEqual({ action: "approve", version: 3 });
  });

  test("fr_g7_20_undo_409_toasts_and_keeps_the_view", async () => {
    route = (s) =>
      s.path.endsWith("/undo")
        ? fail(409, "undo_unavailable", "This can no longer be undone.", { status: "approved" })
        : json(200, APPROVED);
    await mount();
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    expect(await screen.findByText("This can no longer be undone.")).toBeInTheDocument();
    expect(await h1("Post approved")).toBeInTheDocument();
  });

  test("fr_g7_20_changed_shows_the_diff_and_approves_the_shown_version", async () => {
    route = (s) =>
      s.body
        ? json(200, { ...APPROVED, current_version: 6 })
        : json(
            200,
            out("changed", {
              by: "maya@example.com",
              at: "2026-10-21T15:20:00Z",
              current_version: 5,
              changes: [
                { field: "caption", before: "Book the 7pm sitting.", after: "Try the 8:30." },
              ],
              post: { ...POST, caption: "Try the 8:30." },
            }),
          );
    await mount();
    expect(await h1("This post changed after we emailed you")).toBeInTheDocument();
    expect(
      screen.getByText(
        "maya@example.com edited the caption on Wed 21 Oct, 16:20. Check the new version before it goes out.",
      ),
    ).toBeInTheDocument();
    const changes = within(screen.getByRole("region", { name: "What changed" }));
    expect(changes.getByText("In the email")).toBeInTheDocument();
    expect(changes.getByText("Now")).toBeInTheDocument();
    expect(changes.getByText("Book the 7pm sitting.")).toBeInTheDocument();
    expect(changes.getByText("Try the 8:30.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve this version" }));
    expect(await h1("Post approved")).toBeInTheDocument();
    expect(sent).toHaveLength(2);
    expect(bodyOf(sent[1])).toEqual({ action: "approve", version: 5 });
  });

  test("fr_g7_20_already_approved_links_to_the_brand_calendar", async () => {
    route = () => json(200, out("already_approved", { at: "2026-10-21T19:12:00Z" }));
    await mount();
    expect(await h1("You already approved this post")).toBeInTheDocument();
    expect(screen.getByText(/You approved it on Wed 21 Oct, 20:12/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the calendar" })).toHaveAttribute(
      "href",
      "/brands/brand-nori/calendar",
    );
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  });

  test("fr_g7_20_used_after_an_approve", async () => {
    route = () => json(200, out("used", { decision: "approve", at: "2026-10-21T07:40:00Z" }));
    await mount();
    expect(await h1("This link has already been used")).toBeInTheDocument();
    expect(
      screen.getByText("Each link works once. This post was approved on Wed 21 Oct, 08:40."),
    ).toBeInTheDocument();
    expect(screen.getByText("To change that, open it in AutoMarketer.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open in AutoMarketer" })).toHaveAttribute(
      "href",
      "/review",
    );
  });

  test("fr_g7_20_used_after_a_skip", async () => {
    route = () => json(200, out("used", { decision: "skip", at: "2026-10-21T07:40:00Z" }));
    await mount();
    expect(await h1("This link has already been used")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Each link works once. This post was skipped on Wed 21 Oct, 08:40, so it won't go out.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("To change that, open it in AutoMarketer.")).toBeNull();
    expect(screen.getByRole("link", { name: "Open the calendar" })).toHaveAttribute(
      "href",
      "/brands/brand-nori/calendar",
    );
  });

  test.each([
    [
      "rewriting",
      { by: "maya@example.com", at: "2026-10-21T15:20:00Z" },
      "maya@example.com asked for a new version on Wed 21 Oct, 16:20, so there's nothing to approve yet.",
    ],
    ["rewriting", {}, "A new version is being written, so there's nothing to approve yet."],
    [
      "blocked",
      {},
      "Something in it has to be fixed before it can go out, so it can't be approved from the email.",
    ],
    [
      "past",
      { at: "2026-10-23T17:00:00Z" },
      "Its time (Fri 23 Oct, 18:00) has passed, so it can't be approved from the email.",
    ],
    ["failed", {}, "It couldn't be published. Open it in AutoMarketer to see why."],
  ])("fr_g7_20_open_in_app_%s", async (reason, extra, line) => {
    route = () => json(200, out("open_in_app", { reason, ...extra }));
    await mount();
    expect(await h1("This post needs a look in AutoMarketer")).toBeInTheDocument();
    expect(screen.getByText(line)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Review in AutoMarketer" })).toHaveAttribute(
      "href",
      "/review",
    );
    expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
  });

  test("fr_g7_20_404_says_the_link_doesnt_work", async () => {
    route = () => fail(404, "approval_link_not_found", "This link doesn't work.");
    await mount();
    expect(await h1("This link doesn't work")).toBeInTheDocument();
  });

  test.each([true, false])("fr_g7_20_410_expired_waiting_%s", async (waiting) => {
    route = () =>
      fail(410, "approval_link_expired", "m", {
        brand_name: "Nori Kitchen",
        expired_at: "2026-10-26T07:00:00Z",
        waiting,
      });
    await mount();
    expect(await h1("This link has expired")).toBeInTheDocument();
    expect(screen.getByText(/this one ended on Mon 26 Oct/)).toBeInTheDocument();
    const line = "The post is still waiting for you in AutoMarketer, so you can approve it there.";
    if (waiting) expect(screen.getByText(line)).toBeInTheDocument();
    else expect(screen.queryByText(line)).toBeNull();
    expect(screen.queryByRole("article")).toBeNull();
  });

  test.each(["network", "5xx"])("fr_g7_20_load_error_%s_then_try_again", async (kind) => {
    let calls = 0;
    route = () => {
      calls += 1;
      if (calls > 1) return json(200, APPROVED);
      if (kind === "network") throw new TypeError("Failed to fetch");
      return fail(503, "unavailable", "m");
    };
    await mount();
    expect(await h1("Couldn't reach AutoMarketer")).toBeInTheDocument();
    expect(screen.getByText("Check your connection and try again.")).toBeInTheDocument();
    await settle();
    expect(sent).toHaveLength(1); // no automatic retries
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await h1("Post approved")).toBeInTheDocument();
    expect(sent).toHaveLength(2);
  });

  // Round 2 regressions.
  test.each([false, true])("fr_g7_20_undo_then_remount_reload_%s_shows_undone", async (reload) => {
    route = (s) =>
      s.path.endsWith("/undo")
        ? json(200, out("undone", { current_version: 3 }))
        : json(200, APPROVED);
    await mount();
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    expect(await h1("Undone")).toBeInTheDocument();
    cleanup();
    // A reload gets fresh modules, so no tap is held in memory, only what the page stored;
    // a client-side navigation back keeps the module and its last answer.
    if (reload) vi.resetModules();
    const [page, layout] = reload
      ? await Promise.all([import("./page"), import("../../layout")])
      : [PageModule, LayoutModule];
    render(
      createElement(
        StrictMode,
        null,
        await node(layout.default as unknown as Comp<{ children: ReactNode }>, {
          children: await node(page.default as unknown as Comp<TokenProps>, {
            params: Promise.resolve({ token }),
          }),
        }),
      ),
    );
    expect(await h1("Undone")).toBeInTheDocument();
    await settle();
    expect(sent).toHaveLength(2);
  });

  test("fr_g7_20_expired_date_is_in_the_brands_timezone", async () => {
    route = () =>
      fail(410, "approval_link_expired", "m", {
        brand_name: "Nori Kitchen",
        expired_at: "2026-10-26T12:00:00Z",
        waiting: true,
        timezone: "Pacific/Auckland",
      });
    await mount();
    expect(await h1("This link has expired")).toBeInTheDocument();
    expect(screen.getByText(/this one ended on Tue 27 Oct, 01:00/)).toBeInTheDocument();
  });

  test("fr_g7_20_hashtags_show_apart_from_the_caption", async () => {
    const post = { ...POST, caption: `${POST.caption}\n\n#ramen #tonkotsu` };
    route = () => json(200, { ...APPROVED, post });
    await mount();
    expect(await h1("Post approved")).toBeInTheDocument();
    expect(screen.getByText(POST.caption)).toBeInTheDocument();
    expect(screen.getByText("#ramen #tonkotsu")).toBeInTheDocument();
  });

  test("fr_g7_20_heading_lines_wrap_long_addresses", async () => {
    const by = "christopher.alexander.montgomery@restaurantgroupholdings.example.com";
    route = () => json(200, out("open_in_app", { reason: "rewriting", by, at: APPROVED.at }));
    await mount();
    expect(await screen.findByText(new RegExp(by))).toHaveClass("break-words");
  });

  test("fr_g7_20_metadata_is_noindex_and_no_referrer", () => {
    const metadata = PageModule.metadata as {
      title?: unknown;
      robots?: unknown;
      referrer?: unknown;
    };
    expect(metadata.title).toBe("Approve a post · AutoMarketer");
    expect(metadata.robots).toMatchObject({ index: false });
    expect(metadata.referrer).toBe("no-referrer");
  });

  test("fr_g7_20_the_real_page_imports_no_fixtures_or_prototype_code", () => {
    for (const file of ["page.tsx", "api-approval-page.tsx"]) {
      const src = readFileSync(join(__dirname, file), "utf8");
      expect(src, file).not.toMatch(
        /from\s+["'](@\/mocks|@\/app\/prototype|@\/components\/prototype)/,
      );
    }
  });
});

describe("FR-G6 video posts on the approval landing page", () => {
  const NOTE = "Slideshow video of 5 photos";
  const withPost = (state: string, post: Record<string, unknown>, extra = {}) =>
    out(state, { post: { ...POST, ...post }, ...extra });
  const VIDEO = { photo_url: null, video_note: NOTE };
  // The states whose screen shows the post preview (used and open_in_app show none).
  const states: [string, Record<string, unknown>][] = [
    ["approved", {}],
    ["skipped", {}],
    ["undone", {}],
    ["already_approved", { at: "2026-10-21T07:40:00Z" }],
  ];

  test.each(states)(
    "ac18_state_%s_shows_the_note_in_a_film_block_and_no_img",
    async (state, extra) => {
      route = () => json(200, withPost(state, VIDEO, extra));
      await mount();
      const preview = await screen.findByRole("article");
      expect(within(preview).getByText(NOTE)).toBeVisible();
      const film = preview.querySelector("svg.lucide-film");
      expect(film).toHaveAttribute("aria-hidden", "true");
      const block = film!.closest("div")!;
      expect(block).toHaveClass("aspect-video", "bg-muted", "text-muted-foreground");
      expect(block).toContainElement(screen.getByText(NOTE));
      expect(preview.querySelector("img")).toBeNull();
    },
  );

  test("ac18_neither_a_photo_nor_a_note_shows_nothing_in_the_photo_place", async () => {
    route = () => json(200, withPost("approved", { photo_url: null, video_note: null }));
    await mount();
    const preview = await screen.findByRole("article");
    expect(preview.querySelector("img")).toBeNull();
    expect(preview.querySelector("svg.lucide-film")).toBeNull();
  });

  test("ac18_a_photo_wins_over_a_note", async () => {
    route = () => json(200, withPost("approved", { video_note: NOTE }));
    await mount();
    const preview = await screen.findByRole("article");
    expect(within(preview).getByRole("img", { name: POST.photo_alt })).toBeVisible();
    expect(within(preview).queryByText(NOTE)).toBeNull();
    expect(preview.querySelector("svg.lucide-film")).toBeNull();
  });
});
