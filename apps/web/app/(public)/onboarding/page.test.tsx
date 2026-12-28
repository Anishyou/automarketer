/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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

// FR-H8 social accounts routes (the website path's brand is b1, the no-website one is m1)
const LIST = (id: string) => `GET /v1/brands/${id}/social-accounts`;
const SYNC = (id: string) => `POST /v1/brands/${id}/social-accounts/sync`;
const CONNECT = (id: string) => `POST /v1/brands/${id}/social-accounts/connect`;
// FR-N1: "Skip for now" on Photos
const SKIP = "POST /v1/brands/b1/photo-requests/skip";
const acct = (platform: string, status: string, handle: string | null = null) => ({
  platform,
  status,
  handle,
  connected_at: status === "not_connected" ? null : "2026-10-01T10:00:00Z",
});
const accounts = (...items: object[]) => ({ items });
const NONE = accounts(
  acct("instagram", "not_connected"),
  acct("facebook", "not_connected"),
  acct("gbp", "not_connected"),
);
// The stand-in for the partner's window that window.open returns.
type Win = {
  opener: unknown;
  closed: boolean;
  location: { href: string };
  close: ReturnType<typeof vi.fn>;
};
let opened: Win[];
let blocked: boolean;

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
  routes = {
    "GET /v1/me": () => json(200, ME),
    "GET /v1/workspaces/w1": () => json(200, { id: "w1", auto_write: false, timezone: null }),
    // Tests that pass through the Accounts step on the way on answer its list and sync.
    [LIST("b1")]: () => json(200, NONE),
    [SYNC("b1")]: () => json(200, NONE),
    [SKIP]: () => json(204, null), // both paths use b1 where they reach Photos
  };
  // A language without a country: no guess, unless a test names one.
  vi.spyOn(navigator, "language", "get").mockReturnValue("en");
  opened = [];
  blocked = false;
  vi.stubGlobal(
    "open",
    vi.fn(() => {
      if (blocked) return null;
      const w: Win = {
        opener: {},
        closed: false,
        location: { href: "" },
        close: vi.fn(() => {
          w.closed = true;
        }),
      };
      opened.push(w);
      return w;
    }),
  );
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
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
  vi.restoreAllMocks();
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

  test("ac6_accounts_step_is_live_and_skip_for_now_leads_to_photos", async () => {
    await toStrategy();
    await skipFrom("Choose how you'll post");
    await skipVoice();
    expect(screen.queryByText("Not available yet")).toBeNull();
    expect(await screen.findByRole("button", { name: "Connect Facebook" }, SLOW)).toBeVisible();
    click("Skip for now");
    await h1(/photos/i);
  });

  test("ac7_photos_step_sends_the_request_and_shows_pin_and_link", async () => {
    await toStrategy();
    await skipFrom("Choose how you'll post");
    await skipFrom("Which sounds most like you?");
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
    await skipFrom("Which sounds most like you?");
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
  country: null as string | null,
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
  routes["PATCH /v1/brands/b1"] = (body) => {
    const { country = null } = body as { country?: string | null };
    return tz
      ? json(200, { id: "b1", website_url: null, timezone: tz, country, region: null })
      : json(500, err("internal"));
  };
  routes["GET /v1/brands/b1/strategy"] = () => json(200, STRATEGY);
  routes["PUT /v1/brands/b1/strategy"] = () => json(200, { ...STRATEGY, proposed: false });
  // A new brand's drafts are held, so its first plan is a week longer.
  routes["POST /v1/brands/b1/calendar/generate"] = () =>
    json(202, { brand_id: "b1", job_id: "j2", weeks: 5 });
}
// Strategy leads to Voice (FR-N4), which these tests skip on their way to Accounts.
async function skipVoice() {
  await h1("Which sounds most like you?");
  click("Skip for now");
  return h1("Connect your accounts");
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
  await skipVoice();
  click("Skip for now");
  await h1(/photos/i);
  click("Skip for now");
  await h1("Your first weeks");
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
    await skipVoice();
    expect(screen.queryByText("Not available yet")).toBeNull();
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
      expect(screen.getByText("Week of 8 Dec")).toBeVisible(); // the fifth and last
      expect(screen.queryByText("Week of 15 Dec")).toBeNull();
      expect(screen.getByRole("link", { name: "Go to calendar" })).toHaveAttribute(
        "href",
        "/brands/b1/calendar",
      );
    } finally {
      vi.useRealTimers();
    }
  }, 20000);

  test("ac12_the_calendar_request_spans_the_planned_weeks_from_tomorrow_and_a_failed_patch_means_utc", async () => {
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
      expect(searches).toContain("?from=2026-11-10&to=2026-12-15");
    } finally {
      vi.useRealTimers();
    }
  }, 20000);

  test("ac12_a_dead_job_shows_the_banner_and_try_again_posts_generate_again", async () => {
    withStrategy();
    routes["GET /v1/jobs/j2"] = () => json(200, generateJob("dead"));
    await toFirstCalendar();
    expect(await screen.findByText("Couldn't plan your first weeks", {}, SLOW)).toBeVisible();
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
    await skipFrom("Which sounds most like you?");
    await skipFrom("Connect your accounts");
    await h1(/photos/i);
    click("Skip for now");
    await h1("Your first weeks");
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
      json(202, { brand_id: "b1", job_id: ++posts === 1 ? "j2" : "j3", weeks: 5 });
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

describe("FR-D6 the brand's country in onboarding", { timeout: 20000 }, () => {
  const PATCH = "PATCH /v1/brands/b1";
  const language = (tag: string) => vi.spyOn(navigator, "language", "get").mockReturnValue(tag);
  const countryField = () => screen.getByRole("combobox", { name: "Country" });
  const sentCountries = () =>
    calls
      .filter((c) => `${c.method} ${c.path}` === PATCH && "country" in (c.body as object))
      .map((c) => c.body);
  const steps = () =>
    calls
      .filter(
        (c) => c.method !== "GET" && !/\/(social-accounts\/sync|voice\/samples)$/.test(c.path),
      )
      .map((c) => (c.body && "country" in (c.body as object) ? "country" : c.path))
      .slice(-3);
  const PLANNED = ["country", "/v1/brands/b1/strategy", "/v1/brands/b1/calendar/generate"];

  test("the_browser_country_is_prefilled_and_saved_before_planning", async () => {
    language("de-DE");
    withStrategy();
    await toStrategyStep();
    expect(countryField()).toHaveTextContent("Germany");
    expect(sentCountries()).toEqual([]);
    click("Continue");
    await skipVoice();
    expect(sentCountries()).toEqual([{ country: "DE" }]);
    expect(steps()).toEqual(PLANNED);
  });

  test("the_no_website_path_saves_the_changed_country_before_planning", async () => {
    language("de-DE");
    withStrategy();
    routes["POST /v1/workspaces/w1/brands/manual"] = () =>
      json(202, { brand_id: "b1", job_id: "j1" });
    routes["GET /v1/jobs/j1"] = () => json(200, job("succeeded", { type: "manual_profile" }));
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
    await screen.findByText("Proposed", {}, SLOW);
    expect(countryField()).toHaveTextContent("Germany");
    fireEvent.click(countryField());
    fireEvent.click(await screen.findByRole("option", { name: "Australia" }));
    expect(countryField()).toHaveTextContent("Australia");
    click("Continue");
    await skipVoice();
    expect(sentCountries()).toEqual([{ country: "AU" }]);
    expect(steps()).toEqual(PLANNED);
  });

  test.each(["de", "de-419"])(
    "a_language_without_a_country_asks_and_does_not_block_%s",
    async (tag) => {
      language(tag);
      withStrategy();
      await toStrategyStep();
      expect(countryField()).toHaveTextContent("Choose a country");
      expect(screen.getByText(/^Without a country, we plan no public holidays/)).toBeVisible();
      click("Continue");
      await skipVoice();
      expect(sentCountries()).toEqual([]);
      expect(count("POST /v1/brands/b1/calendar/generate")).toBe(1);
    },
  );

  test("a_cleared_guess_is_not_saved", async () => {
    language("de-DE");
    withStrategy();
    await toStrategyStep();
    fireEvent.click(countryField());
    fireEvent.click(await screen.findByRole("option", { name: "No country" }));
    expect(countryField()).toHaveTextContent("Choose a country");
    click("Continue");
    await skipVoice();
    expect(sentCountries()).toEqual([]);
  });

  test("a_guess_never_replaces_a_saved_country", async () => {
    language("de-DE");
    withStrategy();
    routes["GET /v1/brands/b1/strategy"] = () => json(200, { ...STRATEGY, country: "AU" });
    await toStrategyStep();
    expect(countryField()).toHaveTextContent("Australia");
    click("Continue");
    await skipVoice();
    expect(sentCountries()).toEqual([]);
  });

  test("a_failed_country_save_says_so_and_plans_nothing", async () => {
    language("de-DE");
    withStrategy(null);
    await toStrategyStep();
    click("Continue");
    expect(await screen.findByText("Couldn't save the strategy", {}, SLOW)).toBeVisible();
    expect(screen.getByRole("heading", { level: 1, name: "Choose how you'll post" })).toBeVisible();
    expect(countryField()).toHaveTextContent("Germany");
    expect(count("PUT /v1/brands/b1/strategy")).toBe(0);
    expect(count("POST /v1/brands/b1/calendar/generate")).toBe(0);
  });
});

const deferred = () => {
  let answer!: (r: Response) => void;
  const promise = new Promise<Response>((resolve) => (answer = resolve));
  return { promise, answer };
};
const control = (name: string) => screen.getByRole("button", { name });
const PHOTO_CONTROLS = ["Skip for now", "Back", "Exit", "Send link"];
// The brand's draft hold as the server keeps it: set at creation, and released for good by a skip.
let draftHold: string | null;
async function toPhotos(path: "website" | "none") {
  withStrategy();
  routes["GET /v1/jobs/j2"] = () => json(200, generateJob("succeeded", { progress: 100 }));
  routes["GET /v1/brands/b1/calendar"] = () =>
    json(200, {
      brand_id: "b1",
      timezone: "Europe/London",
      drafts_held_until: draftHold,
      slots: [slotOut("a", new Date(Date.now() + 2 * 86_400_000).toISOString())],
    });
  if (path === "website") await toStrategyStep();
  else {
    routes["POST /v1/workspaces/w1/brands/manual"] = () =>
      json(202, { brand_id: "b1", job_id: "j1" });
    routes["GET /v1/jobs/j1"] = () => json(200, job("succeeded", { type: "manual_profile" }));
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
    await screen.findByText("Proposed", {}, SLOW);
  }
  click("Continue");
  await skipFrom("Which sounds most like you?");
  await skipFrom("Connect your accounts");
  await h1("Ask for real photos");
}
const PHOTO_LINK = {
  id: "r1",
  url: "http://localhost:5111/p/tok1",
  pin: null,
  expires_at: "2099-10-27T10:00:00Z",
};
const sendLink = () => {
  fireEvent.change(screen.getByLabelText("Send to"), { target: { value: "owner@example.com" } });
  click("Send link");
};

describe("FR-N1 onboarding photos skip releases the draft hold", { timeout: 25000 }, () => {
  test.each(["website", "none"] as const)(
    "ac16_skip_sends_one_request_and_then_moves_on_%s",
    async (path) => {
      const held = deferred();
      routes[SKIP] = () => held.promise;
      await toPhotos(path);
      expect(count(SKIP)).toBe(0); // the Accounts step's skip sends none
      click("Skip for now");
      await waitFor(() => expect(count(SKIP)).toBe(1));
      for (const name of PHOTO_CONTROLS) expect(control(name)).toBeDisabled();
      click("Skip for now");
      expect(screen.getByRole("heading", { level: 1, name: "Ask for real photos" })).toBeVisible();
      held.answer(json(204, null));
      await h1("Your first weeks");
      expect(count(SKIP)).toBe(1);
      expect(control("Exit")).toBeEnabled();
    },
  );

  test("ac16_two_clicks_before_a_render_send_one_request", async () => {
    await toPhotos("website");
    const skip = control("Skip for now");
    act(() => {
      skip.click();
      skip.click();
    });
    await h1("Your first weeks");
    expect(count(SKIP)).toBe(1);
  });

  test.each([
    ["500", () => json(500, err("internal"))],
    ["network_error", () => Promise.reject(new TypeError("Failed to fetch"))],
  ])("ac16_a_failed_skip_toasts_and_stays_%s", async (_, answer) => {
    routes[SKIP] = answer;
    await toPhotos("website");
    click("Skip for now");
    expect(await screen.findByText("Something went wrong", {}, SLOW)).toBeVisible();
    expect(screen.getByText("Check your connection and try again.")).toBeVisible();
    await waitFor(() => expect(control("Skip for now")).toHaveFocus());
    for (const name of PHOTO_CONTROLS) expect(control(name)).toBeEnabled();
    expect(screen.getByRole("heading", { level: 1, name: "Ask for real photos" })).toBeVisible();
  });

  test("ac16_a_skip_answered_after_leaving_photos_moves_nothing", async () => {
    const held = deferred();
    routes[SKIP] = () => held.promise;
    await toPhotos("website");
    click("Skip for now");
    await waitFor(() => expect(count(SKIP)).toBe(1));
    click("Accounts, done, go back");
    await skipFrom("Connect your accounts");
    await h1("Ask for real photos");
    expect(control("Skip for now")).toBeDisabled(); // the request still runs
    held.answer(json(204, null));
    await waitFor(() => expect(control("Skip for now")).toBeEnabled());
    expect(screen.getByRole("heading", { level: 1, name: "Ask for real photos" })).toBeVisible();
  });

  test("ac16_skip_waits_for_send_link_and_a_sent_link_sends_no_skip", async () => {
    const held = deferred();
    routes["POST /v1/brands/b1/photo-requests"] = () => held.promise;
    await toPhotos("website");
    sendLink();
    await waitFor(() => expect(control("Skip for now")).toBeDisabled());
    held.answer(json(201, PHOTO_LINK));
    expect(await screen.findByText("Link sent to owner@example.com", {}, SLOW)).toBeVisible();
    click("Continue");
    await h1("Your first weeks");
    expect(count(SKIP)).toBe(0);
  });
});

describe("FR-L4 a new brand's time zone", () => {
  test("fr_l4_a_brand_keeps_the_workspaces_zone_even_when_set_meanwhile", async () => {
    withStrategy();
    // Set by someone else after this page read the workspace.
    routes["GET /v1/workspaces/w1"] = () =>
      json(200, {
        id: "w1",
        auto_write: false,
        timezone: count("POST /v1/workspaces/w1/brands") > 0 ? "Asia/Tokyo" : null,
      });
    await toStrategyStep();
    expect(count("PATCH /v1/brands/b1")).toBe(0);
  });
});

describe("FR-E1 first calendar says drafts wait for photos", { timeout: 25000 }, () => {
  const PLANNED = "1 posts planned. Nothing is posted until you approve it.";
  const WAITS = `${PLANNED} We'll write the drafts once the photos arrive, or when the link expires.`;
  const CALENDAR = "GET /v1/brands/b1/calendar";
  const autoWrite = (auto_write: boolean) => {
    routes["GET /v1/workspaces/w1"] = () =>
      json(200, { id: "w1", name: "Ada", ai_images: "fallback_only", auto_write });
  };
  beforeEach(() => {
    draftHold = new Date(Date.now() + 7 * 86_400_000).toISOString();
    autoWrite(true);
    routes["POST /v1/brands/b1/photo-requests"] = () => json(201, PHOTO_LINK);
    routes[SKIP] = () => {
      draftHold = null;
      return json(204, null);
    };
  });

  test("ac17_after_send_link_the_lead_says_drafts_wait", async () => {
    await toPhotos("website");
    sendLink();
    await screen.findByText("Link sent to owner@example.com", {}, SLOW);
    click("Continue");
    expect(await screen.findByText(WAITS, {}, SLOW)).toBeVisible();
  });

  test("ac17_after_a_skip_the_lead_is_unchanged", async () => {
    await toPhotos("website");
    // The first calendar was read before the skip, with the hold still on.
    await waitFor(() => expect(count(CALENDAR)).toBe(1), SLOW);
    click("Skip for now");
    expect(await screen.findByText(PLANNED, {}, SLOW)).toBeVisible();
    await waitFor(() => expect(count(CALENDAR)).toBe(2), SLOW);
    expect(screen.queryByText(WAITS)).toBeNull();
  });

  test("ac17_a_link_sent_after_a_skip_promises_no_wait", async () => {
    await toPhotos("website");
    click("Skip for now");
    await screen.findByText(PLANNED, {}, SLOW);
    click("Back");
    await h1("Ask for real photos");
    sendLink();
    await screen.findByText("Link sent to owner@example.com", {}, SLOW);
    await waitFor(() => expect(count(CALENDAR)).toBe(3), SLOW); // the plan, the skip, the link
    click("Continue");
    expect(await screen.findByText(PLANNED, {}, SLOW)).toBeVisible();
    expect(screen.queryByText(WAITS)).toBeNull();
  });

  test.each([
    ["off", () => autoWrite(false)],
    ["unknown", () => delete routes["GET /v1/workspaces/w1"]],
  ])("ac17_with_automatic_writing_%s_the_lead_promises_no_drafts", async (_, arrange) => {
    arrange();
    await toPhotos("website");
    sendLink();
    await screen.findByText("Link sent to owner@example.com", {}, SLOW);
    await waitFor(() => expect(count("GET /v1/workspaces/w1")).toBe(2), SLOW);
    click("Continue");
    expect(await screen.findByText(PLANNED, {}, SLOW)).toBeVisible();
    expect(screen.queryByText(WAITS)).toBeNull();
  });

  test("ac17_a_failed_reread_keeps_the_plan_and_promises_nothing", async () => {
    await toPhotos("website");
    await waitFor(() => expect(count(CALENDAR)).toBe(1), SLOW);
    routes[CALENDAR] = () => json(500, err("internal"));
    sendLink();
    await screen.findByText("Link sent to owner@example.com", {}, SLOW);
    await waitFor(() => expect(count(CALENDAR)).toBe(2), SLOW);
    click("Continue");
    expect(await screen.findByText(PLANNED, {}, SLOW)).toBeVisible();
    expect(screen.queryByText("Couldn't plan your first weeks")).toBeNull();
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

// ---- FR-H8 the Accounts step on the real social accounts API ----
const ORDER = accounts(
  acct("gbp", "not_connected"),
  acct("instagram", "not_connected"),
  acct("facebook", "not_connected"),
);
const FB_ON = accounts(
  acct("instagram", "not_connected"),
  acct("facebook", "connected", "Nori Kitchen"),
  acct("gbp", "not_connected"),
);
const NAMES = ["Instagram", "Facebook Page", "Google Business Profile", "LinkedIn"];
const PARTNER_URL = "https://partner.example/connect";
const errm = (code: string, message: string) => ({
  error: { code, message, details: null, request_id: "r" },
});
const cad = (ids: string[]) =>
  Object.fromEntries(ids.map((id) => [id, { per_week: 2, auto: true, days: [], time: "18:00" }]));
const gate = () => {
  let release!: () => void;
  const wait = new Promise<void>((r) => (release = r));
  return { wait, release };
};
const settle = (ms = 300) => new Promise((r) => setTimeout(r, ms));
const rowList = () => document.querySelector<HTMLElement>('[data-toasts="top"]')!;
const titles = () =>
  within(rowList())
    .getAllByRole("listitem")
    .map((li) => NAMES.find((n) => li.textContent?.includes(n)));
const button = (name: string) => screen.findByRole("button", { name }, SLOW);
const syncs = (n: number, id = "b1") => waitFor(() => expect(count(SYNC(id))).toBe(n), SLOW);
const comeBack = () => fireEvent(window, new Event("focus"));
const becomeVisible = () => fireEvent(document, new Event("visibilitychange"));
// The toasts' titles; a row's "Not connected" is not one of them.
const toastAbout = /Couldn't connect|Couldn't open|isn't connected|(Instagram|Facebook) connected$/;
const stepH1 = () => screen.getByRole("heading", { level: 1, name: "Connect your accounts" });

// The website path to Accounts, with the strategy saved on Continue holding these platforms
// (null: the strategy never loads and is skipped).
async function toAccounts(cadence: string[] | null = ["instagram", "facebook"]) {
  if (cadence) {
    withStrategy();
    routes["GET /v1/brands/b1/strategy"] = () => json(200, { ...STRATEGY, cadence: cad(cadence) });
    // The PUT answers what was saved, so a second visit saves the same platforms again.
    routes["PUT /v1/brands/b1/strategy"] = () =>
      json(200, { ...STRATEGY, cadence: cad(cadence), proposed: false });
    await toStrategyStep();
    click("Continue");
  } else {
    await toStrategy();
    click("Skip for now");
  }
  await skipVoice();
}
// Connect Facebook, answered at once; resolves once the partner's window shows the URL.
async function connectFacebook() {
  routes[CONNECT("b1")] = () => json(200, { url: PARTNER_URL });
  fireEvent.click(await button("Connect Facebook"));
  await waitFor(() => expect(opened[0]?.location.href).toBe(PARTNER_URL), SLOW);
}

describe("FR-H8 onboarding accounts step", { timeout: 25000 }, () => {
  test("ac1_reaching_accounts_lists_then_syncs_and_shows_the_chosen_rows", async () => {
    const list = gate();
    routes[LIST("b1")] = async () => {
      await list.wait;
      return json(200, NONE);
    };
    await toAccounts();
    await waitFor(() => expect(count(LIST("b1"))).toBe(1), SLOW);
    const busy = within(screen.getByRole("main"))
      .getByText("Loading")
      .closest('[aria-busy="true"]');
    expect(busy).not.toBeNull();
    expect(busy!.querySelectorAll('[data-slot="skeleton"]').length).toBeGreaterThan(0);
    expect(count(SYNC("b1"))).toBe(0);
    list.release();
    expect(await button("Connect Facebook")).toBeVisible();
    expect(screen.queryByText("Not available yet")).toBeNull();
    expect(within(rowList()).getByText("Facebook Page")).toBeVisible();
    expect(within(rowList()).getAllByText("Not connected")).toHaveLength(2);
    await syncs(1);
    const order = calls
      .filter((c) => c.path.endsWith("/social-accounts") || c.path.endsWith("/sync"))
      .map((c) => `${c.method} ${c.path}`);
    expect(order).toEqual([LIST("b1"), SYNC("b1")]);
    await settle();
    expect(count(SYNC("b1"))).toBe(1);

    // Back, then Accounts again: the list and the sync go out a second time.
    click("Back");
    await skipVoice();
    await waitFor(() => expect(count(LIST("b1"))).toBe(2), SLOW);
    await syncs(2);
  });

  test("ac1_gbp_chosen_shows_connect_google_business", async () => {
    await toAccounts(["gbp"]);
    expect(await button("Connect Google Business")).toBeVisible();
    expect(within(rowList()).getByText("Google Business Profile")).toBeVisible();
  });

  test("ac2_the_saved_strategys_platforms_pick_the_rows_in_api_order", async () => {
    routes[LIST("b1")] = () => json(200, ORDER);
    routes[SYNC("b1")] = () => json(200, ORDER);
    await toAccounts(["facebook", "instagram"]);
    await button("Connect Instagram");
    expect(titles()).toEqual(["Instagram", "Facebook Page"]);
  });

  test("ac2_a_connected_platform_outside_the_strategy_is_absent_and_continue_stays_disabled", async () => {
    const answer = accounts(
      acct("gbp", "connected", "@nori.gbp"),
      acct("instagram", "not_connected"),
      acct("facebook", "not_connected"),
    );
    routes[LIST("b1")] = () => json(200, answer);
    routes[SYNC("b1")] = () => json(200, answer);
    await toAccounts(["instagram", "facebook"]);
    await button("Connect Instagram");
    await syncs(1);
    expect(titles()).toEqual(["Instagram", "Facebook Page"]);
    expect(screen.queryByText("@nori.gbp")).toBeNull();
    expect(screen.getByRole("button", { name: "Continue" })).toBeDisabled();
  });

  test("ac2_a_strategy_that_did_not_load_shows_all_rows", async () => {
    routes[LIST("b1")] = () => json(200, ORDER);
    routes[SYNC("b1")] = () => json(200, ORDER);
    await toAccounts(null);
    await button("Connect Instagram");
    expect(titles()).toEqual(["Google Business Profile", "Instagram", "Facebook Page"]);
  });

  test("ac2_a_strategy_with_only_linkedin_shows_all_rows", async () => {
    routes[LIST("b1")] = () => json(200, ORDER);
    routes[SYNC("b1")] = () => json(200, ORDER);
    await toAccounts(["linkedin"]);
    await button("Connect Instagram");
    expect(titles()).toEqual(["Google Business Profile", "Instagram", "Facebook Page"]);
  });

  test("ac3_connect_opens_the_window_at_once_then_sends_the_partner_url_to_it", async () => {
    const answer = gate();
    routes[CONNECT("b1")] = async () => {
      await answer.wait;
      return json(200, { url: PARTNER_URL });
    };
    await toAccounts();
    const facebook = await button("Connect Facebook");
    fireEvent.click(facebook);
    expect(window.open).toHaveBeenCalledWith("", "_blank");
    expect(opened).toHaveLength(1);
    expect(opened[0].opener).toBeNull();
    await waitFor(() => expect(count(CONNECT("b1"))).toBe(1), SLOW);
    expect(bodyOf(CONNECT("b1"))).toEqual({ return_to: "settings" });
    await waitFor(() => expect(facebook).toHaveAttribute("aria-busy", "true"));
    expect(screen.getByRole("button", { name: "Connect Instagram" })).toBeDisabled();
    expect(opened[0].location.href).toBe("");
    answer.release();
    await waitFor(() => expect(opened[0].location.href).toBe(PARTNER_URL), SLOW);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Connect Facebook" })).toBeEnabled(),
    );
    expect(screen.getByRole("button", { name: "Connect Instagram" })).toBeEnabled();
  });

  const GENERIC = ["Couldn't connect", "Check your connection and try again."] as const;
  const failures: [string, () => Response, string, string][] = [
    ["a_non_http_url", () => json(200, { url: "javascript:alert(1)" }), ...GENERIC],
    [
      "a_network_failure",
      () => {
        throw new TypeError("offline");
      },
      ...GENERIC,
    ],
    ["a_409_without_a_message", () => json(409, errm("conflict", "")), ...GENERIC],
    ["a_502_without_a_message", () => json(502, {}), ...GENERIC],
    [
      "a_502_with_a_message",
      () => json(502, errm("aggregator_unavailable", "Partner is down.")),
      "Couldn't connect",
      "Partner is down.",
    ],
    [
      "a_409_with_a_message",
      () => json(409, errm("conflict", "Reconnect it from settings.")),
      "Couldn't connect",
      "Reconnect it from settings.",
    ],
    [
      "a_403",
      () => json(403, errm("forbidden", "m")),
      "You can't connect accounts",
      "Ask an owner, admin or editor to connect them.",
    ],
  ];
  test.each(failures)(
    "ac4_connect_fails_with_%s_closes_the_window_and_toasts",
    async (_name, answer, title, text) => {
      await toAccounts();
      routes[CONNECT("b1")] = answer;
      fireEvent.click(await button("Connect Facebook"));
      expect(await screen.findByText(title, {}, SLOW)).toBeVisible();
      expect(screen.getByText(text)).toBeVisible();
      expect(opened[0].close).toHaveBeenCalled();
      expect(opened[0].location.href).toBe("");
      await waitFor(() =>
        expect(screen.getByRole("button", { name: "Connect Facebook" })).toHaveFocus(),
      );
    },
  );

  test("ac4_a_blocked_window_toasts_and_sends_no_request", async () => {
    await toAccounts();
    blocked = true;
    fireEvent.click(await button("Connect Facebook"));
    expect(await screen.findByText("Couldn't open our partner's window", {}, SLOW)).toBeVisible();
    expect(screen.getByText("Allow pop-ups for this site, then try again.")).toBeVisible();
    await settle();
    expect(count(CONNECT("b1"))).toBe(0);
  });

  test("ac4_a_window_closed_before_the_answer_means_cancelled_with_no_toast_and_no_return_sync", async () => {
    const answer = gate();
    routes[CONNECT("b1")] = async () => {
      await answer.wait;
      return json(200, { url: PARTNER_URL });
    };
    await toAccounts();
    fireEvent.click(await button("Connect Facebook"));
    await waitFor(() => expect(count(CONNECT("b1"))).toBe(1), SLOW);
    opened[0].closed = true;
    answer.release();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Connect Facebook" })).toHaveFocus(),
    );
    await syncs(1);
    expect(opened[0].location.href).toBe("");
    expect(screen.queryByText(toastAbout)).toBeNull();
    comeBack();
    await settle();
    expect(count(SYNC("b1"))).toBe(1);
  });

  test("ac5_each_return_syncs_once_and_toasts_until_the_platform_connects", async () => {
    await toAccounts();
    await connectFacebook();
    await syncs(1);
    comeBack();
    await syncs(2);
    expect(
      await screen.findByText("Facebook isn't connected. Try again, or skip for now.", {}, SLOW),
    ).toBeVisible();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Connect Facebook" })).toHaveFocus(),
    );

    routes[SYNC("b1")] = () => json(200, FB_ON);
    comeBack();
    await syncs(3);
    expect(await screen.findByText("Facebook connected", {}, SLOW)).toBeVisible();
    const row = within(rowList()).getAllByRole("listitem")[1];
    expect(row).toHaveTextContent("Nori Kitchen");
    expect(row).toHaveTextContent("Connected");
    await waitFor(() => expect(stepH1()).toHaveFocus());
    expect(screen.getByRole("button", { name: "Continue" })).toBeEnabled();

    comeBack();
    await settle();
    expect(count(SYNC("b1"))).toBe(3);
  });

  test("ac6_a_return_to_the_tab_alone_sends_one_sync", async () => {
    await toAccounts();
    await connectFacebook();
    await syncs(1);
    becomeVisible();
    await syncs(2);
    await settle();
    expect(count(SYNC("b1"))).toBe(2);
  });

  test("ac6_focus_and_visibilitychange_together_send_one_sync", async () => {
    await toAccounts();
    await connectFacebook();
    await syncs(1);
    comeBack();
    becomeVisible();
    await syncs(2);
    await settle();
    expect(count(SYNC("b1"))).toBe(2);
  });

  test("ac6_a_focus_while_the_connect_request_is_pending_sends_none", async () => {
    const answer = gate();
    routes[CONNECT("b1")] = async () => {
      await answer.wait;
      return json(200, { url: PARTNER_URL });
    };
    await toAccounts();
    fireEvent.click(await button("Connect Facebook"));
    await waitFor(() => expect(count(CONNECT("b1"))).toBe(1), SLOW);
    await syncs(1);
    comeBack();
    becomeVisible();
    await settle();
    expect(count(SYNC("b1"))).toBe(1);
    answer.release();
    await waitFor(() => expect(opened[0].location.href).toBe(PARTNER_URL), SLOW);
  });

  test("ac6_a_focus_with_no_connect_sends_none", async () => {
    await toAccounts();
    await button("Connect Facebook");
    await syncs(1);
    comeBack();
    becomeVisible();
    await settle();
    expect(count(SYNC("b1"))).toBe(1);
  });

  test.each([
    ["Back", "Which sounds most like you?"],
    ["Skip for now", /photos/i],
  ] as const)(
    "ac7_%s_while_the_connect_request_is_pending_closes_the_window_and_drops_the_answer",
    async (leave, next) => {
      const answer = gate();
      routes[CONNECT("b1")] = async () => {
        await answer.wait;
        return json(200, { url: PARTNER_URL });
      };
      await toAccounts();
      fireEvent.click(await button("Connect Facebook"));
      await waitFor(() => expect(count(CONNECT("b1"))).toBe(1), SLOW);
      click(leave);
      await h1(next);
      expect(opened[0].close).toHaveBeenCalled();
      answer.release();
      await settle();
      expect(opened[0].location.href).toBe("");
      expect(screen.queryByText(toastAbout)).toBeNull();
    },
  );

  test("ac7_a_return_sync_in_flight_when_leaving_shows_no_toast_and_moves_no_focus", async () => {
    const late = gate();
    let n = 0;
    routes[SYNC("b1")] = async () => {
      if (++n === 1) return json(200, NONE);
      await late.wait;
      return json(200, FB_ON);
    };
    await toAccounts();
    await connectFacebook();
    await syncs(1);
    comeBack();
    await syncs(2);
    click("Skip for now");
    const photos = await h1(/photos/i);
    late.release();
    await settle();
    expect(screen.queryByText(toastAbout)).toBeNull();
    expect(photos).toHaveFocus();
  });

  test("ac7_after_leaving_while_armed_a_focus_sends_no_sync", async () => {
    await toAccounts();
    await connectFacebook();
    await syncs(1);
    click("Skip for now");
    await h1(/photos/i);
    comeBack();
    becomeVisible();
    await settle();
    expect(count(SYNC("b1"))).toBe(1);
  });

  test("ac7_connecting_another_platform_closes_the_first_window_and_the_next_return_names_it", async () => {
    await toAccounts();
    await connectFacebook();
    routes[CONNECT("b1")] = () => json(200, { url: `${PARTNER_URL}?ig` });
    fireEvent.click(await button("Connect Instagram"));
    await waitFor(() => expect(opened).toHaveLength(2), SLOW);
    expect(opened[0].close).toHaveBeenCalled();
    await waitFor(() => expect(opened[1].location.href).toBe(`${PARTNER_URL}?ig`), SLOW);
    await syncs(1);
    comeBack();
    await syncs(2);
    expect(
      await screen.findByText("Instagram isn't connected. Try again, or skip for now.", {}, SLOW),
    ).toBeVisible();
    expect(screen.queryByText(/Facebook isn't connected/)).toBeNull();
  });

  // A return sync for Facebook still in flight when Connect Instagram is pressed.
  async function connectInstagramDuringAFacebookReturnSync() {
    const late = gate();
    let n = 0;
    routes[SYNC("b1")] = async () => {
      if (++n === 2) await late.wait;
      return json(200, NONE);
    };
    await toAccounts();
    await connectFacebook();
    await syncs(1);
    comeBack();
    await syncs(2);
    routes[CONNECT("b1")] = () => json(200, { url: `${PARTNER_URL}?ig` });
    fireEvent.click(await button("Connect Instagram"));
    await waitFor(() => expect(opened[1]?.location.href).toBe(`${PARTNER_URL}?ig`), SLOW);
    return late;
  }

  test("ac7_a_return_sync_answering_after_another_connect_neither_toasts_nor_disarms_it", async () => {
    const late = await connectInstagramDuringAFacebookReturnSync();
    late.release();
    await settle();
    expect(screen.queryByText(/Facebook isn't connected/)).toBeNull();
    comeBack();
    await syncs(3);
    expect(
      await screen.findByText("Instagram isn't connected. Try again, or skip for now.", {}, SLOW),
    ).toBeVisible();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Connect Instagram" })).toHaveFocus(),
    );
  });

  test("ac7_a_return_after_another_connect_syncs_while_the_older_return_sync_is_in_flight", async () => {
    const late = await connectInstagramDuringAFacebookReturnSync();
    comeBack();
    await syncs(3);
    expect(
      await screen.findByText("Instagram isn't connected. Try again, or skip for now.", {}, SLOW),
    ).toBeVisible();
    late.release();
    await settle();
    expect(screen.queryByText(/Facebook isn't connected/)).toBeNull();
  });

  test("ac7_a_return_sync_answer_survives_a_list_refetch_that_was_already_in_flight", async () => {
    const stale = gate();
    let lists = 0;
    let syncCalls = 0;
    routes[LIST("b1")] = async () => {
      if (++lists === 2) await stale.wait;
      return json(200, NONE);
    };
    routes[SYNC("b1")] = async () => {
      if (++syncCalls === 1) return json(200, NONE);
      if (syncCalls === 2) return json(200, FB_ON);
      return new Promise<Response>(() => {}); // an arrival sync after the stale list stays out
    };
    await toAccounts();
    await button("Connect Facebook");
    await syncs(1);
    click("Back");
    await skipVoice();
    await waitFor(() => expect(count(LIST("b1"))).toBe(2), SLOW);
    await connectFacebook(); // the first answer's rows stay on screen while the list refetches
    comeBack();
    await syncs(2);
    expect(await screen.findByText("Facebook connected", {}, SLOW)).toBeVisible();
    stale.release();
    await settle();
    const row = within(rowList()).getAllByRole("listitem")[1];
    expect(row).toHaveTextContent("Connected");
    expect(row).not.toHaveTextContent("Not connected");
  });

  test("ac8_a_connected_row_has_no_disconnect_and_a_disconnected_row_reconnects", async () => {
    const answer = accounts(
      acct("instagram", "connected", "@nori"),
      acct("facebook", "disconnected", "Nori Kitchen"),
      acct("gbp", "not_connected"),
    );
    routes[LIST("b1")] = () => json(200, answer);
    routes[SYNC("b1")] = () => json(200, answer);
    await toAccounts();
    const reconnect = await button("Reconnect Facebook");
    expect(reconnect).toHaveClass("bg-primary");
    const rows = within(rowList()).getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("@nori");
    expect(rows[0]).toHaveTextContent("Connected");
    expect(rows[1]).toHaveTextContent("Disconnected");
    expect(screen.queryByRole("button", { name: /Disconnect/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Connect Instagram" })).toBeNull();
    const next = screen.getByRole("button", { name: "Continue" });
    expect(next).toBeEnabled();
    fireEvent.click(next);
    await h1("Ask for real photos");
  });

  test("ac8_continue_is_disabled_with_no_connected_row_and_skip_for_now_leads_to_photos", async () => {
    await toAccounts();
    await button("Connect Facebook");
    expect(screen.getByRole("button", { name: "Continue" })).toBeDisabled();
    click("Skip for now");
    await h1("Ask for real photos");
  });

  test("ac9_a_502_sync_shows_the_warning_and_try_again_syncs_on_the_step", async () => {
    let n = 0;
    routes[SYNC("b1")] = () =>
      ++n === 1 ? json(502, errm("aggregator_unavailable", "Partner is down.")) : json(200, NONE);
    await toAccounts();
    expect(
      await screen.findByText("Couldn't check with our publishing partner", {}, SLOW),
    ).toBeVisible();
    expect(screen.getByText("These may be out of date. Try again in a minute.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await syncs(2);
    await waitFor(() =>
      expect(screen.queryByText("Couldn't check with our publishing partner")).toBeNull(),
    );
    expect(stepH1()).toBeVisible();
    await waitFor(() => expect(stepH1()).toHaveFocus());
  });

  test("ac9_a_409_sync_shows_the_api_message_without_try_again", async () => {
    routes[SYNC("b1")] = () => json(409, errm("conflict", "Reconnect this brand in settings."));
    await toAccounts();
    expect(await screen.findByText("Reconnect this brand in settings.", {}, SLOW)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  test("ac9_a_403_sync_shows_nothing", async () => {
    routes[SYNC("b1")] = () => json(403, errm("forbidden", "m"));
    await toAccounts();
    await button("Connect Facebook");
    await syncs(1);
    await settle();
    expect(screen.queryByText("Couldn't check with our publishing partner")).toBeNull();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  test("ac9_a_500_on_the_list_shows_the_banner_sends_no_sync_and_try_again_stays_on_the_step", async () => {
    const LONG = { timeout: 12000 };
    let broken = true;
    routes[LIST("b1")] = () => (broken ? json(500, err("internal")) : json(200, NONE));
    await toAccounts();
    expect(await screen.findByText("Couldn't load social accounts", {}, LONG)).toBeVisible();
    expect(screen.getByText("Check your connection and try again.")).toBeVisible();
    expect(count(SYNC("b1"))).toBe(0);
    // A second failure shows the Banner again, with focus on its Try again.
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(
      () => expect(screen.getByRole("button", { name: "Try again" })).toHaveFocus(),
      LONG,
    );
    expect(stepH1()).toBeVisible();
    expect(screen.getByText("Couldn't load social accounts")).toBeVisible();
    expect(count(SYNC("b1"))).toBe(0);
    broken = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await button("Connect Facebook")).toBeVisible();
    await syncs(1);
    await waitFor(() => expect(stepH1()).toHaveFocus());
    await settle();
    expect(count(SYNC("b1"))).toBe(1);
  }, 60000);

  test("ac9_after_a_failed_list_the_next_arrival_shows_skeletons_and_syncs_once", async () => {
    const list = gate();
    let lists = 0;
    routes[LIST("b1")] = async () => {
      if (++lists <= 4) return json(500, err("internal")); // the first arrival and its 3 retries
      await list.wait;
      return json(200, NONE);
    };
    await toAccounts();
    expect(
      await screen.findByText("Couldn't load social accounts", {}, { timeout: 12000 }),
    ).toBeVisible();
    click("Back");
    await skipVoice();
    await waitFor(() => expect(lists).toBe(5), SLOW);
    expect(screen.queryByText("Couldn't load social accounts")).toBeNull();
    expect(within(screen.getByRole("main")).getByText("Loading")).toBeVisible();
    list.release();
    expect(await button("Connect Facebook")).toBeVisible();
    await syncs(1);
    await settle();
    expect(count(SYNC("b1"))).toBe(1);
  }, 30000);

  test("ac9_a_failed_list_still_lets_the_user_skip", async () => {
    routes[LIST("b1")] = () => json(500, err("internal"));
    await toAccounts();
    expect(
      await screen.findByText("Couldn't load social accounts", {}, { timeout: 12000 }),
    ).toBeVisible();
    click("Skip for now");
    await h1("Ask for real photos");
  }, 30000);

  test.each([404, 422])("ac9_a_%i_on_the_list_shows_the_same_banner", async (status) => {
    routes[LIST("b1")] = () => json(status, err("brand_not_found"));
    await toAccounts();
    expect(
      await screen.findByText("Couldn't load social accounts", {}, { timeout: 12000 }),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Try again" })).toBeVisible();
    expect(count(SYNC("b1"))).toBe(0);
  });

  test("ac10_the_no_website_path_uses_the_manual_brands_id", async () => {
    routes["POST /v1/workspaces/w1/brands/manual"] = () =>
      json(202, { brand_id: "m1", job_id: "j1" });
    routes[LIST("m1")] = () => json(200, NONE);
    routes[SYNC("m1")] = () => json(200, NONE);
    routes[CONNECT("m1")] = () => json(200, { url: PARTNER_URL });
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
    click("Skip for now");
    await skipVoice();
    fireEvent.click(await button("Connect Facebook"));
    await waitFor(() => expect(opened[0]?.location.href).toBe(PARTNER_URL), SLOW);
    expect(count(LIST("m1"))).toBe(1);
    await syncs(1, "m1");
    expect(bodyOf(CONNECT("m1"))).toEqual({ return_to: "settings" });
    expect(calls.filter((c) => c.path.startsWith("/v1/brands/b1/"))).toEqual([]);
  });
});

describe("FR-N4 onboarding voice step", { timeout: 25000 }, () => {
  const samples = (n: number) => ({
    idea: `Idea ${n}`,
    captions: ["Warm", "Playful", "Plain"].map((tone) => ({ tone, caption: `${tone} words ${n}` })),
  });
  const written = (n: number) => {
    routes["POST /v1/brands/b1/voice/samples"] = () =>
      json(202, { brand_id: "b1", job_id: `s${n}` });
    routes[`GET /v1/jobs/s${n}`] = () =>
      json(200, { id: `s${n}`, status: "succeeded", progress: 100, result: samples(n) });
  };
  const toVoice = async () => {
    withStrategy();
    await toStrategyStep();
    click("Continue");
    await h1("Which sounds most like you?");
  };
  const radio = (name: RegExp) => screen.findByRole("radio", { name }, SLOW);
  const next = () => screen.getByRole("button", { name: "Continue" });

  test("fr_n4_a_picked_and_edited_caption_is_saved_then_accounts_follows", async () => {
    written(1);
    let sent = 200;
    await toVoice();
    routes["PATCH /v1/brands/b1"] = (body) =>
      sent === 200 ? json(200, { id: "b1", ...(body as object) }) : json(500, err("internal"));
    fireEvent.click(await radio(/^Playful/));
    const own = screen.getByLabelText("Your version");
    expect(own).toHaveValue("Playful words 1");
    fireEvent.change(own, { target: { value: "  " } });
    expect(next()).toBeDisabled();
    fireEvent.change(own, { target: { value: " My words " } });
    sent = 500;
    click("Continue");
    expect(await screen.findByText("Couldn't save changes", {}, SLOW)).toBeVisible();
    expect(screen.getByLabelText("Your version")).toHaveValue(" My words ");
    sent = 200;
    click("Continue");
    await h1("Connect your accounts");
    const patches = calls.filter((c) => c.method === "PATCH" && c.path === "/v1/brands/b1");
    expect(patches.at(-1)!.body).toEqual({ voice_example: "My words" });

    // Back shows the same captions and the pick, without asking for new ones.
    click("Back");
    await h1("Which sounds most like you?");
    expect(await radio(/^Playful/)).toBeChecked();
    expect(count("POST /v1/brands/b1/voice/samples")).toBe(1);
  });

  test("fr_n4_a_save_answered_after_leaving_moves_nothing", async () => {
    written(1);
    await toVoice();
    let answer = () => {};
    routes["PATCH /v1/brands/b1"] = () =>
      new Promise<Response>((r) => (answer = () => r(json(200, { id: "b1" }))));
    fireEvent.click(await radio(/^Warm/));
    click("Continue");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Skip for now" })).toBeDisabled(),
    );
    click("Strategy, done, go back");
    await h1("Choose how you'll post");
    answer();
    await settle();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Choose how you'll post");
  });

  test("fr_n4_three_others_replace_the_captions_and_the_pick", async () => {
    written(1);
    await toVoice();
    fireEvent.click(await radio(/^Warm/));
    written(2);
    click("Show three others");
    expect(await screen.findByText("Playful words 2", {}, SLOW)).toBeVisible();
    expect(screen.queryByText("Playful words 1")).toBeNull();
    expect(screen.queryByLabelText("Your version")).toBeNull();
    expect(next()).toBeDisabled();
  });

  test("fr_n4_a_failure_offers_another_try_and_a_skip_that_saves_nothing", async () => {
    await toVoice(); // no route: 404
    expect(await screen.findByText("Couldn't write the captions", {}, SLOW)).toBeVisible();
    written(3);
    click("Try again");
    expect(await radio(/^Plain/)).toBeVisible();
    click("Skip for now");
    await h1("Connect your accounts");
    expect(
      calls.some((c) => c.method === "PATCH" && "voice_example" in ((c.body as object) ?? {})),
    ).toBe(false);
  });
});
