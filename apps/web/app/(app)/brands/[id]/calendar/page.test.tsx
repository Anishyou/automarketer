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
