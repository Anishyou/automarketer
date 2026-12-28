/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
// @ts-ignore module is built by this job
import * as LayoutModule from "../../../layout";

const nav = vi.hoisted(() => ({ pathname: "/prototype/brands/nori-kitchen/assets" }));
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
  nav.pathname = `/prototype/brands/${id}/assets`;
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
  URL.revokeObjectURL = () => {};
});
afterEach(cleanup);

const main = () => within(screen.getByRole("main"));
const SLOW = { timeout: 9000 };
// Tiles are buttons named "{name}, {source}"; badges may follow in the name.
const TILE = /, (From the website|Uploaded|From the owner|AI generated)/;
const tiles = () => main().queryAllByRole("button", { name: TILE });

// The source filter is a row of chips (a single-select toggle group); Type and Tag stay Selects.
const chip = (name: string) =>
  (main().queryByRole("radio", { name }) ?? main().getByRole("button", { name })) as HTMLElement;
const isOn = (el: HTMLElement) =>
  el.getAttribute("data-state") === "on" ||
  el.getAttribute("aria-checked") === "true" ||
  el.getAttribute("aria-pressed") === "true";
const pickSource = (name: string) => fireEvent.click(chip(name));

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

// The Prototype states pill holds the Show select and the fail switch, outside main.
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
async function failNextFile() {
  if (!screen.queryByRole("switch", { name: "Fail the next file" }))
    fireEvent.click(screen.getByRole("button", { name: "Prototype states" }));
  fireEvent.click(await screen.findByRole("switch", { name: "Fail the next file" }));
  fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
  await waitFor(() =>
    expect(screen.queryByRole("switch", { name: "Fail the next file" })).toBeNull(),
  );
}

