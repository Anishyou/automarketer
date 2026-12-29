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
const approved = (p: Json) => ({ ...p, status: "approved", version: (p.version as number) + 1 });
const hold = () => {
  let release!: () => void;
  const gate = new Promise<void>((r) => (release = r));
  return { gate, release };
};

let calls: Call[];
let routes: Record<string, (c: Call) => Response | Promise<Response>>;
const count = (key: string) => calls.filter((c) => `${c.method} ${c.path}` === key).length;
const queueCalls = () =>
  calls.filter((c) => `${c.method} ${c.path}` === QUEUE).map((c) => new URLSearchParams(c.search));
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
const main = () => within(screen.getByRole("main"));
const card = () => screen.getByRole("article");
const inCard = () => within(card());
const showing = (id: string) => expect(card()).toHaveTextContent(`Caption ${id}.`);
const queue = () => within(screen.getByRole("list", { name: "Queue" }));
const item = (text: string) => queue().getByText(text).closest("li") as HTMLElement;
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
const P3 = post("p3", { starts_at: "2026-10-25T18:00:00Z" });
const Q1 = post(
  "q1",
  { brand_id: "b2", starts_at: "2026-10-23T05:00:00Z" },
  { platform: "linkedin" },
);

test("fr_g5_a_clients_comments_show_on_the_post", async () => {
  withQueue([
    post("p1", {
      comments: [{ author: "Hana", body: "Use the red bowl", created_at: "2026-10-21T18:24:00Z" }],
    }),
  ]);
  mount();
  const said = await screen.findByRole("region", { name: "Client comments" });
  expect(said).toHaveTextContent("Use the red bowl");
  expect(said).toHaveTextContent("Hana, Wed 21 Oct");
});

