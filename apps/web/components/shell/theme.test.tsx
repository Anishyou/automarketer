/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as LayoutModule from "@/app/prototype/(app)/layout";
import RootLayout from "@/app/layout";

vi.mock("next/headers", () => ({ headers: async () => new Headers({ "x-nonce": "test-nonce" }) }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/prototype",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Comp<P> = (props: P) => unknown;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;

async function mountShell() {
  const props = { children: createElement("p", null, "page body") };
  const ui =
    Layout.constructor.name === "AsyncFunction"
      ? ((await Layout(props)) as ReactNode)
      : createElement(Layout as ComponentType<typeof props>, props);
  return render(ui);
}

// jsdom has no matchMedia; this one can flip the OS preference and notify listeners.
function stubMatchMedia(initialDark: boolean) {
  const state = { dark: initialDark };
  const listeners = new Set<(e: { matches: boolean }) => void>();
  window.matchMedia = ((q: string) => ({
    get matches() {
      return q.includes("prefers-color-scheme: dark") ? state.dark : false;
    },
    media: q,
    onchange: null,
    addEventListener: (_: string, cb: (e: { matches: boolean }) => void) => listeners.add(cb),
    removeEventListener: (_: string, cb: (e: { matches: boolean }) => void) => listeners.delete(cb),
    addListener: (cb: (e: { matches: boolean }) => void) => listeners.add(cb),
    removeListener: (cb: (e: { matches: boolean }) => void) => listeners.delete(cb),
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
  return {
    setDark(v: boolean) {
      state.dark = v;
      act(() => listeners.forEach((cb) => cb({ matches: v })));
    },
  };
}

const html = () => document.documentElement;

beforeEach(() => {
  localStorage.clear();
  html().classList.remove("dark");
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
});

describe("FR-M3 ac5 theme before first paint", () => {
  async function headScript(): Promise<string> {
    const markup = renderToStaticMarkup(
      await RootLayout({ children: createElement("div", null, "x") }),
    );
    expect(markup, "NFR-S4 the policy blocks a script without the nonce").toContain(
      '<script nonce="test-nonce">',
    );
    const scripts = [...markup.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
    const theme = scripts.find((s) => s.includes("localStorage"));
    expect(theme, "inline theme script in the root layout").toBeDefined();
    return theme!;
  }
  let run: () => void;
  beforeEach(async () => {
    const script = await headScript();
    run = () => new Function(script)();
  });

  test("ac5_no_stored_choice_follows_the_system_preference", () => {
    stubMatchMedia(true);
    run();
    expect(html()).toHaveClass("dark");
    html().classList.remove("dark");
    stubMatchMedia(false);
    run();
    expect(html()).not.toHaveClass("dark");
  });

  test("ac5_stored_choice_wins_over_the_system_preference", () => {
    stubMatchMedia(false);
    localStorage.setItem("theme", "dark");
    run();
    expect(html()).toHaveClass("dark");
    html().classList.remove("dark");
    stubMatchMedia(true);
    localStorage.setItem("theme", "light");
    run();
    expect(html()).not.toHaveClass("dark");
    localStorage.setItem("theme", "system");
    run();
    expect(html()).toHaveClass("dark");
  });

  test("ac5_unreadable_local_storage_falls_back_to_system", () => {
    stubMatchMedia(true);
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(run).not.toThrow();
    expect(html()).toHaveClass("dark");
  });
});

describe("FR-M3 ac5 theme menu", () => {
  const trigger = () => screen.getByRole("button", { name: "Theme" });
  async function choose(name: "Light" | "Dark" | "System") {
    fireEvent.keyDown(trigger(), { key: "Enter" });
    fireEvent.click(await screen.findByRole("menuitemradio", { name }));
    await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
  }

  test("ac5_menu_offers_light_dark_system", async () => {
    stubMatchMedia(false);
    await mountShell();
    fireEvent.keyDown(trigger(), { key: "Enter" });
    const items = await screen.findAllByRole("menuitemradio");
    expect(items.map((i) => i.textContent?.trim())).toEqual(["Light", "Dark", "System"]);
  });

  test("ac5_choosing_dark_adds_the_class_and_stores_the_choice", async () => {
    stubMatchMedia(false);
    await mountShell();
    await choose("Dark");
    expect(html()).toHaveClass("dark");
    expect(localStorage.getItem("theme")).toBe("dark");
  });

  test("ac5_choosing_light_removes_the_class_even_when_the_system_is_dark", async () => {
    stubMatchMedia(true);
    html().classList.add("dark");
    await mountShell();
    await choose("Light");
    expect(html()).not.toHaveClass("dark");
    expect(localStorage.getItem("theme")).toBe("light");
  });

  test("ac5_choosing_system_follows_the_media_query_again", async () => {
    const os = stubMatchMedia(false);
    await mountShell();
    await choose("Dark");
    await choose("System");
    expect(localStorage.getItem("theme")).toBe("system");
    expect(html()).not.toHaveClass("dark");
    os.setDark(true);
    await waitFor(() => expect(html()).toHaveClass("dark"));
    os.setDark(false);
    await waitFor(() => expect(html()).not.toHaveClass("dark"));
  });

  test("ac5_choice_still_applies_when_local_storage_is_blocked", async () => {
    stubMatchMedia(false);
    await mountShell();
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    await choose("Dark");
    expect(html()).toHaveClass("dark");
  });
});
