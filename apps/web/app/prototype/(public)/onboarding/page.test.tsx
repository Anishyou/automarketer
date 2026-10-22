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
const h1 = (name: string | RegExp) => screen.findByRole("heading", { level: 1, name }, SLOW);
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const url = () => screen.getByLabelText("Website") as HTMLInputElement;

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

async function crawl(chip: string, address: string) {
  click(chip);
  expect(url().value).toBe(address);
  click("Read my website");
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

  test("ac7_scenario_chips_fill_the_address", async () => {
    await mount();
    for (const [chip, address] of [
      ["Works", "norikitchen.example"],
      ["Typo in address", "norikitchen.exmaple"],
      ["Site blocks us", "members-only.example"],
      ["Site too slow", "slow-site.example"],
    ]) {
      click(chip);
      expect(url().value).toBe(address);
    }
  });

  test("ac7_cancelling_a_crawl_returns_to_the_website_step_with_the_address_kept", async () => {
    await mount();
    await crawl("Works", "norikitchen.example");
    expect(await h1(/Reading norikitchen\.example/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Review profile" })).toBeDisabled();
    click("Cancel");
    expect(await h1("What's your website?")).toBeInTheDocument();
    expect(url().value).toBe("norikitchen.example");
  });
});

describe("FR-B1 ac8 crawl failures each offer a way forward", () => {
  test("ac8_bad_url_offers_edit_address_and_continue_without_a_website", async () => {
    await mount();
    await crawl("Typo in address", "norikitchen.exmaple");
    expect(await h1("We couldn't find norikitchen.exmaple")).toBeInTheDocument();
    expect(screen.getByText("Check the address for typos and try again.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue without a website" })).toBeInTheDocument();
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
    await waitFor(
      () => expect(screen.getByRole("button", { name: "Review profile" })).toBeEnabled(),
      SLOW,
    );
  }, 40000);

  test("ac8_continue_without_a_website_after_a_failure_goes_to_the_business_step", async () => {
    await mount();
    await crawl("Site blocks us", "members-only.example");
    await h1(/doesn't let us read it/);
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
    expectGoes(linkOrButton("Go to calendar"), "/prototype/brands/fresh-start/calendar");
  }, 30000);
});

describe("FR-B1 ac7 J1 every wizard step in order", () => {
  test("ac7_website_to_first_calendar_with_back_keeping_values_and_both_skips_available", async () => {
    await mount();
    await crawl("Works", "norikitchen.example");

    // Crawl progress
    expect(await h1(/Reading norikitchen\.example/)).toBeInTheDocument();
    expect(screen.getByText("Pages read")).toBeInTheDocument();
    expect(screen.getByText("Your profile so far")).toBeInTheDocument();
    await waitFor(
      () => expect(screen.getByRole("button", { name: "Review profile" })).toBeEnabled(),
      SLOW,
    );
    click("Review profile");

    // Profile review: low confidence marked, evidence has a URL and a snippet
    const profileHeading = await h1("Check your brand profile");
    expect(profileHeading).toHaveFocus();
    expect(screen.getByText("3 fields need a look")).toBeInTheDocument();
    expect(screen.getAllByText("Low confidence").length).toBeGreaterThanOrEqual(3);
    fireEvent.click(screen.getAllByRole("button", { name: /^Evidence for / })[0]);
    const pop = await screen.findByRole("dialog");
    expect(within(pop).getByText(/https:\/\/norikitchen\.example\//)).toBeInTheDocument();
    expect(pop.querySelector("blockquote")?.textContent?.length ?? 0).toBeGreaterThan(10);
    fireEvent.keyDown(pop, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.change(screen.getByLabelText("Tagline"), {
      target: { value: "Broth worth the walk" },
    });
    click("Continue");

    // Strategy: proposed defaults
    expect(await h1("Choose how you'll post")).toBeInTheDocument();
    expect(screen.getAllByText("Proposed").length).toBeGreaterThanOrEqual(1);
    click("Continue");

    // Accounts: needs one connection, can be skipped
    expect(await h1("Connect your accounts")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Skip for now" })).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: /^Connect/ })[0]);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Connect Instagram")).toBeInTheDocument();
    expect(within(dialog).getByText("@norikitchen")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Allow" }));
    expect(await screen.findByText("Instagram connected")).toBeInTheDocument();
    expect(screen.getByText("Connected")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue" })).toBeEnabled();

    // Back keeps the edited tagline and the connection
    click("Back");
    await h1("Choose how you'll post");
    click("Back");
    await h1("Check your brand profile");
    expect(screen.getByLabelText("Tagline")).toHaveValue("Broth worth the walk");
    click("Continue");
    await h1("Choose how you'll post");
    click("Continue");
    await h1("Connect your accounts");
    expect(screen.getByText("Connected")).toBeInTheDocument();
    click("Continue");

    // Photo request: send a link, open it, optional PIN
    expect(await h1("Ask for real photos")).toBeInTheDocument();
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
    click("Continue");

    // First calendar
    expect(await h1("Your first 4 weeks")).toBeInTheDocument();
    expect(
      screen.getByText(/16 posts planned\. Nothing is posted until you approve it\./),
    ).toBeInTheDocument();
    expect(screen.getByText("Times in London time.")).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 2, name: /^Week [1-4] ·/ })).toHaveLength(4);
    expect(screen.getByText(/Step 6 of 6/)).toBeInTheDocument();
    expectGoes(linkOrButton("Go to calendar"), "/prototype/brands/nori-kitchen/calendar");
  }, 60000);

  test("ac7_accounts_and_photos_can_each_be_skipped", async () => {
    await mount();
    await crawl("Works", "norikitchen.example");
    await waitFor(
      () => expect(screen.getByRole("button", { name: "Review profile" })).toBeEnabled(),
      SLOW,
    );
    click("Review profile");
    await h1("Check your brand profile");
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

describe("FR-D1 ac7 strategy step validation", () => {
  test("ac7_continue_is_blocked_while_the_mix_does_not_add_up", async () => {
    await mount();
    click("I don't have a website");
    await h1("Tell us about your business");
    fireEvent.change(screen.getByLabelText("Business name"), { target: { value: "Fresh Start" } });
    fireEvent.change(screen.getByLabelText("What you do"), { target: { value: "A salon." } });
    choose(/Industry/, "Salon or spa");
    click("Continue");
    await h1("Choose how you'll post");
    fireEvent.change(screen.getByLabelText(/^Videos$/), { target: { value: "10" } });
    click("Continue");
    expect(
      await screen.findByText("Make the mix add up to 100 %. It's 110 % now."),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Choose how you'll post");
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

  test("ac18_no_exclamation_marks_on_the_first_step", async () => {
    await mount();
    expect(document.body.textContent).not.toContain("!");
  });
});
