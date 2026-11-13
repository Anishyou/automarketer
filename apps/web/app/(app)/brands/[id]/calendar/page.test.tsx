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

  test("ac7_opening_a_card_shows_the_text_sheet_and_moving_is_disabled", async () => {
    pin("2026-10-20T12:00:00Z");
    withSlots("Europe/London", [
      slot("a", "2026-10-26T18:00:00Z"),
      slot("b", "2026-10-28T18:00:00Z"),
    ]);
    await mount();
    const a = await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    expect(a).toHaveAttribute("draggable", "false");
    fireEvent.click(a);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Mon 26 Oct, 18:00")).toBeVisible();
    expect(within(dialog).getByText("Idea a")).toBeVisible();
    expect(within(dialog).getByText("Menu hero, image")).toBeVisible();
    expect(within(dialog).getByText("Why now: Because a")).toBeVisible();
    expect(within(dialog).getByText("When")).toBeVisible();
    expect(within(dialog).getByText("Where")).toBeVisible();
    expect(within(dialog).queryByText("Open post")).toBeNull();
    const move = within(dialog).getByRole("button", { name: "Move post" });
    expect(move).toBeDisabled();
    expect(within(dialog).getByLabelText("Move to another day")).toBeDisabled();
    move.parentElement!.focus();
    expect((await screen.findAllByText("Moving posts isn't available yet")).length).toBeGreaterThan(
      0,
    );
    expect(
      screen.getByText("Open a post to see its idea. Moving posts isn't available yet."),
    ).toBeInTheDocument();
  });

  test("ac7_a_drop_on_another_day_sends_nothing_and_moves_nothing", async () => {
    pin("2026-10-20T12:00:00Z");
    withSlots("Europe/London", [slot("a", "2026-10-26T18:00:00Z")]);
    await mount();
    const a = await card("Mon 26 Oct, 18:00, Instagram, Menu hero");
    const day = (k: string) => document.querySelector(`time[datetime="${k}"]`)!.closest("li")!;
    expect(day("2026-10-26")).toContainElement(a);
    const before = calls.length;
    const dataTransfer = { setData: () => {}, getData: () => "a", effectAllowed: "" };
    fireEvent.dragStart(a, { dataTransfer });
    fireEvent.dragOver(day("2026-10-28"), { dataTransfer });
    fireEvent.drop(day("2026-10-28"), { dataTransfer });
    await new Promise((r) => setTimeout(r, 100));
    expect(calls.length).toBe(before);
    expect(day("2026-10-26")).toContainElement(a);
  });

  test("ac8_generate_follows_the_job_and_refetches_on_success", async () => {
    pin("2026-10-20T12:00:00Z");
    let done = false;
    withSlots("Europe/London", [slot("a", "2026-10-26T18:00:00Z")]);
    routes["POST /v1/brands/b1/calendar/generate"] = () =>
      json(202, { brand_id: "b1", job_id: "j1" });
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
      json(202, { brand_id: "b1", job_id: "j1" });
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
      json(202, { brand_id: "b1", job_id: "j1" });
    routes["GET /v1/jobs/j1"] = () =>
      json(200, result ? job("succeeded", { progress: 100, result }) : job("dead"));
    await mount();
    await screen.findByText("Nothing planned yet", {}, SLOW);
    click("Generate the next 4 weeks");
    expect(await screen.findByText("Couldn't plan the calendar", {}, SLOW)).toBeVisible();
    expect(screen.getByText("Try again, or come back later.")).toBeVisible();
    result = { outcome: "skipped" };
    routes["POST /v1/brands/b1/calendar/generate"] = () =>
      json(202, { brand_id: "b1", job_id: "j2" });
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

  test("ac5_the_caption_counts_through_the_last_generated_day_and_a_phone_opens_on_week", async () => {
    pin("2026-10-20T12:00:00Z");
    desktop = false;
    withSlots("Europe/London", [slot("a", "2026-10-21T17:00:00Z")]);
    await mount();
    // Today to today + 29: a generation from tomorrow plans through 17 Nov.
    await waitFor(() => expect(gets()).toContain("?from=2026-10-20&to=2026-11-18"), SLOW);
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
      json(202, { brand_id: "b1", job_id: "j1" });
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
