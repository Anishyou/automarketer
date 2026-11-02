/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
// @ts-ignore module is built by this job
import * as LayoutModule from "../layout";

vi.mock("next/navigation", () => ({
  usePathname: () => "/prototype/styleguide",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

// Every test renders the whole styleguide (~1 s alone, several under a full parallel run on Windows).
vi.setConfig({ testTimeout: 15_000 });

type Comp<P> = (props: P) => unknown;
const Page = PageModule.default as unknown as Comp<object>;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;

async function node<P extends object>(C: Comp<P>, props: P): Promise<ReactNode> {
  if (C.constructor.name === "AsyncFunction") return (await C(props)) as ReactNode;
  return createElement(C as ComponentType<P>, props);
}

// The page is rendered inside the shell layout because the shell mounts the toast and tooltip providers.
async function mountPage() {
  return render(await node(Layout, { children: await node(Page, {}) }));
}

beforeEach(() => {
  document.documentElement.classList.remove("dark");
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
const buttons = (name: string | RegExp) => main().getAllByRole("button", { name });
const texts = (t: string | RegExp) => main().getAllByText(t);

const COLOUR_TOKENS = [
  "background", "card", "popover", "muted", "secondary", "accent",
  "foreground", "card-foreground", "popover-foreground", "muted-foreground",
  "secondary-foreground", "accent-foreground", "primary-foreground",
  "primary", "primary-subtle", "link", "ring",
  "success", "success-subtle", "warning", "warning-subtle", "destructive", "destructive-subtle",
  "border", "input", "scrim",
  "chart-1", "chart-2", "chart-3", "chart-4", "chart-5",
  "sidebar", "sidebar-foreground", "sidebar-primary", "sidebar-primary-foreground",
  "sidebar-accent", "sidebar-accent-foreground", "sidebar-border", "sidebar-ring",
]; // prettier-ignore

describe("FR-M5 ac6 styleguide sections", () => {
  test("ac6_page_title_and_a_heading_for_each_section", async () => {
    await mountPage();
    expect(main().getByRole("heading", { level: 1, name: "Styleguide" })).toBeInTheDocument();
    for (const name of ["Colours", "Type", "Spacing", "Radii", "Shadows", "Motion", "Components"]) {
      expect(main().getByRole("heading", { level: 2, name }), name).toBeInTheDocument();
      expect(main().getByRole("link", { name }), `${name} section link`).toHaveAttribute(
        "href",
        `#${name.toLowerCase()}`,
      );
    }
  });

  test("ac6_a_swatch_with_name_for_every_colour_token", async () => {
    await mountPage();
    expect(COLOUR_TOKENS).toHaveLength(39);
    for (const token of COLOUR_TOKENS) {
      expect(texts(`--${token}`).length, `--${token}`).toBeGreaterThanOrEqual(1);
    }
  });

  test("ac6_colours_note_follows_the_theme", async () => {
    await mountPage();
    expect(texts("Showing the light theme. Change it from the theme menu.")).toHaveLength(1);
    act(() => document.documentElement.classList.add("dark"));
    expect(
      await screen.findByText("Showing the dark theme. Change it from the theme menu."),
    ).toBeInTheDocument();
  });

  test("ac6_type_scale_spacing_radii_shadows_and_motion_are_shown", async () => {
    await mountPage();
    texts("Your week is planned");
    texts("Fresh yuzu ramen is back this weekend. Come early, it sells out.");
    texts(/^Instagram.{1,3}Thu 22 Oct, 12:00$/); // the redesign drops middle dots in prose, either form passes
    for (const v of ["1,204", "38.2%", "09:41", "111"]) texts(v);
    texts(/34 \/ 40 px/);
    texts(/150 ms/);
    texts(/200 ms/);
    texts(/250 ms/);
    texts(/cubic-bezier\(0\.32, 0\.72, 0, 1\)/);
    buttons("Play");
  });
});

describe("FR-M5 ac6 styleguide components and states", () => {
  test("ac6_every_component_has_a_heading", async () => {
    await mountPage();
    const names = [
      /^Button$/, /^Input$/, /^Textarea$/, /^Label$/, /^Select$/, /^Checkbox$/, /^Switch$/,
      /^Tabs$/, /^Badge$/, /^Card$/, /^Avatar$/, /^Separator$/, /^Skeleton$/, /^Progress$/,
      /^Tooltip$/, /^Popover$/, /^Dropdown ?menu$/i, /^Dialog$/, /^Alert ?dialog$/i, /^Sheet$/,
      /^Toast$/, /^Banner$/,
    ]; // prettier-ignore
    for (const name of names) {
      expect(main().getAllByRole("heading", { level: 3, name }).length, String(name)).toBe(1);
    }
  });

  test("ac6_button_variants_disabled_and_loading", async () => {
    await mountPage();
    for (const label of ["Approve", "Edit", "Preview", "Skip", "Delete"]) buttons(label);
    texts("Learn more");
    buttons("Copy link");
    const saving = buttons("Saving")[0];
    expect(saving).toBeDisabled();
    expect(saving).toHaveAttribute("aria-busy", "true");
    expect(
      main()
        .getAllByRole("button")
        .some((b) => (b as HTMLButtonElement).disabled),
    ).toBe(true);
  });

  test("ac6_input_textarea_select_default_invalid_disabled", async () => {
    await mountPage();
    expect(main().getByLabelText("Website")).toHaveAttribute("placeholder", "https://example.com");
    texts("We read your public pages to build the brand profile.");
    expect(main().getByDisplayValue("nori kitchen")).toHaveAttribute("aria-invalid", "true");
    texts("Enter a full web address, like https://norikitchen.example.");
    expect(main().getByLabelText("Workspace ID")).toBeDisabled();
    expect(main().getByDisplayValue("ws-sato")).toBeDisabled();

    expect(main().getAllByLabelText("Caption").length).toBeGreaterThanOrEqual(2);
    texts("Add a caption.");
    expect(
      main().getByDisplayValue("Fresh yuzu ramen is back this weekend. Come early, it sells out."),
    ).toBeInTheDocument();

    expect(main().getAllByText("Timezone").length).toBeGreaterThanOrEqual(1);
    texts("Choose a timezone.");
    expect(main().getAllByRole("combobox").length).toBeGreaterThanOrEqual(3);
    expect(
      main()
        .getAllByRole("combobox")
        .some((c) => c.hasAttribute("disabled")),
    ).toBe(true);
    expect(
      main()
        .getAllByRole("combobox")
        .some((c) => c.getAttribute("aria-invalid") === "true"),
    ).toBe(true);
  });

  test("ac6_checkbox_switch_tabs_states", async () => {
    await mountPage();
    main().getByRole("checkbox", { name: "Include hashtags" });
    expect(
      main().getByRole("checkbox", { name: "I have the right to post these photos" }),
    ).toHaveAttribute("aria-invalid", "true");
    texts("Confirm you have the right to post these photos.");
    expect(main().getByRole("checkbox", { name: "Post to Instagram" })).toBeDisabled();
    expect(
      main()
        .getAllByRole("checkbox")
        .some((c) => c.getAttribute("aria-checked") === "true"),
    ).toBe(true);

    main().getByRole("switch", { name: "Email me when posts need review" });
    expect(main().getByRole("switch", { name: "Autopilot" })).toBeDisabled();
    expect(
      main()
        .getAllByRole("switch")
        .some((s) => s.getAttribute("aria-checked") === "true"),
    ).toBe(true);

    expect(main().getAllByRole("tab", { name: "Week" }).length).toBeGreaterThanOrEqual(1);
    expect(main().getAllByRole("tab", { name: "Month" }).length).toBeGreaterThanOrEqual(1);
    expect(main().getByRole("tab", { name: "Year" })).toBeDisabled();
  });

  test("ac6_badge_card_avatar_separator_skeleton_progress_banner", async () => {
    await mountPage();
    for (const b of ["Draft", "Scheduled", "Published", "Needs review", "Failed"]) texts(b);
    texts("Next post");
    texts("Yuzu shio ramen is back for the weekend.");
    texts("MS");
    texts("NK");
    expect(document.querySelector('[data-slot="separator"]')).not.toBeNull();
    expect(document.querySelector('[aria-busy="true"]')).not.toBeNull();
    expect(main().getAllByRole("progressbar").length).toBeGreaterThanOrEqual(3);
    texts("Reading your website");
    texts("12 of 30 pages");
    texts("30 of 30 pages");

    texts("Sample data");
    texts(/You.re offline/);
    texts("This is taking longer than usual");
    texts(/Couldn.t load brands/);
    expect(main().getAllByRole("alert").length).toBeGreaterThanOrEqual(1);
    expect(main().getAllByRole("status").length).toBeGreaterThanOrEqual(1);
    expect(buttons("Try again").length).toBeGreaterThanOrEqual(3);
    buttons("Dismiss");
  });
});

describe("FR-M5 ac6 styleguide shows the redesigned system", () => {
  test("ac6_new_components_have_a_heading_each", async () => {
    await mountPage();
    for (const name of [
      /^Toggle ?group$/i,
      /^Radio ?group$/i,
      /^Brand ?mark$/i,
      /^Brand ?sheet$/i,
      /^Prototype states$/i,
    ]) {
      expect(main().getAllByRole("heading", { level: 3, name }).length, String(name)).toBe(1);
    }
  });

  test("ac6_colours_list_the_on_brand_tokens_the_ink_rule_and_three_sample_monograms", async () => {
    await mountPage();
    texts("--on-brand-light");
    texts("--on-brand-dark");
    texts(/On brand colour/);
    const text = screen.getByRole("main").textContent ?? "";
    for (const hex of ["#1F3A2E", "#E9E2D0", "#7B61FF"]) expect(text, hex).toContain(hex);
  });

  test("ac6_type_shows_the_display_stack_in_use", async () => {
    await mountPage();
    expect(screen.getByRole("main").textContent).toMatch(
      /Segoe UI Variable Display|--font-display/,
    );
  });

  test("ac6_brand_sheet_is_shown_complete_and_forming", async () => {
    await mountPage();
    expect(main().getAllByRole("list", { name: "Brand colours" }).length).toBeGreaterThanOrEqual(1);
    expect(document.querySelector('[aria-busy="true"]')).not.toBeNull();
    expect(main().getAllByText("Nori Kitchen").length).toBeGreaterThanOrEqual(1);
  });
});

describe("FR-M5 ac6 overlays open from their trigger and close with Escape", () => {
  const escape = () =>
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });

  const dialogs: [string, string, string][] = [
    ["dialog", "Rename brand", "Rename brand"],
    ["alert_dialog", "Delete draft", "Delete this draft?"],
    ["side_sheet", "Open side sheet", "Details"],
    ["bottom_sheet", "Open bottom sheet", "Details"],
  ];
  for (const [id, trigger, title] of dialogs) {
    test(`ac6_${id}_opens_and_closes_with_escape`, async () => {
      await mountPage();
      const t =
        buttons(trigger).find((b) => b.getAttribute("aria-haspopup") === "dialog") ??
        buttons(trigger)[0];
      fireEvent.click(t);
      const dialog = await screen.findByRole(id === "alert_dialog" ? "alertdialog" : "dialog", {
        name: title,
      });
      expect(dialog).toBeInTheDocument();
      escape();
      await waitFor(() =>
        expect(
          screen.queryByRole(id === "alert_dialog" ? "alertdialog" : "dialog", { name: title }),
        ).toBeNull(),
      );
      await waitFor(() => expect(t).toHaveFocus());
    });
  }

  test("ac6_dialog_content_and_buttons", async () => {
    await mountPage();
    fireEvent.click(buttons("Rename brand")[0]);
    const dialog = await screen.findByRole("dialog", { name: "Rename brand" });
    within(dialog).getByText("This name shows across the app and in emails.");
    expect(within(dialog).getByLabelText("Brand name")).toHaveValue("Nori Kitchen");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Rename brand" })).toBeNull());
  });

  test("ac6_alert_dialog_focuses_cancel_first", async () => {
    await mountPage();
    fireEvent.click(buttons("Delete draft")[0]);
    const dialog = await screen.findByRole("alertdialog", { name: "Delete this draft?" });
    within(dialog).getByText("The draft and its images are removed. This can't be undone.");
    await waitFor(() =>
      expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus(),
    );
    within(dialog).getByRole("button", { name: "Delete draft" });
  });

  test("ac6_popover_opens_and_closes_with_escape", async () => {
    await mountPage();
    const t = buttons("What is a pillar?")[0];
    fireEvent.click(t);
    await screen.findByText(
      "A content pillar is a theme your posts return to, like Behind the scenes or New dishes.",
    );
    escape();
    await waitFor(() => expect(screen.queryByText(/A content pillar is a theme/)).toBeNull());
  });

  test("ac6_dropdown_menu_opens_and_closes_with_escape", async () => {
    await mountPage();
    const t = buttons("Post actions")[0];
    fireEvent.keyDown(t, { key: "Enter" });
    const menu = await screen.findByRole("menu");
    for (const item of ["Edit", "Duplicate", "Delete"])
      within(menu).getByRole("menuitem", { name: item });
    escape();
    await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
    await waitFor(() => expect(t).toHaveFocus());
  });

  test("ac6_tooltip_opens_on_focus_and_closes_with_escape", async () => {
    await mountPage();
    for (const b of buttons("Copy link")) fireEvent.focus(b);
    const tip = await screen.findByRole("tooltip");
    expect(tip).toHaveTextContent("Copy link");
    escape();
    await waitFor(() => expect(screen.queryByRole("tooltip")).toBeNull());
  });

  test("ac6_toasts_open_from_their_triggers", async () => {
    await mountPage();
    fireEvent.click(buttons("Show toast")[0]);
    expect(await screen.findByText("Post moved to Tuesday")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Undo" })).toBeInTheDocument();
    fireEvent.click(buttons("Show success toast")[0]);
    expect(await screen.findByText("Changes saved")).toBeInTheDocument();
    fireEvent.click(buttons("Show error toast")[0]);
    expect(await screen.findByText(/Couldn.t save changes/)).toBeInTheDocument();
    expect(await screen.findByText("Check your connection and try again.")).toBeInTheDocument();
  });
});