describe("FR-G1 real review queue", () => {
  test("ac4_heading_count_brand_names_and_times_in_each_brand_zone", async () => {
    // 12:00 UTC on the 20th is already the 21st in Auckland.
    withQueue([P1, P2, Q1]);
    await mount();
    await ready();
    expect(h1()).toBeVisible();
    expect(main().getByText("3 posts waiting for you")).toBeVisible();
    expect(queueCalls()[0].get("limit")).toBe("50");
    expect(queueCalls()[0].has("brand_id")).toBe(false);
    await waitFor(
      () => expect(item("Fri 18:00, Instagram")).toHaveTextContent("Nori Kitchen"),
      SLOW,
    );
    expect(item("Sat 18:30, Instagram")).toHaveTextContent("Nori Kitchen");
    // 05:00 UTC is 18:00 in Auckland (NZDT, +13).
    await waitFor(() => expect(item("Fri 18:00, LinkedIn")).toHaveTextContent("Pulse Club"), SLOW);
  });

  test("ac4_one_post_reads_singular", async () => {
    withQueue([P1]);
    await mount();
    await ready();
    expect(main().getByText("1 post waiting for you")).toBeVisible();
  });

  test("ac4_title_and_no_prototype_states", async () => {
    expect((PageModule as { metadata?: { title?: string } }).metadata?.title).toBe(
      "Review · AutoMarketer",
    );
    withQueue([P1]);
    await mount();
    await ready();
    expect(screen.queryByRole("button", { name: /Prototype states/ })).toBeNull();
    expect(screen.queryByText("Prototype states")).toBeNull();
  });

  test("ac4_a_failed_profile_reads_brand_and_the_post_can_still_be_approved", async () => {
    withQueue([P1, P2]);
    routes["GET /v1/brands/b1/profile"] = () => json(500, err("internal"));
    routes["POST /v1/posts/p1/approve"] = () => json(200, approved(P1));
    await mount();
    await ready();
    await waitFor(
      () => expect(within(item("Fri 18:00, Instagram")).getByText("Brand")).toBeVisible(),
      LONG,
    );
    click("Approve");
    await waitFor(() => expect(count("POST /v1/posts/p1/approve")).toBe(1), SLOW);
    expect(
      await screen.findByText("Goes out Fri 23 Oct, 18:00 on Instagram.", {}, SLOW),
    ).toBeVisible();
  }, 20000);

  test("ac5_instagram_preview_uses_the_signed_photo_and_cuts_at_125_code_points", async () => {
    const text = "😀".repeat(130);
    withQueue([post("p1", {}, { text, caption: text, hashtags: [], alt_text: "A bowl of ramen" })]);
    await mount();
    await ready();
    const fig = await screen.findByRole("figure", { name: "Instagram preview" }, SLOW);
    const img = await within(fig).findByRole("img", { name: "A bowl of ramen" }, SLOW);
    expect(img).toHaveAttribute("src", "https://files.test/a1.jpg");
    expect(count("GET /v1/assets/a1/url")).toBeGreaterThan(0);
    expect(fig.textContent).toContain(`${"😀".repeat(125)}…`);
    expect(fig.textContent).not.toContain("😀".repeat(126));
    expect(within(fig).getByRole("button", { name: "more" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
  });

  test("ac5_facebook_linkedin_and_google_business_cut_at_their_lengths", async () => {
    const text = "w".repeat(300);
    const v = { text, caption: text, hashtags: [] };
    withQueue([
      post("f1", {}, { ...v, platform: "facebook" }),
      post("l1", { starts_at: "2026-10-24T17:30:00Z" }, { ...v, platform: "linkedin" }),
      post("g1", { starts_at: "2026-10-25T18:00:00Z" }, { ...v, platform: "gbp" }),
    ]);
    await mount();
    await ready();
    const cut = async (name: string, at: number, more: string) => {
      const fig = await screen.findByRole("figure", { name }, SLOW);
      expect(fig.textContent).toContain(`${"w".repeat(at)}…`);
      expect(fig.textContent).not.toContain("w".repeat(at + 1));
      expect(within(fig).getByRole("button", { name: more })).toHaveAttribute(
        "aria-expanded",
        "false",
      );
    };
    await cut("Facebook preview", 240, "See more");
    fireEvent.click(queue().getByText("Sat 18:30, LinkedIn"));
    await cut("LinkedIn preview", 210, "see more");
    fireEvent.click(queue().getByText("Sun 18:00, Google Business"));
    await cut("Google Business preview", 200, "more");
  });

  test("ac5_no_visual_shows_no_photo", async () => {
    withQueue([post("p1", {}, { visual_source: "none", asset_id: null, alt_text: "" })]);
    await mount();
    await ready();
    const fig = await screen.findByRole("figure", { name: "Instagram preview" }, SLOW);
    expect(within(fig).getAllByText("No photo").length).toBeGreaterThan(0);
    expect(within(fig).queryByRole("img")).toBeNull();
    expect(calls.some((c) => c.path.startsWith("/v1/assets/"))).toBe(false);
  });

  test("ac5_an_expanded_caption_is_cut_again_on_the_next_post", async () => {
    const long = (id: string) => {
      const text = `${id} ${"x".repeat(200)}`;
      return { text, caption: text, hashtags: [] };
    };
    withQueue([
      post("p1", {}, long("p1")),
      post("p2", { starts_at: "2026-10-24T17:30:00Z" }, long("p2")),
    ]);
    await mount();
    await ready();
    let fig = await screen.findByRole("figure", { name: "Instagram preview" }, SLOW);
    fireEvent.click(within(fig).getByRole("button", { name: "more" }));
    await waitFor(() => expect(fig.textContent).toContain("x".repeat(200)));
    press("j");
    await waitFor(() => expect(card()).toHaveTextContent("p2 x"), SLOW);
    fig = screen.getByRole("figure", { name: "Instagram preview" });
    expect(fig.textContent).not.toContain("x".repeat(200));
    expect(fig.textContent).toContain("…");
    expect(within(fig).getByRole("button", { name: "more" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
  });

  test("ac5_the_line_under_the_preview_shows_the_source_and_reason", async () => {
    withQueue([
      post("p1", {}, { visual_source: "uploaded", visual_reason: "Your own photo of the dish." }),
    ]);
    await mount();
    await ready();
    const reason = inCard().getByText(/Your own photo of the dish\./);
    expect(reason.parentElement).toHaveTextContent("Uploaded");
  });

  test("ac12_j_and_k_move_the_current_post_and_focus_its_queue_item", async () => {
    withQueue([P1, P2]);
    await mount();
    await ready();
    showing("p1");
    press("j");
    await waitFor(() => showing("p2"), SLOW);
    const second = item("Sat 18:30, Instagram");
    expect(second).toContainElement(document.activeElement as HTMLElement);
    expect(within(second).getByRole("button")).toHaveAttribute("aria-current", "true");
    expect(Element.prototype.scrollIntoView).toHaveBeenCalledWith({
      block: "nearest",
      inline: "nearest",
    });
    press("k");
    await waitFor(() => showing("p1"), SLOW);
    expect(item("Fri 18:00, Instagram")).toContainElement(document.activeElement as HTMLElement);
  });

  test("ac12_keys_are_ignored_while_typing_with_modifiers_in_the_top_bar_and_in_menus", async () => {
    withQueue([P1, P2]);
    routes["POST /v1/posts/p1/approve"] = () => json(200, approved(P1));
    await mount();
    await ready();
    const noAction = () => {
      expect(count("POST /v1/posts/p1/approve")).toBe(0);
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(inCard().queryByRole("textbox", { name: "Caption" })).toBeNull();
    };
    for (const key of ["a", "e", "r"]) press(key, { ctrlKey: true });
    await tick();
    noAction();
    for (const key of ["a", "e", "r"]) fireEvent.keyDown(screen.getByRole("banner"), { key });
    await tick();
    noAction();
    fireEvent.keyDown(screen.getByRole("button", { name: "Account" }), { key: "Enter" });
    const menu = await screen.findByRole("menu");
    fireEvent.keyDown(menu, { key: "a" });
    await tick();
    expect(count("POST /v1/posts/p1/approve")).toBe(0);
    fireEvent.keyDown(menu, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());

    // In the reject note.
    click("Reject");
    const dialog = await screen.findByRole("dialog", { name: "Reject this post" }, SLOW);
    const note = within(dialog).getByRole("textbox", { name: "What should change?" });
    for (const key of ["a", "e", "r"]) fireEvent.keyDown(note, { key });
    await tick();
    expect(count("POST /v1/posts/p1/approve")).toBe(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    // In the caption.
    click("Edit");
    const caption = await inCard().findByRole("textbox", { name: "Caption" }, SLOW);
    for (const key of ["a", "e", "r"]) fireEvent.keyDown(caption, { key });
    await tick();
    expect(count("POST /v1/posts/p1/approve")).toBe(0);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  test("ac12_a_decided_post_ignores_a_e_and_r", async () => {
    withQueue([P1, P2]);
    routes["POST /v1/posts/p1/approve"] = () => json(200, approved(P1));
    await mount();
    await ready();
    click("Approve");
    await waitFor(() => showing("p2"), SLOW);
    press("k");
    await waitFor(() => showing("p1"), SLOW);
    expect(inCard().queryByRole("button", { name: "Approve" })).toBeNull();
    expect(inCard().queryByRole("button", { name: "Edit" })).toBeNull();
    expect(inCard().queryByRole("button", { name: "Reject" })).toBeNull();
    for (const key of ["a", "e", "r"]) press(key);
    await tick(200);
    expect(count("POST /v1/posts/p1/approve")).toBe(1);
    expect(calls.filter((c) => c.method !== "GET").length).toBe(1);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(inCard().queryByRole("textbox", { name: "Caption" })).toBeNull();
  });

  test("ac12_actions_are_named_exactly_and_carry_their_shortcuts", async () => {
    withQueue([P1]);
    await mount();
    await ready();
    expect(button("Approve")).toHaveAttribute("aria-keyshortcuts", "A");
    expect(button("Edit")).toHaveAttribute("aria-keyshortcuts", "E");
    expect(button("Reject")).toHaveAttribute("aria-keyshortcuts", "R");
  });

  test("ac18_the_filter_lists_brands_with_posts_and_requests_brand_id", async () => {
    routes["GET /v1/brands/b3/profile"] = () => json(200, profile("Harbour Books"));
    routes[QUEUE] = (c) => {
      const b = new URLSearchParams(c.search).get("brand_id");
      const waiting = [...waitingOf([P1, P2, Q1]), { brand_id: "b3", count: 0, timezone: "UTC" }];
      return json(200, queuePage(b === "b2" ? [Q1] : [P1, P2, Q1], null, waiting));
    };
    await mount();
    await ready();
    const group = within(screen.getByRole("group", { name: "Brand" }));
    expect(group.getByRole("button", { name: "All brands" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    const pulse = await group.findByRole("button", { name: "Pulse Club" }, SLOW);
    expect(group.getByRole("button", { name: "Nori Kitchen" })).toBeVisible();
    expect(group.queryByRole("button", { name: "Harbour Books" })).toBeNull();
    expect(group.getAllByRole("button")).toHaveLength(3);
    fireEvent.click(pulse);
    expect(group.getByRole("button", { name: "Pulse Club" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await waitFor(
      () => expect(queueCalls().some((q) => q.get("brand_id") === "b2")).toBe(true),
      SLOW,
    );
    await waitFor(() => expect(queue().getAllByRole("listitem")).toHaveLength(1), SLOW);
  });

  test("ac18_after_an_approve_a_brand_whose_count_is_2_reads_2_posts", async () => {
    const Q2 = post("q2", { brand_id: "b2", starts_at: "2026-10-24T05:00:00Z" });
    routes[QUEUE] = (c) => {
      const b = new URLSearchParams(c.search).get("brand_id");
      return b === "b2"
        ? json(200, queuePage([Q1, Q2], null, waitingOf([P2, Q1, Q2])))
        : json(200, queuePage([P1, P2, Q1, Q2]));
    };
    routes["POST /v1/posts/p1/approve"] = () => json(200, approved(P1));
    await mount();
    await ready();
    expect(main().getByText("4 posts waiting for you")).toBeVisible();
    click("Approve");
    expect(await main().findByText("3 posts waiting for you", {}, SLOW)).toBeVisible();
    const group = within(screen.getByRole("group", { name: "Brand" }));
    fireEvent.click(await group.findByRole("button", { name: "Pulse Club" }, SLOW));
    expect(await main().findByText("2 posts waiting for you", {}, SLOW)).toBeVisible();
  });

  test("ac18_show_more_adds_new_posts_once_and_focuses_the_first_new_one", async () => {
    routes[QUEUE] = (c) =>
      new URLSearchParams(c.search).get("cursor") === "p2"
        ? json(200, queuePage([P2, P3], null, waitingOf([P1, P2, P3])))
        : json(200, queuePage([P1, P2], "p2", waitingOf([P1, P2, P3])));
    await mount();
    await ready();
    fireEvent.click(await screen.findByRole("button", { name: "Show more posts" }, SLOW));
    await waitFor(
      () => expect(queueCalls().some((q) => q.get("cursor") === "p2")).toBe(true),
      SLOW,
    );
    const third = await queue().findByText("Sun 18:00, Instagram", {}, SLOW);
    expect(queue().getAllByText("Sat 18:30, Instagram")).toHaveLength(1);
    expect(
      queue()
        .getAllByRole("listitem")
        .filter((li) => within(li).queryByText(/, Instagram$/)),
    ).toHaveLength(3);
    await waitFor(() =>
      expect(third.closest("li")).toContainElement(document.activeElement as HTMLElement),
    );
    expect(screen.queryByRole("button", { name: "Show more posts" })).toBeNull();
  });

  test("ac18_a_held_show_more_answer_for_the_previous_filter_changes_nothing", async () => {
    const held = hold();
    const late = post("p9", { starts_at: "2026-10-26T18:00:00Z" });
    routes[QUEUE] = async (c) => {
      const q = new URLSearchParams(c.search);
      if (q.get("brand_id") === "b2")
        return json(200, queuePage([Q1], null, waitingOf([P1, P2, Q1])));
      if (q.get("cursor") === "p2") {
        await held.gate;
        return json(200, queuePage([late], null, waitingOf([P1, P2, Q1, late])));
      }
      return json(200, queuePage([P1, P2, Q1], "p2"));
    };
    await mount();
    await ready();
    fireEvent.click(await screen.findByRole("button", { name: "Show more posts" }, SLOW));
    await waitFor(
      () => expect(queueCalls().some((q) => q.get("cursor") === "p2")).toBe(true),
      SLOW,
    );
    const group = within(screen.getByRole("group", { name: "Brand" }));
    fireEvent.click(await group.findByRole("button", { name: "Pulse Club" }, SLOW));
    await waitFor(() => expect(queue().getAllByRole("listitem")).toHaveLength(1), SLOW);
    held.release();
    await tick(300);
    expect(queue().getAllByRole("listitem")).toHaveLength(1);
    expect(queue().queryByText("Mon 18:00, Instagram")).toBeNull();
  });

  test("ac18_invalid_cursor_reloads_the_first_page", async () => {
    routes[QUEUE] = (c) =>
      new URLSearchParams(c.search).has("cursor")
        ? json(422, err("invalid_cursor", "This page link is out of date. Start again."))
        : json(200, queuePage([P1, P2], "p2"));
    await mount();
    await ready();
    const before = queueCalls().filter((q) => !q.has("cursor")).length;
    fireEvent.click(await screen.findByRole("button", { name: "Show more posts" }, SLOW));
    await waitFor(() => expect(queueCalls().some((q) => q.has("cursor"))).toBe(true), SLOW);
    await waitFor(
      () => expect(queueCalls().filter((q) => !q.has("cursor")).length).toBeGreaterThan(before),
      SLOW,
    );
    const last = queueCalls().at(-1)!;
    expect(last.has("cursor")).toBe(false);
  });

  test("ac19_an_empty_queue_is_all_caught_up_without_brand_links", async () => {
    withQueue([]);
    await mount();
    // The session gate renders main once GET /v1/me answers, so wait on the screen first.
    expect(
      await screen.findByRole("heading", { name: "You're all caught up" }, SLOW),
    ).toBeVisible();
    expect(main().getByText("New posts show up here as soon as they're written.")).toBeVisible();
    expect(main().queryByRole("link", { name: "Back to brands" })).toBeNull();
    expect(main().queryByRole("link", { name: "Open the calendar" })).toBeNull();
  });

  test("ac19_deciding_the_last_listed_post_with_a_cursor_offers_show_more", async () => {
    withQueue([P1], "p1", waitingOf([P1, P2]));
    routes["POST /v1/posts/p1/approve"] = () => json(200, approved(P1));
    await mount();
    await ready();
    click("Approve");
    await waitFor(() => expect(count("POST /v1/posts/p1/approve")).toBe(1), SLOW);
    await screen.findByText("Goes out Fri 23 Oct, 18:00 on Instagram.", {}, SLOW);
    expect(screen.getByRole("button", { name: "Show more posts" })).toBeVisible();
    expect(main().queryByRole("heading", { name: "You're all caught up" })).toBeNull();
  });

  test("ac19_deciding_the_last_waiting_post_offers_the_calendar", async () => {
    withQueue([P1]);
    routes["POST /v1/posts/p1/approve"] = () => json(200, approved(P1));
    await mount();
    await ready();
    click("Approve");
    expect(
      await main().findByRole("heading", { name: "You're all caught up" }, SLOW),
    ).toBeVisible();
    expect(main().getByRole("link", { name: "Open the calendar" })).toHaveAttribute(
      "href",
      "/brands/b1/calendar",
    );
    expect(main().queryByRole("link", { name: "Back to brands" })).toBeNull();
  });

  test("ac19_loading_is_busy", async () => {
    const held = hold();
    routes[QUEUE] = async () => {
      await held.gate;
      return json(200, queuePage([P1]));
    };
    await mount();
    await waitFor(() => expect(queueCalls().length).toBe(1), SLOW);
    const busy = screen.getByRole("main").querySelector('[aria-busy="true"]') as HTMLElement;
    expect(busy).not.toBeNull();
    expect(within(busy).getByText("Loading")).toBeInTheDocument();
    held.release();
    await ready();
  });

  test("ac19_a_500_shows_the_error_and_try_again_reloads", async () => {
    let fail = true;
    routes[QUEUE] = () => (fail ? json(500, err("internal")) : json(200, queuePage([P1])));
    await mount();
    expect(await screen.findByText("Couldn't load the review queue", {}, LONG)).toBeVisible();
    expect(screen.getByText("Check your connection and try again.")).toBeVisible();
    fail = false;
    const before = queueCalls().length;
    click("Try again");
    await waitFor(() => expect(queueCalls().length).toBeGreaterThan(before), SLOW);
    await ready();
    expect(screen.queryByText("Couldn't load the review queue")).toBeNull();
  }, 20000);
});

describe("FR-N2 AI image badge", () => {
  test("ac6_an_ai_image_is_badged_on_the_preview_and_the_thumbnail_and_real_photos_are_not", async () => {
    withQueue([
      post(
        "p1",
        {},
        { visual_source: "generated", ai_generated: true, visual_reason: "Made for this post." },
      ),
      post("p2", { starts_at: "2026-10-24T17:30:00Z" }, { visual_source: "crawled" }),
      post("p3", { starts_at: "2026-10-25T18:00:00Z" }, { visual_source: "owner" }),
    ]);
    await mount();
    await ready();
    const fig = await screen.findByRole("figure", { name: "Instagram preview" }, SLOW);
    expect(within(fig).getByText("AI image")).toBeVisible();
    expect(within(item("Fri 18:00, Instagram")).getByText("AI image")).toBeInTheDocument();
    expect(within(item("Sat 18:30, Instagram")).queryByText("AI image")).toBeNull();
    expect(within(item("Sun 18:00, Instagram")).queryByText("AI image")).toBeNull();
    fireEvent.click(queue().getByText("Sat 18:30, Instagram"));
    await waitFor(() => showing("p2"), SLOW);
    expect(
      within(screen.getByRole("figure", { name: "Instagram preview" })).queryByText("AI image"),
    ).toBeNull();
    fireEvent.click(queue().getByText("Sun 18:00, Instagram"));
    await waitFor(() => showing("p3"), SLOW);
    expect(
      within(screen.getByRole("figure", { name: "Instagram preview" })).queryByText("AI image"),
    ).toBeNull();
  });
});

describe("FR-D4 empty why now", () => {
  test("ac19_a_post_with_no_why_now_shows_no_why_this_slot_row", async () => {
    withQueue([post("p1", { why_now: "" })]);
    await mount();
    await ready();
    expect(screen.getByText("Goes out")).toBeVisible();
    expect(screen.queryByText("Why this slot")).toBeNull();
  });

  test("ac19_a_post_with_a_why_now_still_shows_it", async () => {
    withQueue([post("p1")]);
    await mount();
    await ready();
    expect(screen.getByText("Why this slot")).toBeVisible();
    expect(screen.getByText("Why p1")).toBeVisible();
  });
});

describe("autopilot (FR-G4)", () => {
  test("fr_g4_says_when_autopilot_approves_a_post_until_someone_decides", async () => {
    const P1 = post("p1", { auto_approve_at: "2026-10-21T08:12:00Z" });
    withQueue([P1, post("p2")]);
    routes["POST /v1/posts/p1/approve"] = () =>
      json(200, { ...approved(P1), auto_approve_at: null });
    await mount();
    await ready();
    showing("p1");
    expect(inCard().getByText("Autopilot approves it")).toBeInTheDocument();
    expect(card()).toHaveTextContent(
      "Wed 21 Oct, 09:12, unless you change, reject or approve it first.",
    );
    click("Approve");
    await waitFor(() => showing("p2"), SLOW);
    expect(inCard().queryByText("Autopilot approves it")).toBeNull();
  });

  test("fr_g4_a_flagged_post_waits_for_a_person", async () => {
    const flags = [{ level: "warn", code: "too_many_links", message: "Two links.", match: null }];
    withQueue([post("p1", { auto_approve_at: "2026-10-21T08:12:00Z" }, { review_flags: flags })]);
    await mount();
    await ready();
    showing("p1");
    expect(inCard().queryByText("Autopilot approves it")).toBeNull();
  });
});
