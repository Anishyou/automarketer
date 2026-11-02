import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import * as PageModule from "./page";
import * as LayoutModule from "../../../layout";
import { posts } from "@/mocks/posts";
import { reviewPosts } from "@/mocks/review";

const nav = vi.hoisted(() => ({ pathname: "/prototype/brands/nori-kitchen/calendar" }));
vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({ id: nav.pathname.split("/")[3] }),
}));

type Comp<P> = (props: P) => unknown;
type IdProps = { params: Promise<{ id: string }> };
const Page = PageModule.default as unknown as Comp<IdProps>;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;

async function mount(id: string) {
  nav.pathname = `/prototype/brands/${id}/calendar`;
  const page = (await Page({ params: Promise.resolve({ id }) })) as ReactNode;
  return render(createElement(Layout as ComponentType<{ children: ReactNode }>, null, page));
}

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
  Element.prototype.setPointerCapture ??= () => {};
  Element.prototype.releasePointerCapture ??= () => {};
  Element.prototype.scrollIntoView ??= () => {};
});
afterEach(cleanup);

const main = () => within(screen.getByRole("main"));
const card = (name: RegExp) => main().getByRole("button", { name });
const cell = (day: string) => document.querySelector(`time[datetime="${day}"]`)!.closest("li")!;

function show(option: string) {
  if (!screen.queryByRole("combobox", { name: /Show/ }))
    fireEvent.click(screen.getByRole("button", { name: "Prototype states" }));
  fireEvent.click(screen.getByRole("combobox", { name: /Show/ }));
  fireEvent.click(screen.getByRole("option", { name: option }));
}

