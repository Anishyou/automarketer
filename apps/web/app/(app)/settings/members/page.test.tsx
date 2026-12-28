import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { Providers } from "@/app/providers";
import AppLayout from "../../layout";
import MembersPage, { metadata } from "./page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/settings/members",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

const INVITE = "POST /v1/workspaces/w1/invites";
const json = (status: number, body: unknown) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const err = (code: string, message = "m") => ({
  error: { code, message, details: null, request_id: "r" },
});
const person = (n: number, email: string, role: string) => ({
  id: `m${n}`,
  user_id: `u${n}`,
  email,
  role,
  joined_at: "2026-09-02T10:15:00Z",
});
const invited = (id: string, email: string, expires_at = "2099-01-01T00:00:00Z") => ({
  id,
  email,
  role: "viewer",
  expires_at,
});

let role: string;
let memberships: { workspace_id: string; workspace_name: string }[];
let items: ReturnType<typeof person>[];
let invites: ReturnType<typeof invited>[];
let sent: [string, unknown][];
let routes: Record<string, () => Response>;

beforeEach(() => {
  role = "owner";
  memberships = [{ workspace_id: "w1", workspace_name: "Sato" }];
  items = [person(1, "ada@example.com", "owner"), person(2, "ken@example.com", "editor")];
  invites = [];
  sent = [];
  routes = {
    "GET /v1/me": () =>
      json(200, {
        id: "u1",
        email: "ada@example.com",
        memberships: memberships.map((m) => ({ ...m, role })),
      }),
    "GET /v1/workspaces/w1/brands": () => json(200, { items: [], next_cursor: null }),
    "GET /v1/workspaces/w1/members": () => json(200, { items, invites }),
    [INVITE]: () => {
      invites = [invited("i1", "lee@example.com")];
      return json(201, invites[0]);
    },
    "PATCH /v1/memberships/m2": () => {
      items = [items[0], { ...items[1], role: "admin" }];
      return json(200, items[1]);
    },
    "DELETE /v1/memberships/m2": () => {
      items = items.slice(0, 1);
      return json(204, null);
    },
    "DELETE /v1/invites/i1": () => {
      invites = [];
      return json(204, null);
    },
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
        <MembersPage />
      </AppLayout>
    </Providers>,
  );
const rows = async () =>
  within(await screen.findByRole("list", { name: "Members" })).getAllByRole("listitem");
const choose = async (name: string, option: string) => {
  fireEvent.keyDown(screen.getByRole("combobox", { name }), { key: "Enter" });
  fireEvent.keyDown(await screen.findByRole("option", { name: option }), { key: "Enter" });
};
const invite = async (email: string) => {
  await rows();
  fireEvent.click(screen.getByRole("button", { name: "Invite member" }));
  const dialog = within(screen.getByRole("dialog"));
  fireEvent.change(dialog.getByRole("textbox", { name: "Email" }), { target: { value: email } });
  fireEvent.click(dialog.getByRole("button", { name: "Send invite" }));
};

describe("FR-A5 members settings", () => {
  test("fr_a5_an_open_invite_can_be_sent_again", async () => {
    invites = [invited("i1", "lee@example.com")];
    mount();
    await invite("lee@example.com");
    await screen.findByText("Invite sent");
    expect(sent).toEqual([[INVITE, { email: "lee@example.com", role: "editor" }]]);
  });

  test("fr_a5_lists_members_and_open_invites", async () => {
    invites = [invited("i1", "lee@example.com"), invited("i2", "sam@example.com", "2020-01-01")];
    expect(metadata.title).toBe("Members · AutoMarketer");
    mount();
    const [ada, ken, lee, sam] = await rows();
    expect(ada).toHaveTextContent("ada@example.com (you)Owner");
    expect(within(ken).getByRole("combobox")).toHaveTextContent("Editor");
    expect(lee).toHaveTextContent("Invite sent, not accepted yet");
    expect(sam).toHaveTextContent("The invite expired. Invite them again to send a new link.");
  });

  test("fr_a5_an_invite_is_sent_and_listed", async () => {
    mount();
    await invite(" Lee@Example.com ");
    expect(await screen.findByText("Invite sent")).toBeInTheDocument();
    expect(sent).toEqual([[INVITE, { email: "lee@example.com", role: "editor" }]]);
    await waitFor(async () => expect(await rows()).toHaveLength(3));
  });

  test("fr_a5_a_refused_invite_keeps_the_form_and_says_why", async () => {
    routes[INVITE] = () => json(502, err("email_failed", "We couldn't send the email. Try again."));
    mount();
    await invite("lee@example.com");
    expect(await screen.findByText("We couldn't send the email. Try again.")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Email" })).toHaveValue("lee@example.com");
    expect(screen.queryByText("Invite sent")).toBeNull();
  });

  test("fr_a3_a_role_changes_for_the_member", async () => {
    mount();
    await rows();
    await choose("Role for ken@example.com", "Admin");
    expect(await screen.findByText("ken@example.com is now an admin")).toBeInTheDocument();
    expect(sent).toEqual([["PATCH /v1/memberships/m2", { role: "admin" }]]);
    expect((await rows())[1]).toHaveTextContent("Admin");
  });

  test("fr_a3_a_failed_change_says_so_and_keeps_the_role", async () => {
    routes["PATCH /v1/memberships/m2"] = () => json(500, err("internal_error"));
    mount();
    await rows();
    await choose("Role for ken@example.com", "Admin");
    expect(
      await screen.findByText("Couldn't change the role of ken@example.com"),
    ).toBeInTheDocument();
    expect((await rows())[1]).toHaveTextContent("Editor");
  });

  test("fr_a3_remove_asks_first", async () => {
    mount();
    await rows();
    fireEvent.click(screen.getByRole("button", { name: "Remove ken@example.com" }));
    expect(sent).toEqual([]);
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", { name: "Remove member" }),
    );
    expect(await screen.findByText("ken@example.com removed")).toBeInTheDocument();
    expect(await rows()).toHaveLength(1);
  });

  test("fr_a5_an_invite_can_be_cancelled", async () => {
    invites = [invited("i1", "lee@example.com")];
    mount();
    await rows();
    fireEvent.click(screen.getByRole("button", { name: "Cancel invite for lee@example.com" }));
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", { name: "Cancel invite" }),
    );
    expect(await screen.findByText("Invite cancelled")).toBeInTheDocument();
    expect(await rows()).toHaveLength(2);
  });

  test.each(["editor", "viewer"])("fr_a3_an_%s_only_reads_the_list", async (as) => {
    role = as;
    mount();
    expect(await rows()).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "Invite member" })).toBeNull();
    expect(within((await rows())[1]).queryByRole("button")).toBeNull();
    expect(within((await rows())[1]).queryByRole("combobox")).toBeNull();
  });

  test("fr_a3_someone_in_no_workspace_sees_what_to_do", async () => {
    memberships = [];
    mount();
    expect(await screen.findByText(/Ask a workspace owner to invite you/)).toBeInTheDocument();
  });

  test("fr_a5_a_list_that_fails_offers_try_again", async () => {
    const list = routes["GET /v1/workspaces/w1/members"];
    routes["GET /v1/workspaces/w1/members"] = () => json(403, err("forbidden"));
    mount();
    expect(await screen.findByText("Couldn't load the members")).toBeInTheDocument();
    routes["GET /v1/workspaces/w1/members"] = list;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await rows()).toHaveLength(2);
  });
});