// Opens the tile whose sheet is titled `title`; the tile's own name may be alt text.
async function openAsset(title: RegExp) {
  for (const tile of tiles()) {
    fireEvent.click(tile);
    const dialog = await screen.findByRole("dialog");
    if (within(dialog).queryByRole("heading", { name: title })) return dialog;
    fireEvent.keyDown(dialog, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  }
  throw new Error(`no asset titled ${title}`);
}

const fileInput = () => document.querySelector<HTMLInputElement>('input[type="file"]')!;
const file = (name: string, type: string, size?: number) => {
  const f = new File(["x"], name, { type });
  if (size) Object.defineProperty(f, "size", { value: size });
  return f;
};
const upload = (...files: File[]) => fireEvent.change(fileInput(), { target: { files } });
const MB = 1024 * 1024;

describe("FR-M1 ac3 asset library renders for every fixture brand", () => {
  for (const id of ["nori-kitchen", "pulse-club", "fresh-start"]) {
    test(`ac3_assets_${id.replaceAll("-", "_")}_has_an_h1_inside_the_shell`, async () => {
      await mount(id);
      expect(main().getByRole("heading", { level: 1 })).toHaveTextContent("Assets");
      expect(document.querySelector('[data-slot="sidebar-nav"]')).not.toBeNull();
    });
  }

  test("ac3_an_unknown_brand_id_shows_not_designed_yet", async () => {
    await mount("harbour-coffee");
    expect(main().getByRole("heading", { name: /This screen isn.t designed yet/ })).toBeVisible();
  });
});

describe("FR-C2 ac14 grid and filters", () => {
  test("ac14_nori_shows_14_assets_with_the_ai_image_badge_and_the_stated_limits", async () => {
    await mount("nori-kitchen");
    expect(tiles()).toHaveLength(14);
    expect(main().getByRole("heading", { level: 2, name: "Library" })).toBeInTheDocument();
    expect(main().getByText(/14 assets/)).toBeInTheDocument();
    expect(main().getAllByText("AI image").length).toBeGreaterThanOrEqual(1);
    expect(main().getAllByText("Rights unconfirmed").length).toBeGreaterThanOrEqual(2);
    expect(main().getByText("0:15")).toBeInTheDocument();
    expect(screen.getByRole("main").textContent).toMatch(
      /Drop files anywhere on this page, or use Upload files\./,
    );
    expect(screen.getByRole("main").textContent).toMatch(
      /Images up to 25 MB, videos up to 500 MB\./,
    );
    expect(screen.getByRole("main").textContent).not.toContain("·");
  });

  test("ac14_the_header_offers_upload_files_and_request_photos", async () => {
    await mount("nori-kitchen");
    expect(main().getByRole("button", { name: "Upload files" })).toBeInTheDocument();
    expect(main().getByRole("button", { name: "Request photos" })).toBeInTheDocument();
    expect(main().queryByRole("button", { name: "Choose files" })).toBeNull();
  });

  test("ac14_source_filter_is_a_row_of_chips_that_changes_the_grid", async () => {
    await mount("nori-kitchen");
    for (const name of [
      "All sources",
      "From the website",
      "Uploaded",
      "From the owner",
      "AI generated",
    ]) {
      expect(chip(name), name).toBeInTheDocument();
    }
    expect(isOn(chip("All sources"))).toBe(true);
    expect(main().queryByRole("combobox", { name: /Source/ })).toBeNull();
    pickSource("AI generated");
    await waitFor(() => expect(tiles()).toHaveLength(1));
    expect(isOn(chip("AI generated"))).toBe(true);
    expect(isOn(chip("All sources"))).toBe(false);
    expect(main().getAllByText("AI image").length).toBeGreaterThanOrEqual(1);
    pickSource("From the owner");
    await waitFor(() => expect(tiles()).toHaveLength(5));
    pickSource("From the website");
    await waitFor(() => expect(tiles()).toHaveLength(4));
    pickSource("Uploaded");
    await waitFor(() => expect(tiles()).toHaveLength(4));
    pickSource("All sources");
    await waitFor(() => expect(tiles()).toHaveLength(14));
  });

  test("ac14_type_and_tag_filters_change_the_grid_and_filters_combine", async () => {
    await mount("nori-kitchen");
    choose(/Type/, "Videos");
    await waitFor(() => expect(tiles()).toHaveLength(1));
    choose(/Type/, "Fonts");
    await waitFor(() => expect(tiles()).toHaveLength(1));
    choose(/Type/, "All types");
    await waitFor(() => expect(tiles()).toHaveLength(14));
    choose(/Tag/, /^drinks$/i);
    await waitFor(() => {
      expect(tiles().length).toBeGreaterThanOrEqual(1);
      expect(tiles().length).toBeLessThan(14);
    });
    pickSource("AI generated");
    await waitFor(() => expect(tiles()).toHaveLength(0));
    expect(main().getByText("No assets match these filters.")).toBeInTheDocument();
    fireEvent.click(main().getAllByRole("button", { name: "Clear filters" })[0]);
    await waitFor(() => expect(tiles()).toHaveLength(14));
    expect(isOn(chip("All sources"))).toBe(true);
  });
});

describe("FR-C3 ac14 asset detail sheet", () => {
  test("ac14_sheet_shows_alt_text_four_crops_versions_and_rights", async () => {
    await mount("nori-kitchen");
    const sheet = await openAsset(/omakase.counter/i);
    const alt = within(sheet).getByRole("textbox", { name: /Alt text/ });
    expect((alt as HTMLTextAreaElement).value.length).toBeGreaterThan(0);
    for (const crop of ["1:1", "4:5", "9:16", "16:9"]) {
      expect(within(sheet).getByText(crop), crop).toBeInTheDocument();
    }
    expect(within(sheet).getByRole("heading", { name: "Crops" })).toBeInTheDocument();
    expect(within(sheet).getByRole("heading", { name: "Versions" })).toBeInTheDocument();
    expect(within(sheet).getByRole("heading", { name: "Details" })).toBeInTheDocument();
    expect(sheet.querySelector("dl")).not.toBeNull();
    expect(within(sheet).getByText("Current")).toBeInTheDocument();
    expect(within(sheet).getByText(/Uploaded by Maya Sato on 12 Oct/)).toBeInTheDocument();
    expect(within(sheet).getByText("Original")).toBeInTheDocument();
  });

  test("fr_c4_improving_a_photo_opens_the_new_version_and_the_original_stays", async () => {
    await mount("nori-kitchen");
    const sheet = await openAsset(/omakase.counter/i);
    const make = () => within(sheet).getByRole("button", { name: "Make a new version" });
    fireEvent.click(make());
    expect(within(sheet).getByText("Say in a few words what should change.")).toBeInTheDocument();
    fireEvent.change(within(sheet).getByLabelText("What should change?"), {
      target: { value: "Make the light warmer" },
    });
    fireEvent.click(make());
    expect(make()).toBeDisabled();
    expect(await screen.findByText("New version ready", {}, { timeout: 5000 })).toBeInTheDocument();
    expect(within(sheet).getByText("Version 2")).toBeInTheDocument();
    expect(within(sheet).getByText(/^Made with AI on/)).toBeInTheDocument();
    expect(within(sheet).getByRole("heading", { level: 2 })).toHaveFocus();
    fireEvent.click(within(sheet).getByRole("button", { name: "Open Original" }));
    expect(within(sheet).getByText(/Uploaded by Maya Sato/)).toBeInTheDocument();
    expect(within(sheet).getByLabelText("What should change?")).toHaveValue("");
  });

  test("ac14_alt_text_is_editable_and_empty_alt_text_is_refused", async () => {
    await mount("nori-kitchen");
    const sheet = await openAsset(/omakase.counter/i);
    const alt = within(sheet).getByRole("textbox", { name: /Alt text/ });
    fireEvent.change(alt, { target: { value: "" } });
    fireEvent.click(within(sheet).getByRole("button", { name: "Save alt text" }));
    expect(
      await within(sheet).findByText("Describe the image in a few words."),
    ).toBeInTheDocument();
    fireEvent.change(alt, { target: { value: "Chef plating nigiri at the counter" } });
    fireEvent.click(within(sheet).getByRole("button", { name: "Save alt text" }));
    expect(await screen.findByText("Alt text saved")).toBeInTheDocument();
  });

  test("ac14_a_crawled_asset_cannot_be_used_until_rights_are_confirmed", async () => {
    await mount("nori-kitchen");
    const sheet = await openAsset(/sake.shelf/i);
    expect(within(sheet).getByText("Confirm your rights to use this")).toBeInTheDocument();
    expect(
      within(sheet).getByText(/You can.t use it in posts until you confirm/),
    ).toBeInTheDocument();
    expect(within(sheet).getByText("Rights unconfirmed")).toBeInTheDocument();
    fireEvent.click(within(sheet).getByRole("checkbox", { name: /I have the rights to use this/ }));
    expect(
      await screen.findByText("Rights confirmed", { selector: "[data-slot=toast] *" }),
    ).toBeInTheDocument();
    expect(within(sheet).queryByText("Confirm your rights to use this")).toBeNull();
    expect(within(sheet).getAllByText("Rights confirmed").length).toBeGreaterThanOrEqual(1);
  });

  test("ac14_delete_asks_first_and_the_toast_offers_undo", async () => {
    await mount("nori-kitchen");
    const sheet = await openAsset(/omakase.counter/i);
    fireEvent.click(within(sheet).getByRole("button", { name: "Delete asset" }));
    const confirm = await screen.findByRole("alertdialog");
    expect(within(confirm).getByText("Delete this asset?")).toBeInTheDocument();
    fireEvent.click(within(confirm).getByRole("button", { name: "Delete asset" }));
    expect(await screen.findByText("Asset deleted")).toBeInTheDocument();
    await waitFor(() => expect(tiles()).toHaveLength(13));
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() => expect(tiles()).toHaveLength(14));
  });
});

