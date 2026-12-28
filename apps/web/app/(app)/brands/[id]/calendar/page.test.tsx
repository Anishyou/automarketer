/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
// @ts-ignore module is built by this job
import * as LayoutModule from "../../../layout";
// @ts-ignore module is built by this job
import * as ProvidersModule from "../../../../providers";

const nav = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/brands/b1/calendar",
  useRouter: () => ({ push: nav.push, replace: nav.replace, prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({ id: "b1" }),
}));

type Comp<P> = (props: P) => unknown;
const Page = PageModule.default as unknown as Comp<{ params: Promise<{ id: string }> }>;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;
const Providers = ((ProvidersModule as Record<string, unknown>).Providers ??
  (ProvidersModule as Record<string, unknown>).default) as ComponentType<{ children: ReactNode }>;

const json = (status: number, body: unknown) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const err = (code: string) => ({ error: { code, message: "m", details: null, request_id: "r" } });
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
const slot = (id: string, starts_at: string, extra: object = {}) => ({
  id,
  platform: "instagram",
  starts_at,
  pillar: "Menu hero",
  format: "image",
  idea: `Idea ${id}`,
  why_now: `Because ${id}`,
  cites: [],
  ...extra,
});
const cal = (timezone: string, slots: unknown[]) => ({ brand_id: "b1", timezone, slots });
const job = (status: string, extra: object = {}) => ({
  id: "j1",
  type: "calendar_generation",
  status,
  progress: 0,
  result: null,
  error: null,
  ...extra,
});

type Call = { method: string; path: string; search: string; body: unknown };
let calls: Call[];
let desktop: boolean;
let routes: Record<string, (c: Call) => Response | Promise<Response>>;
const count = (key: string) => calls.filter((c) => `${c.method} ${c.path}` === key).length;
const gets = () =>
  calls
    .filter((c) => c.method === "GET" && c.path === "/v1/brands/b1/calendar")
    .map((c) => c.search);

