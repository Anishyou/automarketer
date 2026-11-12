/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
// @ts-ignore module is built by this job
import * as LayoutModule from "../../../layout";

const nav = vi.hoisted(() => ({ pathname: "/prototype/brands/nori-kitchen/profile" }));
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
  nav.pathname = `/prototype/brands/${id}/profile`;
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
  URL.createObjectURL = () => "blob:mock";
});
afterEach(cleanup);

const main = () => within(screen.getByRole("main"));
const btn = (name: string | RegExp) => main().getByRole("button", { name });
// Sections read like content; a section's fields are inputs only after Edit.
const openSection = (section: string) => fireEvent.click(btn(`Edit ${section}`));
const change = (label: string | RegExp, value: string) =>
  fireEvent.change(main().getAllByLabelText(label)[0], { target: { value } });
const editTagline = (value: string) => {
  openSection("Basics");
  change("Tagline", value);
};

// The Prototype states pill holds the Show select and the conflict switch, outside main.
function openStates() {
  if (!screen.queryByRole("combobox", { name: /Show/ }))
    fireEvent.click(screen.getByRole("button", { name: "Prototype states" }));
}
function show(option: string) {
  openStates();
  const trigger = screen.getByRole("combobox", { name: /Show/ });
  if (trigger instanceof HTMLSelectElement) {
    const match = Array.from(trigger.options).find((o) => o.text === option)!;
    fireEvent.change(trigger, { target: { value: match.value } });
  } else {
    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("option", { name: option }));
  }
}
async function flip(name: string) {
  if (!screen.queryByRole("switch", { name }))
    fireEvent.click(screen.getByRole("button", { name: "Prototype states" }));
  fireEvent.click(await screen.findByRole("switch", { name }));
  // Switches leave the layer open; Escape closes it.
  fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("switch", { name })).toBeNull());
}

describe("FR-M1 ac3 profile editor renders for every fixture brand", () => {
  for (const id of ["nori-kitchen", "pulse-club", "fresh-start"]) {
    test(`ac3_profile_${id.replaceAll("-", "_")}_has_an_h1_inside_the_shell`, async () => {
      await mount(id);
      const h1 = main().getByRole("heading", { level: 1 });
      expect(h1).toHaveTextContent("Brand profile");
      expect(document.querySelector('[data-slot="sidebar-nav"]')).not.toBeNull();
      expect(main().getByRole("navigation", { name: "Brand" })).toBeInTheDocument();
    });
  }

  test("ac3_an_unknown_brand_id_shows_not_designed_yet", async () => {
    await mount("harbour-coffee");
    expect(main().getByRole("heading", { name: /This screen isn.t designed yet/ })).toBeVisible();
  });
});

