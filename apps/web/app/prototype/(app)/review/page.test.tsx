import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import * as PageModule from "./page";
import * as LayoutModule from "../layout";
import { brands } from "@/mocks/brands";
import { reviewPosts } from "@/mocks/review";

vi.mock("next/navigation", () => ({
  usePathname: () => "/prototype/review",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Comp<P> = (props: P) => unknown;
const Page = PageModule.default as unknown as Comp<object>;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;
const node = <P extends object>(C: Comp<P>, props: P) =>
  createElement(C as ComponentType<P>, props) as ReactNode;
const mount = () => render(node(Layout, { children: node(Page, {}) }));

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
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.scrollIntoView ??= () => {};
});
afterEach(cleanup);

const main = () => within(screen.getByRole("main"));
const post = () => main().getByRole("article");
const queue = () => within(main().getByRole("list", { name: "Queue" }));
const action = (name: string) =>
  within(post()).getByRole("button", { name: new RegExp(`^${name}`) });

describe("FR-E review queue", () => {
  test("review_queue_matches_each_brands_needs_review_count", () => {
    for (const b of brands) {
      expect(
        reviewPosts.filter((p) => p.brandId === b.id),
        b.id,
      ).toHaveLength(b.needsReview);
    }
    mount();
    expect(main().getByRole("heading", { level: 1, name: "Review" })).toBeInTheDocument();
    expect(main().getByText("3 posts waiting for you")).toBeInTheDocument();
    expect(queue().getAllByRole("button")).toHaveLength(3);
  });

  test("review_card_shows_photo_caption_when_where_and_why", () => {
    mount();
    const card = within(post());
    expect(card.getByRole("img", { name: /tonkotsu ramen/ })).toHaveAttribute(
      "src",
      "/mock/assets/tonkotsu-ramen.jpg",
    );
    expect(card.getByText(/The broth has been going since Thursday/)).toBeInTheDocument();
    expect(card.getByText("Fri 23 Oct, 18:00")).toBeInTheDocument();
    expect(card.getByText("Instagram")).toBeInTheDocument();
    expect(card.getByText("Facebook")).toBeInTheDocument();
    expect(card.getByText(/reach 31% more people/)).toBeInTheDocument();
  });

  test("review_approve_marks_the_post_toasts_with_undo_and_moves_on", () => {
    mount();
    fireEvent.click(action("Approve"));
    expect(screen.getAllByText("Approved").length).toBeGreaterThan(0);
    expect(main().getByText("2 posts waiting for you")).toBeInTheDocument();
    expect(within(post()).getByText(/Salmon nigiri, cut to order/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(main().getByText("3 posts waiting for you")).toBeInTheDocument();
    expect(within(post()).getByText(/The broth has been going/)).toBeInTheDocument();
  });

  test("review_edit_saves_the_new_caption", () => {
    mount();
    fireEvent.click(action("Edit"));
    const box = within(post()).getByRole("textbox", { name: "Caption" });
    fireEvent.change(box, { target: { value: "Ramen tonight from 6pm." } });
    fireEvent.click(within(post()).getByRole("button", { name: "Save changes" }));
    expect(within(post()).getByText("Ramen tonight from 6pm.")).toBeInTheDocument();
    expect(screen.getByText("Caption saved")).toBeInTheDocument();
  });

  test("review_keyboard_a_approves_r_rejects_and_j_k_move", () => {
    mount();
    fireEvent.keyDown(window, { key: "j" });
    expect(within(post()).getByText(/Salmon nigiri/)).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "k" });
    expect(within(post()).getByText(/The broth/)).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "r" });
    expect(screen.getAllByText("Rejected").length).toBeGreaterThan(0);
    fireEvent.keyDown(window, { key: "a" });
    fireEvent.keyDown(window, { key: "a" });
    expect(main().getByRole("heading", { name: "You're all caught up" })).toBeInTheDocument();
    expect(main().getByRole("link", { name: "Back to brands" })).toHaveAttribute(
      "href",
      "/prototype/brands",
    );
  });

  test("review_brand_filter_shows_only_that_brands_posts", () => {
    mount();
    fireEvent.click(main().getByRole("button", { name: "Pulse Club" }));
    expect(main().getByRole("button", { name: "Pulse Club" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(queue().getAllByRole("button")).toHaveLength(1);
    expect(within(post()).getByText(/hiring bar staff/)).toBeInTheDocument();
    expect(main().getByText("1 post waiting for you")).toBeInTheDocument();
  });

  test("review_copy_has_no_exclamation_marks", () => {
    mount();
    expect(screen.getByRole("main").textContent).not.toContain("!");
  });
});
