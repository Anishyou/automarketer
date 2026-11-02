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
  usePathname: () => "/prototype/auth",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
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
// Public pages sit in the (public) layout, which mounts the tooltip and toast providers.
const mount = async () => render(await node(Layout, { children: await node(Page, {}) }));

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

const tab = (name: string) => fireEvent.mouseDown(screen.getByRole("tab", { name }));
const type = (label: string | RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const wait = (ms: number) => act(() => new Promise<void>((r) => setTimeout(r, ms)));
const pill = () => screen.getByRole("button", { name: "Prototype states" });
const openStates = () => {
  if (!screen.queryByRole("button", { name: "Open sample invite" })) fireEvent.click(pill());
};
// Every focusable element on the page, in DOM order (jsdom has no layout, so DOM order is Tab order).
const focusables = () =>
  Array.from(
    document.querySelectorAll<HTMLElement>(
      'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select, textarea, [tabindex]:not([tabindex="-1"])',
    ),
  );

describe("FR-M1 ac3 auth renders its screen without the shell", () => {
  test("ac3_auth_has_an_h1_with_the_value_proposition_and_no_shell", async () => {
    await mount();
    const h1 = screen.getByRole("heading", { level: 1 });
    expect(h1).toHaveTextContent("Your website, turned into a month of posts");
    expect(h1).not.toHaveTextContent(/designed yet/);
    expect(document.querySelector('[data-slot="sidebar-nav"]')).toBeNull();
    expect(document.querySelector('[data-slot="tab-bar"]')).toBeNull();
  });

  test("ac3_the_three_icon_bullets_are_one_lead_line", async () => {
    await mount();
    expect(
      screen.getByText(
        "Paste your address. We learn your brand, plan four weeks of posts and wait for your OK.",
      ),
    ).toBeVisible();
    expect(screen.queryByText("Paste your website. We learn your brand in minutes.")).toBeNull();
  });

  test("ac3_the_nori_kitchen_demo_panel_is_one_labelled_image_with_three_dated_posts", async () => {
    await mount();
    const demo = screen.getByRole("img", {
      name: "Example: Nori Kitchen's website turned into a week of posts",
    });
    expect(demo).toBeInTheDocument();
    for (const day of ["Tue 27 Oct", "Thu 29 Oct", "Sat 31 Oct"]) {
      expect(within(demo).getByText(day)).toBeInTheDocument();
    }
    expect(demo.querySelectorAll("img").length).toBeGreaterThanOrEqual(3);
    // The panel is described once; its children are hidden from assistive tech.
    expect(demo.querySelector("[aria-hidden='true']")).not.toBeNull();
  });
});

describe("FR-M5 ac3 the Prototype states pill replaces the strip", () => {
  test("ac3_there_is_no_inline_prototype_strip_and_the_pill_is_the_last_tab_stop", async () => {
    await mount();
    expect(screen.queryByRole("complementary", { name: "Prototype states" })).toBeNull();
    expect(screen.queryByText("Prototype", { exact: true })).toBeNull();
    const all = focusables();
    const last = all[all.length - 1];
    expect(last).toBe(pill());
  });

  test("ac3_the_pill_opens_the_hint_and_the_sample_invite_and_escape_returns_focus_to_it", async () => {
    await mount();
    expect(screen.queryByText(/Any password signs in/)).toBeNull();
    fireEvent.click(pill());
    expect(await screen.findByText(/Any password signs in/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open sample invite" })).toBeInTheDocument();
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Open sample invite" })).toBeNull(),
    );
    await waitFor(() => expect(pill()).toHaveFocus());
  });

  test("ac3_pressing_a_state_button_closes_the_layer_and_moves_focus_to_the_h1", async () => {
    await mount();
    fireEvent.click(pill());
    fireEvent.click(await screen.findByRole("button", { name: "Open sample invite" }));
    await screen.findByRole("heading", { name: "Join Night Owl Group" });
    await waitFor(() => expect(screen.getByRole("heading", { level: 1 })).toHaveFocus());
  });
});

describe("FR-A1 ac6 sign in and sign up are reachable", () => {
  test("ac6_sign_in_and_sign_up_tabs_each_show_their_form_and_keep_the_typed_email", async () => {
    await mount();
    expect(screen.getByRole("tab", { name: "Sign in" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
    type("Email", "new@example.com");
    tab("Sign up");
    expect(screen.getByRole("button", { name: "Create account" })).toBeInTheDocument();
    expect(screen.getByText("At least 10 characters.")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue("new@example.com");
  });

  test("ac6_sign_up_with_invalid_fields_shows_errors_that_say_what_to_do", async () => {
    await mount();
    tab("Sign up");
    click("Create account");
    expect(await screen.findByText("Enter an email like name@example.com.")).toBeInTheDocument();
    type("Email", "new@example.com");
    type("Password", "short");
    click("Create account");
    expect(await screen.findByText("Use at least 10 characters.")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toHaveAttribute("aria-invalid", "true");
  });

  test("ac6_sign_up_with_an_existing_email_offers_sign_in_instead", async () => {
    await mount();
    tab("Sign up");
    type("Email", "maya@example.com");
    type("Password", "a-long-password");
    click("Create account");
    expect(
      await screen.findByText("There's already an account with this email."),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Sign in instead" }));
    expect(screen.getByRole("tab", { name: "Sign in" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByLabelText("Email")).toHaveValue("maya@example.com");
  });
});

describe("FR-A2 ac6 error and rate-limited states", () => {
  test("ac6_wrong_password_shows_an_error_banner_that_says_to_check_and_try_again", async () => {
    await mount();
    type("Email", "maya@example.com");
    type("Password", "wrong");
    click("Sign in");
    expect(await screen.findByText("That email and password don't match")).toBeInTheDocument();
    expect(screen.getByText("Check them and try again.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText("Password")).toHaveValue(""));
  });

  test("ac6_five_wrong_attempts_in_a_row_show_the_rate_limit_and_disable_sign_in", async () => {
    await mount();
    type("Email", "maya@example.com");
    for (let i = 0; i < 5; i++) {
      type("Password", "wrong");
      click("Sign in");
      await wait(900);
    }
    expect(await screen.findByText("Too many attempts")).toBeInTheDocument();
    expect(screen.getByText(/Try again in \d{1,2}:\d{2}/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Reset attempts" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled());
    expect(screen.queryByText("Too many attempts")).toBeNull();
  }, 20000);
});

describe("FR-A5 ac6 invite accept", () => {
  test("ac6_open_sample_invite_shows_the_workspace_inviter_and_role_with_accept_and_decline", async () => {
    await mount();
    openStates();
    fireEvent.click(await screen.findByRole("button", { name: "Open sample invite" }));
    expect(
      await screen.findByRole("heading", { level: 2, name: "Join Night Owl Group" }),
    ).toBeInTheDocument();
    // The invite replaces the Sign in / Sign up tabs in the form column.
    expect(screen.queryByRole("tablist")).toBeNull();
    expect(screen.getByText(/Ken Ito invited you as an editor/)).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue("maya@example.com");
    expect(screen.getByLabelText("Email")).toHaveAttribute("readonly");
    expect(screen.getByRole("button", { name: "Accept and join" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Decline" }));
    expect(await screen.findByText("Invite declined")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Sign in" })).toHaveAttribute("aria-selected", "true");
  });

  test("ac6_a_wrong_password_on_the_invite_shows_the_same_error_banner", async () => {
    await mount();
    openStates();
    fireEvent.click(await screen.findByRole("button", { name: "Open sample invite" }));
    await screen.findByRole("heading", { name: "Join Night Owl Group" });
    type("Password", "wrong");
    click("Accept and join");
    expect(await screen.findByText("That email and password don't match")).toBeInTheDocument();
  });
});

describe("NFR-U3 ac18 auth copy", () => {
  test("ac18_copy_is_sentence_case_with_no_exclamation_marks", async () => {
    await mount();
    expect(document.body.textContent).not.toContain("!");
    expect(document.body.textContent).not.toContain("·");
    fireEvent.click(pill());
    const hint = await screen.findByText(/Any password signs in/);
    expect(hint).toHaveTextContent(
      'Any password signs in. Use "wrong" to see the error; five in a row show the limit.',
    );
    expect(document.body.textContent).not.toContain("!");
  });
});
