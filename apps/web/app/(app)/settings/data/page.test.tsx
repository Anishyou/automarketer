import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { Providers } from "@/app/providers";
import AppLayout from "../../layout";
import DataPage, { metadata } from "./page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/settings/data",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

const json = (status: number, body: unknown) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const WS = "/v1/workspaces/w1";
const file = (status: string) => ({
  status,
  requested_at: "2026-10-22T08:00:00Z",
  expires_at: status === "ready" ? "2026-10-29T08:00:00Z" : null,
  url: status === "ready" ? "https://files.example/export.zip?sig=1" : null,
});

let role: string;
let deleteAfter: string | null;
let exported: ReturnType<typeof file> | null;
let fail: number | null; // what every write answers instead
let sent: [string, unknown][];

beforeEach(() => {
  role = "owner";
  deleteAfter = null;
  exported = null;
  fail = null;
  sent = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const route = `${request.method} ${new URL(request.url).pathname}`;
    if (request.method !== "GET") {
      sent.push([route, await request.json().catch(() => null)]);
      if (fail) return json(fail, { error: { code: "x", message: "x" } });
    }
    if (route === "GET /v1/me")
      return json(200, {
        id: "u1",
        email: "ada@example.com",
        memberships: [
          { workspace_id: "w1", workspace_name: "Sato", role, delete_after: deleteAfter },
        ],
      });
    if (route === `GET ${WS}/export`) return json(200, { export: exported });
    if (route === `POST ${WS}/export`) {
      exported = file("preparing");
      return json(202, { export: exported });
    }
    if (route === `POST ${WS}/deletion`) {
      deleteAfter = "2026-10-29T12:00:00Z";
      return json(200, { delete_after: deleteAfter });
    }
    if (route === `DELETE ${WS}/deletion`) {
      deleteAfter = null;
      return json(204, null);
    }
    return json(200, { items: [], next_cursor: null });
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
        <DataPage />
      </AppLayout>
    </Providers>,
  );
const confirmDelete = async (name: string) => {
  fireEvent.click(await screen.findByRole("button", { name: "Delete workspace" }));
  const dialog = within(await screen.findByRole("alertdialog"));
  fireEvent.change(dialog.getByRole("textbox", { name: "Type Sato to confirm" }), {
    target: { value: name },
  });
  return dialog.getByRole("button", { name: "Delete workspace" });
};

describe("FR-L5 export and delete", () => {
  test("fr_l5_an_export_is_started_and_followed", async () => {
    expect(metadata.title).toBe("Export and delete · AutoMarketer");
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Export data" }));
    expect(await screen.findByText("Export started")).toBeVisible();
    expect(screen.getByText(/ada@example.com a link/)).toBeVisible();
    expect(screen.getByText(/We're preparing your file/)).toBeVisible();
    await waitFor(() => expect(screen.getByRole("button", { name: "Export data" })).toBeDisabled());
    expect(sent).toEqual([[`POST ${WS}/export`, null]]);
  });

  test("fr_l5_a_ready_export_has_a_download_link", async () => {
    exported = file("ready");
    mount();
    expect(await screen.findByRole("link", { name: "Download your data" })).toHaveAttribute(
      "href",
      "https://files.example/export.zip?sig=1",
    );
    expect(screen.getByRole("button", { name: "Export again" })).toBeEnabled();
  });

  test("fr_l5_a_failed_export_says_so_and_so_does_one_that_cannot_start", async () => {
    exported = file("failed");
    fail = 500;
    mount();
    expect(await screen.findByText("We couldn't prepare your file. Try again.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Export data" }));
    expect(await screen.findByText("Couldn't start the export")).toBeVisible();
  });

  test("fr_l5_deleting_needs_the_name_and_can_be_cancelled", async () => {
    mount();
    expect(await confirmDelete("Sat")).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Sato" } });
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", { name: "Delete workspace" }),
    );
    expect(await screen.findByText("Sato will be deleted on 29 Oct 2026")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(screen.queryByRole("button", { name: "Delete workspace" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Cancel deletion" }));
    expect(await screen.findByText("Deletion cancelled")).toBeVisible();
    expect(await screen.findByRole("button", { name: "Delete workspace" })).toBeVisible();
    expect(screen.queryByText(/will be deleted on/)).toBeNull();
    await waitFor(() =>
      expect(screen.getByRole("heading", { level: 1, name: "Export and delete" })).toHaveFocus(),
    );
    expect(sent).toEqual([
      [`POST ${WS}/deletion`, { name: "Sato" }],
      [`DELETE ${WS}/deletion`, null],
    ]);
  });

  test("fr_l5_a_refused_deletion_keeps_the_dialog_and_a_refused_cancel_keeps_the_banner", async () => {
    fail = 422;
    mount();
    fireEvent.click(await confirmDelete("Sato"));
    expect(await screen.findByText("Couldn't delete the workspace")).toBeInTheDocument();
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    cleanup();
    deleteAfter = "2026-10-29T12:00:00Z";
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Cancel deletion" }));
    expect(await screen.findByText("Couldn't cancel the deletion")).toBeVisible();
    expect(screen.getByText("Sato will be deleted on 29 Oct 2026")).toBeVisible();
  });

  test("fr_l5_only_the_owner_gets_the_controls", async () => {
    role = "admin";
    mount();
    expect(
      await screen.findByText("Only the owner of Sato can export or delete it."),
    ).toBeVisible();
    expect(screen.queryByRole("button", { name: "Export data" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete workspace" })).toBeNull();
  });
});