describe("FR-C1 ac14 upload", () => {
  test("ac14_choosing_files_shows_per_file_progress_then_new_tiles", async () => {
    await mount("nori-kitchen");
    const before = main().getAllByText("Uploaded").length; // source captions under tiles
    upload(file("a.jpg", "image/jpeg"), file("b.jpg", "image/jpeg"), file("c.png", "image/png"));
    for (const n of ["a.jpg", "b.jpg", "c.png"]) expect(main().getByText(n)).toBeInTheDocument();
    expect(main().getAllByRole("progressbar").length).toBeGreaterThanOrEqual(1);
    await waitFor(() => expect(tiles()).toHaveLength(17), SLOW);
    expect(main().getAllByText("Uploaded").length).toBeGreaterThanOrEqual(before + 3);
  }, 20000);

  test("ac14_dragging_files_over_the_page_shows_the_drop_overlay_and_dropping_starts_the_upload", async () => {
    await mount("nori-kitchen");
    const target = main().getByRole("heading", { level: 1 });
    const dataTransfer = { types: ["Files"], files: [file("dropped.jpg", "image/jpeg")] };
    expect(main().queryByText("Drop to upload")).toBeNull();
    fireEvent.dragEnter(target, { dataTransfer });
    fireEvent.dragOver(target, { dataTransfer });
    expect(await main().findByText("Drop to upload")).toBeInTheDocument();
    fireEvent.drop(target, { dataTransfer });
    expect(await main().findByText("dropped.jpg")).toBeInTheDocument();
    expect(main().getAllByRole("progressbar").length).toBeGreaterThanOrEqual(1);
    await waitFor(() => expect(main().queryByText("Drop to upload")).toBeNull());
    await waitFor(() => expect(tiles()).toHaveLength(15), SLOW);
  }, 20000);

  test("ac14_too_large_and_wrong_type_files_say_what_to_do", async () => {
    await mount("nori-kitchen");
    upload(
      file("huge.jpg", "image/jpeg", 26 * MB),
      file("huge.mp4", "video/mp4", 501 * MB),
      file("notes.txt", "text/plain"),
    );
    expect(await main().findByText("Too large. Images can be up to 25 MB.")).toBeInTheDocument();
    expect(main().getByText("Too large. Videos can be up to 500 MB.")).toBeInTheDocument();
    expect(
      main().getByText("We can't use this file type. Upload images, videos, logos or fonts."),
    ).toBeInTheDocument();
  });

  test("ac14_upload_error_can_be_reached_and_retried", async () => {
    await mount("nori-kitchen");
    await failNextFile();
    upload(file("flaky.jpg", "image/jpeg"));
    const before = tiles().length;
    expect(
      await main().findByText("Couldn't upload. Check your connection and try again.", {}, SLOW),
    ).toBeInTheDocument();
    fireEvent.click(main().getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(tiles()).toHaveLength(before + 1), SLOW);
  }, 20000);
});

