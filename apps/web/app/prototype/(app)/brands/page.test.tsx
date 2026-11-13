/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
// @ts-ignore module is built by this job
import * as LayoutModule from "../layout";
import { agencyBrands } from "@/mocks/agency-brands";
import { workspaces } from "@/mocks/workspaces";

const nav = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/prototype/brands",
  useRouter: () => ({ push: nav.push, replace: nav.push, prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Comp<P> = (props: P) => unknown;
const Page = PageModule.default as unknown as Comp<object>;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;

async function node<P extends object>(C: Comp<P>, props: P): Promise<ReactNode> {
  if (C.constructor.name === "AsyncFunction") return (await C(props)) as ReactNode;
  return createElement(C as ComponentType<P>, props);
}
const mount = async () => render(await node(Layout, { children: await node(Page, {}) }));

beforeEach(() => {
  nav.push.mockReset();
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
afterEach(cleanup);

const main = () => within(screen.getByRole("main"));

// The Show control lives in the Prototype states pill, outside main. Choosing closes it.
function show(option: string) {
  if (!screen.queryByRole("combobox", { name: /Show/ }))
    fireEvent.click(screen.getByRole("button", { name: "Prototype states" }));
  const trigger = screen.getByRole("combobox", { name: /Show/ });
  if (trigger instanceof HTMLSelectElement) {
    const match = Array.from(trigger.options).find((o) => o.text === option)!;
    fireEvent.change(trigger, { target: { value: match.value } });
  } else {
    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("option", { name: option }));
  }
}

// A link goes where it says; a button must navigate with the router.
function expectGoes(el: HTMLElement, href: string) {
  if (el.getAttribute("href")) return expect(el).toHaveAttribute("href", href);
  fireEvent.click(el);
  expect(nav.push).toHaveBeenCalledWith(href);
}
// The brand name is the card's (or the row's) main link to the profile.
const cardLinks = () =>
  main()
    .getAllByRole("link")
    .filter(
      (a) =>
        /^\/prototype\/brands\/[^/]+\/profile$/.test(a.getAttribute("href") ?? "") &&
        (a.textContent ?? "").trim() !== "",
    );
const cardOf = (name: string) =>
  main().getByRole("link", { name }).closest('[data-slot="card"]') as HTMLElement;
const photosIn = (card: HTMLElement) =>
  Array.from(card.querySelectorAll("img")).filter((i) =>
    decodeURIComponent(i.getAttribute("src") ?? "").includes("/mock/assets/"),
  );

describe("FR-M1 ac3 brand list renders inside the shell", () => {
  test("ac3_brands_has_an_h1_and_the_shell", async () => {
    await mount();
    const h1 = main().getByRole("heading", { level: 1 });
    expect(h1).toHaveTextContent("Brands");
    expect(h1).not.toHaveTextContent(/designed yet/);
    expect(document.querySelector('[data-slot="sidebar-nav"]')).not.toBeNull();
    expect(document.querySelector('[data-slot="tab-bar"]')).not.toBeNull();
  });

  test("ac3_the_current_sidebar_item_is_tinted_and_the_switcher_shows_each_brands_mark", async () => {
    await mount();
    const side = document.querySelector<HTMLElement>('[data-slot="sidebar-nav"]')!;
    const current = within(side).getByRole("link", { name: "Brands" });
    expect(current).toHaveAttribute("aria-current", "page");
    // The rail tints the current item's icon tile and its label.
    expect(current.className).toMatch(/text-sidebar-accent-foreground/);
    expect(current.innerHTML).toMatch(/bg-sidebar-accent/);

    const switcher = screen.getByRole("button", { name: /Switch brand, current:/ });
    // Nori Kitchen has a logo file; the menu shows Fresh Start as a monogram.
    expect(switcher.querySelector('img[src*="nori-kitchen-logo"]')).not.toBeNull();
    fireEvent.keyDown(switcher, { key: "Enter" });
    const menu = await screen.findByRole("menu");
    expect(menu.querySelector('img[src*="pulse-club-logo"]')).not.toBeNull();
    expect(within(menu).getByText("FS")).toBeInTheDocument();
  });
});

describe("FR-M1 ac12 brand list cards", () => {
  test("ac12_one_card_per_fixture_brand_that_leads_to_the_brands_screens", async () => {
    await mount();
    const links = cardLinks();
    expect(links.map((a) => a.textContent?.trim())).toEqual([
      "Nori Kitchen",
      "Pulse Club",
      "Fresh Start",
    ]);
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      "/prototype/brands/nori-kitchen/profile",
      "/prototype/brands/pulse-club/profile",
      "/prototype/brands/fresh-start/profile",
    ]);
    expect(main().getAllByText("3 brands").length).toBeGreaterThanOrEqual(1);
    expect(main().getByRole("textbox", { name: "Search brands" })).toBeInTheDocument();
    expect(main().getByRole("tab", { name: "Wall" })).toHaveAttribute("aria-selected", "true");
    expect(main().getByRole("tab", { name: "List" })).toBeInTheDocument();
  });

  test("ac12_cards_lead_with_a_photo_strip_and_fall_back_to_no_photos_yet", async () => {
    await mount();
    const nori = photosIn(cardOf("Nori Kitchen"));
    expect(nori).toHaveLength(3);
    expect(nori.every((i) => i.getAttribute("alt") === "")).toBe(true);
    // The photo whose rights are unconfirmed (the sake shelf) is on the sheet, never on a card.
    expect(nori.some((i) => decodeURIComponent(i.src).includes("sake-shelf"))).toBe(false);
    expect(photosIn(cardOf("Pulse Club"))).toHaveLength(2);
    const fresh = cardOf("Fresh Start");
    expect(photosIn(fresh)).toHaveLength(0);
    expect(within(fresh).getByRole("link", { name: "Add photos" })).toHaveAttribute(
      "href",
      "/prototype/brands/fresh-start/assets",
    );
  });

  test("ac12_cards_show_next_post_needs_review_and_health_as_three_plain_rows", async () => {
    await mount();
    expect(main().getByRole("link", { name: /Next post Sat 24 Oct, 18:30/ })).toBeInTheDocument();
    expect(main().getByRole("link", { name: /Next post Fri 23 Oct, 21:00/ })).toBeInTheDocument();
    // The platform is an icon with a hidden label, so it reads "on Instagram".
    expect(
      main().getByRole("link", { name: /Next post Sat 24 Oct, 18:30.*Instagram/ }),
    ).toBeVisible();
    expect(main().getByText("Nothing planned yet")).toBeInTheDocument();
    expect(main().getByRole("link", { name: "2 to review" })).toHaveAttribute(
      "href",
      "/prototype/review",
    );
    expect(main().getByRole("link", { name: "1 to review" })).toBeInTheDocument();
    expect(main().getByText("Nothing to review")).toBeInTheDocument();
    expect(cardOf("Nori Kitchen")).toHaveTextContent(/Connected\s*Instagram, Facebook/);
    expect(main().getByText("Token expiring")).toBeInTheDocument();
    expect(main().getByText("No accounts")).toBeInTheDocument();
    expect(cardOf("Nori Kitchen")).toHaveTextContent("Restaurant");
    expect(cardOf("Nori Kitchen")).toHaveTextContent("Sato Hospitality");
    expect(screen.getByRole("main").textContent).not.toContain("·");
  });

  test("ac12_only_what_needs_you_is_blue_on_a_row", async () => {
    await mount();
    for (const name of ["Reconnect LinkedIn", "Plan posts", "Connect accounts", "2 to review"]) {
      expect(main().getByRole("link", { name }).className, name).toMatch(/text-link/);
    }
    for (const name of [/Next post Sat 24 Oct/, "Nori Kitchen"]) {
      expect(main().getByRole("link", { name }).className, String(name)).not.toMatch(/text-link/);
    }
  });

  test("ac12_exits_to_later_screens_link_to_their_routes", async () => {
    await mount();
    expect(main().getByRole("link", { name: "Reconnect LinkedIn" })).toHaveAttribute(
      "href",
      "/prototype/settings/social-accounts?brand=pulse-club",
    );
    expect(main().getByRole("link", { name: "Connect accounts" })).toHaveAttribute(
      "href",
      "/prototype/settings/social-accounts?brand=fresh-start",
    );
    expect(main().getByRole("link", { name: "Plan posts" })).toHaveAttribute(
      "href",
      "/prototype/brands/fresh-start/strategy",
    );
    expect(main().getByRole("link", { name: /Next post Sat 24 Oct/ })).toHaveAttribute(
      "href",
      "/prototype/brands/nori-kitchen/calendar",
    );
  });

  test("ac12_add_brand_starts_onboarding", async () => {
    await mount();
    const add = main().getByRole("link", { name: "Add brand" });
    expectGoes(add, "/prototype/onboarding");
  });
});

describe("FR-M1 ac12 brand list states", () => {
  test("ac12_empty_state_is_one_line_and_one_button_into_onboarding", async () => {
    await mount();
    show("No brands");
    expect(await main().findByText("Add a brand to start planning posts.")).toBeInTheDocument();
    expectGoes(main().getByRole("link", { name: "Add your first brand" }), "/prototype/onboarding");
    expect(cardLinks()).toHaveLength(0);
    expect(main().queryByRole("textbox", { name: "Search brands" })).toBeNull();
    expect(main().queryByRole("tab", { name: "List" })).toBeNull();
    // One action: the header's Add brand is hidden.
    expect(main().queryByRole("link", { name: "Add brand" })).toBeNull();
    expect(main().queryByRole("button", { name: "Add brand" })).toBeNull();
  });

  test("ac12_forty_brands_open_as_a_list_grouped_by_workspace_with_monograms", async () => {
    await mount();
    show("40 brands");
    await waitFor(() => expect(cardLinks()).toHaveLength(40));
    expect(main().getByRole("tab", { name: "List" })).toHaveAttribute("aria-selected", "true");
    // No pager: every row is on the page.
    expect(main().queryByRole("button", { name: "Next" })).toBeNull();
    expect(main().queryByRole("button", { name: "Previous" })).toBeNull();
    for (const ws of workspaces) {
      const n = agencyBrands.filter((b) => b.workspaceId === ws.id).length;
      expect(main().getByRole("heading", { level: 2, name: ws.name }), ws.name).toBeInTheDocument();
      expect(
        main().getAllByText(new RegExp(`^${n} brands?$`)).length,
        ws.name,
      ).toBeGreaterThanOrEqual(1);
    }
    // Brands without a logo file show two initials.
    expect(main().getAllByText("HC").length).toBeGreaterThanOrEqual(1);
    expect(main().getAllByText("KB").length).toBeGreaterThanOrEqual(1);
    expect(main().getAllByText("Token expiring").length).toBeGreaterThanOrEqual(1);
  });

  test("ac12_search_narrows_across_all_forty_and_hides_empty_workspace_groups", async () => {
    await mount();
    show("40 brands");
    await waitFor(() => expect(cardLinks()).toHaveLength(40));
    const search = main().getByRole("textbox", { name: "Search brands" });
    fireEvent.change(search, { target: { value: "Nori" } });
    await waitFor(() => expect(cardLinks()).toHaveLength(1));
    expect(cardLinks()[0]).toHaveTextContent("Nori Kitchen");
    expect(main().queryByRole("heading", { level: 2, name: "Night Owl Group" })).toBeNull();
    fireEvent.change(search, { target: { value: "zzzz" } });
    expect(await main().findByText('No brands match "zzzz".')).toBeInTheDocument();
    fireEvent.click(main().getByRole("button", { name: "Clear search" }));
    await waitFor(() => expect(cardLinks()).toHaveLength(40));
  });

  test("ac12_the_grid_and_list_views_can_be_switched_at_any_count", async () => {
    await mount();
    fireEvent.mouseDown(main().getByRole("tab", { name: "List" }));
    expect(
      await main().findByRole("heading", { level: 2, name: "Sato Hospitality" }),
    ).toBeVisible();
    expect(cardLinks()).toHaveLength(3);
    fireEvent.mouseDown(main().getByRole("tab", { name: "Wall" }));
    await waitFor(() =>
      expect(main().queryByRole("heading", { level: 2, name: "Sato Hospitality" })).toBeNull(),
    );
    expect(cardLinks()).toHaveLength(3);
  });

  test("ac12_slash_focuses_the_search_field", async () => {
    await mount();
    fireEvent.keyDown(document.body, { key: "/" });
    await waitFor(() =>
      expect(main().getByRole("textbox", { name: "Search brands" })).toHaveFocus(),
    );
  });

  test("ac12_choosing_a_state_moves_focus_to_the_h1", async () => {
    await mount();
    show("40 brands");
    await waitFor(() => expect(main().getByRole("heading", { level: 1 })).toHaveFocus());
  });

  test("ac12_loading_is_busy_and_load_error_offers_try_again", async () => {
    await mount();
    show("Loading");
    await waitFor(() => expect(document.querySelector('[aria-busy="true"]')).not.toBeNull());
    expect(cardLinks()).toHaveLength(0);
    show("Load error");
    expect(await main().findByText("Couldn't load your brands")).toBeInTheDocument();
    expect(main().getByText("Check your connection and try again.")).toBeInTheDocument();
    fireEvent.click(main().getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(cardLinks()).toHaveLength(3));
  });
});

describe("FR-M5 ac3 the pill is the screen's last tab stop inside main", () => {
  test("ac3_prototype_states_is_the_last_focusable_element_in_main", async () => {
    await mount();
    const els = Array.from(
      screen
        .getByRole("main")
        .querySelectorAll<HTMLElement>("a[href], button:not([disabled]), input, select, textarea"),
    );
    expect(els[els.length - 1]).toBe(screen.getByRole("button", { name: "Prototype states" }));
    expect(screen.queryByRole("complementary", { name: "Prototype states" })).toBeNull();
  });
});

describe("NFR-U3 ac18 brand list copy", () => {
  test("ac18_no_exclamation_marks", async () => {
    await mount();
    expect(screen.getByRole("main").textContent).not.toContain("!");
  });
});
