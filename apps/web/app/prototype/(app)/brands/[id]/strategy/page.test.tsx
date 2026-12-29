/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
// @ts-ignore module is built by this job
import * as LayoutModule from "../../../layout";

const nav = vi.hoisted(() => ({ pathname: "/prototype/brands/nori-kitchen/strategy" }));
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

async function node<P extends object>(C: Comp<P>, props: P): Promise<ReactNode> {
  if (C.constructor.name === "AsyncFunction") return (await C(props)) as ReactNode;
  return createElement(C as ComponentType<P>, props);
}
async function mount(id: string) {
  nav.pathname = `/prototype/brands/${id}/strategy`;
  const page = await node(Page, { params: Promise.resolve({ id }) });
  return render(await node(Layout, { children: page }));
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
const pillars = () => main().getAllByLabelText(/Pillar name/) as HTMLInputElement[];
const checkbox = (name: RegExp | string) => main().getByRole("checkbox", { name });
const mix = (label: RegExp, value: string) =>
  fireEvent.change(main().getByLabelText(label), { target: { value } });
const save = () => fireEvent.click(main().getByRole("button", { name: "Save strategy" }));
// The goal is a radio group of cards; the days are toggle chips. Radix may expose either as a
// radio or a pressed button, so read the state from whichever attribute it sets.
const isOn = (el: HTMLElement) =>
  el.getAttribute("data-state") === "on" ||
  el.getAttribute("data-state") === "checked" ||
  el.getAttribute("aria-checked") === "true" ||
  el.getAttribute("aria-pressed") === "true";
const goal = (name: RegExp) => main().getByRole("radio", { name });
const days = (name: string) => [
  ...main().queryAllByRole("button", { name }),
  ...main().queryAllByRole("radio", { name }),
];
const summary = () => main().getByText(/ every 4 weeks on |Pick a platform to see your plan\./);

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

// A disabled button cannot be focused, so its tooltip sits on a wrapping span.
async function tooltipOn(button: HTMLElement) {
  const wrapper = button.parentElement!;
  fireEvent.focus(wrapper);
  fireEvent.pointerMove(wrapper);
  return (await screen.findByRole("tooltip")).textContent;
}

describe("FR-M1 ac3 strategy renders for every fixture brand", () => {
  for (const id of ["nori-kitchen", "pulse-club", "fresh-start"]) {
    test(`ac3_strategy_${id.replaceAll("-", "_")}_has_an_h1_inside_the_shell`, async () => {
      await mount(id);
      expect(main().getByRole("heading", { level: 1 })).toHaveTextContent("Strategy");
      expect(document.querySelector('[data-slot="sidebar-nav"]')).not.toBeNull();
      expect(main().getByRole("navigation", { name: "Brand" })).toBeInTheDocument();
    });
  }

  test("ac3_an_unknown_brand_id_shows_not_designed_yet", async () => {
    await mount("harbour-coffee");
    expect(main().getByRole("heading", { name: /This screen isn.t designed yet/ })).toBeVisible();
  });
});

describe("FR-D1 ac15 strategy shows goal, platforms, cadence, pillars, language and mix", () => {
  test("ac15_nori_kitchen_shows_its_saved_strategy", async () => {
    await mount("nori-kitchen");
    for (const h of [
      "Goal",
      "Platforms",
      "Content pillars",
      "Language",
      "Content mix",
      "Autopilot",
    ]) {
      expect(main().getByRole("heading", { level: 2, name: h }), h).toBeInTheDocument();
    }
    expect(main().getByRole("radiogroup", { name: "Main goal" })).toBeInTheDocument();
    expect(main().getAllByRole("radio")).toHaveLength(6);
    expect(isOn(goal(/^Conversions/))).toBe(true);
    expect(isOn(goal(/^Awareness/))).toBe(false);
    expect(main().getByText("Get bookings or orders.")).toBeInTheDocument();
    // The plan in one live line.
    expect(summary()).toHaveTextContent(
      /^16 posts every 4 weeks on Instagram, Facebook and Google Business\.?$/,
    );
    expect(summary()).toHaveAttribute("aria-live", "polite");
    expect(checkbox(/^Instagram/)).toBeChecked();
    expect(checkbox(/^Facebook Page/)).toBeChecked();
    expect(checkbox(/^Google Business Profile/)).toBeChecked();
    expect(checkbox(/^LinkedIn/)).not.toBeChecked();
    expect(main().getAllByRole("combobox", { name: /Posts per week/ })).toHaveLength(3);
    expect(pillars().map((p) => p.value)).toEqual([
      "Menu hero",
      "Behind the scenes",
      "Offers",
      "Events",
      "Social proof",
    ]);
    expect(main().getAllByLabelText(/Example angle/).length).toBeGreaterThanOrEqual(10);
    expect(checkbox(/^English/)).toBeChecked();
    expect(checkbox(/^Japanese/)).not.toBeChecked();
    expect(main().getByLabelText(/^Images$/)).toHaveValue(60);
    expect(main().getByLabelText(/^Carousels$/)).toHaveValue(20);
    expect(main().getByLabelText(/^Videos$/)).toHaveValue(20);
    expect(main().getByText(/Total 100 %/)).toBeInTheDocument();
    // The mix bar is labelled in text, so colour is never the only cue.
    expect(screen.getByRole("main").textContent).toMatch(/Images\s*60\s*%/);
    expect(screen.getByRole("main").textContent).toMatch(/Carousels\s*20\s*%/);
    expect(screen.getByRole("main").textContent).not.toContain("·");
  });

  test("ac15_saved_strategies_are_not_marked_proposed", async () => {
    await mount("nori-kitchen");
    expect(main().queryByText("Proposed")).toBeNull();
    expect(main().queryByText("We proposed this from your brand profile")).toBeNull();
    expect(screen.getByRole("main").textContent).toMatch(/Saved 14 Oct/);
  });

  test("ac15_pulse_club_fixed_days_show_as_chips_when_automatic_times_are_off", async () => {
    await mount("pulse-club");
    expect(pillars()).toHaveLength(4);
    expect(isOn(goal(/^Awareness/))).toBe(true);
    expect(checkbox(/^LinkedIn/)).toBeChecked();
    expect(checkbox(/^Instagram/)).toBeChecked();
    expect(summary()).toHaveTextContent(/^20 posts every 4 weeks on Instagram and LinkedIn\.?$/);
    for (const day of ["Thursday", "Friday", "Saturday"]) {
      expect(days(day), day).toHaveLength(2); // one row per platform
      for (const chip of days(day)) expect(isOn(chip), day).toBe(true);
    }
    for (const chip of days("Monday")) expect(isOn(chip)).toBe(false);
    // The chip shows Thu, Fri and so on; its accessible name is the whole day.
    expect(main().getAllByText("Thu").length).toBeGreaterThanOrEqual(2);
    expect(
      main().getAllByRole("switch", { name: "Let AutoMarketer pick days and times" }),
    ).toHaveLength(2);
  });

  test("ac15_automatic_times_hide_the_days_and_fixed_times_need_at_least_one_day", async () => {
    await mount("pulse-club");
    for (const day of ["Thursday", "Friday", "Saturday"])
      for (const chip of days(day)) fireEvent.click(chip);
    save();
    expect((await main().findAllByText("Pick at least one day.")).length).toBeGreaterThanOrEqual(1);
    const auto = main().getAllByRole("switch", { name: "Let AutoMarketer pick days and times" });
    fireEvent.click(auto[0]);
    fireEvent.click(auto[1]);
    await waitFor(() => expect(days("Thursday")).toHaveLength(0));
  });
});

describe("FR-D2 ac15 defaults are proposed until saved", () => {
  test("ac15_fresh_start_is_marked_proposed_with_autopilot_off_and_four_pillars", async () => {
    await mount("fresh-start");
    expect(main().getAllByText("Proposed").length).toBeGreaterThanOrEqual(1);
    expect(main().getByText("We proposed this from your brand profile")).toBeInTheDocument();
    expect(
      main().getByText("Change anything, then save. Nothing is planned until you do."),
    ).toBeInTheDocument();
    expect(main().getByRole("switch", { name: "Post without asking me" })).toHaveAttribute(
      "aria-checked",
      "false",
    );
    expect(
      main().getByText(
        "When this is on, we approve a post without warnings 24 hours after we email you about it, unless you change or reject it first. It stays off until you turn it on.",
      ),
    ).toBeInTheDocument();
    expect(isOn(goal(/^Leads/))).toBe(true);
    expect(pillars().map((p) => p.value)).toEqual([
      "Before and after",
      "Meet the team",
      "Offers",
      "Hair care tips",
    ]);
    expect(main().getByLabelText(/^Images$/)).toHaveValue(70);
    expect(main().getByLabelText(/^Videos$/)).toHaveValue(0);
  });

  test("ac15_pillars_stay_between_four_and_six", async () => {
    await mount("fresh-start");
    for (const name of ["Before and after", "Meet the team", "Offers", "Hair care tips"]) {
      expect(main().getByRole("button", { name: `Remove ${name}` }), name).toBeDisabled();
    }
    fireEvent.click(main().getByRole("button", { name: "Add pillar" }));
    fireEvent.click(main().getByRole("button", { name: "Add pillar" }));
    expect(pillars()).toHaveLength(6);
    expect(main().getByRole("button", { name: "Add pillar" })).toBeDisabled();
    expect(main().getByRole("button", { name: "Remove Before and after" })).toBeEnabled();
    expect(await tooltipOn(main().getByRole("button", { name: "Add pillar" }))).toContain(
      "Up to 6 pillars",
    );
  });

  test("ac15_a_disabled_remove_explains_the_minimum", async () => {
    await mount("fresh-start");
    const remove = main().getByRole("button", { name: "Remove Before and after" });
    expect(remove).toBeDisabled();
    expect(await tooltipOn(remove)).toContain("Keep at least 4 pillars");
  });

  test("ac15_pillars_are_editable", async () => {
    await mount("fresh-start");
    fireEvent.change(pillars()[0], { target: { value: "Colour stories" } });
    expect(pillars()[0]).toHaveValue("Colour stories");
    expect(main().getByRole("button", { name: "Remove Colour stories" })).toBeInTheDocument();
  });

  test("ac15_a_mix_that_does_not_add_up_blocks_saving_and_says_how_far_off", async () => {
    await mount("fresh-start");
    mix(/^Videos$/, "10");
    expect(main().getByText(/Total 110 %/)).toBeInTheDocument();
    save();
    expect(
      await main().findByText("Make the mix add up to 100 %. It's 110 % now."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Strategy saved")).toBeNull();
    expect(main().getAllByText("Proposed").length).toBeGreaterThanOrEqual(1);
  });

  test("ac15_other_invalid_states_say_what_to_fix", async () => {
    await mount("fresh-start");
    fireEvent.change(pillars()[0], { target: { value: "" } });
    fireEvent.click(checkbox(/^Instagram/));
    fireEvent.click(checkbox(/^Google Business Profile/));
    save();
    expect(await main().findByText("Pick at least one platform.")).toBeInTheDocument();
    expect(main().getByText("Name this pillar.")).toBeInTheDocument();
  });

  test("ac15_saving_a_valid_strategy_removes_the_proposed_marks", async () => {
    await mount("fresh-start");
    save();
    expect(await screen.findByText("Strategy saved")).toBeInTheDocument();
    await waitFor(() => expect(main().queryByText("Proposed")).toBeNull());
    expect(main().queryByText("We proposed this from your brand profile")).toBeNull();
  });

  test("ac15_autopilot_applies_at_once_with_a_toast", async () => {
    await mount("fresh-start");
    fireEvent.click(main().getByRole("switch", { name: "Post without asking me" }));
    expect(await screen.findByText("Autopilot on")).toBeInTheDocument();
    expect(main().getByRole("switch", { name: "Post without asking me" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    fireEvent.click(main().getByRole("switch", { name: "Post without asking me" }));
    expect(await screen.findByText("Autopilot off")).toBeInTheDocument();
  });

  test("ac15_the_goal_is_chosen_from_cards_that_each_say_what_they_mean", async () => {
    await mount("fresh-start");
    expect(main().getByText("Get known by more people nearby.")).toBeInTheDocument();
    fireEvent.click(goal(/^Awareness/));
    expect(isOn(goal(/^Awareness/))).toBe(true);
    expect(isOn(goal(/^Leads/))).toBe(false);
  });

  test("ac15_the_summary_line_follows_the_platforms_and_the_mix_bar_follows_the_numbers", async () => {
    await mount("fresh-start");
    expect(summary()).toHaveTextContent(/^12 posts every 4 weeks on /);
    mix(/^Videos$/, "10");
    expect(screen.getByRole("main").textContent).toMatch(/Videos\s*10\s*%/);
    fireEvent.click(checkbox(/^Instagram/));
    expect(summary()).toHaveTextContent(/^4 posts every 4 weeks on Google/);
    fireEvent.click(checkbox(/^Google Business Profile/));
    expect(summary()).toHaveTextContent("Pick a platform to see your plan.");
  });

  test("ac15_loading_and_load_error_states_are_reachable", async () => {
    await mount("nori-kitchen");
    show("Loading");
    await waitFor(() => expect(document.querySelector('[aria-busy="true"]')).not.toBeNull());
    show("Load error");
    expect(await main().findByText("Couldn't load the strategy")).toBeInTheDocument();
    fireEvent.click(main().getByRole("button", { name: "Try again" }));
    expect(await main().findByRole("heading", { name: "Goal" })).toBeInTheDocument();
  });
});

describe("FR-M5 ac3 the pill replaces the strip", () => {
  test("ac3_there_is_no_inline_strip_and_the_pill_is_the_last_tab_stop_in_main", async () => {
    await mount("nori-kitchen");
    expect(screen.queryByRole("complementary", { name: "Prototype states" })).toBeNull();
    const els = Array.from(
      screen
        .getByRole("main")
        .querySelectorAll<HTMLElement>("a[href], button:not([disabled]), input, select, textarea"),
    );
    expect(els[els.length - 1]).toBe(screen.getByRole("button", { name: "Prototype states" }));
  });
});

describe("NFR-U3 ac18 strategy copy", () => {
  test("ac18_no_exclamation_marks", async () => {
    await mount("fresh-start");
    expect(screen.getByRole("main").textContent).not.toContain("!");
  });
});
