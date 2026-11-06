/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
// @ts-ignore module is built by this job
import * as LayoutModule from "../layout";

const nav = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/prototype/onboarding",
  useRouter: () => ({ push: nav.push, replace: nav.push, prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Comp<P> = (props: P) => unknown;
const Page = PageModule.default as unknown as Comp<object>;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;

async function node<P extends object>(C: Comp<P>, props: P): Promise<ReactNode> {
  if (C.constructor.name === "AsyncFunction") return (await C(props)) as ReactNode;
  return createElement(C as ComponentType<P>, props);
}
const mount = async () => render(await node(Layout, { children: await node(Page, {}) }));

beforeEach(() => {
  nav.push.mockReset();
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

const SLOW = { timeout: 15000 };
// An h1 is found by the start of its name: the Strategy h1 carries a "Proposed" badge after the title.
const h1 = (name: string) =>
  screen.findByRole("heading", { level: 1, name: (n: string) => n.startsWith(name) }, SLOW);
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const url = () => screen.getByLabelText("Website") as HTMLInputElement;
const rail = () => screen.getByRole("navigation", { name: "Setup steps" });
const reviewEnabled = () =>
  waitFor(() => expect(screen.getByRole("button", { name: "Review profile" })).toBeEnabled(), SLOW);

function choose(name: RegExp | string, option: RegExp | string) {
  const trigger = screen.getByRole("combobox", { name });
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

// A link goes where it says; a button must navigate with the router.
function expectGoes(el: HTMLElement, href: string) {
  if (el.getAttribute("href")) return expect(el).toHaveAttribute("href", href);
  fireEvent.click(el);
  expect(nav.push).toHaveBeenCalledWith(href);
}

const linkOrButton = (name: string, root: { queryByRole: typeof screen.queryByRole } = screen) =>
  (root.queryByRole("link", { name }) ?? root.queryByRole("button", { name }))!;

// The scenarios live in the Prototype states pill. Picking one fills the address and focuses it.
async function scenario(label: string, address: string) {
  if (!screen.queryByRole("button", { name: label }))
    fireEvent.click(screen.getByRole("button", { name: "Prototype states" }));
  fireEvent.click(await screen.findByRole("button", { name: label }));
  await waitFor(() => expect(url().value).toBe(address));
}

async function crawl(label: string, address: string) {
  await scenario(label, address);
  fireEvent.click(await screen.findByRole("button", { name: "Read my website" }));
}

async function toProfileStep() {
  await mount();
  await crawl("Works", "norikitchen.example");
  await reviewEnabled();
  click("Review profile");
  return h1("Check your brand profile");
}

async function toStrategyStepWithoutAWebsite() {
  await mount();
  click("I don't have a website");
  await h1("Tell us about your business");
  fireEvent.change(screen.getByLabelText("Business name"), { target: { value: "Fresh Start" } });
  fireEvent.change(screen.getByLabelText("What you do"), { target: { value: "A salon." } });
  choose(/Industry/, "Salon or spa");
  click("Continue");
  return h1("Choose how you'll post");
}

describe("FR-M1 ac3 onboarding renders without the shell", () => {
  test("ac3_onboarding_starts_on_the_website_step_with_an_h1_and_no_shell", async () => {
    await mount();
    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading).toHaveTextContent("What's your website?");
    expect(heading).not.toHaveTextContent(/designed yet/);
    expect(document.querySelector('[data-slot="sidebar-nav"]')).toBeNull();
    expect(document.querySelector('[data-slot="tab-bar"]')).toBeNull();
    expect(screen.getByText(/Step 1 of 6/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Back" })).toBeNull();
    expect(
      screen.getByText("We'll read it to learn your brand. It takes about a minute."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Website")).toHaveAttribute("placeholder", "yourbusiness.com");
  });
});

describe("FR-M3 ac3 the step rail", () => {
  test("ac3_the_rail_lists_six_steps_marks_the_current_one_and_only_done_steps_are_buttons", async () => {
    await mount();
    const steps = Array.from(rail().querySelectorAll("ol > li")).map((li) => li.textContent);
    expect(steps).toHaveLength(6);
    ["Website", "Profile", "Strategy", "Accounts", "Photos", "First calendar"].forEach((name, i) =>
      expect(steps[i], name).toContain(name),
    );
    const current = rail().querySelectorAll('[aria-current="step"]');
    expect(current).toHaveLength(1);
    expect(current[0]).toHaveTextContent("Website");
    // Upcoming steps are not interactive.
    expect(within(rail()).queryAllByRole("button")).toHaveLength(0);
    expect(within(rail()).queryAllByRole("link")).toHaveLength(0);
  });

  test("ac3_the_rail_shows_five_steps_on_the_no_website_path", async () => {
    await mount();
    click("I don't have a website");
    await h1("Tell us about your business");
    const steps = Array.from(rail().querySelectorAll("ol > li")).map((li) => li.textContent);
    expect(steps).toHaveLength(5);
    expect(steps[0]).toContain("Your business");
    expect(rail().querySelector('[aria-current="step"]')).toHaveTextContent("Your business");
  });
});

describe("FR-B1 ac7 website step", () => {
  test("ac7_empty_and_malformed_addresses_show_errors_and_do_not_crawl", async () => {
    await mount();
    click("Read my website");
    expect(await screen.findByText("Enter your website address.")).toBeInTheDocument();
    fireEvent.change(url(), { target: { value: "not a url" } });
    click("Read my website");
    expect(
      await screen.findByText(
        "That doesn't look like a web address. Try something like yourbusiness.com.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("What's your website?");
  });

  test("ac7_scenarios_are_in_the_prototype_states_pill_not_on_the_page", async () => {
    await mount();
    expect(screen.queryByRole("button", { name: "Works" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Site blocks us" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Prototype states" }));
    expect(
      await screen.findByText("Pick a scenario. It fills in the address."),
    ).toBeInTheDocument();
    for (const b of ["Works", "Typo in address", "Site blocks us", "Site too slow"]) {
      expect(screen.getByRole("button", { name: b }), b).toBeInTheDocument();
    }
  });

  test("ac7_a_scenario_fills_the_address_and_focuses_the_field", async () => {
    await mount();
    for (const [label, address] of [
      ["Works", "norikitchen.example"],
      ["Typo in address", "norikitchen.exmaple"],
      ["Site blocks us", "members-only.example"],
      ["Site too slow", "slow-site.example"],
    ]) {
      await scenario(label, address);
      await waitFor(() => expect(url()).toHaveFocus());
    }
  });

  test("ac8_typing_a_different_address_after_a_scenario_clears_the_scenario", async () => {
    await mount();
    await scenario("Site blocks us", "members-only.example");
    fireEvent.change(url(), { target: { value: "norikitchen.example" } });
    click("Read my website");
    expect(await h1("Reading norikitchen.example")).toBeInTheDocument();
    await reviewEnabled();
  }, 30000);

  test("ac7_cancelling_a_crawl_returns_to_the_website_step_with_the_address_kept", async () => {
    await mount();
    await crawl("Works", "norikitchen.example");
    expect(await h1("Reading norikitchen.example")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Review profile" })).toBeDisabled();
    click("Cancel");
    expect(await h1("What's your website?")).toBeInTheDocument();
    expect(url().value).toBe("norikitchen.example");
  });
});

describe("FR-B1 ac7 reading is the one moment the brand sheet forms", () => {
  test("ac7_the_sheet_forms_while_pages_are_read_then_the_page_says_it_is_ready", async () => {
    await mount();
    await crawl("Works", "norikitchen.example");
    expect(await h1("Reading norikitchen.example")).toBeInTheDocument();
    expect(
      screen.getByText("This takes about a minute. Watch your profile take shape."),
    ).toBeInTheDocument();
    // While forming: the sheet is busy and the colours are not there yet.
    expect(document.querySelector('[aria-busy="true"]')).not.toBeNull();
    expect(screen.queryByRole("list", { name: "Brand colours" })).toBeNull();
    expect(screen.getByRole("heading", { level: 2, name: "Pages read" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Found so far" })).toBeInTheDocument();
    expect(screen.getAllByRole("progressbar").length).toBeGreaterThanOrEqual(1);

    // Parts fade in as their group lands: the colours come before the end.
    const colours = await screen.findByRole("list", { name: "Brand colours" }, SLOW);
    const items = within(colours).getAllByRole("listitem");
    expect(items).toHaveLength(3);
    expect(items[0]).toHaveTextContent(/Colour\s*#1F3A2E/);

    // The live region announces the end; the h1 changes and nothing steals focus.
    const done = await screen.findByText("Profile ready. 12 pages read.", {}, SLOW);
    expect(done.closest("[aria-live]")).not.toBeNull();
    expect(await h1("We've read norikitchen.example")).not.toHaveFocus();
    expect(document.querySelector('[aria-busy="true"]')).toBeNull();
    expect(screen.getByRole("button", { name: "Review profile" })).toBeEnabled();
    expect(document.body.textContent).not.toContain("·");
  }, 40000);
});

describe("FR-B1 ac8 crawl failures each offer a way forward", () => {
  test("ac8_bad_url_offers_edit_address_and_continue_without_a_website", async () => {
    await mount();
    await crawl("Typo in address", "norikitchen.exmaple");
    expect(await h1("We couldn't find norikitchen.exmaple")).toBeInTheDocument();
    expect(screen.getByText("Check the address for typos and try again.")).toBeInTheDocument();
    const retry = screen.getByRole("button", { name: "Edit address" });
    const skip = screen.getByRole("button", { name: "Continue without a website" });
    // The retry comes first, then the way around it, and the sheet is gone.
    expect(retry.compareDocumentPosition(skip) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Brand colours" })).toBeNull();
    click("Edit address");
    expect(await h1("What's your website?")).toBeInTheDocument();
    expect(url().value).toBe("norikitchen.exmaple");
  }, 30000);

  test("ac8_blocked_site_offers_try_another_address_and_continue_without_a_website", async () => {
    await mount();
    await crawl("Site blocks us", "members-only.example");
    expect(await h1("members-only.example doesn't let us read it")).toBeInTheDocument();
    expect(screen.getByText(/The site blocks automated visitors/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue without a website" })).toBeInTheDocument();
    click("Try another address");
    expect(await h1("What's your website?")).toBeInTheDocument();
  }, 30000);

  test("ac8_timeout_offers_try_again_which_succeeds_the_second_time", async () => {
    await mount();
    await crawl("Site too slow", "slow-site.example");
    expect(await h1("slow-site.example took too long to answer")).toBeInTheDocument();
    expect(screen.getByText(/We read 3 pages before it stopped answering/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue without a website" })).toBeInTheDocument();
    click("Try again");
    await reviewEnabled();
  }, 40000);

  test("ac8_continue_without_a_website_after_a_failure_goes_to_the_business_step", async () => {
    await mount();
    await crawl("Site blocks us", "members-only.example");
    await h1("members-only.example doesn't let us read it");
    click("Continue without a website");
    expect(await h1("Tell us about your business")).toBeInTheDocument();
    expect(screen.getByText(/Step 1 of 5/)).toBeInTheDocument();
  }, 30000);
});

describe("FR-B7 ac10 no-website path", () => {
  test("ac10_business_step_validates_then_the_same_later_steps_end_at_fresh_start", async () => {
    await mount();
    click("I don't have a website");
    expect(await h1("Tell us about your business")).toBeInTheDocument();
    click("Continue");
    expect(await screen.findByText("Enter your business name.")).toBeInTheDocument();
    expect(screen.getByText("Describe what you do in a sentence or two.")).toBeInTheDocument();
    expect(screen.getByText("Choose an industry.")).toBeInTheDocument();
    const name = screen.getByLabelText("Business name");
    expect(name).toHaveAttribute("aria-invalid", "true");
    expect(name).toHaveAccessibleDescription("Enter your business name.");
    expect(screen.getByRole("combobox", { name: /Industry/ })).toHaveAccessibleDescription(
      "Choose an industry.",
    );
    await waitFor(() => expect(name).toHaveFocus());

    fireEvent.change(screen.getByLabelText("Business name"), { target: { value: "Fresh Start" } });

    fireEvent.change(screen.getByLabelText("What you do"), {
      target: { value: "A neighbourhood salon in Ancoats." },
    });
    choose(/Industry/, "Salon or spa");
    click("Continue");
    expect(await h1("Choose how you'll post")).toBeInTheDocument();
    expect(screen.getByText(/Step 2 of 5/)).toBeInTheDocument();
    expect(screen.getAllByLabelText(/Pillar name/).length).toBe(4);

    click("Back");
    expect(await h1("Tell us about your business")).toBeInTheDocument();
    expect(screen.getByLabelText("Business name")).toHaveValue("Fresh Start");
    expect(screen.getByLabelText("What you do")).toHaveValue("A neighbourhood salon in Ancoats.");
    click("Continue");
    await h1("Choose how you'll post");
    click("Continue");

    expect(await h1("Connect your accounts")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue" })).toBeDisabled();
    click("Skip for now");
    expect(await h1("Ask for real photos")).toBeInTheDocument();
    click("Skip for now");
    expect(await h1("Your first 4 weeks")).toBeInTheDocument();
    expect(screen.getByText(/12 posts planned/)).toBeInTheDocument();
    expect(
      screen.getAllByRole("heading", { level: 2, name: /^Week of \d{1,2} \w{3}$/ }),
    ).toHaveLength(4);
    expect(screen.getAllByText(/^Why now:/)).toHaveLength(12);
    expectGoes(linkOrButton("Go to calendar"), "/prototype/brands/fresh-start/calendar");
  }, 30000);

  test("ac10_logo_or_photos_are_picked_as_thumbnails_with_a_remove_button_each", async () => {
    await mount();
    click("I don't have a website");
    await h1("Tell us about your business");
    expect(screen.getByText("Logo or photos")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Choose files" })).toBeInTheDocument();
    const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
    const f = (name: string) => new File(["x"], name, { type: "image/png" });
    fireEvent.change(input, { target: { files: [f("logo.png"), f("shopfront.png")] } });
    const remove = await screen.findAllByRole("button", { name: /^Remove/ });
    expect(remove).toHaveLength(2);
    fireEvent.click(remove[0]);
    await waitFor(() => expect(screen.getAllByRole("button", { name: /^Remove/ })).toHaveLength(1));
  });
});

describe("FR-B4 ac9 profile step", () => {
  test("ac9_the_sheet_the_warning_and_show_me_open_the_first_low_confidence_section", async () => {
    const heading = await toProfileStep();
    expect(heading).toHaveFocus();
    expect(screen.getByText(/Step 2 of 6/)).toBeInTheDocument();
    expect(
      screen.getByText(
        "This is what we learned. Fix anything that's off; you can change it later too.",
      ),
    ).toBeInTheDocument();
    // The same sheet that formed, now complete and static.
    const colours = screen.getAllByRole("list", { name: "Brand colours" })[0];
    expect(within(colours).getAllByRole("listitem")).toHaveLength(3);
    expect(document.querySelector('[aria-busy="true"]')).toBeNull();

    expect(screen.getByText("3 fields need a look")).toBeInTheDocument();
    expect(
      screen.getByText("We weren't sure about these. Check them before you continue."),
    ).toBeInTheDocument();
    expect(screen.getAllByText("Low confidence").length).toBeGreaterThanOrEqual(3);

    // Sections read like content, each with an Edit button.
    expect(screen.queryByLabelText("Tagline")).toBeNull();
    expect(screen.getByRole("button", { name: "Edit Basics" })).toBeInTheDocument();
    click("Show me");
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Edit Audiences" })).toBeNull(),
    );
    expect(screen.getByRole("button", { name: "Edit Basics" })).toBeInTheDocument();
    const focused = document.activeElement as HTMLElement;
    expect(focused).not.toBe(document.body);
    expect(focused.closest('[data-slot="card"]')).toHaveTextContent(/Audiences/);
    expect(document.body.textContent).not.toContain("·");
  }, 40000);

  test("ac9_evidence_shows_a_page_url_a_quote_and_the_confidence", async () => {
    await toProfileStep();
    fireEvent.click(screen.getAllByRole("button", { name: /^Evidence for / })[0]);
    const pop = await screen.findByRole("dialog");
    expect(within(pop).getByText(/https:\/\/norikitchen\.example\//)).toBeInTheDocument();
    expect(within(pop).getByText(/confidence \(0\.\d+\)/)).toBeInTheDocument();
    expect((pop.textContent ?? "").length).toBeGreaterThan(50);
    fireEvent.keyDown(pop, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  }, 40000);
});

describe("FR-B1 ac7 J1 every wizard step in order", () => {
  test("ac7_website_to_first_calendar_with_back_and_the_rail_keeping_values_and_both_skips_available", async () => {
    await mount();
    await crawl("Works", "norikitchen.example");
    expect(await h1("Reading norikitchen.example")).toBeInTheDocument();
    await reviewEnabled();
    click("Review profile");

    // Profile: edit one section in place; Continue keeps what is typed even if the section is open.
    await h1("Check your brand profile");
    click("Edit Basics");
    fireEvent.change(await screen.findByLabelText("Tagline"), {
      target: { value: "Broth worth the walk" },
    });
    click("Continue");

    // Strategy: proposed defaults, a goal radio group, a live summary line
    const strategy = await h1("Choose how you'll post");
    expect(strategy).toHaveFocus();
    expect(screen.getAllByText("Proposed").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole("radiogroup", { name: "Main goal" })).toBeInTheDocument();
    const summary = screen.getByText(/^16 posts every 4 weeks on /);
    expect(summary).toHaveTextContent(
      /^16 posts every 4 weeks on Instagram, Facebook and Google Business\.?$/,
    );
    expect(summary).toHaveAttribute("aria-live", "polite");
    click("Continue");

    // Accounts: needs one connection, can be skipped
    expect(await h1("Connect your accounts")).toHaveFocus();
    expect(
      screen.getByText(
        "We post through our publishing partner. You can do this later in settings.",
      ),
    ).toBeInTheDocument();
    expect(screen.getAllByText("Not connected")).toHaveLength(3);
    expect(screen.getByRole("button", { name: "Continue" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Skip for now" })).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: /^Connect/ })[0]);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Connect Instagram")).toBeInTheDocument();
    expect(within(dialog).getByText("@norikitchen")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Allow" }));
    expect(await screen.findByText("Instagram connected")).toBeInTheDocument();
    expect(screen.getByText("Connected")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Disconnect" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue" })).toBeEnabled();

    // The rail jumps back with the typed tagline and the connection kept
    fireEvent.click(within(rail()).getByRole("button", { name: "Profile, done, go back" }));
    await h1("Check your brand profile");
    expect(screen.getAllByText("Broth worth the walk").length).toBeGreaterThanOrEqual(1);
    click("Continue");
    await h1("Choose how you'll post");
    click("Back");
    await h1("Check your brand profile");
    click("Continue");
    await h1("Choose how you'll post");
    click("Continue");
    await h1("Connect your accounts");
    expect(screen.getByText("Connected")).toBeInTheDocument();
    click("Continue");

    // Photo request: send a link, open it, optional PIN; Skip for now goes once it is sent
    expect(await h1("Ask for real photos")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Real photos beat AI images. We'll text or email the owner a link; they pick photos from their phone.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Skip for now" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue" })).toBeDisabled();
    expect(screen.getByLabelText("Send to")).toHaveValue("owner@norikitchen.example");
    fireEvent.click(screen.getByRole("checkbox", { name: "Protect with a PIN" }));
    expect(screen.getByText("PIN 4821. Share it with them separately.")).toBeInTheDocument();
    click("Send link");
    expect(await screen.findByText("Link sent to owner@norikitchen.example")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open link" })).toHaveAttribute(
      "href",
      "/prototype/p/nori-kitchen-pin",
    );
    expect(screen.queryByRole("button", { name: "Skip for now" })).toBeNull();
    click("Continue");

    // First calendar: an agenda of four weeks
    expect(await h1("Your first 4 weeks")).toBeInTheDocument();
    expect(
      screen.getByText(/16 posts planned\. Nothing is posted until you approve it\./),
    ).toBeInTheDocument();
    expect(screen.getByText("Times in London time.")).toBeInTheDocument();
    const weeks = screen.getAllByRole("heading", { level: 2, name: /^Week of \d{1,2} \w{3}$/ });
    expect(weeks).toHaveLength(4);
    expect(weeks[0]).toHaveTextContent("Week of 26 Oct");
    expect(screen.getAllByText("4 posts")).toHaveLength(4);
    expect(screen.getAllByText(/^Why now:/)).toHaveLength(16);
    expect(screen.getByText(/Step 6 of 6/)).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("·");
    expectGoes(linkOrButton("Go to calendar"), "/prototype/brands/nori-kitchen/calendar");
  }, 90000);

  test("ac7_the_rail_can_return_to_the_website_with_the_address_kept", async () => {
    await toProfileStep();
    fireEvent.click(within(rail()).getByRole("button", { name: "Website, done, go back" }));
    await h1("What's your website?");
    expect(url().value).toBe("norikitchen.example");
    // The address was already read, so the way forward is Continue, not another crawl.
    expect(screen.getByRole("button", { name: "Continue" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Read my website" })).toBeNull();
  }, 40000);

  test("ac7_accounts_and_photos_can_each_be_skipped", async () => {
    await toProfileStep();
    click("Continue");
    await h1("Choose how you'll post");
    click("Continue");
    await h1("Connect your accounts");
    click("Skip for now");
    await h1("Ask for real photos");
    click("Skip for now");
    expect(await h1("Your first 4 weeks")).toBeInTheDocument();
    expectGoes(linkOrButton("Go to calendar"), "/prototype/brands/nori-kitchen/calendar");
  }, 60000);
});

describe("FR-D1 ac7 strategy step", () => {
  test("ac7_continue_is_blocked_while_the_mix_does_not_add_up", async () => {
    await toStrategyStepWithoutAWebsite();
    fireEvent.change(screen.getByLabelText(/^Videos$/), { target: { value: "10" } });
    click("Continue");
    expect(
      await screen.findByText("Make the mix add up to 100 %. It's 110 % now."),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Choose how you'll post");
  });

  test("ac7_the_strategy_step_has_no_save_bar_of_its_own", async () => {
    await toStrategyStepWithoutAWebsite();
    expect(screen.queryByRole("button", { name: "Save strategy" })).toBeNull();
  });
});

describe("FR-M2 ac18 leaving setup", () => {
  test("ac18_exit_asks_first_and_leaves_to_the_brand_list", async () => {
    await mount();
    click("Exit");
    const confirm = await screen.findByRole("alertdialog");
    expect(within(confirm).getByText("Leave setup?")).toBeInTheDocument();
    expect(within(confirm).getByText("What you entered here won't be kept.")).toBeInTheDocument();
    fireEvent.click(within(confirm).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    click("Exit");
    const again = await screen.findByRole("alertdialog");
    expectGoes(linkOrButton("Leave setup", within(again)), "/prototype/brands");
  });

  test("ac18_no_exclamation_marks_or_middle_dots_on_the_first_step", async () => {
    await mount();
    expect(document.body.textContent).not.toContain("!");
    expect(document.body.textContent).not.toContain("·");
  });
});
