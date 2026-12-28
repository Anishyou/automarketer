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
  usePathname: () => "/brands/b1/strategy",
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
const pillars = (names: string[]) => names.map((name) => ({ name, angles: [`${name} idea`] }));
const NAMES = ["Menu", "Team", "Offers", "Events", "Stories"];
const STRATEGY = {
  brand_id: "b1",
  objective: "awareness",
  cadence: { gbp: { per_week: 2, auto: true, days: [] as string[], time: "18:00" } },
  pillars: pillars(NAMES),
  languages: ["en", "de"],
  mix: { images: 60, carousels: 20, videos: 20 },
  campaign_starts_on: "2026-11-01",
  campaign_ends_on: "2026-12-01",
  autopilot: false,
  proposed: true,
  saved_at: null as string | null,
  pillars_job_id: null,
  country: null as string | null,
};
const job = (status: string, extra: object = {}) => ({
  id: "j1",
  type: "strategy_pillars",
  status,
  progress: 0,
  result: null,
  error: null,
  ...extra,
});

type Call = { method: string; path: string; body: unknown };
let calls: Call[];
let routes: Record<string, (body: unknown) => Response | Promise<Response>>;
const count = (key: string) => calls.filter((c) => `${c.method} ${c.path}` === key).length;
const find = (key: string) => calls.find((c) => `${c.method} ${c.path}` === key);

