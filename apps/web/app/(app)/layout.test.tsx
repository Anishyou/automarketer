/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as LayoutModule from "./layout";
// @ts-ignore module is built by this job
import * as ProvidersModule from "../providers";

const nav = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn(), path: "/brands" }));
vi.mock("next/navigation", () => ({
  usePathname: () => nav.path,
  useRouter: () => ({ push: nav.push, replace: nav.replace, prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Comp<P> = (props: P) => unknown;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;
// The query client lives in app/providers.tsx (named `Providers` or the default export).
const Providers = ((ProvidersModule as Record<string, unknown>).Providers ??
  (ProvidersModule as Record<string, unknown>).default) as ComponentType<{ children: ReactNode }>;

const json = (status: number, body: unknown) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const ME = {
  id: "u1",
  email: "ada@example.com",
  memberships: [{ workspace_id: "w1", workspace_name: "Ada workspace", role: "owner" }],
};
const err = (code: string) => ({ error: { code, message: "x", details: null, request_id: "r" } });

const calls = vi.fn<(url: string, method: string) => Promise<Response>>();
beforeEach(() => {
  nav.path = "/brands";
  nav.replace.mockReset();
  calls.mockReset();
  vi.stubGlobal("fetch", (input: Request | string, init?: RequestInit) => {
    const req = input instanceof Request ? input : new Request(input, init);
    return calls(new URL(req.url).pathname, req.method);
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

const mount = () =>
  render(
    createElement(
      Providers,
      null,
      createElement(
        Layout as ComponentType<{ children: ReactNode }>,
        null,
        createElement("p", null, "page body"),
      ),
    ),
  );
const meCalls = () => calls.mock.calls.filter(([u]) => u === "/v1/me");
const openMenu = async () => {
  await screen.findByRole("button", { name: "Account" });
  fireEvent.keyDown(screen.getByRole("button", { name: "Account" }), { key: "Enter" });
  return screen.findByRole("menu");
};

describe("FR-M1 session gate", () => {
  test("ac10_401_unauthenticated_replaces_to_auth_with_one_request", async () => {
    calls.mockResolvedValue(json(401, err("unauthenticated")));
    mount();
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/auth"));
    await new Promise((r) => setTimeout(r, 300));
    expect(meCalls()).toHaveLength(1);
  });

  test("ac10_200_renders_the_shell_with_the_email", async () => {
    calls.mockResolvedValue(json(200, ME));
    mount();
    await waitFor(() => expect(document.querySelector("main#main")).not.toBeNull());
    expect(document.querySelector('[data-slot="sidebar-nav"]')).not.toBeNull();
    expect(screen.getByText("page body")).toBeInTheDocument();
    const menu = await openMenu();
    expect(within(menu).getByText("ada@example.com")).toBeInTheDocument();
    expect(nav.replace).not.toHaveBeenCalled();
  });

  test("ac10_500_shows_load_error_and_try_again_refetches", async () => {
    calls.mockResolvedValue(json(500, err("internal")));
    mount();
    expect(
      await screen.findByText("Couldn't load your account", {}, { timeout: 12000 }),
    ).toBeInTheDocument();
    expect(screen.getByText("Check your connection and try again.")).toBeInTheDocument();
    const before = meCalls().length;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(meCalls().length).toBeGreaterThan(before), { timeout: 12000 });
    expect(nav.replace).not.toHaveBeenCalled();
  }, 30000);

  test("a_failed_refetch_keeps_the_page", async () => {
    calls.mockResolvedValue(json(200, ME));
    mount();
    await screen.findByText("page body");
    const before = meCalls().length;
    calls.mockResolvedValue(json(500, err("internal")));
    window.dispatchEvent(new Event("visibilitychange")); // back on the tab: refetch, 3 retries
    await waitFor(() => expect(meCalls().length).toBe(before + 4), { timeout: 12000 });
    await new Promise((r) => setTimeout(r, 200));
    expect(screen.getByText("page body")).toBeInTheDocument();
    expect(screen.queryByText("Couldn't load your account")).toBeNull();
  }, 30000);

  test("ac10_pending_request_shows_an_aria_busy_container", async () => {
    calls.mockReturnValue(new Promise(() => {}));
    mount();
    await waitFor(() => expect(document.querySelector('[aria-busy="true"]')).not.toBeNull());
    expect(screen.getByText("Loading")).toBeInTheDocument();
  });

  test("ac12_sign_out_204_replaces_to_auth", async () => {
    calls.mockImplementation(async (url) =>
      url === "/v1/auth/logout" ? json(204, null) : json(200, ME),
    );
    mount();
    const menu = await openMenu();
    fireEvent.click(within(menu).getByRole("menuitem", { name: /Sign out/ }));
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/auth"));
    expect(calls.mock.calls.some(([u, m]) => u === "/v1/auth/logout" && m === "POST")).toBe(true);
  });

  test("ac12_sign_out_network_failure_shows_a_toast_and_stays", async () => {
    calls.mockImplementation(async (url) => {
      if (url === "/v1/auth/logout") throw new TypeError("Failed to fetch");
      return json(200, ME);
    });
    mount();
    const menu = await openMenu();
    fireEvent.click(within(menu).getByRole("menuitem", { name: /Sign out/ }));
    expect(await screen.findByText("Couldn't sign you out")).toBeInTheDocument();
    expect(nav.replace).not.toHaveBeenCalled();
    expect(document.querySelector("main#main")).not.toBeNull();
  });
});

const ME2 = {
  ...ME,
  memberships: [
    ...ME.memberships,
    { workspace_id: "w2", workspace_name: "Bob workspace", role: "editor" },
  ],
};
const apiBrand = (id: string, name: string | null, extra: object = {}) => ({
  id,
  website_url: name ? `https://${id}.example/` : "https://www.setup.example/",
  timezone: "Europe/London",
  name,
  vertical: name ? "restaurant" : null,
  colour: name ? "#1F3A2E" : null,
  next_post: null,
  needs_review: 0,
  accounts: [],
  covers: [],
  ...extra,
});
const serve = (me: unknown, brands: Record<string, unknown[]>) =>
  calls.mockImplementation(async (url) => {
    if (url === "/v1/me") return json(200, me);
    const m = url.match(/^\/v1\/workspaces\/([^/]+)\/brands$/);
    if (m) return json(200, { items: brands[m[1]] ?? [], next_cursor: null });
    return json(404, err("not_found"));
  });
const switcher = () => screen.findByRole("button", { name: /^Switch brand, current:/ });
const brandCalls = () =>
  calls.mock.calls.filter(([u]) => /^\/v1\/workspaces\/[^/]+\/brands$/.test(u));

describe("FR-M1 shell brand switcher", () => {
  test("ac18_the_switcher_shows_the_first_brand_and_calendar_links_to_it", async () => {
    serve(ME, { w1: [apiBrand("b1", "Nori Kitchen"), apiBrand("b2", "Pulse Club")] });
    mount();
    expect(await switcher()).toHaveAccessibleName(/^Switch brand, current: ?Nori Kitchen$/);
    const side = document.querySelector<HTMLElement>('[data-slot="sidebar-nav"]')!;
    expect(within(side).getByRole("link", { name: "Calendar" })).toHaveAttribute(
      "href",
      "/brands/b1/calendar",
    );
  });

  test("ac18_the_menu_lists_brands_under_their_workspaces_and_leaves_out_setting_up_brands", async () => {
    serve(ME2, {
      w1: [apiBrand("b1", "Nori Kitchen"), apiBrand("b3", null)],
      w2: [apiBrand("b2", "Pulse Club")],
    });
    mount();
    fireEvent.keyDown(await switcher(), { key: "Enter" });
    const menu = await screen.findByRole("menu");
    const text = menu.textContent ?? "";
    expect(text.indexOf("Ada workspace")).toBeGreaterThanOrEqual(0);
    expect(text.indexOf("Ada workspace")).toBeLessThan(text.indexOf("Nori Kitchen"));
    expect(text.indexOf("Nori Kitchen")).toBeLessThan(text.indexOf("Bob workspace"));
    expect(text.indexOf("Bob workspace")).toBeLessThan(text.indexOf("Pulse Club"));
    expect(text).not.toContain("www.setup.example");
    expect(text).not.toContain("New brand");
    expect(within(menu).getAllByRole("menuitemradio")).toHaveLength(2);
  });

  test("ac18_a_brand_route_makes_its_brand_current", async () => {
    nav.path = "/brands/b2/profile";
    serve(ME, { w1: [apiBrand("b1", "Nori Kitchen"), apiBrand("b2", "Pulse Club")] });
    mount();
    expect(await switcher()).toHaveAccessibleName(/^Switch brand, current: ?Pulse Club$/);
  });

  test("ac18_with_no_brands_there_is_no_switcher", async () => {
    serve(ME, { w1: [] });
    mount();
    await waitFor(() => expect(brandCalls()).toHaveLength(1));
    await new Promise((r) => setTimeout(r, 200));
    expect(screen.queryByRole("button", { name: /Switch brand/ })).toBeNull();
    expect(document.querySelector('[data-slot="sidebar-nav"]')).not.toBeNull();
  });

  test("ac18_with_only_setting_up_brands_there_is_no_switcher", async () => {
    serve(ME, { w1: [apiBrand("b3", null)] });
    mount();
    await waitFor(() => expect(brandCalls()).toHaveLength(1));
    await new Promise((r) => setTimeout(r, 200));
    expect(screen.queryByRole("button", { name: /Switch brand/ })).toBeNull();
  });

  test("v1_a_brand_route_whose_brand_is_not_listed_hides_the_switcher", async () => {
    // Just created (the cached list predates it) or still setting up: no other brand is current.
    nav.path = "/brands/b9/calendar";
    serve(ME, { w1: [apiBrand("b1", "Nori Kitchen"), apiBrand("b9", null)] });
    mount();
    await waitFor(() => expect(brandCalls()).toHaveLength(1));
    await new Promise((r) => setTimeout(r, 200));
    expect(screen.queryByRole("button", { name: /Switch brand/ })).toBeNull();
    const side = document.querySelector<HTMLElement>('[data-slot="sidebar-nav"]')!;
    expect(within(side).getByRole("link", { name: "Calendar" })).toHaveAttribute("href", "/brands");
  });

  test("ac18_a_401_on_me_sends_exactly_one_request_and_no_brands_request", async () => {
    calls.mockResolvedValue(json(401, err("unauthenticated")));
    mount();
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/auth"));
    await new Promise((r) => setTimeout(r, 300));
    expect(calls.mock.calls).toHaveLength(1);
    expect(brandCalls()).toHaveLength(0);
  });

  test("ac18_a_failed_brands_request_leaves_the_shell_without_a_switcher", async () => {
    calls.mockImplementation(async (url) =>
      url === "/v1/me" ? json(200, ME) : json(500, err("internal")),
    );
    mount();
    await waitFor(() => expect(document.querySelector("main#main")).not.toBeNull());
    await new Promise((r) => setTimeout(r, 300));
    expect(screen.queryByRole("button", { name: /Switch brand/ })).toBeNull();
    expect(screen.getByText("page body")).toBeInTheDocument();
  });
});
