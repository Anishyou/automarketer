import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import * as PageModule from "./page";
import * as LayoutModule from "../layout";
import { brands } from "@/mocks/brands";
import * as postMocks from "@/mocks/posts";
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
const toastUndo = () =>
  screen.getAllByRole("button", { name: "Undo" }).find((b) => b.closest('[role="region"]'))!;
// Shortcuts are handled on the screen's root, so keys go to an element inside it.
const press = (key: string) => {
  const a = document.activeElement;
  const inside = a && a !== document.body && screen.getByRole("main").contains(a);
  fireEvent.keyDown(inside ? a : main().getByRole("heading", { level: 1, name: "Review" }), {
    key,
  });
};
// The Show control lives in the Prototype states pill, outside main.
const showOptions = () => {
  if (!screen.queryByRole("combobox", { name: /Show/ }))
    fireEvent.click(screen.getByRole("button", { name: "Prototype states" }));
  const trigger = screen.getByRole("combobox", { name: /Show/ });
  if (trigger instanceof HTMLSelectElement) return Array.from(trigger.options).map((o) => o.text);
  fireEvent.click(trigger);
  return screen.getAllByRole("option").map((o) => o.textContent?.trim());
};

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
    expect(card.getAllByText("Instagram").length).toBeGreaterThan(0);
    expect(card.getAllByText("Facebook").length).toBeGreaterThan(0);
    expect(card.getByText(/reach 31% more people/)).toBeInTheDocument();
  });

  test("review_approve_marks_the_post_toasts_with_undo_and_moves_on", async () => {
    mount();
    fireEvent.click(action("Approve"));
    expect((await screen.findAllByText("Approved")).length).toBeGreaterThan(0);
    expect(await main().findByText("2 posts waiting for you")).toBeInTheDocument();
    expect(within(post()).getByText(/Salmon nigiri, cut to order/)).toBeInTheDocument();
    fireEvent.click(toastUndo());
    expect(await main().findByText("3 posts waiting for you")).toBeInTheDocument();
    await waitFor(() =>
      expect(within(post()).getByText(/The broth has been going/)).toBeInTheDocument(),
    );
  });

  test("review_edit_saves_the_new_caption", async () => {
    mount();
    fireEvent.click(action("Edit"));
    const box = within(post()).getByRole("textbox", { name: "Caption" });
    fireEvent.change(box, { target: { value: "Ramen tonight from 6pm." } });
    fireEvent.click(within(post()).getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Changes saved")).toBeInTheDocument();
    await waitFor(() =>
      expect(within(post()).queryByRole("textbox", { name: "Caption" })).toBeNull(),
    );
    expect(within(post()).getByText(/Ramen tonight from 6pm\./)).toBeInTheDocument();
  });

  test("review_keyboard_a_approves_r_rejects_and_j_k_move", async () => {
    mount();
    press("j");
    expect(within(post()).getByText(/Salmon nigiri/)).toBeInTheDocument();
    press("k");
    expect(within(post()).getByText(/The broth/)).toBeInTheDocument();
    press("r");
    const dialog = await screen.findByRole("dialog", { name: "Reject this post" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Off brand" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject post" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect((await screen.findAllByText("Rejected")).length).toBeGreaterThan(0);
    await waitFor(() => expect(within(post()).getByText(/Salmon nigiri/)).toBeInTheDocument());
    press("a");
    await waitFor(() => expect(within(post()).getByText(/hiring bar staff/)).toBeInTheDocument());
    press("a");
    expect(
      await main().findByRole("heading", { name: "You're all caught up" }),
    ).toBeInTheDocument();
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

  test("review_show_offers_loading_load_error_and_a_blocked_post", () => {
    mount();
    expect(showOptions()).toEqual(
      expect.arrayContaining([
        "3 posts waiting",
        "All caught up",
        "Loading",
        "Load error",
        "A blocked post",
      ]),
    );
  });

  test("review_fixtures_show_a_warning_flag_and_an_ai_image_badge", async () => {
    type Extra = { flags?: { level: string; match?: string | null }[]; aiGenerated?: boolean };
    const extra = reviewPosts as unknown as Extra[];
    expect(extra.some((p) => p.flags?.some((f) => f.level === "warn" && f.match))).toBe(true);
    expect(extra.some((p) => p.aiGenerated)).toBe(true);
    mount();
    expect(main().getAllByText("AI image").length).toBeGreaterThan(0);
    const warned = () => document.querySelector('[data-slot="banner"][data-variant="warning"]');
    for (const b of queue().getAllByRole("button")) {
      if (warned()) break;
      fireEvent.click(b);
      await waitFor(() => expect(b).toHaveAttribute("aria-current", "true"));
    }
    expect(warned()).not.toBeNull();
  });

  test("review_photo_picker_leaves_out_photos_whose_rights_are_unconfirmed", async () => {
    mount();
    fireEvent.click(
      within(screen.getByRole("group", { name: "Brand" })).getByRole("button", {
        name: "Nori Kitchen",
      }),
    );
    fireEvent.click(action("Edit"));
    fireEvent.click(within(post()).getByRole("button", { name: "Change photo" }));
    const sheet = await screen.findByRole("dialog", { name: "Choose a photo" });
    expect(
      await within(sheet).findByRole("button", { name: /^A lunch platter of sushi/ }),
    ).toBeInTheDocument();
    expect(within(sheet).queryByRole("button", { name: /Rights unconfirmed/ })).toBeNull();
    expect(within(sheet).queryByRole("button", { name: /^Sake bottles/ })).toBeNull();
  });
});

describe("FR-G1 prototype video post", () => {
  const clip = (postMocks as unknown as { slideshowClip: { src: string; poster: string } })
    .slideshowClip;
  // showOptions() leaves the listbox open, so the option is picked there.
  const show = (name: string) => {
    showOptions();
    fireEvent.click(screen.getByRole("option", { name }));
  };

  test("fr_g1_19_the_fixture_clip_is_the_shared_slideshow", () => {
    expect(clip).toEqual({
      src: "/mock/assets/ramen-slideshow.mp4",
      poster: "/mock/assets/tonkotsu-ramen.jpg",
    });
  });

  test("fr_g1_19_show_a_video_post_plays_the_clip_in_a_single_variant_card", () => {
    mount();
    expect(showOptions()).toContain("A video post");
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    show("A video post");
    const card = document.querySelector("article")!;
    const video = card.querySelector("video");
    expect(video).not.toBeNull();
    expect(video).toHaveAttribute("src", clip.src);
    expect(video).toHaveAttribute("poster", clip.poster);
    expect(card.querySelectorAll("figure")).toHaveLength(1);
    expect(within(card).queryByRole("tablist", { name: "Platform" })).toBeNull();
    expect(card.querySelector(`img[src="${clip.src}"]`)).toBeNull();
    // The queue item's thumbnail is the poster (the card itself shows no img).
    const imgs = Array.from(document.querySelectorAll("img")).map((i) => i.getAttribute("src"));
    expect(imgs).toContain(clip.poster);
  });

  test("fr_g1_19_saving_a_picked_photo_makes_the_post_a_photo_post", async () => {
    mount();
    showOptions();
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    show("A video post");
    fireEvent.click(action("Edit"));
    fireEvent.click(within(post()).getByRole("button", { name: "Change photo" }));
    const sheet = await screen.findByRole("dialog", { name: "Choose a photo" });
    fireEvent.click(
      await within(sheet).findByRole("button", { name: /^The dining room at night/ }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.click(within(post()).getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Changes saved")).toBeInTheDocument();
    await waitFor(() =>
      expect(within(post()).queryByRole("button", { name: "Save changes" })).toBeNull(),
    );
    expect(post().querySelector("video")).toBeNull();
    expect(
      within(post()).getByRole("img", { name: /^The dining room at night/ }),
    ).toBeInTheDocument();
    const imgs = Array.from(document.querySelectorAll("img")).map((i) => i.getAttribute("src"));
    expect(imgs).not.toContain(clip.poster);
    fireEvent.click(action("Edit"));
    expect(within(post()).getByRole("textbox", { name: "Photo description" })).toBeInTheDocument();
    expect(within(post()).queryByRole("textbox", { name: "Video description" })).toBeNull();
  });

  test("fr_g1_19_the_other_options_still_render_a_photo_card", () => {
    mount();
    expect(post().querySelector("video")).toBeNull();
    expect(within(post()).getByRole("img", { name: /tonkotsu ramen/ })).toBeInTheDocument();
  });
});