beforeEach(() => {
  nav.replace.mockReset();
  nav.push.mockReset();
  calls = [];
  desktop = true;
  routes = {
    "GET /v1/me": () => json(200, ME),
    "GET /v1/brands/b1/profile": () => json(200, PROFILE),
  };
  vi.stubGlobal("fetch", async (input: Request | string, init?: RequestInit) => {
    const req = input instanceof Request ? input : new Request(input, init);
    const url = new URL(req.url);
    const text = req.method === "GET" ? "" : await req.clone().text();
    const call = {
      method: req.method,
      path: url.pathname,
      search: url.search,
      body: text ? JSON.parse(text) : undefined,
    };
    calls.push(call);
    const h = routes[`${req.method} ${url.pathname}`];
    return h ? h(call) : json(404, err("not_found"));
  });
  window.matchMedia = ((q: string) => ({
    matches: desktop && q === "(min-width: 1024px)",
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
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

// Only Date is faked, so polling and waitFor keep running on real timers.
const pin = (iso: string) => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(iso));
};
async function node<P extends object>(C: Comp<P>, props: P): Promise<ReactNode> {
  if (C.constructor.name === "AsyncFunction") return (await C(props)) as ReactNode;
  return createElement(C as ComponentType<P>, props);
}
const mount = async () =>
  render(
    createElement(
      Providers,
      null,
      await node(Layout, {
        children: await node(Page, { params: Promise.resolve({ id: "b1" }) }),
      }),
    ),
  );
const SLOW = { timeout: 6000 };
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const tab = (name: string) => fireEvent.mouseDown(screen.getByRole("tab", { name }));
const withSlots = (tz: string, slots: unknown[]) => {
  routes["GET /v1/brands/b1/calendar"] = () => json(200, cal(tz, slots));
};
const card = (name: string) => screen.findByRole("button", { name }, SLOW);

describe("FR-D4 real calendar", () => {
  test("ac5_week_view_requests_the_brand_local_week", async () => {
    pin("2026-11-09T23:30:00Z");
    // One slot, so the grid shows instead of the empty state.
    withSlots("Asia/Tokyo", [slot("a", "2026-11-12T03:00:00Z")]);
    await mount();
    await waitFor(() => expect(gets().length).toBeGreaterThan(0), SLOW);
    await screen.findByRole("tab", { name: "Week" }, SLOW);
    expect(gets()[0]).toBe("");
    tab("Week");
    await waitFor(() => expect(gets()).toContain("?from=2026-11-09&to=2026-11-16"), SLOW);
    const today = document.querySelector('time[datetime="2026-11-10"]')!;
    expect(today).toBeInTheDocument();
    expect(today.className).toContain("bg-foreground");
    expect(document.querySelector('time[datetime="2026-11-09"]')!.className).not.toContain(
      "bg-foreground",
    );
    click("Next week");
    await waitFor(() => expect(gets()).toContain("?from=2026-11-16&to=2026-11-23"), SLOW);
    tab("Month");
    await waitFor(() => expect(gets()).toContain("?from=2026-10-26&to=2026-12-07"), SLOW);
  });

  test("ac7_opening_a_card_shows_the_text_sheet_with_a_live_move_form", async () => {
    pin("2026-10-20T12:00:00Z");
    withSlots("Europe/London", [
      slot("a", "2026-10-26T18:00:00Z", { post_id: null }),
      slot("b", "2026-10-28T18:00:00Z", { post_id: null }),
    ]);
    await mount();
    const a = await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    await waitFor(() => expect(a).toHaveAttribute("draggable", "true"), SLOW);
    fireEvent.click(a);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Mon 26 Oct, 18:00")).toBeVisible();
    expect(within(dialog).getByText("Idea a")).toBeVisible();
    expect(within(dialog).getByText("Menu hero, image")).toBeVisible();
    expect(within(dialog).getByText("Why now: Because a")).toBeVisible();
    expect(within(dialog).getByText("When")).toBeVisible();
    expect(within(dialog).getByText("Where")).toBeVisible();
    expect(within(dialog).queryByText("Open post")).toBeNull();
    const day = within(dialog).getByLabelText("Move to another day");
    expect(day).toBeEnabled();
    expect(day).toHaveAttribute("min", "2026-10-20");
    // The brand-zone date of now + 366 days (London is still on summer time on 21 Oct 2027).
    expect(day).toHaveAttribute("max", "2027-10-21");
    expect(within(dialog).getByRole("button", { name: "Move post" })).toBeDisabled(); // same day
    expect(document.body.textContent).not.toContain("Moving posts isn't available yet");
  });

  test("fr_n1_a_held_brand_plans_and_says_five_weeks", async () => {
    pin("2026-10-20T12:00:00Z");
    let done = false;
    routes["GET /v1/brands/b1/calendar"] = () =>
      json(200, {
        ...cal("Europe/London", [slot("a", "2026-10-26T18:00:00Z")]),
        drafts_held_until: "2026-10-27T12:00:00Z",
        default_weeks: 5,
      });
    routes["POST /v1/brands/b1/calendar/generate"] = () =>
      json(202, { brand_id: "b1", job_id: "j1", weeks: 5 });
    routes["GET /v1/jobs/j1"] = () =>
      done
        ? json(200, job("succeeded", { result: { outcome: "generated", slots: 20 } }))
        : json(200, job("running"));
    await mount();
    await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    click("Generate the next 5 weeks");
    expect(await screen.findByText("Planning the next 5 weeks", {}, SLOW)).toBeVisible();
    done = true;
    expect(await screen.findByText("Next 5 weeks planned", {}, { timeout: 8000 })).toBeVisible();
  }, 15000);

  test("ac8_generate_follows_the_job_and_refetches_on_success", async () => {
    pin("2026-10-20T12:00:00Z");
    let done = false;
    withSlots("Europe/London", [slot("a", "2026-10-26T18:00:00Z")]);
    routes["POST /v1/brands/b1/calendar/generate"] = () =>
      json(202, { brand_id: "b1", job_id: "j1", weeks: 4 });
    routes["GET /v1/jobs/j1"] = () =>
      done
        ? json(
            200,
            job("succeeded", { progress: 100, result: { outcome: "generated", slots: 16 } }),
          )
        : json(200, job("running", { progress: 0 }));
    await mount();
    await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    const before = gets().length;
    click("Generate the next 4 weeks");
    await waitFor(() => expect(count("POST /v1/brands/b1/calendar/generate")).toBe(1), SLOW);
    expect(calls.find((c) => c.method === "POST" && c.path.endsWith("/generate"))!.body).toEqual(
      {},
    );
    expect(await screen.findByText("Planning the next 4 weeks", {}, SLOW)).toBeVisible();
    expect(screen.getByText("0 %")).toBeVisible();
    expect(screen.getByRole("progressbar", { name: "Planning posts" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Generate the next 4 weeks" })).toHaveAttribute(
      "aria-busy",
      "true",
    );
    done = true; // the next poll finishes the job
    expect(
      await screen.findByText(
        "16 posts planned. Nothing is posted until you approve it.",
        {},
        { timeout: 8000 },
      ),
    ).toBeVisible();
    expect(gets().length).toBeGreaterThan(before);
  }, 15000);

  test("ac8_from_an_empty_calendar_the_progress_block_replaces_the_empty_state", async () => {
    pin("2026-10-20T12:00:00Z");
    withSlots("Europe/London", []);
    routes["POST /v1/brands/b1/calendar/generate"] = () =>
      json(202, { brand_id: "b1", job_id: "j1", weeks: 4 });
    routes["GET /v1/jobs/j1"] = () => json(200, job("running", { progress: 25 }));
    await mount();
    expect(await screen.findByText("Nothing planned yet", {}, SLOW)).toBeVisible();
    click("Generate the next 4 weeks");
    expect(await screen.findByText("Planning the next 4 weeks", {}, SLOW)).toBeVisible();
    expect(screen.queryByText("Nothing planned yet")).toBeNull();
  });

  test("ac9_409_strategy_not_saved_offers_go_to_strategy", async () => {
    pin("2026-10-20T12:00:00Z");
    withSlots("Europe/London", []);
    routes["POST /v1/brands/b1/calendar/generate"] = () => json(409, err("strategy_not_saved"));
    await mount();
    await screen.findByText("Nothing planned yet", {}, SLOW);
    click("Generate the next 4 weeks");
    expect(await screen.findByText("Save your strategy first", {}, SLOW)).toBeVisible();
    expect(screen.getByText("We plan the calendar from your saved strategy.")).toBeVisible();
    click("Go to strategy");
    expect(nav.push).toHaveBeenCalledWith("/brands/b1/strategy");
  });

  test("ac9_a_dead_job_and_a_skipped_outcome_show_their_toasts", async () => {
    pin("2026-10-20T12:00:00Z");
    withSlots("Europe/London", []);
    let result: unknown = null;
    routes["POST /v1/brands/b1/calendar/generate"] = () =>
      json(202, { brand_id: "b1", job_id: "j1", weeks: 4 });
    routes["GET /v1/jobs/j1"] = () =>
      json(200, result ? job("succeeded", { progress: 100, result }) : job("dead"));
    await mount();
    await screen.findByText("Nothing planned yet", {}, SLOW);
    click("Generate the next 4 weeks");
    expect(await screen.findByText("Couldn't plan the calendar", {}, SLOW)).toBeVisible();
    expect(screen.getByText("Try again, or come back later.")).toBeVisible();
    result = { outcome: "skipped" };
    routes["POST /v1/brands/b1/calendar/generate"] = () =>
      json(202, { brand_id: "b1", job_id: "j2", weeks: 4 });
    routes["GET /v1/jobs/j2"] = () =>
      json(200, job("succeeded", { id: "j2", progress: 100, result }));
    click("Generate the next 4 weeks");
    expect(
      await screen.findByText("Your strategy changed while we planned", {}, SLOW),
    ).toBeVisible();
    expect(screen.getByText("Generate again to plan with the new one.")).toBeVisible();
  });

  test("ac9_a_500_on_the_grid_request_shows_the_error_banner", async () => {
    pin("2026-10-20T12:00:00Z");
    let fail = true;
    // Only the October grid (from its first Monday, 28 Sep) fails; the zone and caption load.
    routes["GET /v1/brands/b1/calendar"] = (c) =>
      fail && c.search.startsWith("?from=2026-09-28")
        ? json(500, err("internal"))
        : json(200, cal("Europe/London", [slot("a", "2026-10-26T18:00:00Z")]));
    await mount();
    expect(await screen.findByText("Couldn't load the calendar", {}, SLOW)).toBeVisible();
    expect(screen.getByText("Check your connection and try again.")).toBeVisible();
    expect(screen.getByRole("tab", { name: "Month" })).toBeInTheDocument();
    fail = false;
    click("Try again");
    expect(await card("Mon 26 Oct, 18:00, Instagram, Menu hero")).toBeVisible();
    expect(screen.queryByText("Couldn't load the calendar")).toBeNull();
  });

  test("ac5_the_caption_counts_as_far_ahead_as_the_api_lists_and_a_phone_opens_on_week", async () => {
    pin("2026-10-20T12:00:00Z");
    desktop = false;
    withSlots("Europe/London", [slot("a", "2026-10-21T17:00:00Z")]);
    await mount();
    // 92 days, so a post added months ahead never hides behind "Nothing planned yet".
    await waitFor(() => expect(gets()).toContain("?from=2026-10-20&to=2027-01-20"), SLOW);
    expect(await screen.findByRole("tab", { name: "Week", selected: true }, SLOW)).toBeVisible();
    await waitFor(() => expect(gets()).toContain("?from=2026-10-19&to=2026-10-26"), SLOW);
  });
});

describe("FR-H7 calendar times in the brand zone", () => {
  test("ac6_both_sides_of_the_clock_change_show_18_00_in_london", async () => {
    pin("2026-10-20T12:00:00Z");
    withSlots("Europe/London", [
      slot("a", "2026-10-24T17:00:00Z"),
      slot("b", "2026-10-26T18:00:00Z", { idea: "<b>Ramen</b>" }),
      slot("c", "2026-10-27T18:00:00Z", { platform: "gbp", pillar: "Local" }),
    ]);
    await mount();
    const sat = await card("Sat 24 Oct, 18:00, Instagram, Menu hero");
    const mon = await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    const day = (k: string) => document.querySelector(`time[datetime="${k}"]`)!.closest("li")!;
    expect(day("2026-10-24")).toContainElement(sat);
    expect(day("2026-10-26")).toContainElement(mon);
    expect(within(sat).getByText("18:00")).toBeVisible();
    expect(within(mon).getByText("18:00")).toBeVisible();
    expect(within(mon).getByText("<b>Ramen</b>")).toBeVisible();
    expect(mon.querySelector("b")).toBeNull();
    const gbp = await card("Tue 27 Oct, 18:00, Google Business, Local");
    expect(gbp).toBeVisible();
  });
});

describe("FR-D4 write posts", () => {
  const WRITE = "POST /v1/brands/b1/posts/generate";
  const planned = () => withSlots("Europe/London", [slot("a", "2026-10-26T18:00:00Z")]);
  const writeButton = () => screen.getByRole("button", { name: "Write posts" });
  const toasts = () => document.querySelectorAll('[data-slot="toast"]');
  // Holds the write request open until `release` is called.
  const hold = () => {
    let release: (r: Response) => void = () => {};
    routes[WRITE] = () => new Promise<Response>((resolve) => (release = resolve));
    return (r: Response) => release(r);
  };
  const shown = async (title: string, variant: string, description: string) => {
    const el = (await screen.findByText(title, {}, SLOW)).closest('[data-slot="toast"]')!;
    expect(el).toHaveAttribute("data-variant", variant);
    expect(within(el as HTMLElement).getByText(description)).toBeVisible();
    expect(toasts().length).toBe(1);
  };

  test("ac13_write_posts_sits_before_generate_in_the_title_row", async () => {
    pin("2026-10-20T12:00:00Z");
    planned();
    await mount();
    await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    const write = writeButton();
    const generate = screen.getByRole("button", { name: "Generate the next 4 weeks" });
    expect(write.parentElement).toBe(generate.parentElement);
    expect(write.compareDocumentPosition(generate) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  test("ac13_a_click_posts_once_shows_busy_and_gives_focus_back", async () => {
    pin("2026-10-20T12:00:00Z");
    planned();
    const release = hold();
    await mount();
    await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    writeButton().focus();
    click("Write posts");
    await waitFor(() => expect(count(WRITE)).toBe(1), SLOW);
    expect(calls.find((c) => `${c.method} ${c.path}` === WRITE)!.body).toBeUndefined();
    await waitFor(() => expect(writeButton()).toHaveAttribute("aria-busy", "true"), SLOW);
    expect(writeButton()).toBeDisabled();
    release(json(202, { brand_id: "b1", queued: 3, over_limit: 0 }));
    await screen.findByText("Writing 3 posts", {}, SLOW);
    await waitFor(() => expect(writeButton()).toHaveFocus(), SLOW);
    expect(writeButton()).not.toBeDisabled();
    expect(count(WRITE)).toBe(1);
  });

  test.each([
    [
      "3_0",
      { queued: 3, over_limit: 0 },
      "success",
      "Writing 3 posts",
      "They appear in Review when they're ready. Nothing is posted until you approve it.",
    ],
    [
      "1_0",
      { queued: 1, over_limit: 0 },
      "success",
      "Writing 1 post",
      "They appear in Review when they're ready. Nothing is posted until you approve it.",
    ],
    [
      "2_4",
      { queued: 2, over_limit: 4 },
      "success",
      "Writing 2 posts",
      "4 more posts wait for the next daily limit. Use Write posts again after it resets.",
    ],
    [
      "2_1",
      { queued: 2, over_limit: 1 },
      "success",
      "Writing 2 posts",
      "1 more post waits for the next daily limit. Use Write posts again after it resets.",
    ],
    [
      "0_4",
      { queued: 0, over_limit: 4 },
      "error",
      "Today's limit for new posts is reached",
      "Use Write posts again after the daily limit resets.",
    ],
    [
      "0_0",
      { queued: 0, over_limit: 0 },
      "default",
      "All planned posts are written or being written",
      "They appear in Review when they're ready.",
    ],
  ])("ac13_answer_%s_shows_its_toast", async (_name, body, variant, title, description) => {
    pin("2026-10-20T12:00:00Z");
    planned();
    routes[WRITE] = () => json(202, { brand_id: "b1", ...body });
    await mount();
    await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    click("Write posts");
    await shown(title, variant, description);
  });

  test("ac13_409_strategy_not_saved_offers_go_to_strategy", async () => {
    pin("2026-10-20T12:00:00Z");
    planned();
    routes[WRITE] = () => json(409, err("strategy_not_saved"));
    await mount();
    await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    click("Write posts");
    await shown("Save your strategy first", "error", "We write posts from your saved strategy.");
    click("Go to strategy");
    expect(nav.push).toHaveBeenCalledWith("/brands/b1/strategy");
  });

  test("ac13_403_says_you_cant_write_posts", async () => {
    pin("2026-10-20T12:00:00Z");
    planned();
    routes[WRITE] = () => json(403, err("forbidden"));
    await mount();
    await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    click("Write posts");
    await shown("You can't write posts for this brand", "error", "Ask someone who can edit it.");
  });

  test.each([
    ["a_500", () => json(500, err("internal"))],
    [
      "a_network_failure",
      () => {
        throw new TypeError("Failed to fetch");
      },
    ],
  ])("ac13_%s_shows_the_generic_error", async (_name, answer) => {
    pin("2026-10-20T12:00:00Z");
    planned();
    routes[WRITE] = answer;
    await mount();
    await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    click("Write posts");
    await shown("Couldn't write posts", "error", "Check your connection and try again.");
  });

  test("ac14_no_slots_means_no_write_posts_button", async () => {
    pin("2026-10-20T12:00:00Z");
    withSlots("Europe/London", []);
    await mount();
    expect(await screen.findByText("Nothing planned yet", {}, SLOW)).toBeVisible();
    expect(screen.getByRole("button", { name: "Generate the next 4 weeks" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Write posts" })).toBeNull();
  });

  test("ac14_while_a_generation_runs_write_posts_is_disabled_with_its_reason", async () => {
    pin("2026-10-20T12:00:00Z");
    planned();
    routes["POST /v1/brands/b1/calendar/generate"] = () =>
      json(202, { brand_id: "b1", job_id: "j1", weeks: 4 });
    routes["GET /v1/jobs/j1"] = () => json(200, job("running", { progress: 10 }));
    await mount();
    await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    click("Generate the next 4 weeks");
    expect(await screen.findByText("Planning the next 4 weeks", {}, SLOW)).toBeVisible();
    const write = writeButton();
    expect(write).toBeDisabled();
    write.parentElement!.focus();
    expect(
      (await screen.findAllByText("Wait until the calendar is planned")).length,
    ).toBeGreaterThan(0);
    expect(count(WRITE)).toBe(0);
  });

  test("ac14_generate_stays_enabled_while_posts_are_being_requested", async () => {
    pin("2026-10-20T12:00:00Z");
    planned();
    hold();
    await mount();
    await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    click("Write posts");
    await waitFor(() => expect(writeButton()).toHaveAttribute("aria-busy", "true"), SLOW);
    expect(screen.getByRole("button", { name: "Generate the next 4 weeks" })).toBeEnabled();
  });
});

describe("FR-D4 auto-write switch", () => {
  const WS_GET = "GET /v1/workspaces/w1";
  const WS_PATCH = "PATCH /v1/workspaces/w1";
  const workspace = (auto_write = true) => ({
    id: "w1",
    name: "Ada workspace",
    ai_images: "fallback_only",
    auto_write,
  });
  const setup = (role = "owner", auto_write = true) => {
    pin("2026-10-20T12:00:00Z");
    withSlots("Europe/London", [slot("a", "2026-10-26T18:00:00Z")]);
    routes["GET /v1/me"] = () =>
      json(200, {
        ...ME,
        memberships: [{ workspace_id: "w1", workspace_name: "Ada workspace", role }],
      });
    routes[WS_GET] = () => json(200, workspace(auto_write));
  };
  const SWITCH = { name: "Write posts automatically" };
  const toggle = () => screen.getByRole("switch", SWITCH);
  const ready = async () => {
    await mount();
    await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    return screen.findByRole("switch", SWITCH, SLOW);
  };
  const patches = () => calls.filter((c) => `${c.method} ${c.path}` === WS_PATCH);
  const shown = async (title: string, variant: string, description: string) => {
    const el = (await screen.findByText(title, {}, SLOW)).closest('[data-slot="toast"]')!;
    expect(el).toHaveAttribute("data-variant", variant);
    expect(within(el as HTMLElement).getByText(description)).toBeVisible();
  };

  test("acs7_an_owner_sees_a_checked_switch_with_its_caption", async () => {
    setup();
    expect(await ready()).toBeChecked();
    expect(
      screen.getByText(
        "We write each post 8 days before it goes out, for every brand in this workspace. Nothing is posted until you approve it.",
      ),
    ).toBeVisible();
    expect(toggle()).toBeEnabled();
    expect(document.getElementById("auto-write")).toBe(toggle());
  });

  test("acs7_switching_off_and_on_patches_once_each_keeps_focus_and_toasts", async () => {
    setup();
    let release: (r: Response) => void = () => {};
    routes[WS_PATCH] = () => new Promise<Response>((resolve) => (release = resolve));
    const sw = await ready();
    sw.focus();
    fireEvent.click(sw);
    expect(toggle()).not.toBeChecked(); // at once, before the answer
    expect(toggle()).toHaveFocus();
    fireEvent.click(toggle()); // ignored while the request runs
    await waitFor(() => expect(patches().length).toBe(1), SLOW);
    expect(patches()[0].body).toEqual({ auto_write: false });
    release(json(200, workspace(false)));
    await shown(
      "Automatic writing is off",
      "default",
      "We won't write posts until you use Write posts or turn this on again.",
    );
    expect(toggle()).not.toBeChecked();
    expect(toggle()).toHaveFocus();
    expect(patches().length).toBe(1);
    routes[WS_PATCH] = () => json(200, workspace(true));
    fireEvent.click(toggle());
    await shown(
      "Automatic writing is on",
      "success",
      "We write each post 8 days before it goes out.",
    );
    expect(patches().length).toBe(2);
    expect(patches()[1].body).toEqual({ auto_write: true });
    expect(toggle()).toBeChecked();
  });

  test.each([
    [
      "a_403",
      () => json(403, err("forbidden")),
      "You can't change this setting",
      "Ask an owner or admin to change this.",
    ],
    [
      "a_500",
      () => json(500, err("internal")),
      "Couldn't change automatic writing",
      "Check your connection and try again.",
    ],
  ])("acs7_%s_shows_its_toast_and_reverts_the_switch", async (_name, answer, title, text) => {
    setup();
    routes[WS_PATCH] = answer;
    const sw = await ready();
    fireEvent.click(sw);
    await shown(title, "error", text);
    await waitFor(() => expect(toggle()).toBeChecked(), SLOW);
  });

  test.each(["editor", "viewer"])(
    "acs7_a_%s_gets_a_disabled_switch_with_a_reason",
    async (role) => {
      setup(role);
      const sw = await ready();
      expect(sw).toBeDisabled();
      sw.parentElement!.focus();
      expect(
        (await screen.findAllByText("Ask an owner or admin to change this")).length,
      ).toBeGreaterThan(0);
      expect(patches().length).toBe(0);
    },
  );

  test("acs7_the_switch_is_absent_in_the_empty_state", async () => {
    setup();
    withSlots("Europe/London", []);
    await mount();
    expect(await screen.findByText("Nothing planned yet", {}, SLOW)).toBeVisible();
    expect(screen.queryByRole("switch")).toBeNull();
  });

  test("acs7_the_switch_is_absent_while_the_workspace_is_pending", async () => {
    setup();
    routes[WS_GET] = () => new Promise<Response>(() => {});
    await mount();
    await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    await waitFor(() => expect(count(WS_GET)).toBe(1), SLOW);
    expect(screen.queryByRole("switch")).toBeNull();
  });

  test("acs7_the_switch_is_absent_when_the_workspace_request_fails", async () => {
    setup();
    routes[WS_GET] = () => json(500, err("internal"));
    await mount();
    await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    await waitFor(() => expect(count(WS_GET)).toBeGreaterThan(0), SLOW);
    await new Promise((r) => setTimeout(r, 200));
    expect(screen.queryByRole("switch")).toBeNull();
  });
});

describe("FR-D4 moving slots", () => {
  type Json = Record<string, unknown>;
  type Held = { call: Call; settle: (r: Response | Error) => void };
  const SAT24 = "Sat 24 Oct, 18:00, Instagram, Menu hero";
  const MON26 = "Mon 26 Oct, 18:00, Instagram, Menu hero";
  const TUE27 = "Tue 27 Oct, 18:00, Instagram, Menu hero";
  const WED28 = "Wed 28 Oct, 18:00, Instagram, Menu hero";
  const apiSlot = (id: string, starts_at: string, extra: Json = {}): Json => ({
    ...slot(id, starts_at),
    cites: { kind: "season", label: "autumn" },
    post_id: null,
    ...extra,
  });
  let store: Json[];
  let held: Held[];
  let getsFail: boolean;
  const toasts = () => document.querySelectorAll('[data-slot="toast"]');
  const dayLi = (k: string) =>
    document.querySelector(`time[datetime="${k}"]`)!.closest("li") as HTMLElement;
  const cardOn = (k: string, name: string) =>
    within(dayLi(k)).getByRole("button", { name }) as HTMLElement;
  const setup = (slots: Json[], now = "2026-10-20T12:00:00Z", role = "owner") => {
    pin(now);
    store = slots;
    held = [];
    getsFail = false;
    routes["GET /v1/brands/b1/calendar"] = () =>
      getsFail ? json(500, err("internal")) : json(200, cal("Europe/London", store));
    routes["GET /v1/me"] = () =>
      json(200, {
        ...ME,
        memberships: [{ workspace_id: "w1", workspace_name: "Ada workspace", role }],
      });
    for (const id of ["a", "b", "p", "past"])
      routes[`PATCH /v1/calendar-slots/${id}`] = (c) =>
        new Promise<Response>((resolve, reject) =>
          held.push({ call: c, settle: (r) => (r instanceof Error ? reject(r) : resolve(r)) }),
        );
  };
  const startsAt = (h: Held) => (h.call.body as { starts_at: string }).starts_at;
  // The answer a server would give: the slot at `at`, the stored one untouched.
  const answer = (h: Held, id: string, at: string) =>
    h.settle(
      json(200, { slot: { ...store.find((s) => s.id === id)!, starts_at: at }, job_id: null }),
    );
  // A 200 that also moves the stored slot, so a later refetch agrees.
  const accept = (h: Held, id = "a") => {
    const at = new Date(startsAt(h)).toISOString();
    store = store.map((s) => (s.id === id ? { ...s, starts_at: at } : s));
    answer(h, id, at);
  };
  const transfer = (id: string) => ({ setData: () => {}, getData: () => id, effectAllowed: "" });
  const drag = (from: HTMLElement, day: string, id = "a") => {
    const dataTransfer = transfer(id);
    fireEvent.dragStart(from, { dataTransfer });
    fireEvent.dragOver(dayLi(day), { dataTransfer });
    fireEvent.drop(dayLi(day), { dataTransfer });
  };
  const ready = async (name: string) => {
    const el = await card(name);
    await waitFor(() => expect(el).toHaveAttribute("draggable", "true"), SLOW);
    return el;
  };
  const focusedOn = (k: string, name: string) =>
    waitFor(() => expect(document.activeElement).toBe(cardOn(k, name)), SLOW);
  const shown = async (title: string, description: string, variant?: string) => {
    const el = (await screen.findByText(title, {}, SLOW)).closest('[data-slot="toast"]')!;
    if (variant) expect(el).toHaveAttribute("data-variant", variant);
    expect(within(el as HTMLElement).getByText(description)).toBeVisible();
    expect(toasts().length).toBe(1);
    return el as HTMLElement;
  };
  const closeSheet = async () => {
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull(), SLOW);
  };
  const reason = async (move: HTMLElement, text: string) => {
    await waitFor(() => expect(move).toBeDisabled(), SLOW);
    move.parentElement!.focus();
    expect((await screen.findAllByText(text)).length).toBeGreaterThan(0);
  };

  test("ac14_a_drop_sends_one_patch_keeps_the_zone_time_and_shows_the_card_at_once", async () => {
    // Sat 24 Oct is still summer time (18:00 = 17:00 UTC); Mon 26 Oct is not (18:00 = 18:00 UTC).
    setup([apiSlot("a", "2026-10-24T17:00:00Z"), apiSlot("b", "2026-10-27T18:00:00Z")]);
    await mount();
    const a = await ready(SAT24);
    expect(dayLi("2026-10-24")).toContainElement(a);
    drag(a, "2026-10-26");
    await waitFor(() => expect(held.length).toBe(1), SLOW);
    expect(count("PATCH /v1/calendar-slots/a")).toBe(1);
    const body = held[0].call.body as Json;
    expect(Object.keys(body)).toEqual(["starts_at"]);
    expect(startsAt(held[0])).toMatch(/(Z|[+-]\d\d:\d\d)$/);
    expect(Date.parse(startsAt(held[0]))).toBe(Date.parse("2026-10-26T18:00:00Z"));
    // Before the answer: on the new day, off the old one, and no toast.
    await waitFor(() => expect(cardOn("2026-10-26", MON26)).toBeInTheDocument(), SLOW);
    expect(within(dayLi("2026-10-24")).queryByRole("button", { name: SAT24 })).toBeNull();
    expect(screen.queryByText("Post moved")).toBeNull();
    accept(held[0]);
    const toast = await shown("Post moved", "It's now planned for Mon 26 Oct, 18:00.");
    await focusedOn("2026-10-26", MON26);
    // Undo sends the old instant and shows no second "Post moved".
    fireEvent.click(within(toast).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(held.length).toBe(2), SLOW);
    expect(Date.parse(startsAt(held[1]))).toBe(Date.parse("2026-10-24T17:00:00Z"));
    accept(held[1]);
    await focusedOn("2026-10-24", SAT24);
    // Undo closed the first toast and opened none.
    await waitFor(() => expect(screen.queryByText("Post moved")).toBeNull(), SLOW);
    expect(toasts().length).toBe(0);
    expect(count("PATCH /v1/calendar-slots/a")).toBe(2);
  });

  const STRATEGY = {
    brand_id: "b1",
    objective: "awareness",
    cadence: { instagram: { per_week: 2, auto: true, days: [], time: "18:00" } },
    pillars: ["Menu hero", "Team"].map((name) => ({ name, angles: [`${name} idea`] })),
    languages: ["en"],
    mix: { images: 60, carousels: 20, videos: 20 },
    campaign_starts_on: null,
    campaign_ends_on: null,
    autopilot: false,
    proposed: false,
    saved_at: "2026-10-14T10:00:00Z",
    pillars_job_id: null,
  };
  const ADD = "POST /v1/brands/b1/calendar/slots";
  // The slot editing API on `store`: adding, removing, and a new idea through job j1.
  const editable = (...args: Parameters<typeof setup>) => {
    setup(...args);
    routes["GET /v1/brands/b1/strategy"] = () => json(200, STRATEGY);
    routes[ADD] = (c) => {
      const added = apiSlot("n1", (c.body as Json).starts_at as string, {
        ...(c.body as Json),
        why_now: "",
      });
      store = [...store, added];
      return json(201, added);
    };
    for (const id of ["a", "n1"])
      routes[`DELETE /v1/calendar-slots/${id}`] = () => {
        store = store.filter((s) => s.id !== id);
        return json(204, null);
      };
  };
  const sheetOf = async (name: string) => {
    fireEvent.click(await ready(name));
    return within(await screen.findByRole("dialog"));
  };
  const idea = (status: string, outcome?: string) => () =>
    json(200, job(status, { type: "slot_idea", result: outcome ? { outcome } : null }));
  const askIdea = async () => {
    routes["GET /v1/jobs/j1"] = idea("running");
    const sheet = await sheetOf(MON26);
    fireEvent.click(await sheet.findByRole("button", { name: "New idea" }, SLOW));
    await waitFor(() => expect(held.length).toBe(1), SLOW);
    expect(held[0].call.body).toEqual({ regenerate_idea: true });
    held[0].settle(json(200, { slot: store[0], job_id: "j1" }));
    await waitFor(() => expect(count("GET /v1/jobs/j1")).toBeGreaterThan(0), SLOW);
    expect(sheet.getByRole("status")).toHaveTextContent(/^Writing a new idea/);
    return sheet;
  };

  test("fr_d4_add_a_post_sends_the_strategys_choices_and_undo_removes_it", async () => {
    editable([apiSlot("a", "2026-10-26T18:00:00Z")]);
    await mount();
    fireEvent.click(await screen.findByRole("button", { name: "Add post" }, SLOW));
    const sheet = within(await screen.findByRole("dialog", { name: "Add a post" }));
    fireEvent.change(sheet.getByLabelText("Idea"), { target: { value: "Meet the gyoza chef" } });
    fireEvent.change(sheet.getByLabelText("Date"), { target: { value: "2026-10-28" } });
    fireEvent.click(sheet.getByRole("button", { name: "Add post" }));
    const toast = await shown("Post added", "It's planned for Wed 28 Oct, 18:00.");
    expect(calls.find((c) => `${c.method} ${c.path}` === ADD)!.body).toEqual({
      starts_at: "2026-10-28T18:00:00.000Z",
      platform: "instagram",
      pillar: "Menu hero",
      format: "image",
      idea: "Meet the gyoza chef",
    });
    await focusedOn("2026-10-28", WED28);
    const before = gets().length;
    fireEvent.click(within(toast).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(count("DELETE /v1/calendar-slots/n1")).toBe(1), SLOW);
    await waitFor(() => expect(screen.queryByRole("button", { name: WED28 })).toBeNull(), SLOW);
    await waitFor(() => expect(gets().length).toBeGreaterThan(before), SLOW);
    expect(screen.queryByRole("button", { name: WED28 })).toBeNull();
    expect(cardOn("2026-10-26", MON26)).toBeInTheDocument();
  });

  test("fr_d4_an_add_too_close_to_another_post_says_so_at_its_time_and_adds_nothing", async () => {
    editable([apiSlot("a", "2026-10-26T18:00:00Z")]);
    routes[ADD] = () => json(409, err("slot_too_close"));
    await mount();
    fireEvent.click(await screen.findByRole("button", { name: "Add post" }, SLOW));
    const sheet = within(await screen.findByRole("dialog", { name: "Add a post" }));
    fireEvent.change(sheet.getByLabelText("Idea"), { target: { value: "Gyoza" } });
    fireEvent.click(sheet.getByRole("button", { name: "Add post" }));
    expect(
      await sheet.findByText(
        "Another Instagram post is less than 2 hours away. Pick another time.",
        {},
        SLOW,
      ),
    ).toBeVisible();
    expect(sheet.getByLabelText("Time")).toHaveFocus();
    expect(sheet.getByLabelText("Idea")).toHaveValue("Gyoza");
    expect(toasts().length).toBe(0);
  });

  test("fr_d4_without_a_saved_strategy_there_is_no_add_post", async () => {
    editable([apiSlot("a", "2026-10-26T18:00:00Z")]);
    routes["GET /v1/brands/b1/strategy"] = () =>
      json(200, { ...STRATEGY, proposed: true, saved_at: null });
    await mount();
    const sheet = await sheetOf(MON26);
    expect(await sheet.findByRole("button", { name: "New idea" }, SLOW)).toBeEnabled();
    await waitFor(() => expect(count("GET /v1/brands/b1/strategy")).toBeGreaterThan(0), SLOW);
    await closeSheet();
    expect(screen.queryByRole("button", { name: "Add post" })).toBeNull();
  });

  const removeA = async () => {
    const sheet = await sheetOf(MON26);
    fireEvent.click(await sheet.findByRole("button", { name: "Remove post" }, SLOW));
    const confirm = within(await screen.findByRole("alertdialog", { name: "Remove this post?" }));
    fireEvent.click(confirm.getByRole("button", { name: "Remove post" }));
  };

  test("fr_d4_remove_deletes_the_slot_once", async () => {
    editable([apiSlot("a", "2026-10-26T18:00:00Z"), apiSlot("b", "2026-10-27T18:00:00Z")]);
    await mount();
    await removeA();
    await shown("Post removed", "Nothing goes out on Instagram Mon 26 Oct, 18:00.");
    expect(count("DELETE /v1/calendar-slots/a")).toBe(1);
    expect(screen.queryByRole("button", { name: MON26 })).toBeNull();
    expect(screen.getByRole("button", { name: TUE27 })).toBeInTheDocument();
    await waitFor(
      () => expect(screen.getByRole("heading", { level: 2, name: "October 2026" })).toHaveFocus(),
      SLOW,
    );
  });

  test("fr_d4_a_refused_remove_shows_the_post_that_was_written_meanwhile", async () => {
    editable([apiSlot("a", "2026-10-26T18:00:00Z")]);
    routes["DELETE /v1/calendar-slots/a"] = () => {
      store = [{ ...store[0], post_id: "post1", post_status: "needs_review" }];
      return json(409, err("slot_has_post"));
    };
    await mount();
    await removeA();
    await shown("This post is written or being written", "Change it in Review.", "error");
    expect(await card(`${MON26}, post written`)).toBeInTheDocument();
  });

  test("fr_d4_a_new_idea_is_on_the_calendar_once_its_job_ends", async () => {
    editable([apiSlot("a", "2026-10-26T18:00:00Z")]);
    await mount();
    const sheet = await askIdea();
    expect(sheet.getByText("Idea a")).toBeVisible();
    store = [{ ...store[0], idea: "Prep before the doors open" }];
    routes["GET /v1/jobs/j1"] = idea("succeeded", "regenerated");
    await waitFor(
      () => expect(sheet.getByRole("status")).toHaveTextContent("New idea ready"),
      SLOW,
    );
    expect(sheet.getByText("Prep before the doors open")).toBeVisible();
    expect(sheet.queryByText("Idea a")).toBeNull();
  });

  test("fr_d4_a_new_idea_waits_for_a_calendar_read_that_failed", async () => {
    editable([apiSlot("a", "2026-10-26T18:00:00Z")]);
    await mount();
    const sheet = await askIdea();
    const read = routes["GET /v1/brands/b1/calendar"];
    let failed = 0;
    routes["GET /v1/brands/b1/calendar"] = (c) =>
      failed++ < 3 ? json(500, err("internal_error")) : read(c);
    store = [{ ...store[0], idea: "Prep before the doors open" }];
    routes["GET /v1/jobs/j1"] = idea("succeeded", "regenerated");
    await waitFor(
      () => expect(sheet.getByRole("status")).toHaveTextContent("New idea ready"),
      SLOW,
    );
    expect(failed).toBeGreaterThan(3);
    expect(sheet.getByText("Prep before the doors open")).toBeVisible();
  });

  test.each([
    ["dead", undefined, "This idea stays as it is. Try again, or come back later."],
    ["succeeded", "skipped", "The post or your strategy changed while we wrote it. Try again."],
  ])("fr_d4_a_new_idea_whose_job_is_%s_%s_keeps_the_old_one", async (status, outcome, text) => {
    editable([apiSlot("a", "2026-10-26T18:00:00Z")]);
    await mount();
    const sheet = await askIdea();
    routes["GET /v1/jobs/j1"] = idea(status, outcome);
    const alert = await sheet.findByRole("alert", {}, SLOW);
    expect(alert).toHaveTextContent("Couldn't write a new idea");
    expect(alert).toHaveTextContent(text);
    expect(sheet.getByText("Idea a")).toBeVisible();
    expect(sheet.queryByText("New idea ready.")).toBeNull();
  });

  test("fr_d4_a_move_during_a_new_idea_keeps_its_day_and_the_idea_of_its_own_job", async () => {
    editable([apiSlot("a", "2026-10-26T18:00:00Z")]);
    await mount();
    await askIdea();
    await closeSheet();
    drag(cardOn("2026-10-26", MON26.concat(", writing a new idea")), "2026-10-28");
    await waitFor(() => expect(held.length).toBe(2), SLOW);
    // The first job skips, as its slot moved; the move asked for the idea again, in job j2.
    routes["GET /v1/jobs/j1"] = idea("succeeded", "skipped");
    routes["GET /v1/jobs/j2"] = idea("succeeded", "regenerated");
    const polls = count("GET /v1/jobs/j1");
    await waitFor(() => expect(count("GET /v1/jobs/j1")).toBeGreaterThan(polls), SLOW);
    store = [{ ...store[0], starts_at: "2026-10-28T18:00:00Z", idea: "Prep before opening" }];
    held[1].settle(json(200, { slot: { ...store[0], idea: "Idea a" }, job_id: "j2" }));
    expect(await screen.findByText("New idea ready", {}, SLOW)).toBeVisible();
    expect(screen.getByText("For Wed 28 Oct, 18:00.")).toBeVisible();
    expect(screen.queryByText("Couldn't write a new idea")).toBeNull();
    expect(cardOn("2026-10-28", WED28)).toHaveTextContent("Prep before opening");
  });

  test("fr_d4_a_viewer_sees_no_add_remove_or_new_idea", async () => {
    editable([apiSlot("a", "2026-10-26T18:00:00Z")], "2026-10-20T12:00:00Z", "viewer");
    await mount();
    fireEvent.click(await card(MON26));
    const sheet = within(await screen.findByRole("dialog"));
    await waitFor(() => expect(count("GET /v1/me")).toBeGreaterThan(0), SLOW);
    await waitFor(() => expect(count("GET /v1/brands/b1/strategy")).toBeGreaterThan(0), SLOW);
    expect(sheet.queryByRole("button", { name: /New idea|Remove post/ })).toBeNull();
    await closeSheet();
    expect(screen.queryByRole("button", { name: "Add post" })).toBeNull();
  });

  test.each([
    ["needs_review", "This post is written.", "Change its time in Review", "/review"],
    ["scheduled", "This post is scheduled.", "Open post", "/posts/post1"],
    ["published", "This post is published.", "Open post", "/posts/post1"],
    ["skipped", "This post was skipped, so it won't go out.", "Open post", "/posts/post1"],
    ["failed", "This post couldn't be published.", "Open post", "/posts/post1"],
  ])("g23_a_slot_whose_post_is_%s_links_to_it", async (post_status, line, link, href) => {
    editable([apiSlot("a", "2026-10-26T18:00:00Z", { post_id: "post1", post_status })]);
    await mount();
    fireEvent.click(await card(`${MON26}, post written`));
    const sheet = within(await screen.findByRole("dialog"));
    expect(sheet.getByText(line)).toBeVisible();
    expect(sheet.getByRole("link", { name: link })).toHaveAttribute("href", href);
    expect(sheet.getAllByRole("link").length).toBe(1);
  });

  const HOLD =
    "We're waiting for photos before we write this brand's posts, until Fri 23 Oct, 13:00 at the latest. Use Write posts to write them now.";
  test.each([
    ["on", "2026-10-23T12:00:00Z", true, 1],
    ["over", "2026-10-20T11:00:00Z", true, 0],
    ["on_without_automatic_writing", "2026-10-23T12:00:00Z", false, 0],
  ])("g24_while_the_draft_hold_is_%s", async (_, drafts_held_until, auto_write, lines) => {
    editable([apiSlot("a", "2026-10-26T18:00:00Z")]);
    routes["GET /v1/brands/b1/calendar"] = () =>
      json(200, { ...cal("Europe/London", store), drafts_held_until });
    routes["GET /v1/workspaces/w1"] = () =>
      json(200, { id: "w1", name: "Ada", ai_images: "fallback_only", auto_write });
    await mount();
    await screen.findByRole("switch", { name: "Write posts automatically" }, SLOW);
    expect(screen.queryAllByText(HOLD).length).toBe(lines);
    expect(screen.queryAllByText(/waiting for photos/).length).toBe(lines);
  });

  test("ac14_a_day_whose_time_has_passed_is_not_a_target_and_a_drop_there_sends_nothing", async () => {
    // 18:30 UTC is 19:30 in London: today's 18:00 has gone, tomorrow's has not.
    setup([apiSlot("a", "2026-10-24T17:00:00Z")], "2026-10-20T18:30:00Z");
    await mount();
    const a = await ready(SAT24);
    const dataTransfer = transfer("a");
    fireEvent.dragStart(a, { dataTransfer });
    fireEvent.dragOver(dayLi("2026-10-20"), { dataTransfer });
    expect(dayLi("2026-10-20").className).not.toContain("bg-primary-subtle");
    fireEvent.dragOver(dayLi("2026-10-21"), { dataTransfer });
    expect(dayLi("2026-10-21").className).toContain("bg-primary-subtle");
    fireEvent.drop(dayLi("2026-10-20"), { dataTransfer });
    expect(dayLi("2026-10-24")).toContainElement(a);
    // The next real drop is the first request that was sent.
    drag(a, "2026-10-26");
    await waitFor(() => expect(held.length).toBe(1), SLOW);
    expect(Date.parse(startsAt(held[0]))).toBe(Date.parse("2026-10-26T18:00:00Z"));
    expect(count("PATCH /v1/calendar-slots/a")).toBe(1);
  });

  test("ac14_a_day_more_than_366_days_ahead_is_not_a_target_and_the_date_field_stops_there", async () => {
    // now + 366 days is 21 Oct 2026 12:00 UTC: 09:00 in London is in range that day, not the next.
    setup([apiSlot("a", "2026-10-23T08:00:00Z")], "2025-10-20T12:00:00Z");
    await mount();
    await screen.findByRole("tab", { name: "Month" }, SLOW); // the zone and the plan are loaded
    for (let i = 0; i < 12; i++) click("Next month");
    expect(
      await screen.findByRole("heading", { level: 2, name: "October 2026" }, SLOW),
    ).toBeVisible();
    const a = await ready("Fri 23 Oct, 09:00, Instagram, Menu hero");
    const dataTransfer = transfer("a");
    fireEvent.dragStart(a, { dataTransfer });
    fireEvent.dragOver(dayLi("2026-10-22"), { dataTransfer });
    expect(dayLi("2026-10-22").className).not.toContain("bg-primary-subtle");
    fireEvent.dragOver(dayLi("2026-10-21"), { dataTransfer });
    expect(dayLi("2026-10-21").className).toContain("bg-primary-subtle");
    fireEvent.drop(dayLi("2026-10-22"), { dataTransfer });
    expect(dayLi("2026-10-23")).toContainElement(a);
    drag(a, "2026-10-21");
    await waitFor(() => expect(held.length).toBe(1), SLOW);
    expect(Date.parse(startsAt(held[0]))).toBe(Date.parse("2026-10-21T08:00:00Z"));
    expect(count("PATCH /v1/calendar-slots/a")).toBe(1);
    // The Sheet's date field has the same last day, and Move post refuses the day after it.
    fireEvent.click(await card("Wed 21 Oct, 09:00, Instagram, Menu hero"));
    const dialog = await screen.findByRole("dialog");
    const day = within(dialog).getByLabelText("Move to another day");
    expect(day).toHaveAttribute("max", "2026-10-21");
    fireEvent.change(day, { target: { value: "2026-10-22" } });
    expect(within(dialog).getByRole("button", { name: "Move post" })).toBeDisabled();
    fireEvent.change(day, { target: { value: "2026-10-20" } });
    expect(within(dialog).getByRole("button", { name: "Move post" })).toBeEnabled();
  });

  test("ac15_a_slot_with_a_post_or_a_past_time_is_locked_and_says_why", async () => {
    setup([
      apiSlot("p", "2026-10-26T18:00:00Z", { post_id: "post1" }),
      apiSlot("past", "2026-10-19T18:00:00Z"),
      apiSlot("a", "2026-10-27T18:00:00Z"),
    ]);
    await mount();
    await ready(TUE27);
    const written = await card(`${MON26}, post written`);
    const past = await card("Mon 19 Oct, 19:00, Instagram, Menu hero, time passed");
    expect(written).toHaveAttribute("draggable", "false");
    expect(past).toHaveAttribute("draggable", "false");
    expect(
      screen.getByText("Drag a post to another day to move it, or open it to see more."),
    ).toBeInTheDocument();
    expect(screen.getByText("Open a post to see it or move it.")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("Moving posts isn't available yet");
    fireEvent.click(written);
    let dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("This post is written.")).toBeVisible();
    expect(within(dialog).getByRole("link", { name: "Change its time in Review" })).toHaveAttribute(
      "href",
      "/review",
    );
    expect(within(dialog).queryByRole("button", { name: "Move post" })).toBeNull();
    expect(within(dialog).queryByLabelText("Move to another day")).toBeNull();
    await closeSheet();
    fireEvent.click(past);
    dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("This time has passed.")).toBeVisible();
    expect(within(dialog).queryByRole("button", { name: "Move post" })).toBeNull();
    expect(within(dialog).queryByLabelText("Move to another day")).toBeNull();
    expect(count("PATCH /v1/calendar-slots/p")).toBe(0);
  });

  test("ac15b_while_a_generation_runs_slots_do_not_move", async () => {
    setup([apiSlot("a", "2026-10-20T18:00:00Z")]); // today, so its card is not a skeleton
    routes["POST /v1/brands/b1/calendar/generate"] = () =>
      json(202, { brand_id: "b1", job_id: "j1", weeks: 4 });
    routes["GET /v1/jobs/j1"] = () => json(200, job("running", { progress: 10 }));
    await mount();
    const a = await ready("Tue 20 Oct, 19:00, Instagram, Menu hero");
    click("Generate the next 4 weeks");
    expect(await screen.findByText("Planning the next 4 weeks", {}, SLOW)).toBeVisible();
    await waitFor(() => expect(a).toHaveAttribute("draggable", "false"), SLOW);
    fireEvent.click(a);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByLabelText("Move to another day")).toBeDisabled();
    await reason(
      within(dialog).getByRole("button", { name: "Move post" }),
      "Wait until the calendar is planned",
    );
  });

  test("ac15c_a_viewer_cannot_move_slots", async () => {
    setup([apiSlot("a", "2026-10-26T18:00:00Z")], "2026-10-20T12:00:00Z", "viewer");
    await mount();
    const a = await card(MON26);
    await waitFor(() => expect(count("GET /v1/me")).toBeGreaterThan(0), SLOW);
    fireEvent.click(a);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByLabelText("Move to another day")).toBeDisabled();
    await reason(
      within(dialog).getByRole("button", { name: "Move post" }),
      "Ask someone who can edit it.",
    );
    expect(a).toHaveAttribute("draggable", "false");
    expect(count("PATCH /v1/calendar-slots/a")).toBe(0);
  });

  test("ac16_the_sheet_moves_a_slot_with_one_patch_then_the_toast", async () => {
    setup([apiSlot("a", "2026-10-26T18:00:00Z"), apiSlot("b", "2026-10-27T18:00:00Z")]);
    await mount();
    fireEvent.click(await ready(MON26));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Move to another day"), {
      target: { value: "2026-10-28" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Move post" }));
    await waitFor(() => expect(held.length).toBe(1), SLOW);
    expect(count("PATCH /v1/calendar-slots/a")).toBe(1);
    expect(Date.parse(startsAt(held[0]))).toBe(Date.parse("2026-10-28T18:00:00Z"));
    expect(screen.queryByText("Post moved")).toBeNull();
    accept(held[0]);
    await shown("Post moved", "It's now planned for Wed 28 Oct, 18:00.");
    await focusedOn("2026-10-28", WED28);
    expect(count("PATCH /v1/calendar-slots/a")).toBe(1);
  });

  test.each([
    [
      "409_slot_has_post",
      () => json(409, err("slot_has_post")),
      "This post is written or being written",
      "Change its time in Review.",
    ],
    [
      "409_slot_too_close",
      () => json(409, err("slot_too_close")),
      "Too close to another post",
      "Posts on one platform need at least 2 hours between them.",
    ],
    [
      "409_slot_started",
      () => json(409, err("slot_started")),
      "This post's time has passed",
      "Only upcoming posts can move.",
    ],
    [
      "422",
      () => json(422, err("invalid_slot_time")),
      "Pick a later day",
      "Posts can move to a day from now to a year ahead.",
    ],
    [
      "404",
      () => json(404, err("calendar_slot_not_found")),
      "This post isn't on the calendar any more",
      "We loaded the calendar again.",
    ],
    [
      "403",
      () => json(403, err("forbidden")),
      "You can't move posts for this brand",
      "Ask someone who can edit it.",
    ],
    [
      "500",
      () => json(500, err("internal")),
      "Couldn't move the post",
      "Check your connection and try again.",
    ],
    [
      "network",
      () => new TypeError("Failed to fetch"),
      "Couldn't move the post",
      "Check your connection and try again.",
    ],
  ])(
    "ac17_%s_shows_its_one_toast_and_puts_the_card_back",
    async (name, answerWith, title, text) => {
      setup([apiSlot("a", "2026-10-26T18:00:00Z"), apiSlot("b", "2026-10-27T18:00:00Z")]);
      await mount();
      const a = await ready(MON26);
      drag(a, "2026-10-28");
      await waitFor(() => expect(held.length).toBe(1), SLOW);
      await waitFor(() => expect(cardOn("2026-10-28", WED28)).toBeInTheDocument(), SLOW);
      getsFail = true; // the refetch that follows fails too
      const before = gets().length;
      held[0].settle(answerWith());
      await shown(title, text, "error");
      await waitFor(() => expect(gets().length).toBeGreaterThan(before), SLOW);
      expect(screen.queryByText("Post moved")).toBeNull();
      expect(toasts().length).toBe(1);
      expect(within(dayLi("2026-10-28")).queryByRole("button", { name: WED28 })).toBeNull();
      if (name === "404") {
        expect(screen.queryByRole("button", { name: MON26 })).toBeNull();
        expect(screen.getByRole("button", { name: TUE27 })).toBeInTheDocument();
        await waitFor(
          () =>
            expect(document.activeElement).toBe(
              screen.getByRole("heading", { level: 2, name: "October 2026" }),
            ),
          SLOW,
        );
      } else {
        await focusedOn("2026-10-26", MON26);
      }
    },
  );

  test.each([
    ["an_error", (h: Held) => h.settle(json(409, err("slot_too_close")))],
    ["a_200", (h: Held) => answer(h, "a", "2026-10-26T18:00:00Z")],
  ])("ac18_a_first_move_that_answers_last_with_%s_shows_nothing", async (_name, lateAnswer) => {
    setup([apiSlot("a", "2026-10-24T17:00:00Z"), apiSlot("b", "2026-10-27T18:00:00Z")]);
    await mount();
    drag(await ready(SAT24), "2026-10-26");
    await waitFor(() => expect(held.length).toBe(1), SLOW);
    await waitFor(() => expect(cardOn("2026-10-26", MON26)).toBeInTheDocument(), SLOW);
    drag(cardOn("2026-10-26", MON26), "2026-10-28");
    await waitFor(() => expect(held.length).toBe(2), SLOW);
    await waitFor(() => expect(cardOn("2026-10-28", WED28)).toBeInTheDocument(), SLOW);
    // No refetch while a newer move of the slot is in flight.
    const before = gets().length;
    accept(held[1]);
    await shown("Post moved", "It's now planned for Wed 28 Oct, 18:00.");
    expect(gets().length).toBe(before);
    lateAnswer(held[0]);
    // The slot's last answer ends the moves: the calendar is read again.
    await waitFor(() => expect(gets().length).toBeGreaterThan(before), SLOW);
    expect(toasts().length).toBe(1);
    expect(screen.queryAllByText("Post moved").length).toBe(1);
    expect(screen.queryByText("Too close to another post")).toBeNull();
    expect(dayLi("2026-10-28")).toContainElement(cardOn("2026-10-28", WED28));
    expect(within(dayLi("2026-10-26")).queryByRole("button", { name: MON26 })).toBeNull();
  });

  test("ac18_a_move_answering_while_another_slots_move_is_in_flight_starts_no_refetch", async () => {
    setup([apiSlot("a", "2026-10-24T17:00:00Z"), apiSlot("b", "2026-10-27T18:00:00Z")]);
    await mount();
    drag(await ready(SAT24), "2026-10-26");
    await waitFor(() => expect(held.length).toBe(1), SLOW);
    drag(await ready(TUE27), "2026-10-28", "b");
    await waitFor(() => expect(held.length).toBe(2), SLOW);
    await waitFor(() => expect(cardOn("2026-10-28", WED28)).toBeInTheDocument(), SLOW);
    const before = gets().length;
    accept(held[0], "a");
    await shown("Post moved", "It's now planned for Mon 26 Oct, 18:00.");
    // A refetch now could read b at its old time and put its card back on Tue.
    expect(gets().length).toBe(before);
    expect(dayLi("2026-10-28")).toContainElement(cardOn("2026-10-28", WED28));
    accept(held[1], "b");
    await waitFor(() => expect(gets().length).toBeGreaterThan(before), SLOW);
  });

  test("ac16_focus_stops_following_the_card_once_it_has_landed", async () => {
    setup([apiSlot("a", "2026-10-24T17:00:00Z"), apiSlot("b", "2026-10-27T18:00:00Z")]);
    await mount();
    drag(await ready(SAT24), "2026-10-26");
    await waitFor(() => expect(held.length).toBe(1), SLOW);
    const before = gets().length;
    accept(held[0], "a");
    await focusedOn("2026-10-26", MON26);
    await waitFor(() => expect(gets().length).toBeGreaterThan(before), SLOW);
    // The user clicks blank page space; a later calendar change must not pull focus back.
    fireEvent.pointerDown(document.body);
    (document.activeElement as HTMLElement).blur();
    drag(await ready(TUE27), "2026-10-28", "b");
    await waitFor(() => expect(cardOn("2026-10-28", WED28)).toBeInTheDocument(), SLOW);
    expect(document.activeElement).toBe(document.body);
  });

  test("ac19_a_slot_with_no_why_now_shows_no_why_now_line_in_its_sheet", async () => {
    setup([apiSlot("a", "2026-10-26T18:00:00Z", { why_now: "" })]);
    await mount();
    fireEvent.click(await card(MON26));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Idea a")).toBeVisible();
    expect(within(dialog).queryByText(/Why now:/)).toBeNull();
  });
});
