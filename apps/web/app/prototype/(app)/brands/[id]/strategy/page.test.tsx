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
const comboText = (el: HTMLElement) => `${el.textContent} ${(el as HTMLSelectElement).value ?? ""}`;

function choose(name: RegExp | string, option: RegExp | string) {
  const trigger = main().getByRole("combobox", { name });
  if (trigger instanceof HTMLSelectElement) {
    const match = Array.from(trigger.options).find((o) =>
      typeof option === "string" ? o.text === option : option.test(o.text),
    )!;
    fireEvent.change(trigger, { target: { value: match.value } });
  } else {
    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("option", { name: option }));
  }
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
    expect(comboText(main().getByRole("combobox", { name: /Main goal/ }))).toMatch(/Conversions/);
    expect(main().getByText("Get bookings or orders.")).toBeInTheDocument();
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
  });

  test("ac15_saved_strategies_are_not_marked_proposed", async () => {
    await mount("nori-kitchen");
    expect(main().queryByText("Proposed")).toBeNull();
    expect(main().queryByText("We proposed this from your brand profile")).toBeNull();
    expect(screen.getByRole("main").textContent).toMatch(/Saved 14 Oct/);
  });

  test("ac15_pulse_club_fixed_days_show_when_automatic_times_are_off", async () => {
    await mount("pulse-club");
    expect(pillars()).toHaveLength(4);
    expect(comboText(main().getByRole("combobox", { name: /Main goal/ }))).toMatch(/Awareness/);
    expect(checkbox(/^LinkedIn/)).toBeChecked();
    expect(checkbox(/^Instagram/)).toBeChecked();
    for (const day of [/^Thu/, /^Fri/, /^Sat/]) {
      for (const box of main().getAllByRole("checkbox", { name: day })) expect(box).toBeChecked();
    }
    expect(main().getAllByRole("checkbox", { name: /^Mon/ })[0]).not.toBeChecked();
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
    expect(main().getByRole("switch", { name: /Autopilot/ })).toHaveAttribute(
      "aria-checked",
      "false",
    );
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
    fireEvent.click(main().getByRole("switch", { name: /Autopilot/ }));
    expect(await screen.findByText("Autopilot on")).toBeInTheDocument();
    expect(main().getByRole("switch", { name: /Autopilot/ })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    fireEvent.click(main().getByRole("switch", { name: /Autopilot/ }));
    expect(await screen.findByText("Autopilot off")).toBeInTheDocument();
  });

  test("ac15_changing_the_goal_updates_its_description", async () => {
    await mount("fresh-start");
    choose(/Main goal/, "Awareness");
    expect(await main().findByText("Get known by more people nearby.")).toBeInTheDocument();
  });

  test("ac15_loading_and_load_error_states_are_reachable", async () => {
    await mount("nori-kitchen");
    choose(/Show/, "Loading");
    await waitFor(() => expect(document.querySelector('[aria-busy="true"]')).not.toBeNull());
    choose(/Show/, "Load error");
    expect(await main().findByText("Couldn't load the strategy")).toBeInTheDocument();
    fireEvent.click(main().getByRole("button", { name: "Try again" }));
    expect(await main().findByRole("heading", { name: "Goal" })).toBeInTheDocument();
  });
});

describe("NFR-U3 ac18 strategy copy", () => {
  test("ac18_no_exclamation_marks", async () => {
    await mount("fresh-start");
    expect(screen.getByRole("main").textContent).not.toContain("!");
  });
});