describe("calendar", () => {
  test("posts_fixture_includes_the_review_posts_as_needs_review", () => {
    for (const r of reviewPosts) {
      const p = posts.find((x) => x.id === r.id)!;
      expect(p.status).toBe("needs_review");
      expect([p.at, p.caption, p.photo]).toEqual([r.at, r.caption, r.photo]);
    }
    expect(posts.filter((p) => p.status === "needs_review")).toHaveLength(reviewPosts.length);
    expect(new Set(posts.map((p) => p.status)).size).toBe(5);
  });

  test("calendar_month_shows_posts_as_photo_cards_with_status", async () => {
    await mount("nori-kitchen");
    // The calendar opens on this week; the month is one tab away.
    fireEvent.mouseDown(main().getByRole("tab", { name: "Month" }));
    expect(main().getByRole("heading", { level: 1, name: "Calendar" })).toBeInTheDocument();
    expect(main().getByRole("navigation", { name: "Brand" })).toBeInTheDocument();
    expect(main().getByRole("heading", { level: 2, name: "October 2026" })).toBeInTheDocument();
    const fri = card(/^Fri 23 Oct, 18:00, Instagram and Facebook, Needs review/);
    expect(fri.querySelector("img")).toHaveAttribute("src", "/mock/assets/tonkotsu-ramen.jpg");
    expect(card(/^Mon 19 Oct, 12:00, .*Published/)).toBeInTheDocument();
    expect(card(/^Wed 21 Oct, 18:00, .*Failed/)).toBeInTheDocument();
    expect(card(/^Tue 27 Oct, 18:00, .*Scheduled/)).toBeInTheDocument();
    expect(main().getByRole("link", { name: "2 to review" })).toHaveAttribute(
      "href",
      "/prototype/review",
    );
    expect(screen.getByRole("main").textContent).not.toMatch(/[!·]/);
  });

  test("calendar_slot_sheet_shows_caption_when_status_and_open_post", async () => {
    await mount("nori-kitchen");
    fireEvent.click(card(/^Fri 23 Oct/));
    const sheet = within(screen.getByRole("dialog"));
    expect(sheet.getByRole("heading", { name: "Fri 23 Oct, 18:00" })).toBeInTheDocument();
    expect(sheet.getByText(/The broth has been going since Thursday/)).toBeInTheDocument();
    expect(sheet.getByText("Needs review")).toBeInTheDocument();
    expect(sheet.getByRole("link", { name: "Open post" })).toHaveAttribute(
      "href",
      "/prototype/posts/post-nori-fri",
    );
  });

  test("calendar_move_from_the_sheet_toasts_with_undo", async () => {
    await mount("nori-kitchen");
    fireEvent.click(card(/^Fri 23 Oct/));
    const sheet = within(screen.getByRole("dialog"));
    fireEvent.change(sheet.getByLabelText("Move to another day"), {
      target: { value: "2026-10-26" },
    });
    fireEvent.click(sheet.getByRole("button", { name: "Move post" }));
    expect(screen.getByText("Post moved")).toBeInTheDocument();
    // The clocks go back on 25 Oct, so 18:00 London stays 18:00 on the new day.
    expect(screen.getByText("It now goes out Mon 26 Oct, 18:00.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(card(/^Fri 23 Oct, 18:00/)).toBeInTheDocument();
  });

  test("calendar_drag_a_post_to_another_day", async () => {
    await mount("nori-kitchen");
    // The calendar opens on this week; the month is one tab away.
    fireEvent.mouseDown(main().getByRole("tab", { name: "Month" }));
    const sat = card(/^Sat 24 Oct, 18:30/);
    fireEvent.dragStart(sat, { dataTransfer: { setData: () => {}, getData: () => "" } });
    fireEvent.dragOver(cell("2026-10-28"));
    fireEvent.drop(cell("2026-10-28"), {
      dataTransfer: { getData: () => "post-nori-sat" },
    });
    // 18:30 London either side of the clock change.
    expect(
      within(cell("2026-10-28")).getByRole("button", { name: /^Wed 28 Oct, 18:30/ }),
    ).toBeInTheDocument();
    expect(screen.getByText("Post moved")).toBeInTheDocument();
    // Published posts and past days are not drop targets.
    expect(card(/^Mon 19 Oct/)).toHaveAttribute("draggable", "false");
  });

  test("calendar_week_view_shows_this_week", async () => {
    await mount("nori-kitchen");
    fireEvent.mouseDown(main().getByRole("tab", { name: "Week" }));
    expect(
      main().getByRole("heading", { level: 2, name: "19 Oct to 25 Oct 2026" }),
    ).toBeInTheDocument();
    expect(main().getAllByRole("button", { name: /Oct, \d\d:\d\d/ })).toHaveLength(4);
    fireEvent.click(main().getByRole("button", { name: "Next week" }));
    expect(main().getByRole("heading", { level: 2, name: "26 Oct to 1 Nov 2026" })).toBeVisible();
  });

  test("calendar_empty_horizon_has_one_cta_that_generates", async () => {
    await mount("fresh-start");
    expect(main().getByRole("heading", { name: "Nothing planned yet" })).toBeInTheDocument();
    const cta = main().getAllByRole("button", { name: "Generate the next 4 weeks" });
    expect(cta).toHaveLength(1);
    fireEvent.click(cta[0]);
    expect(main().getByRole("progressbar", { name: "Writing posts" })).toBeInTheDocument();
    expect(main().getByText("0 of 12")).toBeInTheDocument();
  });

  test("calendar_states_nothing_planned_generating_and_failed_slot", async () => {
    await mount("nori-kitchen");
    show("Nothing planned");
    expect(main().getByRole("heading", { name: "Nothing planned yet" })).toBeInTheDocument();
    show("Generating");
    expect(main().getByText("Writing posts for the next 4 weeks")).toBeInTheDocument();
    show("A post couldn't be written");
    fireEvent.click(card(/^Tue 27 Oct, 18:00, .*Couldn't write this post/));
    const sheet = within(screen.getByRole("dialog"));
    expect(sheet.getByText("Couldn't write this post")).toBeInTheDocument();
    expect(sheet.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    show("Posts planned");
    expect(card(/^Tue 27 Oct, 18:00, .*Scheduled/)).toBeInTheDocument();
  });
});
