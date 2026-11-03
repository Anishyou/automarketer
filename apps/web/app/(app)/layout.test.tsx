/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as LayoutModule from "./layout";
// @ts-ignore module is built by this job
import * as ProvidersModule from "../providers";

const nav = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/brands",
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
