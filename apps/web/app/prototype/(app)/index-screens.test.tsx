/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/prototype",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

const Page = PageModule.default as unknown as () => unknown;
afterEach(cleanup);

const CARDS: [RegExp, string][] = [
  [/Styleguide/, "/prototype/styleguide"],
  [/Not designed yet/, "/prototype/help"],
  [/Auth/, "/prototype/auth"],
  [/Onboarding/, "/prototype/onboarding"],
  [/^Brands/, "/prototype/brands"],
  [/Brand profile/, "/prototype/brands/nori-kitchen/profile"],
  [/Assets/, "/prototype/brands/nori-kitchen/assets"],
  [/Strategy/, "/prototype/brands/nori-kitchen/strategy"],
  [/Photo request page/, "/prototype/p/nori-kitchen-photos"],
  [/^Review/, "/prototype/review"],
  [/^Calendar/, "/prototype/brands/nori-kitchen/calendar"],
  [/^Post detail/, "/prototype/posts/post-nori-lunch"],
  [/^Failed post/, "/prototype/posts/post-nori-gyoza"],
  [/^Video preview/, "/prototype/posts/post-nori-lanterns/video"],
  [/^Approval email/, "/prototype/email/digest"],
  [/^Approval landing/, "/prototype/a/nori-fri-approve"],
  [/^Analytics/, "/prototype/brands/nori-kitchen/analytics"],
  [/^Learnings/, "/prototype/brands/nori-kitchen/learnings"],
  [/^Campaign plan/, "/prototype/brands/nori-kitchen/campaigns"],
  [/^Settings/, "/prototype/settings"],
];

describe("FR-M5 ac21 prototype index lists the screens", () => {
  test("ac21_lists_the_seven_new_screens_plus_the_two_existing_each_linking_to_its_route", async () => {
    const ui =
      Page.constructor.name === "AsyncFunction"
        ? ((await Page()) as ReactNode)
        : createElement(Page as ComponentType);
    render(ui);
    const main = within(document.body);
    const links = main
      .getAllByRole("link")
      .filter((a) => a.getAttribute("href")?.startsWith("/prototype/"));
    for (const [name, href] of CARDS) {
      const link = links.find((a) => name.test(a.textContent ?? ""));
      expect(link, String(name)).toBeDefined();
      expect(link).toHaveAttribute("href", href);
    }
    // Styleguide and Not designed yet stay first, the new cards follow in order.
    const order = CARDS.map(([, href]) => links.findIndex((a) => a.getAttribute("href") === href));
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    expect(screen.getByRole("heading", { level: 1, name: "Prototype" })).toBeInTheDocument();
  });

  test("ac21_card_descriptions_are_from_the_design", async () => {
    render(createElement(Page as ComponentType));
    for (const text of [
      "Sign in, sign up and invite accept.",
      "From a website to a first 4-week plan.",
      "Every brand with its next post and account health.",
      "Nori Kitchen's profile, evidence and versions.",
      "Nori Kitchen's photos, uploads and photo requests.",
      "Goal, platforms, cadence and pillars.",
      "What the owner sees on their phone.",
    ]) {
      expect(screen.getByText(text), text).toBeInTheDocument();
    }
  });

  test("ac21_cards_are_grouped_under_system_onboarding_and_brands_and_journeys", async () => {
    render(createElement(Page as ComponentType));
    const h2 = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(h2).toEqual([
      "System",
      "Onboarding and brands",
      "Plan and approve",
      "Results",
      "Settings",
      "Journeys",
    ]);
  });

  test("ac21_journeys_j1_to_j7_are_an_ordered_list_of_links_to_their_start_routes", async () => {
    render(createElement(Page as ComponentType));
    expect(screen.getByRole("heading", { level: 2, name: "Journeys" })).toBeInTheDocument();
    const list = document.querySelector("ol")!;
    expect(list).not.toBeNull();
    const items = Array.from(list.querySelectorAll(":scope > li"));
    expect(items).toHaveLength(7);
    [
      /sign up/i,
      /no website/i,
      /fail/i,
      /return/i,
      /add a brand/i,
      /photo request/i,
      /invite/i,
    ].forEach((name, i) => {
      expect(items[i].textContent, `J${i + 1}`).toMatch(name);
      const link = within(items[i] as HTMLElement).getByRole("link");
      expect(link.getAttribute("href"), `J${i + 1}`).toMatch(/^\/prototype\//);
    });
    expect(document.body.textContent).not.toContain("·");
  });
});
