/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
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

describe("FR-M5 req11 prototype index", () => {
  test("req11_lists_the_prototype_screens_with_a_link_to_the_styleguide", async () => {
    const ui =
      Page.constructor.name === "AsyncFunction"
        ? ((await Page()) as ReactNode)
        : createElement(Page as ComponentType);
    render(ui);
    expect(screen.getByRole("heading", { level: 1, name: "Prototype" })).toBeInTheDocument();
    expect(
      screen.getByText("Clickable screens on sample data. Pick one to review."),
    ).toBeInTheDocument();
    const styleguide = screen.getByRole("link", { name: /Styleguide/ });
    expect(styleguide).toHaveAttribute("href", "/prototype/styleguide");
    expect(screen.getByRole("link", { name: /Not designed yet/ })).toHaveAttribute(
      "href",
      "/prototype/settings",
    );
  });
});