describe("FR-C4 ac14 empty and load states", () => {
  test("ac14_fresh_start_shows_the_empty_state_with_one_way_forward", async () => {
    await mount("fresh-start");
    expect(
      main().getByText("No photos yet. Ask the owner to send some from their phone."),
    ).toBeInTheDocument();
    expect(tiles()).toHaveLength(0);
    expect(main().getAllByRole("button", { name: "Request photos" }).length).toBeGreaterThanOrEqual(
      1,
    );
    expect(main().getByRole("button", { name: "Upload files" })).toBeInTheDocument();
    // No filters, requests or library heading when there is nothing to filter.
    expect(main().queryByText("All sources")).toBeNull();
    expect(main().queryByRole("combobox", { name: /Type/ })).toBeNull();
    expect(main().queryByRole("heading", { name: "Library" })).toBeNull();
    expect(main().queryByText("Photo requests")).toBeNull();
  });

  test("ac14_loading_and_load_error_states_are_reachable", async () => {
    await mount("nori-kitchen");
    show("Loading");
    await waitFor(() => expect(document.querySelector('[aria-busy="true"]')).not.toBeNull());
    show("Load error");
    expect(await main().findByText("Couldn't load your assets")).toBeInTheDocument();
    fireEvent.click(main().getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(tiles()).toHaveLength(14));
  });
});

