/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
// @ts-ignore module is built by this job
import * as LayoutModule from "../layout";

const nav = vi.hoisted(() => ({ pathname: "/prototype/review" }));
vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Comp<P> = (props: P) => unknown;
type SlugProps = { params: Promise<{ slug: string[] }> };
const Page = PageModule.default as unknown as Comp<SlugProps>;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;

async function node<P extends object>(C: Comp<P>, props: P): Promise<ReactNode> {
  if (C.constructor.name === "AsyncFunction") return (await C(props)) as ReactNode;
  return createElement(C as ComponentType<P>, props);
}

const slugProps = (...slug: string[]): SlugProps => ({ params: Promise.resolve({ slug }) });

beforeEach(() => {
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
});
afterEach(cleanup);

describe("FR-M5 ac13 not designed yet", () => {
  for (const path of ["review", "settings", "brands/nori-kitchen/calendar", "anything/at/all"]) {
    test(`ac13_${path.replaceAll("/", "_").replaceAll("-", "_")}_shows_one_line_and_a_button_back`, async () => {
      nav.pathname = `/prototype/${path}`;
      const page = await node(Page, slugProps(...path.split("/")));
      render(await node(Layout, { children: page }));
      const main = screen.getByRole("main");
      expect(
        within(main).getByRole("heading", { name: /This screen isn.t designed yet/ }),
      ).toBeInTheDocument();
      const back = within(main).getByRole("link", { name: "Back to prototype" });
      expect(back).toHaveAttribute("href", "/prototype");
    });
  }

  test("ac13_copy_has_no_exclamation_marks", async () => {
    nav.pathname = "/prototype/review";
    render(await node(Page, slugProps("review")));
    expect(document.body.textContent).not.toContain("!");
  });
});
