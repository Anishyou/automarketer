import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import * as PageModule from "./page";
import * as LayoutModule from "../../../layout";

const nav = vi.hoisted(() => ({ pathname: "/prototype/brands/nori-kitchen/learnings" }));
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
  nav.pathname = `/prototype/brands/${id}/learnings`;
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

// The Show select lives in the Prototype states pill, outside main.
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

const card = (text: RegExp) => within(main().getByRole("article", { name: text }));

describe("FR-I5 learnings", () => {
  test("fr_i5_current_learnings_show_as_cards_with_evidence", async () => {
    await mount("nori-kitchen");
    expect(main().getByRole("heading", { level: 1, name: "Learnings" })).toBeInTheDocument();
    expect(main().getByText("Updated Mon 19 Oct. Next update Mon 26 Oct.")).toBeInTheDocument();
    expect(main().getAllByRole("article")).toHaveLength(4);
    const c = card(/Food close-ups get twice the saves/);
    expect(c.getByText("Pinned")).toBeInTheDocument();
    expect(c.getByText(/averaged 536 saves/)).toBeInTheDocument();
    expect(c.getByRole("img", { name: /tonkotsu ramen/ })).toHaveAttribute(
      "src",
      "/mock/assets/tonkotsu-ramen.jpg",
    );
    expect(c.getByText("612 saves")).toBeInTheDocument();
  });

  test("fr_i5_pin_and_unpin_a_learning", async () => {
    await mount("nori-kitchen");
    const c = () => card(/Friday at 6pm/);
    expect(c().queryByText("Pinned")).not.toBeInTheDocument();
    fireEvent.click(c().getByRole("button", { name: /^Pin/ }));
    expect(await screen.findByText("It stays when the weekly update runs.")).toBeInTheDocument();
    expect(c().getByText("Pinned")).toBeInTheDocument();
    fireEvent.click(c().getByRole("button", { name: /^Unpin/ }));
    await waitFor(() => expect(c().queryByText("Pinned")).not.toBeInTheDocument());
  });

  test("fr_i5_edit_a_learning_inline", async () => {
    await mount("nori-kitchen");
    fireEvent.click(card(/Put the price in lunch posts/).getByRole("button", { name: /^Edit/ }));
    const box = main().getByRole("textbox", { name: "Learning" });
    fireEvent.change(box, { target: { value: "Always show the £14 price on lunch posts." } });
    fireEvent.click(main().getByRole("button", { name: "Save changes" }));
    expect(
      await main().findByRole("heading", { name: "Always show the £14 price on lunch posts." }),
    ).toBeInTheDocument();
    expect(screen.getByText("Learning saved")).toBeInTheDocument();
  });

  test("fr_i5_remove_a_learning_after_a_question", async () => {
    await mount("nori-kitchen");
    fireEvent.click(card(/Put the price in lunch posts/).getByRole("button", { name: /^Remove/ }));
    fireEvent.click(screen.getByRole("button", { name: "Remove learning" }));
    await waitFor(() => expect(main().getAllByRole("article")).toHaveLength(3));
    const history = within(main().getByRole("region", { name: "Earlier learnings" }));
    expect(history.getByText(/Put the price in lunch posts/)).toBeInTheDocument();
    expect(history.getByText("Removed by you.")).toBeInTheDocument();
  });

  test("fr_i5_history_lists_earlier_learnings_with_dates", async () => {
    await mount("nori-kitchen");
    const history = within(main().getByRole("region", { name: "Earlier learnings" }));
    expect(history.getAllByRole("listitem")).toHaveLength(3);
    expect(history.getByText("Use #shoreditch on every post.")).toBeInTheDocument();
    expect(history.getByText("10 Aug to 14 Sep")).toBeInTheDocument();
    expect(history.getByText("Removed by Maya Sato.")).toBeInTheDocument();
  });

  test("learnings_empty_says_what_triggers_them", async () => {
    await mount("fresh-start");
    expect(main().getByRole("heading", { name: "No learnings yet" })).toBeInTheDocument();
    expect(main().getByText(/the Monday after your first week of posts/)).toBeInTheDocument();
    cleanup();
    await mount("nori-kitchen");
    show("No learnings yet");
    expect(main().getByRole("heading", { name: "No learnings yet" })).toBeInTheDocument();
    expect(main().queryAllByRole("article")).toHaveLength(0);
  });

  test("learnings_copy_has_no_exclamation_marks", async () => {
    await mount("nori-kitchen");
    expect(screen.getByRole("main").textContent).not.toContain("!");
  });
});
