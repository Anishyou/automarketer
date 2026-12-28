import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { Providers } from "@/app/providers";
import AppLayout from "../../layout";
import NotificationsPage, { metadata } from "./page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/settings/notifications",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const person = (n: number, email: string, role: string, approval_emails = true) => ({
  id: `m${n}`,
  user_id: `u${n}`,
  email,
  role,
  approval_emails,
  joined_at: "2026-09-02T10:15:00Z",
});
const BRAND = {
  id: "b1",
  website_url: null,
  timezone: "UTC",
  name: "Nori Kitchen",
  vertical: null,
  colour: null,
  next_post: null,
  needs_review: 0,
  accounts: [],
  covers: [],
};

let role: string;
let status: number;
let digest: string;
let held: Record<string, Promise<void>>; // answers a PATCH of that path once resolved
let items: ReturnType<typeof person>[];
let sent: [string, unknown][];

beforeEach(() => {
  role = "owner";
  status = 200;
  digest = "daily";
  held = {};
  sent = [];
  items = [
    person(1, "ada@example.com", "owner"),
    person(2, "ken@example.com", "editor", false),
    person(3, "sam@example.com", "viewer"),
  ];
  vi.stubGlobal("fetch", async (request: Request) => {
    const { pathname } = new URL(request.url);
    if (request.method === "PATCH") {
      const body = (await request.json()) as { digest?: string; approval_emails?: boolean };
      sent.push([pathname, body]);
      await held[pathname];
      if (status === 200) {
        digest = body.digest ?? digest;
        items = items.map((m) => (pathname.endsWith(m.id) ? { ...m, ...body } : m));
      }
      return json(status, {});
    }
    if (pathname === "/v1/me")
      return json(200, {
        id: "u1",
        email: "ada@example.com",
        memberships: [{ workspace_id: "w1", workspace_name: "Sato", role }],
      });
    if (pathname === "/v1/workspaces/w1/members") return json(200, { items, invites: [] });
    if (pathname === "/v1/workspaces/w1/brands")
      return json(200, { items: [BRAND], next_cursor: null });
    if (pathname === "/v1/brands/b1") return json(200, { id: "b1", digest });
    return json(404, {});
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
  Element.prototype.scrollIntoView ??= () => {};
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const mount = () =>
  render(
    <Providers>
      <AppLayout>
        <NotificationsPage />
      </AppLayout>
    </Providers>,
  );
const DIGEST = "Review digest for Nori Kitchen";

describe("FR-L4 notifications", () => {
  test("fr_l4_shows_the_brands_digest_and_who_gets_it", async () => {
    expect(metadata.title).toBe("Notifications · AutoMarketer");
    mount();
    expect(await screen.findByRole("combobox", { name: DIGEST })).toHaveTextContent(
      "Every morning",
    );
    expect(screen.getByRole("switch", { name: /ada@example.com/ })).toBeChecked();
    expect(screen.getByRole("switch", { name: /ken@example.com/ })).not.toBeChecked();
    expect(screen.queryByRole("switch", { name: /sam@example.com/ })).toBeNull(); // a viewer
  });

  test("fr_l4_a_switch_changes_that_member", async () => {
    mount();
    fireEvent.click(await screen.findByRole("switch", { name: /ken@example.com/ }));
    expect(await screen.findByText("ken@example.com gets the digest")).toBeVisible();
    expect(sent).toEqual([["/v1/memberships/m2", { approval_emails: true }]]);
    expect(screen.getByRole("switch", { name: /ken@example.com/ })).toBeChecked();
  });

  test("fr_l4_two_changes_at_once_keep_their_own_state", async () => {
    let release = () => {};
    held["/v1/memberships/m1"] = new Promise((r) => (release = r));
    mount();
    const ada = await screen.findByRole("switch", { name: /ada@example.com/ });
    const ken = screen.getByRole("switch", { name: /ken@example.com/ });
    fireEvent.click(ada);
    fireEvent.click(ken);
    expect(await screen.findByText("ken@example.com gets the digest")).toBeInTheDocument();
    expect(ada).not.toBeChecked();
    expect(ken).toBeChecked();
    release();
    expect(
      await screen.findByText("ada@example.com no longer gets the digest"),
    ).toBeInTheDocument();
    expect(ada).not.toBeChecked();
  });

  test("fr_l4_a_refused_change_goes_back", async () => {
    status = 500;
    mount();
    fireEvent.click(await screen.findByRole("switch", { name: /ada@example.com/ }));
    expect(await screen.findByText("Couldn't save the change")).toBeVisible();
    expect(screen.getByRole("switch", { name: /ada@example.com/ })).toBeChecked();
  });

  test("fr_g6_the_digest_can_change", async () => {
    mount();
    const select = await screen.findByRole("combobox", { name: DIGEST });
    fireEvent.keyDown(select, { key: "Enter" });
    fireEvent.keyDown(await screen.findByRole("option", { name: "Off" }), { key: "Enter" });
    expect(await screen.findByText("Digest turned off")).toBeVisible();
    expect(sent).toEqual([["/v1/brands/b1", { digest: "off" }]]);
    await waitFor(() => expect(select).toHaveTextContent("Off"));
  });

  test("fr_l4_an_editor_sets_the_digest_but_not_who_gets_it", async () => {
    role = "editor";
    mount();
    expect(await screen.findByRole("combobox", { name: DIGEST })).toBeEnabled();
    expect(screen.getByRole("switch", { name: /ada@example.com/ })).toBeDisabled();
  });
});
