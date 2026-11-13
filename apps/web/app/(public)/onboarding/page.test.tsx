/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, Fragment, type ComponentType, type ReactNode } from "react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
// @ts-ignore module is built by this job
import * as LayoutModule from "../layout";
// @ts-ignore module is built by this job
import * as ProvidersModule from "../../providers";

const nav = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/onboarding",
  useRouter: () => ({ push: nav.push, replace: nav.replace, prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Comp<P> = (props: P) => unknown;
const Page = PageModule.default as unknown as ComponentType;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;
const Providers = ((ProvidersModule as Record<string, unknown>).Providers ??
  (ProvidersModule as Record<string, unknown>).default) as ComponentType<{ children: ReactNode }>;

const json = (status: number, body: unknown) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const err = (code: string, details: unknown = null) => ({
  error: { code, message: "m", details, request_id: "r" },
});
const ME = {
  id: "u1",
  email: "ada@example.com",
  memberships: [{ workspace_id: "w1", workspace_name: "Ada workspace", role: "owner" }],
};
const field = (value: unknown, confidence = 0.9) => ({
  value,
  confidence,
  evidence: { url: "https://norikitchen.example/", snippet: "Nori Kitchen" },
});
const PROFILE = {
  version: 1,
  created_at: "2026-10-14T10:00:00Z",
  created_by: "u1",
  note: null,
  job_id: "j1",
  edited: [],
  fields: {
    name: field("Nori Kitchen"),
    tagline: field("Fresh sushi daily"),
    description: field("A small sushi restaurant."),
    industry: field({ vertical: "restaurant", speciality: "sushi" }),
    products: field([]),
    usps: field([]),
    audiences: field([]),
    tone: field({ words: ["Warm", "plain"], dos: [], donts: [] }),
    colours: field(["#1F3A2E"]),
    fonts: field([]),
    locations: field([]),
    languages: field(["English"]),
    offers: field([]),
    hashtags: field(["#sushi"]),
    competitors: field([]),
  },
};

type Call = { method: string; path: string; body: unknown };
let calls: Call[];
let routes: Record<string, (body: unknown) => Response | Promise<Response>>;
const count = (key: string) => calls.filter((c) => `${c.method} ${c.path}` === key).length;
const bodyOf = (key: string) => calls.find((c) => `${c.method} ${c.path}` === key)?.body;

class FakeXhr {
  static opened: { url: string; withCredentials: boolean }[] = [];
  status = 0;
  responseText = "";
  withCredentials = false;
  upload = { onprogress: null as null | ((e: unknown) => void) };
  onload: null | (() => void) = null;
  onerror: null | (() => void) = null;
  private url = "";
  open(_m: string, url: string) {
    this.url = url;
  }
  setRequestHeader() {}
  addEventListener() {}
  send() {
    FakeXhr.opened.push({
      url: new URL(this.url, "http://x").pathname,
      withCredentials: this.withCredentials,
    });
    setTimeout(() => {
      this.status = 201;
      this.responseText = JSON.stringify({ id: "a1" });
      this.onload?.();
    }, 5);
  }
}

beforeEach(() => {
  nav.replace.mockReset();
  calls = [];
  FakeXhr.opened = [];
  routes = { "GET /v1/me": () => json(200, ME) };
  vi.stubGlobal("XMLHttpRequest", FakeXhr);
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
  URL.createObjectURL = () => "blob:mock";
  URL.revokeObjectURL = () => {};
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const mount = () =>
  render(
    createElement(
      Providers,
      null,
      createElement(Layout as ComponentType<{ children: ReactNode }>, null, createElement(Page)),
    ),
  );
const SLOW = { timeout: 6000 };
const h1 = (name: string | RegExp) => screen.findByRole("heading", { level: 1, name }, SLOW);
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const address = "norikitchen.example";

const job = (status: string, extra: object = {}) => ({
  id: "j1",
  type: "crawl",
  status,
  progress: 0,
  result: null,
  error: null,
  ...extra,
});
async function startRead(jobs: unknown[]) {
  let i = 0;
  routes["POST /v1/workspaces/w1/brands"] = () => json(202, { brand_id: "b1", job_id: "j1" });
  routes["GET /v1/jobs/j1"] = () => json(200, jobs[Math.min(i++, jobs.length - 1)]);
  routes["GET /v1/brands/b1/profile"] = () => json(200, PROFILE);
  mount();
  await h1("What's your website?");
  fireEvent.change(screen.getByLabelText("Website"), { target: { value: address } });
  click("Read my website");
}
async function toProfileStep() {
  await startRead([job("succeeded", { progress: 100, result: { pages: 12 } })]);
  await h1(`We've read ${address}`);
  await waitFor(() => expect(screen.getByRole("button", { name: "Review profile" })).toBeEnabled());
  click("Review profile");
}
async function toStrategy() {
  await toProfileStep();
  await waitFor(() => expect(screen.getByRole("button", { name: "Continue" })).toBeVisible());
  click("Continue");
  await h1("Choose how you'll post");
}
const skipFrom = async (title: string) => {
  await h1(title);
  click("Skip for now");
};

describe("FR-M1 real onboarding wizard", () => {
  test("ac1_renders_outside_the_shell_and_validates_the_address", async () => {
    mount();
    expect(await h1("What's your website?")).toBeVisible();
    expect(screen.queryByRole("navigation", { name: "Main" })).toBeNull();
    const rail = screen.getByRole("navigation", { name: "Setup steps" });
    for (const s of ["Website", "Profile", "Strategy", "Accounts", "Photos", "First calendar"])
      expect(within(rail).getAllByText(s).length).toBeGreaterThan(0);
    click("Read my website");
    expect(await screen.findByText("Enter your website address.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Website"), { target: { value: "nori" } });
    click("Read my website");
    expect(
      await screen.findByText(
        "That doesn't look like a web address. Try something like yourbusiness.com.",
      ),
    ).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
  });

  test("ac4_failure_blocks_by_error_code", async () => {
    const cases: [string, string, string][] = [
      ["dns_error", `We couldn't find ${address}`, "Edit address"],
      ["robots_disallowed", `${address} doesn't let us read it`, "Try another address"],
      ["timeout", `${address} took too long to answer`, "Try again"],
      ["job_failed", `We couldn't read ${address}`, "Try again"],
    ];
    for (const [code, title, retry] of cases) {
      cleanup();
      calls = [];
      await startRead([job("dead", { error: { code, message: "m" } })]);
      expect(await h1(title)).toBeVisible();
      expect(screen.getByRole("button", { name: retry })).toBeVisible();
      expect(screen.getByRole("button", { name: "Continue without a website" })).toBeVisible();
      if (code === "dns_error") {
        click("Edit address");
        await h1("What's your website?");
        expect(screen.getByLabelText("Website")).toHaveValue(address);
      }
    }
  }, 30000);

  test("ac4_timeout_try_again_recrawls_and_polls_the_new_job", async () => {
    await startRead([job("dead", { error: { code: "timeout", message: "m" } })]);
    await h1(`${address} took too long to answer`);
    routes["POST /v1/brands/b1/recrawl"] = () => json(202, { brand_id: "b1", job_id: "j2" });
    routes["GET /v1/jobs/j2"] = () => json(200, job("running", { id: "j2", progress: 10 }));
    click("Try again");
    await h1(`Reading ${address}`);
    expect(count("POST /v1/brands/b1/recrawl")).toBe(1);
    await waitFor(() => expect(count("GET /v1/jobs/j2")).toBeGreaterThan(0), SLOW);
  });

  test("ac5_profile_continue_patches_only_the_changed_field", async () => {
    await toProfileStep();
    expect(screen.queryByText("Logo")).toBeNull();
    routes["PATCH /v1/brands/b1/profile"] = () => json(200, { ...PROFILE, version: 2 });
    fireEvent.click(await screen.findByRole("button", { name: "Edit Basics" }));
    fireEvent.change(screen.getByLabelText("Tagline"), { target: { value: "Best sushi" } });
    click("Continue");
    await h1("Choose how you'll post");
    const patch = bodyOf("PATCH /v1/brands/b1/profile") as {
      base_version: number;
      fields: Record<string, unknown>;
    };
    expect(patch.base_version).toBe(1);
    expect(Object.keys(patch.fields)).toEqual(["tagline"]);
  });

  test("ac5_profile_continue_without_edit_sends_no_patch", async () => {
    await toStrategy();
    expect(count("PATCH /v1/brands/b1/profile")).toBe(0);
  });

  test("ac6_accounts_step_is_not_available_and_sends_no_request", async () => {
    await toStrategy();
    await skipFrom("Choose how you'll post");
    await h1("Connect your accounts");
    const before = calls.length;
    expect(screen.getByText("Not available yet")).toBeInTheDocument();
    click("Skip for now");
    await h1(/photos/i);
    expect(calls.length).toBe(before);
  });

  test("ac7_photos_step_sends_the_request_and_shows_pin_and_link", async () => {
    await toStrategy();
    await skipFrom("Choose how you'll post");
    await skipFrom("Connect your accounts");
    await h1(/photos/i);
    routes["POST /v1/brands/b1/photo-requests"] = () =>
      json(201, {
        id: "r1",
        url: "http://localhost:5111/p/tok1",
        pin: "4821",
        expires_at: "2099-10-27T10:00:00Z",
      });
    fireEvent.change(screen.getByLabelText("Send to"), { target: { value: "owner@example.com" } });
    fireEvent.click(screen.getByLabelText("Protect with a PIN"));
    click("Send link");
    expect(await screen.findByText("Link sent to owner@example.com", {}, SLOW)).toBeVisible();
    expect(bodyOf("POST /v1/brands/b1/photo-requests")).toEqual({
      email: "owner@example.com",
      brand_name: "Nori Kitchen",
      vertical: "restaurant",
      pin: true,
    });
    expect(screen.getByText(/PIN 4821/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open link" })).toHaveAttribute("href", "/p/tok1");
    expect(screen.queryByRole("button", { name: "Skip for now" })).toBeNull();
  });

  test("ac7_photos_step_502_email_failed_shows_the_field_error", async () => {
    await toStrategy();
    await skipFrom("Choose how you'll post");
    await skipFrom("Connect your accounts");
    await h1(/photos/i);
    routes["POST /v1/brands/b1/photo-requests"] = () => json(502, err("email_failed"));
    fireEvent.change(screen.getByLabelText("Send to"), { target: { value: "owner@example.com" } });
    click("Send link");
    expect(
      await screen.findByText("We couldn't send the email. Try again.", {}, SLOW),
    ).toBeVisible();
  });

  test("ac8_no_website_path_creates_one_brand_and_uploads_with_credentials", async () => {
    routes["POST /v1/workspaces/w1/brands/manual"] = () =>
      json(202, { brand_id: "b1", job_id: "j1" });
    mount();
    await h1("What's your website?");
    click("I don't have a website");
    await h1("Tell us about your business");
    const rail = screen.getByRole("navigation", { name: "Setup steps" });
    for (const s of ["Your business", "Strategy", "Accounts", "Photos", "First calendar"])
      expect(within(rail).getAllByText(s).length).toBeGreaterThan(0);
    // An empty Continue marks and describes each field and focuses the first.
    click("Continue");
    const name = screen.getByLabelText("Business name");
    expect(name).toHaveAttribute("aria-invalid", "true");
    expect(name).toHaveAccessibleDescription("Enter your business name.");
    expect(screen.getByLabelText("Industry")).toHaveAccessibleDescription("Choose an industry.");
    await waitFor(() => expect(name).toHaveFocus());
    expect(count("POST /v1/workspaces/w1/brands/manual")).toBe(0);
    fireEvent.change(screen.getByLabelText("Business name"), { target: { value: "Nori" } });

    fireEvent.change(screen.getByLabelText("What you do"), {
      target: { value: "We serve sushi to the neighbourhood." },
    });
    fireEvent.click(screen.getByLabelText("Industry"));
    fireEvent.click(await screen.findByRole("option", { name: "Restaurant" }));
    const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
    fireEvent.change(input, {
      target: { files: [new File(["x"], "door.jpg", { type: "image/jpeg" })] },
    });
    click("Continue");
    await h1("Choose how you'll post");
    expect(bodyOf("POST /v1/workspaces/w1/brands/manual")).toEqual({
      name: "Nori",
      description: "We serve sushi to the neighbourhood.",
      vertical: "restaurant",
    });
    expect(FakeXhr.opened).toEqual([{ url: "/v1/brands/b1/assets", withCredentials: true }]);
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    await h1("Tell us about your business");
    click("Continue");
    await h1("Choose how you'll post");
    expect(count("POST /v1/workspaces/w1/brands/manual")).toBe(1);
  });

  test("ac9_401_on_me_replaces_to_auth", async () => {
    routes["GET /v1/me"] = () => json(401, err("unauthenticated"));
    mount();
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/auth"));
  });
});

describe("FR-K2 live crawl progress", () => {
  test("ac2_reading_shows_polled_progress_then_the_profile_and_stops_polling", async () => {
    // The job runs until the test has checked the Reading step, so no poll races the checks.
    await startRead([job("running", { progress: 40 })]);
    expect(await h1(`Reading ${address}`)).toBeVisible();
    expect(bodyOf("POST /v1/workspaces/w1/brands")).toEqual({ url: `https://${address}` });
    const bar = screen.getByRole("progressbar", { name: "Pages read" });
    expect(bar).toHaveAttribute("aria-valuenow", "40");
    expect(screen.getByRole("button", { name: "Review profile" })).toBeDisabled();
    await waitFor(() => expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus());
    routes["GET /v1/jobs/j1"] = () =>
      json(200, job("succeeded", { progress: 100, result: { pages: 12 } }));
    expect(await h1(`We've read ${address}`)).toBeVisible();
    expect(await screen.findByText("Profile ready. 12 pages read.", {}, SLOW)).toBeInTheDocument();
    expect(await screen.findByText("Nori Kitchen", {}, SLOW)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Review profile" })).toBeEnabled();
    const polls = count("GET /v1/jobs/j1");
    await new Promise((r) => setTimeout(r, 2500));
    expect(count("GET /v1/jobs/j1")).toBe(polls);
  }, 20000);

  test("ac3_cancel_posts_and_returns_to_the_website_step_with_the_address", async () => {
    routes["POST /v1/jobs/j1/cancel"] = () => json(200, job("cancelled"));
    await startRead([job("running", { progress: 10 })]);
    await h1(`Reading ${address}`);
    click("Cancel");
    await h1("What's your website?");
    expect(count("POST /v1/jobs/j1/cancel")).toBe(1);
    expect(screen.getByLabelText("Website")).toHaveValue(address);
  });
});

const STRATEGY = {
  brand_id: "b1",
  objective: "awareness",
  cadence: { instagram: { per_week: 2, auto: true, days: [], time: "18:00" } },
  pillars: ["Menu", "Team", "Offers", "Events"].map((name) => ({ name, angles: [`${name} idea`] })),
  languages: ["en"],
  mix: { images: 60, carousels: 20, videos: 20 },
  campaign_starts_on: null,
  campaign_ends_on: null,
  autopilot: false,
  proposed: true,
  saved_at: null,
  pillars_job_id: null,
};
const slotOut = (id: string, starts_at: string) => ({
  id,
  platform: "instagram",
  starts_at,
  pillar: "Menu",
  format: "image",
  idea: `Idea ${id}`,
  why_now: "Now",
  cites: [],
});
const generateJob = (status: string, extra: object = {}) =>
  job(status, { id: "j2", type: "calendar_generation", ...extra });
const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
function withStrategy(tz: string | null = "Europe/London") {
  routes["PATCH /v1/brands/b1"] = () =>
    tz
      ? json(200, { id: "b1", website_url: null, timezone: tz, country: null, region: null })
      : json(500, err("internal"));
  routes["GET /v1/brands/b1/strategy"] = () => json(200, STRATEGY);
  routes["PUT /v1/brands/b1/strategy"] = () => json(200, { ...STRATEGY, proposed: false });
  routes["POST /v1/brands/b1/calendar/generate"] = () =>
    json(202, { brand_id: "b1", job_id: "j2" });
}
async function toStrategyStep() {
  await toProfileStep();
  await waitFor(() => expect(screen.getByRole("button", { name: "Continue" })).toBeVisible());
  click("Continue");
  await h1("Choose how you'll post");
  await screen.findByText("Proposed", {}, SLOW);
}
async function toFirstCalendar() {
  await toStrategyStep();
  click("Continue");
  await h1("Connect your accounts");
  click("Skip for now");
  await h1(/photos/i);
  click("Skip for now");
  await h1("Your first 4 weeks");
}

describe("FR-M1 real onboarding wizard strategy and calendar", () => {
  test("ac10_patches_the_timezone_then_continue_saves_and_starts_planning", async () => {
    withStrategy();
    routes["GET /v1/jobs/j2"] = () => json(200, generateJob("running"));
    await toStrategyStep();
    expect(bodyOf("PATCH /v1/brands/b1")).toEqual({ timezone: zone });
    expect(count("PATCH /v1/brands/b1")).toBe(1);
    expect(screen.queryByRole("button", { name: "Save strategy" })).toBeNull();
    click("Continue");
    await h1("Connect your accounts");
    expect(screen.getByText("Not available yet")).toBeInTheDocument();
    const order = calls
      .filter((c) => c.path === "/v1/brands/b1/strategy" || c.path.endsWith("/generate"))
      .map((c) => `${c.method} ${c.path}`);
    expect(order.slice(-2)).toEqual([
      "PUT /v1/brands/b1/strategy",
      "POST /v1/brands/b1/calendar/generate",
    ]);
    expect(bodyOf("POST /v1/brands/b1/calendar/generate")).toEqual({});
  });

  test("ac10_a_500_on_the_put_shows_the_toast_and_stays", async () => {
    withStrategy();
    routes["PUT /v1/brands/b1/strategy"] = () => json(500, err("internal"));
    await toStrategyStep();
    click("Continue");
    expect(await screen.findByText("Couldn't save the strategy", {}, SLOW)).toBeVisible();
    expect(screen.getByRole("heading", { level: 1, name: "Choose how you'll post" })).toBeVisible();
    expect(count("POST /v1/brands/b1/calendar/generate")).toBe(0);
  });

  test("ac11_no_website_path_waits_for_the_manual_profile_job", async () => {
    withStrategy();
    let done = false;
    routes["POST /v1/workspaces/w1/brands/manual"] = () =>
      json(202, { brand_id: "b1", job_id: "j1" });
    routes["GET /v1/jobs/j1"] = () =>
      json(
        200,
        done
          ? job("succeeded", { type: "manual_profile", progress: 100 })
          : job("running", { type: "manual_profile" }),
      );
    mount();
    await h1("What's your website?");
    click("I don't have a website");
    await h1("Tell us about your business");
    fireEvent.change(screen.getByLabelText("Business name"), { target: { value: "Nori" } });
    fireEvent.change(screen.getByLabelText("What you do"), { target: { value: "Sushi." } });
    fireEvent.click(screen.getByLabelText("Industry"));
    fireEvent.click(await screen.findByRole("option", { name: "Restaurant" }));
    click("Continue");
    await h1("Choose how you'll post");
    await waitFor(() => expect(count("GET /v1/jobs/j1")).toBeGreaterThan(0), SLOW);
    expect(count("GET /v1/brands/b1/strategy")).toBe(0);
    done = true; // the next poll finishes the manual job
    await waitFor(() => expect(count("GET /v1/brands/b1/strategy")).toBeGreaterThan(0), {
      timeout: 8000,
    });
  }, 15000);

  test("ac12_first_calendar_shows_progress_then_the_plan_in_the_brand_zone", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-09T23:30:00Z"));
    try {
      withStrategy("Europe/London");
      let done = false;
      routes["GET /v1/jobs/j2"] = () =>
        json(
          200,
          done
            ? generateJob("succeeded", { progress: 100 })
            : generateJob("running", { progress: 40 }),
        );
      routes["GET /v1/brands/b1/calendar"] = () =>
        json(200, {
          brand_id: "b1",
          timezone: "Europe/London",
          slots: [slotOut("a", "2026-11-11T18:00:00Z"), slotOut("b", "2026-11-20T18:00:00Z")],
        });
      await toFirstCalendar();
      expect(await screen.findByText("Planning posts", {}, SLOW)).toBeVisible();
      expect(screen.getByText("40 %")).toBeVisible();
      done = true; // the next poll finishes the job
      expect(
        await screen.findByText(
          "2 posts planned. Nothing is posted until you approve it.",
          {},
          { timeout: 8000 },
        ),
      ).toBeVisible();
      expect(screen.getByText("Times in London time.")).toBeVisible();
      expect(screen.getByText("Week of 10 Nov")).toBeVisible();
      expect(screen.getByText("Week of 1 Dec")).toBeVisible();
      expect(screen.getByRole("link", { name: "Go to calendar" })).toHaveAttribute(
        "href",
        "/brands/b1/calendar",
      );
    } finally {
      vi.useRealTimers();
    }
  }, 20000);

  test("ac12_the_calendar_request_spans_28_days_from_tomorrow_and_a_failed_patch_means_utc", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-09T23:30:00Z"));
    try {
      withStrategy(null);
      routes["GET /v1/jobs/j2"] = () => json(200, generateJob("succeeded", { progress: 100 }));
      routes["GET /v1/brands/b1/calendar"] = () =>
        json(200, { brand_id: "b1", timezone: "UTC", slots: [] });
      const searches: string[] = [];
      const orig = globalThis.fetch;
      vi.stubGlobal("fetch", (input: Request | string, init?: RequestInit) => {
        const req = input instanceof Request ? input : new Request(input, init);
        const u = new URL(req.url);
        if (u.pathname === "/v1/brands/b1/calendar") searches.push(u.search);
        return orig(input, init);
      });
      await toFirstCalendar();
      expect(await screen.findByText("Times in UTC.", {}, SLOW)).toBeVisible();
      // 23:30 UTC on 9 Nov is still 9 Nov in UTC, so tomorrow is 10 Nov.
      expect(searches).toContain("?from=2026-11-10&to=2026-12-08");
    } finally {
      vi.useRealTimers();
    }
  }, 20000);

  test("ac12_a_dead_job_shows_the_banner_and_try_again_posts_generate_again", async () => {
    withStrategy();
    routes["GET /v1/jobs/j2"] = () => json(200, generateJob("dead"));
    await toFirstCalendar();
    expect(await screen.findByText("Couldn't plan your first 4 weeks", {}, SLOW)).toBeVisible();
    expect(screen.getByText("Try again, or plan it later from the calendar.")).toBeVisible();
    const before = count("POST /v1/brands/b1/calendar/generate");
    click("Try again");
    await waitFor(
      () => expect(count("POST /v1/brands/b1/calendar/generate")).toBe(before + 1),
      SLOW,
    );
  });

  test("ac12_skipping_the_strategy_shows_nothing_planned_and_the_calendar_link", async () => {
    await toStrategy();
    await skipFrom("Choose how you'll post");
    await skipFrom("Connect your accounts");
    await h1(/photos/i);
    click("Skip for now");
    await h1("Your first 4 weeks");
    expect(await screen.findByText("Nothing planned yet")).toBeVisible();
    expect(screen.getByText("Save your strategy, then plan your calendar.")).toBeVisible();
    expect(screen.getByRole("link", { name: "Go to calendar" })).toHaveAttribute(
      "href",
      "/brands/b1/calendar",
    );
  });

  test("ac1_the_strategy_loads_only_once_the_step_is_reached", async () => {
    withStrategy();
    await toProfileStep();
    await waitFor(() => expect(screen.getByRole("button", { name: "Continue" })).toBeVisible());
    await new Promise((r) => setTimeout(r, 300));
    expect(count("GET /v1/brands/b1/strategy")).toBe(0);
    click("Continue");
    await h1("Choose how you'll post");
    await waitFor(() => expect(count("GET /v1/brands/b1/strategy")).toBe(1), SLOW);
  });

  test("ac12_a_skipped_plan_plans_again_and_never_shows_as_planned", async () => {
    withStrategy();
    let posts = 0;
    routes["POST /v1/brands/b1/calendar/generate"] = () =>
      json(202, { brand_id: "b1", job_id: ++posts === 1 ? "j2" : "j3" });
    // The first job was saved over meanwhile; the second plans.
    routes["GET /v1/jobs/j2"] = () =>
      json(200, generateJob("succeeded", { progress: 100, result: { outcome: "skipped" } }));
    routes["GET /v1/jobs/j3"] = () =>
      json(
        200,
        generateJob("succeeded", {
          id: "j3",
          progress: 100,
          result: { outcome: "generated", slots: 1 },
        }),
      );
    routes["GET /v1/brands/b1/calendar"] = () =>
      json(200, {
        brand_id: "b1",
        timezone: "Europe/London",
        slots: [slotOut("a", new Date(Date.now() + 2 * 86_400_000).toISOString())],
      });
    await toFirstCalendar();
    expect(
      await screen.findByText("1 posts planned. Nothing is posted until you approve it.", {}, SLOW),
    ).toBeVisible();
    expect(count("POST /v1/brands/b1/calendar/generate")).toBe(2);
    expect(screen.queryByText(/^0 posts planned/)).toBeNull();
  });
});

describe("FR-M1 leaving onboarding refreshes the brand list", () => {
  test("ac21_unmounting_the_wizard_marks_the_brands_queries_stale", async () => {
    let client!: QueryClient;
    const Probe = () => {
      client = useQueryClient();
      return null;
    };
    const view = render(
      createElement(
        Providers,
        null,
        createElement(
          Fragment,
          null,
          createElement(Probe),
          createElement(
            Layout as ComponentType<{ children: ReactNode }>,
            null,
            createElement(Page),
          ),
        ),
      ),
    );
    await h1("What's your website?");
    client.setQueryData(["brands", "w1"], []);
    expect(client.getQueryState(["brands", "w1"])?.isInvalidated).toBe(false);
    view.unmount();
    expect(client.getQueryState(["brands", "w1"])?.isInvalidated).toBe(true);
  });
});
