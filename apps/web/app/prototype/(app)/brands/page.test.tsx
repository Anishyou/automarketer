/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
// @ts-ignore module is built by this job
import * as LayoutModule from "../layout";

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

// Works for a Radix Select and for a native select.
function choose(name: RegExp | string, option: RegExp | string) {
  const trigger = main().getByRole("combobox", { name });
  if (trigger instanceof HTMLSelectElement) {
    const match = Array.from(trigger.options).find((o) =>
      typeof option === "string" ? o.text === option : option.test(o.text),
    )!;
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
const cardLinks = () =>
  main()
    .getAllByRole("link")
    .filter((a) => /^\/prototype\/brands\/[^/]+\/profile$/.test(a.getAttribute("href") ?? ""));

describe("FR-M1 ac3 brand list renders inside the shell", () => {
  test("ac3_brands_has_an_h1_and_the_shell", async () => {
    await mount();
    const h1 = main().getByRole("heading", { level: 1 });
    expect(h1).toHaveTextContent("Brands");
    expect(h1).not.toHaveTextContent(/designed yet/);
    expect(document.querySelector('[data-slot="sidebar-nav"]')).not.toBeNull();
    expect(document.querySelector('[data-slot="tab-bar"]')).not.toBeNull();
  });
});

describe("FR-M1 ac12 brand list cards", () => {
  test("ac12_one_card_per_fixture_brand_that_leads_to_the_brands_screens", async () => {
    await mount();
    const links = cardLinks();
    expect(links.map((a) => a.textContent)).toEqual(["Nori Kitchen", "Pulse Club", "Fresh Start"]);
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      "/prototype/brands/nori-kitchen/profile",
      "/prototype/brands/pulse-club/profile",
      "/prototype/brands/fresh-start/profile",
    ]);
    expect(main().getAllByText("3 brands").length).toBeGreaterThanOrEqual(1);
  });

  test("ac12_cards_show_next_post_needs_review_and_health", async () => {
    await mount();
    expect(main().getByText(/Next post Thu 24 Oct, 18:30 · Instagram/)).toBeInTheDocument();
    expect(main().getByText(/Next post Fri 23 Oct, 21:00 · LinkedIn/)).toBeInTheDocument();
    expect(main().getByText("Nothing planned yet")).toBeInTheDocument();
    expect(main().getByRole("link", { name: "2 to review" })).toHaveAttribute(
      "href",
      "/prototype/review",
    );
    expect(main().getByRole("link", { name: "1 to review" })).toBeInTheDocument();
    expect(main().getByText("Nothing to review")).toBeInTheDocument();
    expect(main().getByText("Connected")).toBeInTheDocument();
    expect(main().getByText("Token expiring")).toBeInTheDocument();
    expect(main().getByText("No accounts")).toBeInTheDocument();
  });

  test("ac12_exits_to_later_screens_link_to_their_routes", async () => {
    await mount();
    expect(main().getByRole("link", { name: "Reconnect LinkedIn" })).toHaveAttribute(
      "href",
      "/prototype/settings/social-accounts",
    );
    expect(main().getByRole("link", { name: "Connect accounts" })).toHaveAttribute(
      "href",
      "/prototype/settings/social-accounts",
    );
    expect(main().getByRole("link", { name: "Plan posts" })).toHaveAttribute(
      "href",
      "/prototype/brands/fresh-start/strategy",
    );
    expect(main().getByRole("link", { name: /Next post Thu 24 Oct/ })).toHaveAttribute(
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
    choose(/Show/, "No brands");
    expect(await main().findByText("Add a brand to start planning posts.")).toBeInTheDocument();
    expectGoes(main().getByRole("link", { name: "Add your first brand" }), "/prototype/onboarding");
    expect(cardLinks()).toHaveLength(0);
    expect(main().queryByRole("searchbox")).toBeNull();
    expect(main().queryByRole("textbox", { name: "Search brands" })).toBeNull();
    expect(main().queryByRole("link", { name: "Add brand" })).toBeNull();
  });

  test("ac12_forty_brands_show_24_a_page_search_across_all_and_a_next_page", async () => {
    await mount();
    choose(/Show/, "40 brands");
    await waitFor(() => expect(cardLinks()).toHaveLength(24));
    expect(main().getAllByText("40 brands").length).toBeGreaterThanOrEqual(2); // select value and caption
    expect(main().getByText(/1.24 of 40/)).toBeInTheDocument();
    fireEvent.click(main().getByRole("button", { name: "Next" }));
    await waitFor(() => expect(cardLinks()).toHaveLength(16));
    expect(main().getByText(/25.40 of 40/)).toBeInTheDocument();
    fireEvent.click(main().getByRole("button", { name: "Previous" }));
    await waitFor(() => expect(cardLinks()).toHaveLength(24));

    const search = main().getByRole("textbox", { name: "Search brands" });
    fireEvent.change(search, { target: { value: "Nori" } });
    await waitFor(() => expect(cardLinks().length).toBeLessThan(24));
    expect(cardLinks().map((a) => a.textContent)).toContain("Nori Kitchen");
    fireEvent.change(search, { target: { value: "zzzz" } });
    expect(await main().findByText('No brands match "zzzz".')).toBeInTheDocument();
    fireEvent.click(main().getByRole("button", { name: "Clear search" }));
    await waitFor(() => expect(cardLinks()).toHaveLength(24));
  });

  test("ac12_loading_is_busy_and_load_error_offers_try_again", async () => {
    await mount();
    choose(/Show/, "Loading");
    await waitFor(() => expect(document.querySelector('[aria-busy="true"]')).not.toBeNull());
    expect(cardLinks()).toHaveLength(0);
    choose(/Show/, "Load error");
    expect(await main().findByText("Couldn't load your brands")).toBeInTheDocument();
    expect(main().getByText("Check your connection and try again.")).toBeInTheDocument();
    fireEvent.click(main().getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(cardLinks()).toHaveLength(3));
  });
});

describe("NFR-U3 ac18 brand list copy", () => {
  test("ac18_no_exclamation_marks", async () => {
    await mount();
    expect(screen.getByRole("main").textContent).not.toContain("!");
  });
});
