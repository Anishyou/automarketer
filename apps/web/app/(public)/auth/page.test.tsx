/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
// @ts-ignore module is built by this job
import * as LayoutModule from "../layout";

const nav = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/auth",
  useRouter: () => ({ push: nav.push, replace: nav.replace, prefetch: vi.fn(), back: vi.fn() }),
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

type Seen = { url: string; method: string; body: unknown };
const seen: Seen[] = [];
let responder: () => Response | Promise<Response>;
const envelope = (status: number, code: string, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify({ error: { code, message: "m", details: null, request_id: "r" } }), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
const ME = { id: "u1", email: "a@b.co", memberships: [] };
const ok = (status = 200) =>
  new Response(JSON.stringify(ME), { status, headers: { "content-type": "application/json" } });

beforeEach(() => {
  seen.length = 0;
  nav.push.mockReset();
  nav.replace.mockReset();
  responder = () => ok();
  vi.stubGlobal("fetch", async (input: Request | string, init?: RequestInit) => {
    const req = input instanceof Request ? input : new Request(input, init);
    const text = await req.clone().text();
    seen.push({
      url: new URL(req.url).pathname,
      method: req.method,
      body: text ? JSON.parse(text) : undefined,
    });
    return responder();
  });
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
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const tab = (name: string) => fireEvent.mouseDown(screen.getByRole("tab", { name }));
const type = (label: string | RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const submit = (mode: "signin" | "signup", email: string, password: string) => {
  if (mode === "signup") tab("Sign up");
  type("Email", email);
  type("Password", password);
  click(mode === "signin" ? "Sign in" : "Create account");
};

describe("FR-M5 real auth matches the design", () => {
  test("ac6_renders_the_designed_screen_without_prototype_parts", async () => {
    await mount();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Your website, turned into a month of posts",
    );
    expect(
      screen.getByRole("img", {
        name: "Example: Nori Kitchen's website turned into a week of posts",
      }),
    ).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Sign up" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Prototype states" })).toBeNull();
    expect(screen.queryByText("Open sample invite")).toBeNull();
    expect(screen.queryByText("Reset attempts")).toBeNull();
    expect(document.querySelector('[data-slot="sidebar-nav"]')).toBeNull();
    expect(document.querySelector('[data-slot="tab-bar"]')).toBeNull();
  });
});

describe("FR-M1 real auth talks to the API", () => {
  test("ac7_login_401_shows_the_mismatch_banner_and_focuses_an_empty_password", async () => {
    responder = () => envelope(401, "invalid_credentials");
    await mount();
    submit("signin", "a@b.co", "longenough1");
    expect(await screen.findByText("That email and password don't match")).toBeInTheDocument();
    expect(screen.getByText("Check them and try again.")).toBeInTheDocument();
    const pw = screen.getByLabelText("Password") as HTMLInputElement;
    await waitFor(() => expect(pw).toHaveFocus());
    expect(pw.value).toBe("");
  });

  test("ac7_login_422_shows_the_same_banner", async () => {
    responder = () => envelope(422, "validation_error");
    await mount();
    submit("signin", "a@b.co", "short");
    expect(await screen.findByText("That email and password don't match")).toBeInTheDocument();
  });

  test("ac7_login_429_shows_the_lock_countdown_and_disables_submit", async () => {
    responder = () => envelope(429, "rate_limited", { "Retry-After": "900" });
    await mount();
    submit("signin", "a@b.co", "longenough1");
    expect(await screen.findByText("Too many attempts")).toBeInTheDocument();
    expect(screen.getByText(/Try again in 15:00/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeDisabled();
  });

  test("ac7_signup_409_offers_sign_in_instead_and_keeps_the_email", async () => {
    responder = () => envelope(409, "email_taken");
    await mount();
    submit("signup", "a@b.co", "longenough1");
    expect(
      await screen.findByText("There's already an account with this email."),
    ).toBeInTheDocument();
    click("Sign in instead");
    await waitFor(() =>
      expect(screen.getByRole("tab", { name: "Sign in" })).toHaveAttribute("aria-selected", "true"),
    );
    expect((screen.getByLabelText("Email") as HTMLInputElement).value).toBe("a@b.co");
  });

  test("ac7_a_rejected_fetch_shows_something_went_wrong_and_keeps_the_fields", async () => {
    responder = () => Promise.reject(new TypeError("Failed to fetch"));
    await mount();
    submit("signin", "a@b.co", "longenough1");
    expect(await screen.findByText("Something went wrong")).toBeInTheDocument();
    expect(screen.getByText("Check your connection and try again.")).toBeInTheDocument();
    expect((screen.getByLabelText("Email") as HTMLInputElement).value).toBe("a@b.co");
    expect((screen.getByLabelText("Password") as HTMLInputElement).value).toBe("longenough1");
  });

  test("ac7_sign_in_success_pushes_brands_with_the_right_body", async () => {
    await mount();
    submit("signin", "a@b.co", "longenough1");
    await waitFor(() => expect(nav.push).toHaveBeenCalledWith("/brands"));
    expect(seen).toEqual([
      { url: "/v1/auth/login", method: "POST", body: { email: "a@b.co", password: "longenough1" } },
    ]);
  });

  test("ac7_sign_up_success_pushes_onboarding_with_the_right_body", async () => {
    responder = () => ok(201);
    await mount();
    submit("signup", "new@b.co", "longenough1");
    await waitFor(() => expect(nav.push).toHaveBeenCalledWith("/onboarding"));
    expect(seen).toEqual([
      {
        url: "/v1/auth/signup",
        method: "POST",
        body: { email: "new@b.co", password: "longenough1" },
      },
    ]);
  });

  test("ac8_client_validation_blocks_the_request", async () => {
    await mount();
    submit("signin", "nope", "");
    expect(screen.getByText("Enter an email like name@example.com.")).toBeInTheDocument();
    expect(screen.getByText("Enter your password.")).toBeInTheDocument();
    cleanup();
    await mount();
    submit("signup", "a@b.co", "short");
    expect(screen.getByText("Use at least 10 characters.")).toBeInTheDocument();
    await act(async () => {});
    expect(seen).toHaveLength(0);
  });
});
