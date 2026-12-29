import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { Providers } from "@/app/providers";
import { Toaster } from "@/components/ui/toast";
import ClientLinksPage, { metadata } from "./page";

const shell = vi.hoisted(() => ({
  value: { brand: { id: "b1", name: "Nori Kitchen" } as { id: string; name: string } | null },
}));
vi.mock("next/navigation", () => ({
  usePathname: () => "/settings/client-links",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));
vi.mock("@/components/shell/app-shell", () => ({
  useShellBrand: () => ({ brand: shell.value.brand, loading: false }),
}));

const LIST = "/v1/brands/b1/client-links";
const link = (id: string, name: string, expires_at = "2999-01-01T09:00:00Z") => ({
  id,
  name,
  url: `https://app.example/c/${id}`,
  created_at: "2026-10-14T10:00:00Z",
  expires_at,
  last_opened_at: null,
});
const json = (status: number, body: unknown) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const err = (code: string, message = "m") => ({
  error: { code, message, details: null, request_id: "r" },
});

let stored: ReturnType<typeof link>[];
let bodies: unknown[];
let routes: Record<string, () => Response>;
const writeText = vi.fn(async () => {});

beforeEach(() => {
  shell.value = { brand: { id: "b1", name: "Nori Kitchen" } };
  stored = [link("l1", "Hana"), link("l2", "Tom", "2020-01-01T09:00:00Z")];
  bodies = [];
  writeText.mockClear();
  routes = {
    [`GET ${LIST}`]: () => json(200, { items: stored }),
    [`POST ${LIST}`]: () => {
      stored = [link("l3", "Ben"), ...stored];
      return json(201, stored[0]);
    },
    "DELETE /v1/client-links/l1": () => {
      stored = stored.filter((l) => l.id !== "l1");
      return json(204, null);
    },
  };
  vi.stubGlobal("fetch", async (request: Request) => {
    if (request.method === "POST") bodies.push(await request.clone().json());
    const route = `${request.method} ${new URL(request.url).pathname}`;
    return routes[route]?.() ?? json(404, err("not_found"));
  });
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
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
      <Toaster>
        <ClientLinksPage />
      </Toaster>
    </Providers>,
  );
const rows = async () =>
  within(await screen.findByRole("list", { name: "Client links" })).getAllByRole("listitem");

describe("FR-G5 client links settings", () => {
  test("fr_g5_lists_the_brands_links_and_copies_one", async () => {
    expect(metadata.title).toBe("Client links · AutoMarketer");
    mount();
    const [hana, tom] = await rows();
    expect(hana).toHaveTextContent("Never opened.");
    expect(tom).toHaveTextContent("Expired");
    expect(screen.getByText(/These are for Nori Kitchen/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Copy the link for Hana" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("https://app.example/c/l1"));
  });

  test("fr_g5_creates_and_removes_a_link", async () => {
    mount();
    await rows();
    fireEvent.click(screen.getByRole("button", { name: "Create link" }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.change(dialog.getByLabelText("Who is it for?"), { target: { value: " Ben " } });
    fireEvent.click(dialog.getByRole("button", { name: "Create link" }));
    await waitFor(async () => expect(await rows()).toHaveLength(3));
    expect(bodies).toEqual([{ name: "Ben", days: 30 }]);
    fireEvent.click(await screen.findByRole("button", { name: "Remove the link for Hana" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove link" }));
    await waitFor(async () => expect(await rows()).toHaveLength(2));
  });

  test("fr_g5_says_why_a_link_was_not_created", async () => {
    routes[`POST ${LIST}`] = () => json(409, err("too_many_client_links", "Remove a link first."));
    mount();
    await rows();
    fireEvent.click(screen.getByRole("button", { name: "Create link" }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.change(dialog.getByLabelText("Who is it for?"), { target: { value: "Ben" } });
    fireEvent.click(dialog.getByRole("button", { name: "Create link" }));
    expect(await screen.findByText("Remove a link first.")).toBeInTheDocument();
    expect(dialog.getByLabelText("Who is it for?")).toHaveValue("Ben");
  });

  test("fr_g5_a_viewer_is_told_and_no_brand_leads_to_the_brands", async () => {
    routes[`GET ${LIST}`] = () => json(403, err("forbidden"));
    mount();
    expect(await screen.findByText(/Only people who can approve posts/)).toBeInTheDocument();
    cleanup();
    shell.value = { brand: null };
    mount();
    expect(screen.getByRole("link", { name: "Go to brands" })).toHaveAttribute("href", "/brands");
  });
});
