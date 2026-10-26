import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import * as PageModule from "./page";
import * as LayoutModule from "../../../layout";

const nav = vi.hoisted(() => ({ pathname: "/prototype/brands/nori-kitchen/analytics" }));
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
  nav.pathname = `/prototype/brands/${id}/analytics`;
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

describe("FR-I2 analytics overview", () => {
  test("fr_i2_kpi_tiles_show_reach_engagement_clicks_followers_with_change", async () => {
    await mount("nori-kitchen");
    expect(main().getByRole("heading", { level: 1, name: "Analytics" })).toBeInTheDocument();
    expect(main().getByText("Last 28 days on Instagram and Facebook")).toBeInTheDocument();
    const totals = within(main().getByRole("region", { name: "Totals" }));
    for (const label of ["Reach", "Engagement rate", "Link clicks", "Followers gained"])
      expect(totals.getByText(label)).toBeInTheDocument();
    expect(totals.getAllByText(/^(Up|Down) \d+%$/).length).toBe(3);
  });

  test("fr_i2_trend_has_a_text_summary_and_a_table", async () => {
    await mount("nori-kitchen");
    expect(
      main().getByText(/people reached over 28 days, up \d+% on the 28 days before/),
    ).toBeInTheDocument();
    const table = main().getByRole("table", { name: "People reached per day" });
    expect(within(table).getAllByRole("row")).toHaveLength(5); // header + 4 weeks
  });

  test("fr_i2_period_filter_changes_totals_and_top_posts", async () => {
    await mount("nori-kitchen");
    const top = () =>
      within(main().getByRole("region", { name: "Top posts" })).getAllByRole("listitem");
    expect(top()).toHaveLength(5);
    fireEvent.click(main().getByRole("radio", { name: "7 days" }));
    expect(main().getByText("Last 7 days on Instagram and Facebook")).toBeInTheDocument();
    expect(top()).toHaveLength(2);
    fireEvent.click(main().getByRole("radio", { name: "90 days" }));
    expect(top()).toHaveLength(8);
  });

  test("fr_i2_best_pillar_format_and_time_and_top_posts_as_photos", async () => {
    await mount("nori-kitchen");
    const best = within(main().getByRole("region", { name: "What works best" }));
    expect(best.getByText("Menu hero")).toBeInTheDocument();
    expect(best.getByText("Carousel")).toBeInTheDocument();
    expect(best.getByText("Friday, 6pm")).toBeInTheDocument();
    const first = within(main().getByRole("region", { name: "Top posts" })).getAllByRole(
      "listitem",
    )[0];
    expect(within(first).getByRole("img")).toHaveAttribute(
      "src",
      "/mock/assets/tonkotsu-ramen.jpg",
    );
    expect(within(first).getByText("9,840")).toBeInTheDocument();
  });

  test("fr_i6_export_csv_confirms_with_a_toast", async () => {
    await mount("nori-kitchen");
    fireEvent.click(main().getByRole("button", { name: "Export CSV" }));
    expect(screen.getByText("CSV exported")).toBeInTheDocument();
  });

  test("analytics_no_data_yet_explains_when_numbers_arrive", async () => {
    await mount("fresh-start");
    expect(main().getByRole("heading", { name: "No numbers yet" })).toBeInTheDocument();
    expect(main().getByText(/a day after your first post goes out/)).toBeInTheDocument();
    expect(main().getByRole("link", { name: "Open the calendar" })).toHaveAttribute(
      "href",
      "/prototype/brands/fresh-start/calendar",
    );
    cleanup();
    await mount("nori-kitchen");
    show("No data yet");
    expect(main().getByRole("heading", { name: "No numbers yet" })).toBeInTheDocument();
    expect(main().queryByRole("button", { name: "Export CSV" })).not.toBeInTheDocument();
  });

  test("analytics_partial_platforms_banner_links_to_reconnect", async () => {
    await mount("nori-kitchen");
    show("A platform not connected");
    expect(main().getByText("Facebook isn't connected")).toBeInTheDocument();
    expect(main().getByText("Last 28 days on Instagram")).toBeInTheDocument();
    expect(main().getByRole("link", { name: "Reconnect" })).toHaveAttribute(
      "href",
      "/prototype/settings/social-accounts",
    );
    cleanup();
    await mount("pulse-club");
    expect(main().getByText("Instagram isn't connected")).toBeInTheDocument();
    expect(main().getAllByText("No earlier numbers")).toHaveLength(4);
  });

  test("analytics_copy_has_no_exclamation_marks", async () => {
    await mount("nori-kitchen");
    expect(screen.getByRole("main").textContent).not.toContain("!");
  });
});
