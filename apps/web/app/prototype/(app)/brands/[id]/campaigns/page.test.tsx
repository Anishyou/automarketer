import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import * as PageModule from "./page";
import * as LayoutModule from "../../../layout";

const nav = vi.hoisted(() => ({ pathname: "/prototype/brands/nori-kitchen/campaigns" }));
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
  nav.pathname = `/prototype/brands/${id}/campaigns`;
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

const plan = () => within(main().getByRole("article", { name: "Weekday lunch, November" }));
const versions = () => within(main().getByRole("region", { name: "Versions" }));
// Each step schedules the next after React commits, so advance one step at a time.
const finishWriting = () => {
  for (let i = 0; i < 3; i++) act(() => vi.advanceTimersByTime(800));
};

describe("FR-J campaign plan", () => {
  test("fr_j1_plan_shows_goal_audience_budget_schedule_and_ads", async () => {
    await mount("nori-kitchen");
    expect(main().getByRole("heading", { level: 1, name: "Campaigns" })).toBeInTheDocument();
    for (const s of ["Goal", "Audience", "Budget", "Schedule", "Ads"])
      expect(plan().getByRole("heading", { name: s })).toBeInTheDocument();
    expect(plan().getByText("Version 2")).toBeInTheDocument();
    expect(plan().getByText("From your numbers")).toBeInTheDocument();
    const split = within(plan().getByRole("list", { name: "Budget split" }));
    expect(split.getByText("Instagram feed")).toBeInTheDocument();
    expect(split.getByText("£300")).toBeInTheDocument();
    expect(plan().getByText("22,000 to 31,000 people")).toBeInTheDocument();
    expect(plan().getByRole("img", { name: /lunch platter of sushi/ })).toHaveAttribute(
      "src",
      "/mock/assets/lunch-set.jpg",
    );
    expect(plan().getByText("The lunch set, £14")).toBeInTheDocument();
  });

  test("fr_j2_switch_between_versions", async () => {
    await mount("nori-kitchen");
    fireEvent.click(versions().getByRole("button", { name: /Version 1/ }));
    expect(plan().getByText("You're looking at version 1")).toBeInTheDocument();
    expect(plan().getByText("No estimate for this version")).toBeInTheDocument();
    expect(versions().getByRole("button", { name: /Version 1/ })).toHaveAttribute(
      "aria-current",
      "true",
    );
    fireEvent.click(plan().getByRole("button", { name: "Show the latest" }));
    expect(plan().getByText("Version 2")).toBeInTheDocument();
  });

  test("fr_j2_regenerate_with_a_tweak_shows_progress_then_a_new_version", async () => {
    vi.useFakeTimers();
    try {
      await mount("nori-kitchen");
      const regenerate = main().getByRole("button", { name: "Regenerate" });
      expect(regenerate).toBeDisabled();
      fireEvent.change(main().getByRole("textbox", { name: "What should change" }), {
        target: { value: "Push the nigiri more." },
      });
      fireEvent.click(regenerate);
      expect(main().getByRole("progressbar", { name: "Writing version 3" })).toBeInTheDocument();
      finishWriting();
      expect(plan().getByText("Version 3")).toBeInTheDocument();
      expect(plan().getByText(/Push the nigiri more\./)).toBeInTheDocument();
      expect(versions().getAllByRole("button")).toHaveLength(3);
      expect(screen.getByText("Version 3 ready")).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  test("fr_j1_provider_error_keeps_the_plan_and_offers_try_again", async () => {
    await mount("nori-kitchen");
    show("Provider error");
    const alert = within(main().getByRole("alert"));
    expect(alert.getByText("Couldn't write a new version")).toBeInTheDocument();
    expect(plan().getByText("Version 2")).toBeInTheDocument();
    vi.useFakeTimers();
    try {
      fireEvent.click(alert.getByRole("button", { name: "Try again" }));
      expect(main().queryByRole("alert")).not.toBeInTheDocument();
      finishWriting();
      expect(plan().getByText("Version 3")).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  test("campaigns_without_a_plan_explain_why", async () => {
    await mount("pulse-club");
    expect(main().getByRole("heading", { name: "No campaign plan yet" })).toBeInTheDocument();
    expect(main().getByRole("link", { name: "See analytics" })).toHaveAttribute(
      "href",
      "/prototype/brands/pulse-club/analytics",
    );
  });

  test("campaigns_copy_has_no_exclamation_marks", async () => {
    await mount("nori-kitchen");
    expect(screen.getByRole("main").textContent).not.toContain("!");
  });
});
