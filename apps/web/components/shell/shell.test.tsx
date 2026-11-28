/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as LayoutModule from "@/app/prototype/(app)/layout";

const nav = vi.hoisted(() => ({ pathname: "/prototype", push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
  useRouter: () => ({
    push: nav.push,
    replace: nav.push,
    prefetch: vi.fn(),
    back: vi.fn(),
    refresh: vi.fn(),
  }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Comp<P> = (props: P) => unknown;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;

async function node<P extends object>(C: Comp<P>, props: P): Promise<ReactNode> {
  if (C.constructor.name === "AsyncFunction") return (await C(props)) as ReactNode;
  return createElement(C as ComponentType<P>, props);
}

async function mountShell(pathname: string) {
  nav.pathname = pathname;
  const ui = await node(Layout, { children: createElement("p", null, "page body") });
  return render(ui);
}

beforeEach(() => {
  nav.push.mockReset();
  localStorage.clear();
  window.matchMedia = ((q: string) => ({
    matches: false,
    media: q,
    onchange: null,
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
afterEach(cleanup);

const open = (el: Element) => fireEvent.keyDown(el, { key: "Enter" });
const sidebar = () => document.querySelector<HTMLElement>('[data-slot="sidebar-nav"]')!;
const tabBar = () => document.querySelector<HTMLElement>('[data-slot="tab-bar"]')!;
const hrefOf = (root: HTMLElement, name: string) =>
  within(root).getByRole("link", { name }).getAttribute("href");
const switcher = () => screen.getByRole("button", { name: /Switch brand, current:/ });

describe("FR-M3 ac7 shell landmarks and skip link", () => {
  test("ac7_shell_has_header_nav_main_and_skip_to_content_first", async () => {
    await mountShell("/prototype");
    expect(screen.getByRole("banner")).toBeInTheDocument();
    expect(screen.getByRole("main")).toBeInTheDocument();
    expect(screen.getAllByRole("navigation").length).toBeGreaterThanOrEqual(1);
    expect(sidebar()).toBeInTheDocument();
    expect(tabBar()).toBeInTheDocument();
    const first = screen.getAllByRole("link")[0];
    expect(first).toHaveTextContent("Skip to content");
    expect(first).toHaveAttribute("href", "#main");
    expect(screen.getByRole("main")).toHaveAttribute("id", "main");
    expect(screen.getByRole("main")).toHaveAttribute("tabindex", "-1");
  });

  test("ac7_shell_children_render_inside_main", async () => {
    await mountShell("/prototype");
    expect(within(screen.getByRole("main")).getByText("page body")).toBeInTheDocument();
  });
});

describe("FR-M3 ac8 destinations and current page", () => {
  test("ac8_sidebar_links_point_at_the_section_8_routes", async () => {
    await mountShell("/prototype/styleguide");
    const side = sidebar();
    expect(hrefOf(side, "Review")).toBe("/prototype/review");
    expect(hrefOf(side, "Calendar")).toBe("/prototype/brands/nori-kitchen/calendar");
    expect(hrefOf(side, "Assets")).toBe("/prototype/brands/nori-kitchen/assets");
    expect(hrefOf(side, "Analytics")).toBe("/prototype/brands/nori-kitchen/analytics");
    expect(hrefOf(side, "Brands")).toBe("/prototype/brands");
    expect(hrefOf(side, "Settings")).toBe("/prototype/settings");
  });

  test("ac8_phone_nav_has_the_four_main_links_and_a_more_button", async () => {
    await mountShell("/prototype/styleguide");
    const bar = tabBar();
    expect(hrefOf(bar, "Review")).toBe("/prototype/review");
    expect(hrefOf(bar, "Calendar")).toBe("/prototype/brands/nori-kitchen/calendar");
    expect(hrefOf(bar, "Assets")).toBe("/prototype/brands/nori-kitchen/assets");
    expect(hrefOf(bar, "Analytics")).toBe("/prototype/brands/nori-kitchen/analytics");
    expect(within(bar).getByRole("button", { name: "More" })).toBeInTheDocument();
  });

  test("ac8_more_sheet_lists_brands_and_settings", async () => {
    await mountShell("/prototype/styleguide");
    fireEvent.click(within(tabBar()).getByRole("button", { name: "More" }));
    const sheet = await screen.findByRole("dialog", { name: "More" });
    expect(within(sheet).getByRole("link", { name: "Brands" })).toHaveAttribute(
      "href",
      "/prototype/brands",
    );
    expect(within(sheet).getByRole("link", { name: "Settings" })).toHaveAttribute(
      "href",
      "/prototype/settings",
    );
  });

  test("ac8_current_destination_has_aria_current_page", async () => {
    await mountShell("/prototype/brands/nori-kitchen/calendar");
    for (const root of [sidebar(), tabBar()]) {
      expect(within(root).getByRole("link", { name: "Calendar" })).toHaveAttribute(
        "aria-current",
        "page",
      );
      expect(within(root).getByRole("link", { name: "Review" })).not.toHaveAttribute(
        "aria-current",
      );
      expect(within(root).getByRole("link", { name: "Assets" })).not.toHaveAttribute(
        "aria-current",
      );
    }
    expect(within(sidebar()).getByRole("link", { name: "Brands" })).not.toHaveAttribute(
      "aria-current",
    );
  });

  test("ac8_brands_and_settings_become_current_on_their_routes", async () => {
    await mountShell("/prototype/brands");
    expect(within(sidebar()).getByRole("link", { name: "Brands" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(sidebar()).getByRole("link", { name: "Calendar" })).not.toHaveAttribute(
      "aria-current",
    );
    cleanup();
    await mountShell("/prototype/settings");
    expect(within(sidebar()).getByRole("link", { name: "Settings" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  test("ac8_nothing_is_current_on_prototype_and_styleguide", async () => {
    for (const path of ["/prototype", "/prototype/styleguide"]) {
      await mountShell(path);
      expect(sidebar().querySelector('[aria-current="page"]')).toBeNull();
      expect(tabBar().querySelector('[aria-current="page"]')).toBeNull();
      cleanup();
    }
  });

  test("ac8_account_menu_shows_user_settings_and_sign_out", async () => {
    await mountShell("/prototype");
    open(screen.getByRole("button", { name: "Account" }));
    const menu = await screen.findByRole("menu");
    expect(within(menu).getByText("Maya Sato")).toBeInTheDocument();
    expect(within(menu).getByText("maya@example.com")).toBeInTheDocument();
    expect(within(menu).getByRole("menuitem", { name: /Settings/ })).toBeInTheDocument();
    expect(within(menu).getByRole("menuitem", { name: /Sign out/ })).toBeInTheDocument();
  });
});

describe("FR-M3 ac9 brand switcher", () => {
  test("ac9_switcher_lists_brands_grouped_under_workspace_names", async () => {
    await mountShell("/prototype/styleguide");
    expect(switcher()).toHaveAccessibleName(/Nori Kitchen/);
    open(switcher());
    const menu = await screen.findByRole("menu");
    const text = menu.textContent ?? "";
    const order = ["Sato Hospitality", "Nori Kitchen", "Night Owl Group", "Pulse Club"].map((s) =>
      text.indexOf(s),
    );
    expect(order.every((i) => i >= 0)).toBe(true);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    expect(text.lastIndexOf("Fresh Start")).toBeGreaterThan(order[3]);
    const items = within(menu).getAllByRole("menuitemradio");
    expect(items.map((i) => i.textContent?.trim())).toEqual([
      "Nori Kitchen",
      "Pulse Club",
      "Fresh Start",
    ]);
    expect(within(menu).getByRole("menuitemradio", { name: "Nori Kitchen" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
  });

  test("ac9_choosing_pulse_club_updates_calendar_link", async () => {
    await mountShell("/prototype/styleguide");
    open(switcher());
    fireEvent.click(await screen.findByRole("menuitemradio", { name: "Pulse Club" }));
    await waitFor(() => expect(switcher()).toHaveAccessibleName(/Pulse Club/));
    expect(screen.queryByRole("menu")).toBeNull();
    for (const root of [sidebar(), tabBar()]) {
      expect(hrefOf(root, "Calendar")).toBe("/prototype/brands/pulse-club/calendar");
      expect(hrefOf(root, "Assets")).toBe("/prototype/brands/pulse-club/assets");
      expect(hrefOf(root, "Analytics")).toBe("/prototype/brands/pulse-club/analytics");
    }
    expect(nav.push).not.toHaveBeenCalled();
  });

  test("ac9_brand_in_the_url_is_the_current_brand", async () => {
    await mountShell("/prototype/brands/pulse-club/assets");
    expect(switcher()).toHaveAccessibleName(/Pulse Club/);
    expect(hrefOf(sidebar(), "Calendar")).toBe("/prototype/brands/pulse-club/calendar");
    cleanup();
    await mountShell("/prototype/brands/xyz/calendar");
    expect(switcher()).toHaveAccessibleName(/Nori Kitchen/);
  });

  test("ac9_choosing_a_brand_on_a_brand_route_goes_to_the_same_section", async () => {
    await mountShell("/prototype/brands/pulse-club/calendar");
    open(switcher());
    fireEvent.click(await screen.findByRole("menuitemradio", { name: "Nori Kitchen" }));
    expect(nav.push).toHaveBeenCalledWith("/prototype/brands/nori-kitchen/calendar");
  });

  test("ac9_switcher_opens_moves_and_chooses_with_the_keyboard_alone", async () => {
    await mountShell("/prototype/styleguide");
    open(switcher());
    await screen.findByRole("menu");
    for (let i = 0; i < 6; i++) {
      if (document.activeElement?.textContent?.trim() === "Pulse Club") break;
      const before = document.activeElement;
      fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" });
      // Radix moves roving focus in a timeout.
      await waitFor(() => expect(document.activeElement).not.toBe(before));
    }
    expect(document.activeElement).toHaveTextContent("Pulse Club");
    fireEvent.keyDown(document.activeElement!, { key: "Enter" });
    await waitFor(() => expect(switcher()).toHaveAccessibleName(/Pulse Club/));
    expect(screen.queryByRole("menu")).toBeNull();
  });

  test("ac9_arrow_down_opens_and_escape_closes_returning_focus_to_the_trigger", async () => {
    await mountShell("/prototype/styleguide");
    fireEvent.keyDown(switcher(), { key: "ArrowDown" });
    await screen.findByRole("menu");
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
    await waitFor(() => expect(switcher()).toHaveFocus());
  });
});

describe("FR-M5 shell with API data", () => {
  const mountReal = async (props: Record<string, unknown>, pathname = "/brands") => {
    nav.pathname = pathname;
    // @ts-ignore module is built by this job
    const { AppShell } = (await import("@/components/shell/app-shell")) as {
      AppShell: ComponentType<Record<string, unknown>>;
    };
    return render(
      createElement(
        AppShell,
        {
          user: { email: "ada@example.com", role: "owner" },
          workspaces: [{ id: "w1", name: "Ada workspace" }],
          brands: [],
          basePath: "",
          ...props,
        },
        createElement("p", null, "page body"),
      ),
    );
  };

  test("ac11_zero_brands_hides_switcher_and_points_brand_scoped_links_at_brands", async () => {
    await mountReal({});
    expect(screen.queryByRole("button", { name: /Switch brand/ })).toBeNull();
    for (const name of ["Calendar", "Assets", "Analytics"]) {
      expect(hrefOf(sidebar(), name)).toBe("/brands");
    }
    expect(hrefOf(sidebar(), "Review")).toBe("/review");
    expect(hrefOf(sidebar(), "Settings")).toBe("/settings");
  });

  test("ac11_user_without_a_name_shows_only_the_email_and_email_initial", async () => {
    await mountReal({});
    const trigger = screen.getByRole("button", { name: "Account" });
    expect(trigger).toHaveTextContent("A");
    open(trigger);
    const menu = await screen.findByRole("menu");
    expect(within(menu).getByText("ada@example.com")).toBeInTheDocument();
    expect(menu).not.toHaveTextContent(/undefined/);
  });

  test("ac12_sign_out_item_calls_on_sign_out", async () => {
    const onSignOut = vi.fn();
    await mountReal({ onSignOut });
    open(screen.getByRole("button", { name: "Account" }));
    const menu = await screen.findByRole("menu");
    fireEvent.click(within(menu).getByRole("menuitem", { name: /Sign out/ }));
    expect(onSignOut).toHaveBeenCalledTimes(1);
  });

  test("ac12_without_on_sign_out_sign_out_is_a_link_to_the_prototype_auth", async () => {
    await mountShell("/prototype");
    open(screen.getByRole("button", { name: "Account" }));
    const menu = await screen.findByRole("menu");
    expect(within(menu).getByRole("menuitem", { name: /Sign out/ })).toHaveAttribute(
      "href",
      "/prototype/auth",
    );
  });
});

describe("FR-M1 shell current brand", () => {
  type Seen = { brand?: { id: string }; loading: boolean };
  const A = { id: "a1", workspaceId: "w1", name: "Nori Kitchen", vertical: "restaurant" };
  const B = { id: "b1", workspaceId: "w1", name: "Pulse Club", vertical: "nightlife" };
  const props = {
    user: { email: "ada@example.com", role: "owner" },
    workspaces: [{ id: "w1", name: "Ada workspace" }],
    basePath: "",
  };
  const seen: { now?: Seen } = {};

  async function mountSeen(pathname: string, extra: Record<string, unknown>) {
    nav.pathname = pathname;
    const mod = (await import("@/components/shell/app-shell")) as unknown as {
      AppShell: ComponentType<Record<string, unknown>>;
      useShellBrand: () => Seen;
    };
    const Probe = () => {
      seen.now = mod.useShellBrand();
      return null;
    };
    const tree = (path: string, more: Record<string, unknown>) => {
      nav.pathname = path;
      return createElement(mod.AppShell, { ...props, ...more }, createElement(Probe));
    };
    const view = render(tree(pathname, extra));
    return { view, tree };
  }

  test("ac12_the_shell_brand_is_the_first_and_the_loading_flag_follows_the_prop", async () => {
    await mountSeen("/settings", { brands: [A, B] });
    expect(seen.now).toEqual({ brand: expect.objectContaining({ id: "a1" }), loading: false });
    cleanup();
    await mountSeen("/settings", { brands: [], brandsLoading: true });
    expect(seen.now).toEqual({ brand: undefined, loading: true });
  });

  test("ac12_a_listed_brand_in_the_url_is_remembered_after_leaving_its_routes", async () => {
    const { view, tree } = await mountSeen("/brands/b1/calendar", { brands: [A, B] });
    expect(seen.now?.brand?.id).toBe("b1");
    view.rerender(tree("/settings", { brands: [A, B] }));
    expect(seen.now?.brand?.id).toBe("b1");
  });

  test("ac12_an_unlisted_brand_in_the_url_is_not_remembered", async () => {
    const { view, tree } = await mountSeen("/brands/zzz/calendar", { brands: [A, B] });
    view.rerender(tree("/settings", { brands: [A, B] }));
    expect(seen.now?.brand?.id).toBe("a1");
  });
});