describe("FR-M5 ac3 the brand screen header", () => {
  test("ac3_the_masthead_names_the_brand_and_its_website_as_plain_text_and_the_caption_has_no_dots", async () => {
    await mount("nori-kitchen");
    expect(main().getAllByText("Nori Kitchen").length).toBeGreaterThanOrEqual(1);
    expect(main().getAllByText("norikitchen.example").length).toBeGreaterThanOrEqual(1);
    // Plain text, not a link, so it is not a second route out.
    expect(main().queryByRole("link", { name: "norikitchen.example" })).toBeNull();
    expect(main().getByText("Version 3, saved 14 Oct by Ken Ito")).toBeInTheDocument();
    expect(screen.getByRole("main").textContent).not.toContain("·");
    // The actions sit beside the title, in the same column as the form.
    expect(btn("Re-crawl website")).toBeInTheDocument();
    expect(btn("Versions")).toBeInTheDocument();
  });

  test("ac3_a_brand_without_a_website_says_so_in_the_masthead", async () => {
    await mount("fresh-start");
    expect(main().getByText("No website")).toBeInTheDocument();
    expect(main().queryByRole("link", { name: "No website" })).toBeNull();
    expect(main().getByText("Version 1, saved 20 Oct by Maya Sato")).toBeInTheDocument();
  });

  test("ac3_the_prototype_states_pill_replaces_the_strip_and_is_the_last_tab_stop_in_main", async () => {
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

describe("FR-M5 ac3 the brand sheet heads the profile", () => {
  test("ac3_the_sheet_shows_the_brands_colours_with_a_hidden_label_and_updates_live", async () => {
    await mount("nori-kitchen");
    const swatches = main().getAllByRole("list", { name: "Brand colours" })[0];
    const items = within(swatches).getAllByRole("listitem");
    expect(items).toHaveLength(3);
    expect(items[0]).toHaveTextContent(/Colour\s*#1F3A2E/);
    expect(
      main().getAllByText("Slow broth, small plates, good sake").length,
    ).toBeGreaterThanOrEqual(1);

    editTagline("Broth worth the walk");
    expect(main().getAllByText("Broth worth the walk").length).toBeGreaterThanOrEqual(1);
    // Edits show on the sheet before they are saved.
    expect(main().queryByText("Slow broth, small plates, good sake")).toBeNull();
  });

  test("ac3_a_brand_without_a_logo_or_photos_still_has_a_sheet", async () => {
    await mount("fresh-start");
    const swatches = main().getAllByRole("list", { name: "Brand colours" })[0];
    expect(within(swatches).getAllByRole("listitem")).toHaveLength(2);
    expect(main().getAllByText("Good hair, close to home").length).toBeGreaterThanOrEqual(1);
  });
});

describe("FR-B4 ac9 one section per field with confidence and evidence", () => {
  test("ac9_all_eight_sections_and_every_fr_b4_field_are_present", async () => {
    await mount("nori-kitchen");
    for (const h of [
      "Basics",
      "Products and services",
      "Audiences",
      "Tone of voice",
      "Look and feel",
      "Places and languages",
      "Offers and events",
      "Social",
    ]) {
      expect(main().getByRole("heading", { level: 2, name: h }), h).toBeInTheDocument();
      expect(btn(`Edit ${h}`), h).toBeInTheDocument();
    }
    for (const label of [
      /^Name$/, /^Tagline$/, /^Description$/, /^Industry$/, /^Products and services$/,
      /^Audiences$/, /^Tone$/, /^Do$/, /^Don.t$/, /^Colours$/, /^Logo$/, /^Fonts$/,
      /^Locations$/, /^Languages$/, /^Offers and events$/, /^Hashtags$/, /^Competitors$/,
    ]) {
      expect(main().getAllByText(label).length, String(label)).toBeGreaterThanOrEqual(1);
    } // prettier-ignore
    // Read mode shows content, not inputs.
    expect(main().queryByRole("textbox")).toBeNull();
    expect(main().getByText("Office workers nearby")).toBeInTheDocument();
    expect(main().getByText("A quick, warm lunch under 45 minutes")).toBeInTheDocument();
  });

  test("ac9_low_confidence_is_a_badge_and_a_note_while_high_confidence_stays_plain_text", async () => {
    await mount("nori-kitchen");
    expect(main().getAllByText("Low confidence").length).toBeGreaterThanOrEqual(3);
    expect(
      main().getAllByText("We weren't sure about this. Check it before you rely on it.").length,
    ).toBeGreaterThanOrEqual(3);
    const high = main().getAllByText("High confidence");
    expect(high.length).toBeGreaterThanOrEqual(1);
    // Quiet when high: plain text, not a coloured badge.
    expect(high[0].closest('[data-slot="badge"]')).toBeNull();
    expect(main().getAllByText("Low confidence")[0].closest('[data-slot="badge"]')).not.toBeNull();
  });

  test("ac9_the_section_index_flags_where_to_look", async () => {
    await mount("nori-kitchen");
    const index = main().getByRole("navigation", { name: "Profile sections" });
    for (const name of [
      "Basics",
      "Products and services",
      "Audiences",
      "Tone of voice",
      "Look and feel",
      "Places and languages",
      "Offers and events",
      "Social",
    ]) {
      expect(
        within(index).getByRole("link", { name: new RegExp(`^${name}`) }),
        name,
      ).toHaveAttribute("href", expect.stringMatching(/^#/));
    }
    for (const flagged of ["Audiences", "Look and feel", "Social"]) {
      const link = within(index).getByRole("link", { name: new RegExp(`^${flagged}`) });
      expect(link, flagged).toHaveTextContent("needs a look");
    }
    for (const calm of ["Places and languages", "Offers and events"]) {
      const link = within(index).getByRole("link", { name: new RegExp(`^${calm}`) });
      expect(link, calm).not.toHaveTextContent("needs a look");
    }
  });

  test("ac9_each_field_has_an_evidence_popover_with_a_page_url_and_a_quoted_snippet", async () => {
    await mount("nori-kitchen");
    const triggers = main().getAllByRole("button", { name: /^Evidence for / });
    expect(triggers.length).toBeGreaterThanOrEqual(16);
    fireEvent.click(triggers[0]);
    const pop = await screen.findByRole("dialog");
    expect(within(pop).getByText(/https:\/\/norikitchen\.example\//)).toBeInTheDocument();
    expect(within(pop).getByText(/Ramen, small plates and sake in Shoreditch/)).toBeInTheDocument();
    expect(within(pop).getByText(/confidence \(0\.\d+\)/)).toBeInTheDocument();
    fireEvent.keyDown(pop, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});

describe("FR-B4 ac9 editing one section at a time", () => {
  test("ac9_edit_opens_a_section_with_its_inputs_focuses_the_first_and_done_returns_to_edit", async () => {
    await mount("nori-kitchen");
    openSection("Basics");
    const name = main().getAllByLabelText(/^Name$/)[0];
    expect(name).toHaveValue("Nori Kitchen");
    await waitFor(() => expect(name).toHaveFocus());
    // Several sections can be open at once; the others stay as content.
    expect(btn("Edit Audiences")).toBeInTheDocument();
    expect(main().queryByRole("button", { name: "Edit Basics" })).toBeNull();
    fireEvent.click(btn(/^Done/));
    await waitFor(() => expect(btn("Edit Basics")).toHaveFocus());
    expect(main().queryAllByLabelText(/^Tagline$/)).toHaveLength(0);
  });

  test("ac9_editing_shows_the_save_bar_and_saving_makes_version_4", async () => {
    await mount("nori-kitchen");
    expect(main().queryByRole("button", { name: "Save changes" })).toBeNull();
    editTagline("Slow broth, small plates");
    expect(main().getByText("Unsaved changes")).toBeInTheDocument();
    expect(main().getAllByText("Edited by you").length).toBeGreaterThanOrEqual(1);
    fireEvent.click(btn(/^Done/));
    expect(main().getAllByText("Slow broth, small plates").length).toBeGreaterThanOrEqual(1);
    fireEvent.click(btn("Save changes"));
    expect(await screen.findByText("Saved as version 4")).toBeInTheDocument();
    await waitFor(() => expect(main().queryByRole("button", { name: "Save changes" })).toBeNull());
  });

  test("ac9_discard_asks_before_throwing_edits_away", async () => {
    await mount("nori-kitchen");
    editTagline("Something else");
    fireEvent.click(btn("Discard"));
    const confirm = await screen.findByRole("alertdialog");
    expect(within(confirm).getByText("Discard your changes?")).toBeInTheDocument();
    fireEvent.click(within(confirm).getByRole("button", { name: "Keep editing" }));
    expect(main().getByText("Unsaved changes")).toBeInTheDocument();
    fireEvent.click(btn("Discard"));
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Discard changes",
      }),
    );
    await waitFor(() => expect(main().queryByText("Unsaved changes")).toBeNull());
  });

  test("ac9_done_validates_the_section_and_keeps_it_open_with_the_error_and_focus", async () => {
    await mount("nori-kitchen");
    openSection("Basics");
    change(/^Name$/, "");
    fireEvent.click(btn(/^Done/));
    expect(await main().findByText("Enter the brand name.")).toBeInTheDocument();
    expect(btn(/^Done/)).toBeInTheDocument();
    await waitFor(() => expect(main().getAllByLabelText(/^Name$/)[0]).toHaveFocus());
    expect(main().getAllByLabelText(/^Name$/)[0]).toHaveAttribute("aria-invalid", "true");
  });

  test("ac9_an_empty_name_blocks_the_save_and_says_what_to_enter", async () => {
    await mount("nori-kitchen");
    openSection("Basics");
    change(/^Name$/, "");
    fireEvent.click(btn("Save changes"));
    expect(await main().findByText("Enter the brand name.")).toBeInTheDocument();
    expect(screen.queryByText(/Saved as version/)).toBeNull();
  });

  test("ac9_a_list_at_its_minimum_explains_why_remove_is_disabled", async () => {
    await mount("nori-kitchen");
    openSection("Audiences");
    const disabled = main()
      .getAllByRole("button", { name: /^Remove/ })
      .filter((b) => (b as HTMLButtonElement).disabled);
    expect(disabled.length).toBeGreaterThanOrEqual(1);
    // The tooltip sits on a wrapping span, since a disabled button can't be focused.
    const wrapper = disabled[0].parentElement!;
    fireEvent.focus(wrapper);
    fireEvent.pointerMove(wrapper);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Keep at least 2 audiences");
  });

  test("ac9_re_crawl_runs_on_nori_and_is_refused_while_a_draft_waits_on_pulse", async () => {
    await mount("nori-kitchen");
    fireEvent.click(btn("Re-crawl website"));
    expect(await main().findByText("Re-crawling norikitchen.example")).toBeInTheDocument();
    expect(
      await screen.findByText(
        "No changes found. Your profile is up to date.",
        {},
        { timeout: 20000 },
      ),
    ).toBeInTheDocument();
    cleanup();
    await mount("pulse-club");
    fireEvent.click(btn("Re-crawl website"));
    expect(
      await screen.findByText("A draft is already waiting. Accept or discard it first."),
    ).toBeInTheDocument();
  }, 30000);

  test("ac9_loading_and_load_error_states_are_reachable_from_the_pill", async () => {
    await mount("nori-kitchen");
    show("Loading");
    await waitFor(() => expect(document.querySelector('[aria-busy="true"]')).not.toBeNull());
    show("Load error");
    expect(await main().findByText("Couldn't load the profile")).toBeInTheDocument();
    fireEvent.click(btn("Try again"));
    expect(await main().findByRole("heading", { name: "Basics" })).toBeInTheDocument();
  });
});

describe("FR-B7 ac10 a brand made without a website", () => {
  test("ac10_fresh_start_shows_no_evidence_and_no_re_crawl", async () => {
    await mount("fresh-start");
    expect(main().queryAllByRole("button", { name: /^Evidence for / })).toHaveLength(0);
    expect(main().queryByRole("button", { name: "Re-crawl website" })).toBeNull();
    expect(main().getAllByText("Added by you").length).toBeGreaterThanOrEqual(1);
    expect(main().queryByText("Low confidence")).toBeNull();
    expect(main().queryByText("High confidence")).toBeNull();
    const index = main().getByRole("navigation", { name: "Profile sections" });
    expect(index).not.toHaveTextContent("needs a look");
  });
});

describe("FR-B5 ac13 versions, diff, draft and conflict", () => {
  test("ac13_two_versions_of_nori_kitchen_can_be_compared", async () => {
    await mount("nori-kitchen");
    fireEvent.click(btn("Versions"));
    const sheet = await screen.findByRole("dialog");
    expect(within(sheet).getByText("Version 3")).toBeInTheDocument();
    expect(within(sheet).getByText("Current")).toBeInTheDocument();
    expect(within(sheet).getByText("Version 1")).toBeInTheDocument();
    // Rows read "14 Oct, Ken Ito", not a dotted line.
    expect(within(sheet).getByText("14 Oct, Ken Ito")).toBeInTheDocument();
    expect(sheet.textContent).not.toContain("·");
    const compare = within(sheet).getAllByRole("button", { name: "Compare with current" });
    fireEvent.click(compare[compare.length - 1]);
    expect(await main().findByRole("heading", { name: "Compare versions" })).toBeInTheDocument();
    expect(main().getByText(/3 fields changed/)).toBeInTheDocument();
    expect(main().getAllByText("Tagline").length).toBeGreaterThanOrEqual(1);
    expect(main().getAllByText("Removed").length).toBeGreaterThanOrEqual(1);
    expect(main().getAllByText("Added").length).toBeGreaterThanOrEqual(1);
    // The compare view replaces the sections but not the brand sheet.
    expect(main().queryByRole("heading", { level: 2, name: "Basics" })).toBeNull();
    expect(main().getAllByRole("list", { name: "Brand colours" }).length).toBeGreaterThanOrEqual(1);
    expect(main().getAllByRole("combobox").length).toBeGreaterThanOrEqual(2); // From and To
    fireEvent.click(btn("Back to profile"));
    expect(await main().findByRole("heading", { name: "Basics" })).toBeInTheDocument();
  });

  test("ac13_pulse_club_draft_can_be_diffed_and_accepted", async () => {
    await mount("pulse-club");
    expect(main().getByText("A re-crawl found changes")).toBeInTheDocument();
    fireEvent.click(btn("Review draft"));
    expect(await main().findByRole("heading", { name: "Compare versions" })).toBeInTheDocument();
    fireEvent.click(btn("Accept draft"));
    expect(await screen.findByText("Draft accepted. It's now version 3.")).toBeInTheDocument();
    expect(main().queryByText("A re-crawl found changes")).toBeNull();
    expect(main().queryByRole("heading", { name: "Compare versions" })).toBeNull();
  });

  test("ac13_pulse_club_draft_can_be_discarded_after_a_confirmation", async () => {
    await mount("pulse-club");
    fireEvent.click(btn("Review draft"));
    await main().findByRole("heading", { name: "Compare versions" });
    fireEvent.click(btn("Discard draft"));
    const confirm = await screen.findByRole("alertdialog");
    expect(within(confirm).getByText("Discard this draft?")).toBeInTheDocument();
    expect(
      within(confirm).getByText("The changes from the re-crawl will be lost."),
    ).toBeInTheDocument();
    fireEvent.click(within(confirm).getByRole("button", { name: "Discard draft" }));
    expect(await screen.findByText("Draft discarded")).toBeInTheDocument();
    expect(main().queryByText("A re-crawl found changes")).toBeNull();
  });

  test("ac13_conflicting_edit_is_reachable_from_the_pill_and_says_what_to_do", async () => {
    await mount("nori-kitchen");
    await flip("Someone else saves first");
    editTagline("Slow broth, small plates");
    fireEvent.click(btn("Save changes"));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Ken Ito saved a newer version")).toBeInTheDocument();
    expect(
      within(dialog).getByText(/Compare first so you don.t undo their changes/),
    ).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Compare versions" })).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Save my changes as version 5" }));
    expect(await screen.findByText("Saved as version 5")).toBeInTheDocument();
  });
});

describe("NFR-U3 ac18 profile copy", () => {
  test("ac18_no_exclamation_marks", async () => {
    await mount("nori-kitchen");
    expect(screen.getByRole("main").textContent).not.toContain("!");
  });
});
