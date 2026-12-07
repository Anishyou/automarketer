import "@testing-library/jest-dom/vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import * as PageModule from "./page";
import * as LayoutModule from "../../layout";

vi.mock("next/navigation", () => ({
  usePathname: () => "/prototype/a/nori-fri-approve",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Comp<P> = (props: P) => unknown;
type TokenProps = { params: Promise<{ token: string }> };
const Page = PageModule.default as unknown as Comp<TokenProps>;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;

async function node<P extends object>(C: Comp<P>, props: P): Promise<ReactNode> {
  if (C.constructor.name === "AsyncFunction") return (await C(props)) as ReactNode;
  return createElement(C as ComponentType<P>, props);
}
const mount = async (token: string) =>
  render(
    await node(Layout, {
      children: await node(Page, { params: Promise.resolve({ token }) }),
    }),
  );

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

const h1 = () => screen.getByRole("heading", { level: 1 });
const button = (name: string) => screen.getByRole("button", { name });
const pill = () => button("Prototype states");

describe("FR-G7 approval landing pages", () => {
  test("fr_g7_approve_link_shows_approved_with_the_post_and_undo", async () => {
    await mount("nori-fri-approve");
    expect(h1()).toHaveTextContent("Post approved");
    expect(screen.getByText("Goes out Fri 23 Oct, 18:00 on Instagram, Facebook.")).toBeVisible();
    expect(screen.getByText("Changed your mind? You can undo this until 10:10.")).toBeVisible();
    expect(screen.getByRole("img", { name: /tonkotsu ramen/ })).toBeInTheDocument();
    // No app shell; the brand band and mark head the page.
    expect(document.querySelector('[data-slot="sidebar-nav"]')).toBeNull();
    expect(document.querySelector('img[src*="nori-kitchen-logo"]')).not.toBeNull();

    fireEvent.click(button("Undo"));
    expect(h1()).toHaveTextContent("Undone");
    fireEvent.click(button("Approve"));
    expect(h1()).toHaveTextContent("Post approved");
  });

  test("fr_g7_skip_link_shows_skipped_with_undo", async () => {
    await mount("pulse-fri-skip");
    expect(h1()).toHaveTextContent("Post skipped");
    expect(screen.getByText("It won't go out on Fri 23 Oct, 21:00.")).toBeVisible();
    expect(screen.getByText(/undo this until 11:10/)).toBeVisible();
    fireEvent.click(button("Undo"));
    expect(h1()).toHaveTextContent("Undone");
    fireEvent.click(button("Skip"));
    expect(h1()).toHaveTextContent("Post skipped");
  });

  test("fr_g7_a_used_approve_link_says_already_approved", async () => {
    await mount("nori-fri-approved-earlier");
    expect(h1()).toHaveTextContent("You already approved this post");
    expect(screen.getByText(/You approved it on Wed 21 Oct, 20:12/)).toBeVisible();
    expect(screen.getByRole("link", { name: "Open the calendar" })).toHaveAttribute(
      "href",
      "/prototype/brands/nori-kitchen/calendar",
    );
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  });

  test("fr_g7_a_stale_link_shows_the_diff_and_approves_the_new_version", async () => {
    await mount("nori-sat-approve");
    expect(h1()).toHaveTextContent("This post changed after we emailed you");
    expect(screen.getByText(/Maya Sato edited the caption on Wed 21 Oct, 16:20/)).toBeVisible();
    const changes = within(screen.getByRole("region", { name: "What changed" }));
    expect(changes.getByText(/Book the 7pm sitting/)).toBeInTheDocument();
    expect(changes.getByText(/try the 8:30/)).toBeInTheDocument();
    expect(changes.getByText("Removed")).toBeInTheDocument();
    expect(changes.getByText("Added")).toBeInTheDocument();
    fireEvent.click(button("Approve this version"));
    expect(h1()).toHaveTextContent("Post approved");
    // The approved preview is the new version.
    expect(screen.getByText(/try the 8:30/)).toBeInTheDocument();
    expect(screen.queryByText(/Book the 7pm sitting/)).toBeNull();
  });

  test("fr_g7_expired_link_says_what_to_do_and_shows_no_post", async () => {
    await mount("nori-sat-expired");
    expect(h1()).toHaveTextContent("This link has expired");
    expect(screen.getByText(/this one ended on Mon 19 Oct/)).toBeVisible();
    expect(screen.getByRole("link", { name: "Review in AutoMarketer" })).toHaveAttribute(
      "href",
      "/prototype/review",
    );
    expect(screen.queryByRole("article")).toBeNull();
    expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
  });

  test("fr_g7_used_link_says_it_works_once", async () => {
    await mount("pulse-fri-used");
    expect(h1()).toHaveTextContent("This link has already been used");
    expect(screen.getByText(/Each link works once/)).toBeVisible();
    expect(screen.getByRole("link", { name: "Open in AutoMarketer" })).toHaveAttribute(
      "href",
      "/prototype/review",
    );
    expect(screen.queryByRole("article")).toBeNull();
  });

  test("fr_g7_unknown_token_says_the_link_doesnt_work", async () => {
    await mount("not-a-real-token");
    expect(h1()).toHaveTextContent("This link doesn't work");
    expect(document.querySelector('img[src*="logo"]')).toBeNull();
  });

  test("fr_g7_the_pill_lists_every_state_and_is_the_last_tab_stop", async () => {
    await mount("nori-fri-approve");
    const els = Array.from(
      document.querySelectorAll<HTMLElement>("a[href], button:not([disabled]), select"),
    );
    expect(els[els.length - 1]).toBe(pill());
    fireEvent.click(pill());
    fireEvent.click(await screen.findByRole("combobox", { name: "Show" }));
    const options = (await screen.findAllByRole("option")).map((o) => o.textContent);
    expect(options).toEqual([
      "Approved",
      "Skipped",
      "Undone",
      "Already approved",
      "Post changed",
      "Link expired",
      "Link already used",
      "Link doesn't work",
    ]);
    fireEvent.click(screen.getByRole("option", { name: "Link expired" }));
    expect(h1()).toHaveTextContent("This link has expired");
  });
});

describe("NFR-U3 approval copy", () => {
  test("nfr_u3_no_exclamation_marks_or_middle_dots_on_any_state", async () => {
    for (const token of [
      "nori-fri-approve",
      "nori-fri-skip",
      "nori-fri-approved-earlier",
      "nori-sat-approve",
      "nori-sat-expired",
      "pulse-fri-used",
      "nope",
    ]) {
      await mount(token);
      expect(document.body.textContent, token).not.toMatch(/[!·]/);
      cleanup();
    }
  });
});

describe("FR-G7 approval screen states", () => {
  // Every option of every select in the pill, whatever its label: the new states are reachable.
  test("fr_g7_21_the_pill_reaches_open_in_app_loading_and_load_error", async () => {
    await mount("nori-fri-approve");
    // `expired` is an existing state: it proves the walk reaches the pill's options.
    const seen = { expired: false, openInApp: false, loading: false, loadError: false };
    const record = () => {
      if (document.querySelector("h1")?.textContent === "This link has expired")
        seen.expired = true;
      if (document.querySelector("h1")?.textContent === "This post needs a look in AutoMarketer")
        seen.openInApp = true;
      if (document.querySelector('main[aria-busy="true"], [aria-busy="true"]')) seen.loading = true;
      if (document.querySelector("h1")?.textContent === "Couldn't reach AutoMarketer")
        seen.loadError = true;
    };
    const selects = async () => {
      if (!screen.queryByRole("dialog")) fireEvent.click(pill());
      return within(await screen.findByRole("dialog")).findAllByRole("combobox");
    };
    const count = (await selects()).length;
    for (let i = 0; i < count; i++) {
      fireEvent.click((await selects())[i]);
      const names = (await screen.findAllByRole("option")).map((o) => o.textContent ?? "");
      fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
      for (const name of names) {
        const select = (await selects())[i];
        fireEvent.click(select);
        fireEvent.click(await screen.findByRole("option", { name }));
        await act(() => new Promise((r) => setTimeout(r, 20)));
        record();
      }
    }
    expect(seen).toEqual({ expired: true, openInApp: true, loading: true, loadError: true });
  });

  test("fr_g7_21_the_shared_screen_imports_no_fixtures", () => {
    const root = join(__dirname, "..", "..", "..", "..", "..");
    const src = readFileSync(join(root, "components", "approval", "approval-screen.tsx"), "utf8");
    expect(src).toMatch(/export (function|const) ApprovalScreen/);
    expect(src).not.toMatch(/from\s+["']@\/mocks/);
    expect(src).not.toMatch(/from\s+["'](@\/app\/prototype|@\/components\/prototype)/);
  });
});

describe("FR-G6 prototype video post", () => {
  const NOTE = "Slideshow video of 4 photos";
  const dialog = async () => {
    if (!screen.queryByRole("dialog")) fireEvent.click(pill());
    return within(await screen.findByRole("dialog"));
  };
  const pick = async (select: "Show" | "More", name: string) => {
    fireEvent.click((await dialog()).getByRole("combobox", { name: select }));
    fireEvent.click(await screen.findByRole("option", { name }));
    await act(() => new Promise((r) => setTimeout(r, 20)));
  };
  const optionsOf = async (select: "Show" | "More") => {
    fireEvent.click((await dialog()).getByRole("combobox", { name: select }));
    const names = (await screen.findAllByRole("option")).map((o) => o.textContent ?? "");
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    return names;
  };
  // Dialogs hide the page from role queries, so the preview is found in the document.
  const preview = () => document.querySelector("article");

  test("fr_g6_21_the_video_post_switch_exists_and_is_off_by_default_with_the_photo_shown", async () => {
    await mount("nori-fri-approve");
    expect(preview()?.querySelector("img[alt]")).not.toBeNull();
    expect(preview()?.querySelector("svg.lucide-film")).toBeNull();
    expect((await dialog()).getByRole("switch", { name: "Video post" })).not.toBeChecked();
  });

  test("fr_g6_21_with_the_switch_on_every_state_with_a_preview_shows_the_note_and_no_photo", async () => {
    await mount("nori-fri-approve");
    fireEvent.click((await dialog()).getByRole("switch", { name: "Video post" }));
    const mustShow = ["Approved", "Skipped", "Undone", "Already approved", "Post changed"];
    const skipped = ["Link expired, nothing waiting", "Loading", "Load error"];
    const shown: string[] = [];
    for (const select of ["Show", "More"] as const) {
      for (const name of await optionsOf(select)) {
        if (skipped.includes(name)) continue;
        await pick(select, name);
        const article = preview();
        if (!article) {
          expect(mustShow, name).not.toContain(name);
          continue;
        }
        shown.push(name);
        expect(article.textContent, name).toContain(NOTE);
        const film = article.querySelector("svg.lucide-film");
        expect(film, name).toHaveAttribute("aria-hidden", "true");
        expect(film?.closest("div"), name).toHaveClass("aspect-video", "bg-muted");
        expect(article.querySelector("img[alt]:not([alt=''])"), name).toBeNull();
      }
    }
    expect(shown).toEqual(expect.arrayContaining(mustShow));
  });
});
