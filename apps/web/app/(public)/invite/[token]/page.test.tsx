import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { Providers } from "@/app/providers";
import PublicLayout from "../../layout";
import InvitePage, { metadata } from "./page";

const nav = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/invite/tok",
  useRouter: () => ({ push: nav.push, replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

const LINK = "GET /v1/invite-links/tok";
const ACCEPT = "POST /v1/invite-links/tok/accept";
const DECLINE = "POST /v1/invite-links/tok/decline";
const json = (status: number, body: unknown, headers = {}) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
const err = (code: string) => ({
  error: { code, message: "m", details: null, request_id: "r" },
});

let link: Record<string, unknown>;
let sent: [string, unknown][];
let routes: Record<string, () => Response>;

beforeEach(() => {
  nav.push.mockClear();
  link = {
    workspace_name: "Night Owl Group",
    inviter: "ken@example.com",
    email: "lee@example.com",
    role: "editor",
    expires_at: "2026-11-03T12:00:00Z",
    has_account: false,
  };
  sent = [];
  routes = {
    [LINK]: () => json(200, link),
    [ACCEPT]: () => json(200, { id: "u1", email: "lee@example.com", memberships: [] }),
    [DECLINE]: () => json(204, null),
  };
  vi.stubGlobal("fetch", async (request: Request) => {
    const route = `${request.method} ${new URL(request.url).pathname}`;
    if (request.method !== "GET") {
      const body = await request.clone().text();
      sent.push([route, body && JSON.parse(body)]);
    }
    return routes[route]?.() ?? json(404, err("not_found"));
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
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const mount = async () => {
  const page = await InvitePage({ params: Promise.resolve({ token: "tok" }) });
  await act(async () => {
    render(
      <Providers>
        <PublicLayout>{page}</PublicLayout>
      </Providers>,
    );
  });
};
const accept = async (label: string, password: string) => {
  fireEvent.change(await screen.findByLabelText(label), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Accept and join" }));
};

describe("FR-A5 the invite page", () => {
  test("fr_a5_someone_new_chooses_a_password_and_joins", async () => {
    expect(metadata.robots).toEqual({ index: false });
    await mount();
    expect(await screen.findByRole("heading", { name: "Join Night Owl Group" })).toBeVisible();
    expect(
      screen.getByText(
        "ken@example.com invited you as an editor. The invite works until 3 Nov 2026.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue("lee@example.com");
    expect(screen.queryByRole("tablist")).toBeNull();
    await accept("Choose a password", "short");
    expect(await screen.findByText("Use at least 10 characters.")).toBeInTheDocument();
    expect(sent).toEqual([]);
    await accept("Choose a password", "a-long-password");
    await waitFor(() => expect(nav.push).toHaveBeenCalledWith("/brands"));
    expect(sent).toEqual([[ACCEPT, { password: "a-long-password" }]]);
  });

  test("fr_a5_a_wrong_password_of_an_existing_account_does_not_join", async () => {
    link.has_account = true;
    routes[ACCEPT] = () => json(401, err("invalid_credentials"));
    await mount();
    await accept("Password", "not-the-password");
    expect(await screen.findByText("That email and password don't match")).toBeInTheDocument();
    expect(nav.push).not.toHaveBeenCalled();
  });

  test("fr_a5_too_many_attempts_pause_it", async () => {
    link.has_account = true;
    routes[ACCEPT] = () => json(429, err("rate_limited"), { "Retry-After": "900" });
    await mount();
    await accept("Password", "not-the-password");
    expect(await screen.findByText("Too many attempts")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Accept and join" })).toBeDisabled();
  });

  test("fr_a5_decline_ends_the_invite", async () => {
    await mount();
    fireEvent.click(await screen.findByRole("button", { name: "Decline" }));
    expect(await screen.findByRole("heading", { name: "Invite declined" })).toHaveFocus();
    expect(sent).toEqual([[DECLINE, ""]]);
  });

  test("fr_a5_a_failed_decline_keeps_the_invite", async () => {
    routes[DECLINE] = () => json(500, err("internal_error"));
    await mount();
    fireEvent.click(await screen.findByRole("button", { name: "Decline" }));
    expect(await screen.findByText("Couldn't decline the invite")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Accept and join" })).toBeEnabled();
  });

  test.each([
    [404, "invite_not_found", "This link doesn't work"],
    [410, "invite_expired", "This invite has expired"],
  ])("fr_a5_a_%i_link_says_so", async (status, code, title) => {
    routes[LINK] = () => json(status, err(code));
    await mount();
    expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to sign in" })).toHaveAttribute("href", "/auth");
  });

  test("fr_a5_an_invite_cancelled_meanwhile_says_so_on_accept", async () => {
    await mount();
    await screen.findByLabelText("Choose a password");
    routes[LINK] = routes[ACCEPT] = () => json(404, err("invite_not_found"));
    await accept("Choose a password", "a-long-password");
    expect(
      await screen.findByRole("heading", { name: "This link doesn't work" }),
    ).toBeInTheDocument();
  });
});