describe("FR-N1 ac17 photo requests in the asset library", () => {
  test("ac16_open_requests_show_status_pin_and_a_link_to_each_request_page", async () => {
    await mount("nori-kitchen");
    expect(main().getByRole("heading", { name: "Photo requests" })).toBeInTheDocument();
    expect(main().getByText("Sent")).toBeInTheDocument();
    expect(main().getByText("12 files received")).toBeInTheDocument();
    expect(main().getByText("Expired")).toBeInTheDocument();
    expect(main().getByText(/PIN 4821/)).toBeInTheDocument();
    // Dates read as prose, and an expired request can be sent again.
    expect(main().getByText("Sent 20 Oct, expires 27 Oct")).toBeInTheDocument();
    expect(main().getByText("Sent 1 Sep, expired 8 Sep")).toBeInTheDocument();
    expect(main().getByRole("button", { name: "Send again" })).toBeInTheDocument();
    const hrefs = main()
      .getAllByRole("link", { name: /Open link/ })
      .map((a) => a.getAttribute("href"));
    expect(hrefs).toEqual(
      expect.arrayContaining([
        "/prototype/p/nori-kitchen-photos",
        "/prototype/p/nori-kitchen-pin",
        "/prototype/p/nori-kitchen-sept",
      ]),
    );
  });

  test("ac17_request_photos_sends_a_link_that_opens_the_photo_request_page", async () => {
    await mount("nori-kitchen");
    fireEvent.click(main().getByRole("button", { name: "Request photos" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "Request photos" })).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Send to")).toHaveValue("owner@norikitchen.example");
    expect(within(dialog).getByText("3 dishes you're proud of")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Send link" }));
    expect(
      await within(dialog).findByText("Link sent to owner@norikitchen.example"),
    ).toBeInTheDocument();
    expect(within(dialog).getByRole("link", { name: "Open link" })).toHaveAttribute(
      "href",
      "/prototype/p/nori-kitchen-photos",
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "Done" }));
    expect(await screen.findByText("Link sent")).toBeInTheDocument();
  });

  test("ac17_a_pin_protected_request_shows_the_pin_and_opens_the_pin_page", async () => {
    await mount("nori-kitchen");
    fireEvent.click(main().getByRole("button", { name: "Request photos" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("checkbox", { name: "Protect with a PIN" }));
    expect(
      within(dialog).getByText("PIN 4821. Share it with them separately."),
    ).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Send link" }));
    const open = await within(dialog).findByRole("link", { name: "Open link" });
    expect(open).toHaveAttribute("href", "/prototype/p/nori-kitchen-pin");
  });

  test("ac17_an_invalid_email_is_refused_with_what_to_enter", async () => {
    await mount("nori-kitchen");
    fireEvent.click(main().getByRole("button", { name: "Request photos" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Send to"), { target: { value: "nope" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Send link" }));
    expect(
      await within(dialog).findByText("Enter an email like name@example.com."),
    ).toBeInTheDocument();
  });
});

describe("FR-M5 ac3 the pill replaces the strip", () => {
  test("ac3_prototype_states_is_the_last_tab_stop_in_main_and_holds_the_fail_switch", async () => {
    await mount("nori-kitchen");
    expect(screen.queryByRole("complementary", { name: "Prototype states" })).toBeNull();
    expect(main().queryByRole("switch", { name: "Fail the next file" })).toBeNull();
    const els = Array.from(
      screen
        .getByRole("main")
        .querySelectorAll<HTMLElement>("a[href], button:not([disabled]), input, select, textarea"),
    );
    expect(els[els.length - 1]).toBe(screen.getByRole("button", { name: "Prototype states" }));
    fireEvent.click(screen.getByRole("button", { name: "Prototype states" }));
    expect(await screen.findByRole("switch", { name: "Fail the next file" })).toBeInTheDocument();
  });
});

describe("NFR-U3 ac18 asset library copy", () => {
  test("ac18_no_exclamation_marks", async () => {
    await mount("nori-kitchen");
    expect(screen.getByRole("main").textContent).not.toContain("!");
  });
});
