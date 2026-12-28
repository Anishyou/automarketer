import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
let hooks: Record<string, unknown>[];
let testStatus: number | null;

beforeEach(() => {
  role = "owner";
  status = 200;
  digest = "daily";
  held = {};
  sent = [];
  testStatus = 200;
  hooks = [
    {
      id: "h1",
      url: "https://hooks.example/one",
      events: ["post.failed"],
      created_at: "2026-10-01T08:00:00Z",
      last_delivery_at: "2026-10-22T08:40:00Z",
      last_status: 500,
      off: false,
    },
  ];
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
    if (request.method === "POST") {
      const body = await request.text();
      sent.push([pathname, body && JSON.parse(body)]);
      if (pathname.endsWith("/test"))
        return json(200, { delivered: testStatus === 200, status: testStatus });
      if (status !== 200) return json(status, {});
      const made = { ...hooks[0], id: "h2", ...JSON.parse(body), last_delivery_at: null };
      hooks = [...hooks, made];
      return json(201, { ...made, secret: "whsec_abc" });
    }
    if (request.method === "DELETE") {
      if (status !== 200) return json(status, {});
      hooks = hooks.filter((h) => !pathname.endsWith(h.id as string));
      return new Response(null, { status: 204 });
    }
    if (pathname === "/v1/workspaces/w1/webhooks") return json(200, { items: hooks });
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

describe("FR-G6 webhooks", () => {
  const row = async (url: string) => (await screen.findByText(url)).closest("li")!;

  test("fr_g6_lists_each_address_with_its_last_answer", async () => {
    mount();
    const one = await row("https://hooks.example/one");
    expect(one).toHaveTextContent("A post failed to go out");
    expect(one).toHaveTextContent("Failing");
    expect(one).toHaveTextContent("error 500");
  });

  test("fr_g6_one_that_was_switched_off_says_how_to_switch_it_on", async () => {
    hooks[0].off = true;
    mount();
    const one = await row("https://hooks.example/one");
    expect(one).toHaveTextContent("Switched off");
    expect(one).toHaveTextContent("A test that gets through switches it on again.");
    expect(one).not.toHaveTextContent("Failing");
  });

  test("fr_g6_adding_one_shows_its_secret_once", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Add webhook" }));
    const dialog = within(screen.getByRole("dialog"));
    const url = dialog.getByRole("textbox", { name: "Address" });
    fireEvent.change(url, { target: { value: "https://u:p@hooks.example/two" } });
    fireEvent.click(dialog.getByRole("button", { name: "Add webhook" }));
    expect(dialog.getByText(/Enter a full https address/)).toBeVisible();
    expect(sent).toEqual([]);
    fireEvent.change(url, { target: { value: " https://hooks.example/two " } });
    fireEvent.click(dialog.getByRole("button", { name: "Add webhook" }));
    expect(await dialog.findByRole("textbox", { name: "Signing secret" })).toHaveValue("whsec_abc");
    expect(sent).toEqual([
      [
        "/v1/workspaces/w1/webhooks",
        { url: "https://hooks.example/two", events: ["post.needs_review"] },
      ],
    ]);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(dialog.getByRole("textbox", { name: "Signing secret" })).toBeVisible();
    fireEvent.click(dialog.getByRole("button", { name: "Done" }));
    expect(await row("https://hooks.example/two")).toHaveTextContent("No deliveries yet");
    expect(screen.queryByDisplayValue("whsec_abc")).toBeNull();
  });

  test("fr_g6_a_failed_add_keeps_what_was_typed", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Add webhook" }));
    const dialog = within(screen.getByRole("dialog"));
    const url = dialog.getByRole("textbox", { name: "Address" });
    fireEvent.change(url, { target: { value: "https://hooks.example/two" } });
    status = 503;
    fireEvent.click(dialog.getByRole("button", { name: "Add webhook" }));
    expect(await screen.findByText("Couldn't add the webhook")).toBeInTheDocument();
    expect(url).toHaveValue("https://hooks.example/two");
  });

  test.each([
    [200, "Test delivered"],
    [null, "Test failed"],
  ])("fr_g6_a_test_says_what_the_address_answered_%s", async (answer, title) => {
    testStatus = answer;
    mount();
    fireEvent.click(await screen.findByRole("button", { name: /^Send test/ }));
    expect(await screen.findByText(title)).toBeVisible();
    expect(sent[0][0]).toBe("/v1/webhooks/h1/test");
  });

  test("fr_g6_removing_one_asks_first", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: /^Remove webhook/ }));
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", { name: "Remove webhook" }),
    );
    expect(await screen.findByText("No webhooks yet.")).toBeVisible();
  });

  test("fr_g6_an_editor_does_not_see_them", async () => {
    role = "editor";
    mount();
    await screen.findByRole("combobox", { name: DIGEST });
    expect(screen.queryByText("Webhooks")).toBeNull();
  });
});
