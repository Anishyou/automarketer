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
const edit = (label: string | RegExp, value: string) =>
  fireEvent.change(main().getAllByLabelText(label)[0], { target: { value } });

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
    }
    for (const label of [
      /^Name$/, /^Tagline$/, /^Description$/, /^Industry$/, /^Products and services$/,
      /^Audiences$/, /^Tone$/, /^Do$/, /^Don.t$/, /^Colours$/, /^Logo$/, /^Fonts$/,
      /^Locations$/, /^Languages$/, /^Offers and events$/, /^Hashtags$/, /^Competitors$/,
    ]) {
      expect(main().getAllByText(label).length, String(label)).toBeGreaterThanOrEqual(1);
    } // prettier-ignore
    expect(screen.getByRole("main").textContent).toMatch(
      /Nori Kitchen · norikitchen\.example · Version 3, saved 14 Oct by Ken Ito/,
    );
  });

  test("ac9_low_confidence_fields_are_marked_and_explained", async () => {
    await mount("nori-kitchen");
    expect(main().getAllByText("Low confidence").length).toBeGreaterThanOrEqual(3);
    expect(
      main().getAllByText("We weren't sure about this. Check it before you rely on it.").length,
    ).toBeGreaterThanOrEqual(3);
    expect(main().getAllByText("High confidence").length).toBeGreaterThanOrEqual(1);
  });

  test("ac9_each_field_has_an_evidence_popover_with_a_page_url_and_a_snippet", async () => {
    await mount("nori-kitchen");
    const triggers = main().getAllByRole("button", { name: /^Evidence for / });
    expect(triggers.length).toBeGreaterThanOrEqual(16);
    fireEvent.click(triggers[0]);
    const pop = await screen.findByRole("dialog");
    expect(within(pop).getByText(/https:\/\/norikitchen\.example\//)).toBeInTheDocument();
    const quote = pop.querySelector("blockquote");
    expect(quote?.textContent?.length ?? 0).toBeGreaterThan(10);
    expect(within(pop).getByText(/confidence \(0\.\d+\)/)).toBeInTheDocument();
    fireEvent.keyDown(pop, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});

describe("FR-B7 ac10 a brand made without a website", () => {
  test("ac10_fresh_start_shows_no_evidence_and_no_re_crawl", async () => {
    await mount("fresh-start");
    expect(main().queryAllByRole("button", { name: /^Evidence for / })).toHaveLength(0);
    expect(main().queryByRole("button", { name: "Re-crawl website" })).toBeNull();
    expect(main().getAllByText("Added by you").length).toBeGreaterThanOrEqual(1);
    expect(main().queryByText("Low confidence")).toBeNull();
    expect(screen.getByRole("main").textContent).toMatch(
      /Fresh Start · No website · Version 1, saved 20 Oct by Maya Sato/,
    );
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
    const compare = within(sheet).getAllByRole("button", { name: "Compare with current" });
    fireEvent.click(compare[compare.length - 1]);
    expect(await main().findByRole("heading", { name: "Compare versions" })).toBeInTheDocument();
    expect(main().getByText(/3 fields changed/)).toBeInTheDocument();
    expect(main().getByRole("heading", { name: "Tagline" })).toBeInTheDocument();
    expect(main().getAllByText("Removed").length).toBeGreaterThanOrEqual(1);
    expect(main().getAllByText("Added").length).toBeGreaterThanOrEqual(1);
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

  test("ac13_conflicting_edit_is_reachable_and_says_what_to_do", async () => {
    await mount("nori-kitchen");
    fireEvent.click(main().getByRole("switch", { name: "Someone else saves first" }));
    edit("Tagline", "Slow broth, small plates");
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

describe("FR-B4 ac9 editing and saving", () => {
  test("ac9_editing_shows_the_save_bar_and_saving_makes_version_4", async () => {
    await mount("nori-kitchen");
    expect(main().queryByRole("button", { name: "Save changes" })).toBeNull();
    edit("Tagline", "Slow broth, small plates");
    expect(main().getByText("Unsaved changes")).toBeInTheDocument();
    expect(main().getAllByText("Edited by you").length).toBeGreaterThanOrEqual(1);
    fireEvent.click(btn("Save changes"));
    expect(await screen.findByText("Saved as version 4")).toBeInTheDocument();
    await waitFor(() => expect(main().queryByRole("button", { name: "Save changes" })).toBeNull());
  });

  test("ac9_discard_asks_before_throwing_edits_away", async () => {
    await mount("nori-kitchen");
    edit("Tagline", "Something else");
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

  test("ac9_an_empty_name_blocks_the_save_and_says_what_to_enter", async () => {
    await mount("nori-kitchen");
    edit(/^Name$/, "");
    fireEvent.click(btn("Save changes"));
    expect(await main().findByText("Enter the brand name.")).toBeInTheDocument();
    expect(screen.queryByText(/Saved as version/)).toBeNull();
  });

  test("ac9_re_crawl_runs_on_nori_and_is_refused_while_a_draft_waits_on_pulse", async () => {
    await mount("nori-kitchen");
    fireEvent.click(btn("Re-crawl website"));
    expect(await main().findByText("Re-crawling norikitchen.example")).toBeInTheDocument();
    expect(
      await screen.findByText(
        "No changes found. Your profile is up to date.",
        {},
        { timeout: 8000 },
      ),
    ).toBeInTheDocument();
    cleanup();
    await mount("pulse-club");
    fireEvent.click(btn("Re-crawl website"));
    expect(
      await screen.findByText("A draft is already waiting. Accept or discard it first."),
    ).toBeInTheDocument();
  }, 20000);

  test("ac9_loading_and_load_error_states_are_reachable", async () => {
    await mount("nori-kitchen");
    choose(/Show/, "Loading");
    await waitFor(() => expect(document.querySelector('[aria-busy="true"]')).not.toBeNull());
    choose(/Show/, "Load error");
    expect(await main().findByText("Couldn't load the profile")).toBeInTheDocument();
    fireEvent.click(btn("Try again"));
    expect(await main().findByRole("heading", { name: "Basics" })).toBeInTheDocument();
  });
});

describe("NFR-U3 ac18 profile copy", () => {
  test("ac18_no_exclamation_marks", async () => {
    await mount("nori-kitchen");
    expect(screen.getByRole("main").textContent).not.toContain("!");
  });
});
