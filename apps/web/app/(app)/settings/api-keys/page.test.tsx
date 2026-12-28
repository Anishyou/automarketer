import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { Providers } from "@/app/providers";
import AppLayout from "../../layout";
import ApiKeysPage, { metadata } from "./page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/settings/api-keys",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

const LIST = "GET /v1/workspaces/w1/api-keys";
const CREATE = "POST /v1/workspaces/w1/api-keys";
const SECRET = "am_live_7c2e1b9d4f6a8e0c";
const key = (id: string, name: string, last_used_at: string | null = null) => ({
  id,
  name,
  prefix: "am_live_3f9a",
  role: "editor",
  created_at: "2026-09-02T10:15:00Z",
  created_by: "maya@example.com",
  last_used_at,
});
const json = (status: number, body: unknown) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const err = (code: string, message = "m") => ({
  error: { code, message, details: null, request_id: "r" },
});
const member = (id: string, name: string) => ({
  workspace_id: id,
  workspace_name: name,
  role: "owner",
});

let stored: ReturnType<typeof key>[];
let bodies: unknown[];
let routes: Record<string, () => Response | Promise<Response>>;

beforeEach(() => {
  stored = [key("k1", "Zapier", "2026-10-22T08:12:00Z"), key("k2", "Weekly report script")];
  bodies = [];
  routes = {
    "GET /v1/me": () =>
      json(200, { id: "u1", email: "ada@example.com", memberships: [member("w1", "Ada")] }),
    "GET /v1/workspaces/w1/brands": () => json(200, { items: [], next_cursor: null }),
    "GET /v1/workspaces/w2/brands": () => json(200, { items: [], next_cursor: null }),
    [LIST]: () => json(200, { items: stored }),
    [CREATE]: () => {
      stored = [key("k3", "Booking system"), ...stored];
      return json(201, { ...stored[0], key: SECRET });
    },
    "DELETE /v1/api-keys/k1": () => {
      stored = stored.filter((k) => k.id !== "k1");
      return json(204, null);
    },
  };
  vi.stubGlobal("fetch", async (request: Request) => {
    const route = `${request.method} ${new URL(request.url).pathname}`;
    if (request.method === "POST") bodies.push(await request.clone().json());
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
        <ApiKeysPage />
      </AppLayout>
    </Providers>,
  );
const rows = async () =>
  within(await screen.findByRole("list", { name: "API keys" })).getAllByRole("listitem");
const dialog = () => within(screen.getByRole("dialog"));
const create = async (name = "Booking system") => {
  await rows();
  fireEvent.click(screen.getByRole("button", { name: "Create key" }));
  fireEvent.change(dialog().getByRole("textbox", { name: "Name" }), { target: { value: name } });
  fireEvent.click(dialog().getByRole("button", { name: "Create key" }));
};

describe("FR-A4 API keys settings", () => {
  test("fr_a4_lists_the_workspaces_keys", async () => {
    expect(metadata.title).toBe("API keys · AutoMarketer");
    mount();
    const [zapier, report] = await rows();
    expect(zapier).toHaveTextContent("Zapieram_live_3f9a••••••••");
    expect(zapier).toHaveTextContent("Editor access. Created 2 Sep 2026 by maya@example.com.");
    expect(zapier).toHaveTextContent("Last used 22 Oct 2026");
    expect(report).toHaveTextContent("Never used.");
    expect(screen.queryByText(/These are/)).toBeNull();
  });

  test("fr_a4_a_created_key_is_shown_once", async () => {
    mount();
    await create("  Booking system ");
    expect(await screen.findByRole("textbox", { name: "API key" })).toHaveValue(SECRET);
    expect(bodies).toEqual([{ name: "Booking system", role: "editor" }]);
    fireEvent.click(dialog().getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.body.innerHTML).not.toContain(SECRET);
    await waitFor(async () => expect(await rows()).toHaveLength(3));
    expect((await rows())[0]).toHaveTextContent("Booking systemNew");
  });

  test("fr_a4_a_blocked_clipboard_says_so", async () => {
    vi.stubGlobal("navigator", {
      clipboard: { writeText: () => Promise.reject(new Error("denied")) },
    });
    mount();
    await create();
    await screen.findByRole("textbox", { name: "API key" });
    fireEvent.click(dialog().getByRole("button", { name: "Copy" }));
    expect(await screen.findByText("Couldn't copy the key")).toBeInTheDocument();
    expect(dialog().queryByRole("button", { name: "Copied" })).toBeNull();
  });

  test("fr_a4_a_key_that_was_not_created_keeps_the_form", async () => {
    routes[CREATE] = () => json(409, err("too_many_api_keys", "A workspace can have 25 API keys."));
    mount();
    await create();
    expect(await screen.findByText("Couldn't create the key")).toBeInTheDocument();
    expect(screen.getByText("A workspace can have 25 API keys.")).toBeInTheDocument();
    expect(dialog().getByRole("textbox", { name: "Name" })).toHaveValue("Booking system");
  });

  test("fr_a4_revoke_asks_first_then_the_key_is_gone", async () => {
    mount();
    await rows();
    fireEvent.click(screen.getByRole("button", { name: "Revoke Zapier" }));
    expect(stored).toHaveLength(2);
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", { name: "Revoke key" }),
    );
    expect(await screen.findByText("Zapier revoked")).toBeInTheDocument();
    expect(await rows()).toHaveLength(1);
  });

  test("fr_a4_a_failed_revoke_says_the_key_still_works", async () => {
    routes["DELETE /v1/api-keys/k1"] = () => json(500, err("internal_error"));
    mount();
    await rows();
    fireEvent.click(screen.getByRole("button", { name: "Revoke Zapier" }));
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", { name: "Revoke key" }),
    );
    expect(await screen.findByText(/Zapier still works/)).toBeInTheDocument();
    expect(await rows()).toHaveLength(2);
  });

  test("fr_a4_an_editor_is_told_who_can_manage_keys", async () => {
    routes[LIST] = () => json(403, err("forbidden"));
    mount();
    expect(
      await screen.findByText("Only an owner or admin can see and manage API keys."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Create key" })).toBeNull();
  });

  test("fr_a4_with_several_workspaces_it_says_whose_keys_these_are", async () => {
    routes["GET /v1/me"] = () =>
      json(200, {
        id: "u1",
        email: "ada@example.com",
        memberships: [member("w1", "Ada"), member("w2", "Bob")],
      });
    mount();
    expect(await screen.findByText(/These are Ada's keys\./)).toBeInTheDocument();
  });
});