beforeEach(() => {
  nav.replace.mockReset();
  calls = [];
  routes = {
    "GET /v1/me": () => json(200, ME),
    "GET /v1/brands/b1/profile": () => json(200, PROFILE),
    "GET /v1/brands/b1/strategy": () => json(200, STRATEGY),
  };
  vi.stubGlobal("fetch", async (input: Request | string, init?: RequestInit) => {
    const req = input instanceof Request ? input : new Request(input, init);
    const path = new URL(req.url).pathname;
    const text = req.method === "GET" ? "" : await req.clone().text();
    const body = text ? JSON.parse(text) : undefined;
    calls.push({ method: req.method, path, body });
    const h = routes[`${req.method} ${path}`];
    return h ? h(body) : json(404, err("not_found"));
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
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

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
const h1 = (name: string) => screen.findByRole("heading", { level: 1, name }, SLOW);
const setPillarName = (i: number, v: string) =>
  fireEvent.change(screen.getAllByLabelText("Pillar name")[i], { target: { value: v } });
const putBody = () => find("PUT /v1/brands/b1/strategy")!.body as Record<string, unknown>;

describe("FR-M1 real strategy page", () => {
  test("ac1_renders_the_proposed_strategy_in_the_shell", async () => {
    let release: (r: Response) => void = () => {};
    routes["GET /v1/brands/b1/strategy"] = () => new Promise<Response>((r) => (release = r));
    await mount();
    await h1("Strategy");
    await waitFor(() => expect(document.querySelector('[aria-busy="true"]')).not.toBeNull(), SLOW);
    release(json(200, STRATEGY));
    expect(await screen.findByText("Proposed", {}, SLOW)).toBeVisible();
    expect(screen.getByText("We proposed this from your brand profile")).toBeVisible();
    expect(screen.getByRole("checkbox", { name: "Google Business Profile" })).toBeChecked();
    expect(screen.getByText("English")).toBeVisible();
    expect(screen.getByText("German")).toBeVisible();
    const brandNav = screen.getByRole("navigation", { name: "Brand" });
    expect(within(brandNav).getByRole("link", { name: "Strategy" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.queryByRole("button", { name: /Prototype states/ })).toBeNull();
  });

  test("ac1_a_500_shows_the_error_banner_and_try_again_refetches", async () => {
    routes["GET /v1/brands/b1/strategy"] = () => json(500, err("internal"));
    await mount();
    expect(await screen.findByText("Couldn't load the strategy", {}, SLOW)).toBeVisible();
    expect(screen.getByText("Check your connection and try again.")).toBeVisible();
    routes["GET /v1/brands/b1/strategy"] = () => json(200, STRATEGY);
    click("Try again");
    expect(await screen.findByText("Proposed", {}, SLOW)).toBeVisible();
  });

  test("ac2_save_sends_exactly_the_strategy_in_keys_and_shows_the_saved_date", async () => {
    routes["PUT /v1/brands/b1/strategy"] = () =>
      json(200, { ...STRATEGY, proposed: false, saved_at: "2026-11-05T12:00:00Z" });
    await mount();
    await screen.findByText("Proposed", {}, SLOW);
    fireEvent.change(screen.getAllByLabelText("Example angle")[0], { target: { value: " Dish " } });
    // A second, blank angle must be dropped.
    fireEvent.click(screen.getAllByRole("button", { name: "Add angle" })[0]);
    click("Save strategy");
    expect(await screen.findByText("Strategy saved", {}, SLOW)).toBeVisible();
    const put = putBody();
    expect(Object.keys(put).sort()).toEqual(
      [
        "objective",
        "cadence",
        "pillars",
        "languages",
        "mix",
        "campaign_starts_on",
        "campaign_ends_on",
        "autopilot",
      ].sort(),
    );
    expect((put.cadence as Record<string, { per_week: number }>).gbp.per_week).toBe(2);
    expect(put.languages).toEqual(["en", "de"]);
    expect((put.pillars as { angles: string[] }[])[0].angles).toEqual(["Dish"]);
    expect(put.campaign_starts_on).toBe("2026-11-01");
    expect(put.campaign_ends_on).toBe("2026-12-01");
    await waitFor(() => expect(screen.queryByText("Proposed")).toBeNull());
    expect(screen.getByText(/^Saved \d{1,2} \w{3}$/)).toBeVisible();
  });

  test("ac2_unchecking_a_language_drops_its_tag", async () => {
    routes["PUT /v1/brands/b1/strategy"] = () => json(200, { ...STRATEGY, proposed: false });
    await mount();
    await screen.findByText("Proposed", {}, SLOW);
    fireEvent.click(screen.getByRole("checkbox", { name: "German" }));
    click("Save strategy");
    await waitFor(() => expect(find("PUT /v1/brands/b1/strategy")).toBeDefined(), SLOW);
    expect(putBody().languages).toEqual(["en"]);
  });

  test("ac2_a_500_on_save_shows_the_toast_and_keeps_the_form", async () => {
    routes["PUT /v1/brands/b1/strategy"] = () => json(500, err("internal"));
    await mount();
    await screen.findByText("Proposed", {}, SLOW);
    setPillarName(0, "Dishes");
    click("Save strategy");
    expect(await screen.findByText("Couldn't save the strategy", {}, SLOW)).toBeVisible();
    expect(screen.getAllByLabelText("Pillar name")[0]).toHaveValue("Dishes");
    expect(screen.getByText("Proposed")).toBeVisible();
  });

  test("ac3_pillar_validation_blocks_the_save", async () => {
    routes["GET /v1/brands/b1/strategy"] = () =>
      json(200, { ...STRATEGY, pillars: pillars(NAMES.slice(0, 3)) });
    await mount();
    await screen.findByText("Proposed", {}, SLOW);
    click("Save strategy");
    expect(await screen.findByText("Add at least 4 pillars.")).toBeVisible();
    // Two pillars whose names differ only by case and spacing.
    fireEvent.click(screen.getByRole("button", { name: "Add pillar" }));
    const names = screen.getAllByLabelText("Pillar name");
    const last = names.length - 1;
    setPillarName(0, "Offers");
    setPillarName(1, " offers ");
    // Only pillar 1 repeats a name, and the new pillar gets an angle, so each error shows once.
    setPillarName(2, "Events");
    setPillarName(last, "Extra");
    fireEvent.change(screen.getAllByLabelText("Example angle")[last], {
      target: { value: "Extra idea" },
    });
    click("Save strategy");
    expect(await screen.findByText("Each pillar needs its own name.")).toBeVisible();
    // A named pillar with only blank angles.
    setPillarName(1, "Fresh");
    fireEvent.change(screen.getAllByLabelText("Example angle")[1], { target: { value: "   " } });
    click("Save strategy");
    expect(await screen.findByText("Add an example angle.")).toBeVisible();
    expect(count("PUT /v1/brands/b1/strategy")).toBe(0);
  });

  test("ac4_empty_pillars_are_suggested_once_and_fill_the_form_on_success", async () => {
    let done = false;
    routes["GET /v1/brands/b1/strategy"] = () =>
      json(200, done ? STRATEGY : { ...STRATEGY, pillars: [] });
    routes["POST /v1/brands/b1/strategy/pillars"] = () =>
      json(202, { brand_id: "b1", job_id: "j1" });
    routes["GET /v1/jobs/j1"] = () =>
      json(200, done ? job("succeeded", { progress: 100 }) : job("running", { progress: 0 }));
    await mount();
    expect(await screen.findByText("Suggesting content pillars", {}, SLOW)).toBeVisible();
    expect(screen.getByText("We're writing them from your brand profile.")).toBeVisible();
    expect(screen.getByRole("progressbar", { name: "Suggesting pillars" })).toBeVisible();
    done = true; // the next poll finishes the job
    await waitFor(() => expect(screen.getAllByLabelText("Pillar name")).toHaveLength(5), {
      timeout: 8000,
    });
    expect(screen.getAllByLabelText("Pillar name")[0]).toHaveValue("Menu");
    expect(count("POST /v1/brands/b1/strategy/pillars")).toBe(1);
  }, 15000);

  test("ac4_a_dead_job_shows_the_warning_and_try_again_posts_again", async () => {
    routes["GET /v1/brands/b1/strategy"] = () => json(200, { ...STRATEGY, pillars: [] });
    routes["POST /v1/brands/b1/strategy/pillars"] = () =>
      json(202, { brand_id: "b1", job_id: "j1" });
    routes["GET /v1/jobs/j1"] = () =>
      json(200, job("dead", { error: { code: "job_failed", message: "m" } }));
    await mount();
    expect(await screen.findByText("Couldn't suggest pillars", {}, SLOW)).toBeVisible();
    expect(screen.getByText("Add at least 4 yourself, or try again.")).toBeVisible();
    expect(count("POST /v1/brands/b1/strategy/pillars")).toBe(1);
    click("Try again");
    await waitFor(() => expect(count("POST /v1/brands/b1/strategy/pillars")).toBe(2), SLOW);
  });
});

describe("FR-D6 the brand's country on the strategy page", () => {
  const SAVED = { ...STRATEGY, proposed: false, saved_at: "2026-11-05T12:00:00Z", country: "DE" };
  const countryField = () => screen.findByRole("combobox", { name: "Country" }, SLOW);
  const pick = async (name: string) => {
    fireEvent.click(await countryField());
    fireEvent.click(await screen.findByRole("option", { name }));
  };
  const writes = () => calls.filter((c) => c.method !== "GET").map((c) => `${c.method} ${c.path}`);
  let country: string | null;
  beforeEach(() => {
    country = "DE";
    routes["GET /v1/brands/b1/strategy"] = () => json(200, { ...SAVED, country });
    routes["PATCH /v1/brands/b1"] = (body) => {
      country = (body as { country: string | null }).country;
      return json(200, { id: "b1", country });
    };
    routes["PUT /v1/brands/b1/strategy"] = () => json(200, { ...SAVED, country });
  });

  test("shows_the_saved_country_and_saves_a_new_one_before_the_strategy", async () => {
    await mount();
    expect(await countryField()).toHaveTextContent("Germany");
    expect(
      screen.getByText(/Posts already planned stay as they are until you generate the calendar/),
    ).toBeVisible();
    await pick("Austria");
    click("Save strategy");
    expect(await screen.findByText("Strategy saved", {}, SLOW)).toBeVisible();
    expect(writes()).toEqual(["PATCH /v1/brands/b1", "PUT /v1/brands/b1/strategy"]);
    expect(find("PATCH /v1/brands/b1")!.body).toEqual({ country: "AT" });
    expect(putBody()).not.toHaveProperty("country");
    expect(await countryField()).toHaveTextContent("Austria");
  });

  test("no_country_clears_it_and_an_unchanged_one_is_not_sent", async () => {
    await mount();
    await pick("No country");
    click("Save strategy");
    await screen.findByText("Strategy saved", {}, SLOW);
    expect(find("PATCH /v1/brands/b1")!.body).toEqual({ country: null });
    expect(await countryField()).toHaveTextContent("Choose a country");
    click("Save strategy");
    await waitFor(() => expect(count("PUT /v1/brands/b1/strategy")).toBe(2), SLOW);
    expect(count("PATCH /v1/brands/b1")).toBe(1);
  });

  test("a_brand_without_a_country_is_asked_and_never_guessed", async () => {
    country = null;
    vi.spyOn(navigator, "language", "get").mockReturnValue("de-DE");
    await mount();
    expect(await countryField()).toHaveTextContent("Choose a country");
  });

  test("a_failed_country_save_toasts_and_saves_nothing_else", async () => {
    routes["PATCH /v1/brands/b1"] = () => json(500, err("internal"));
    await mount();
    await pick("Austria");
    click("Save strategy");
    expect(await screen.findByText("Couldn't save the strategy", {}, SLOW)).toBeVisible();
    expect(await countryField()).toHaveTextContent("Austria");
    expect(count("PUT /v1/brands/b1/strategy")).toBe(0);
  });

  test("a_failed_strategy_save_keeps_the_edits_and_the_saved_country", async () => {
    const save = routes["PUT /v1/brands/b1/strategy"];
    routes["PUT /v1/brands/b1/strategy"] = () => json(500, err("internal"));
    await mount();
    await pick("Austria");
    setPillarName(0, "Dishes");
    click("Save strategy");
    expect(await screen.findByText("Couldn't save the strategy", {}, SLOW)).toBeVisible();
    expect(screen.getAllByLabelText("Pillar name")[0]).toHaveValue("Dishes");
    expect(await countryField()).toHaveTextContent("Austria");
    routes["PUT /v1/brands/b1/strategy"] = save;
    click("Save strategy");
    expect(await screen.findByText("Strategy saved", {}, SLOW)).toBeVisible();
    expect(count("PATCH /v1/brands/b1")).toBe(1); // already saved
  });

  test("a_viewer_sees_the_country_and_can_change_nothing", async () => {
    routes["GET /v1/me"] = () =>
      json(200, { ...ME, memberships: [{ ...ME.memberships[0], role: "viewer" }] });
    await mount();
    expect(await countryField()).toHaveTextContent("Germany");
    expect(await countryField()).toBeDisabled();
    expect(screen.getAllByLabelText("Pillar name")[0]).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save strategy" })).toBeNull();
    expect(screen.getByText("You can't change this strategy")).toBeVisible();
  });
});

describe("FR-M1 strategy limits", () => {
  test("ac3_the_form_keeps_to_the_api_limits", async () => {
    await mount();
    await screen.findByText("Proposed", {}, SLOW);
    expect(screen.getAllByLabelText("Pillar name")[0]).toHaveAttribute("maxlength", "40");
    expect(screen.getAllByLabelText("Example angle")[0]).toHaveAttribute("maxlength", "120");
    const addAngle = () => screen.getAllByRole("button", { name: "Add angle" })[0];
    for (let i = 0; i < 4; i++) fireEvent.click(addAngle());
    expect(addAngle()).toBeDisabled(); // 5 angles
    // Fractions and negatives fail even when the mix adds up to 100.
    fireEvent.change(screen.getByLabelText("Images"), { target: { value: "60.5" } });
    fireEvent.change(screen.getByLabelText("Carousels"), { target: { value: "19.5" } });
    click("Save strategy");
    expect(await screen.findByText("Use whole numbers from 0 to 100.")).toBeVisible();
    expect(count("PUT /v1/brands/b1/strategy")).toBe(0);
  });

  test("ac2_a_422_on_save_says_the_values_not_the_connection", async () => {
    routes["PUT /v1/brands/b1/strategy"] = () => json(422, err("validation_error"));
    await mount();
    await screen.findByText("Proposed", {}, SLOW);
    click("Save strategy");
    expect(await screen.findByText("Couldn't save the strategy", {}, SLOW)).toBeVisible();
    expect(
      screen.getByText("Some of it is outside what we can plan. Check each section and try again."),
    ).toBeVisible();
  });
});
