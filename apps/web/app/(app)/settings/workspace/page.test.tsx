import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { Providers } from "@/app/providers";
import AppLayout from "../../layout";
import WorkspacePage, { metadata } from "./page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/settings/workspace",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const settings = () => ({
  id: "w1",
  name: "Sato",
  ai_images: "fallback_only",
  auto_write: true,
  monthly_budget_usd: null,
  timezone: null as string | null,
  banned_words: ["cheap"],
  text_route: textRoute,
  image_route: null,
});
const luna = { provider: "openai", model: "gpt-6-luna" };
const sonnet = { provider: "anthropic", model: "claude-sonnet-5-6" };
const flare = { provider: "openai", model: "gpt-image-2.6-flare" };

let textRoute: { provider: string; model: string } | null;
let role: string;
let patchStatus: number;
let sent: unknown[];

beforeEach(() => {
  textRoute = null;
  role = "admin";
  patchStatus = 200;
  sent = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const route = `${request.method} ${new URL(request.url).pathname}`;
    if (route === "GET /v1/me")
      return json(200, {
        id: "u1",
        email: "ada@example.com",
        memberships: [{ workspace_id: "w1", workspace_name: "Sato", role }],
      });
    if (route === "GET /v1/workspaces/w1") return json(200, settings());
    if (route === "GET /v1/workspaces/w1/providers")
      return json(200, {
        text: { default: luna, options: [luna, sonnet] },
        image: { default: flare, options: [flare] },
      });
    if (route === "PATCH /v1/workspaces/w1") {
      const body = (await request.json()) as object;
      sent.push(body);
      return json(patchStatus, { ...settings(), ...body });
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
        <WorkspacePage />
      </AppLayout>
    </Providers>,
  );

describe("FR-L4 workspace settings", () => {
  test("fr_l4_the_settings_are_shown_and_saved", async () => {
    expect(metadata.title).toBe("Workspace settings · AutoMarketer");
    mount();
    const name = await screen.findByRole("textbox", { name: "Workspace name" });
    expect(name).toHaveValue("Sato");
    expect(screen.getByRole("combobox", { name: "Default time zone" })).toHaveTextContent(
      "The time zone of whoever adds the brand",
    );
    fireEvent.change(name, { target: { value: " Sato Group " } });
    fireEvent.change(screen.getByRole("textbox", { name: "Banned words" }), {
      target: { value: "cheap\n\n best ever " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Changes saved")).toBeVisible();
    expect(sent).toEqual([
      {
        name: "Sato Group",
        timezone: null,
        ai_images: "fallback_only",
        banned_words: ["cheap", "best ever"],
      },
    ]);
  });

  test("fr_l4_a_missing_name_and_a_long_word_are_not_sent", async () => {
    mount();
    const name = await screen.findByRole("textbox", { name: "Workspace name" });
    fireEvent.change(name, { target: { value: " " } });
    fireEvent.change(screen.getByRole("textbox", { name: "Banned words" }), {
      target: { value: "x".repeat(61) },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(screen.getByText("Enter a name for the workspace.")).toBeVisible();
    expect(screen.getByText("Keep each line to 60 characters.")).toBeVisible();
    await waitFor(() => expect(name).toHaveFocus());
    expect(sent).toEqual([]);
  });

  test("fr_l4_a_failed_save_says_so_and_keeps_the_text", async () => {
    patchStatus = 500;
    mount();
    const name = await screen.findByRole("textbox", { name: "Workspace name" });
    fireEvent.change(name, { target: { value: "Sato Group" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Couldn't save the changes")).toBeVisible();
    expect(name).toHaveValue("Sato Group");
  });

  test("fr_e7_the_ai_that_writes_can_be_chosen", async () => {
    mount();
    const model = await screen.findByRole("combobox", { name: "AI for writing" });
    expect(model).toHaveTextContent("Standard: gpt-6-luna (OpenAI)");
    // One image model only: nothing to choose.
    expect(screen.queryByRole("combobox", { name: "AI for images" })).toBeNull();
    fireEvent.keyDown(model, { key: "Enter" });
    fireEvent.click(await screen.findByRole("option", { name: "claude-sonnet-5-6 (Anthropic)" }));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Changes saved")).toBeVisible();
    expect(sent).toEqual([expect.objectContaining({ text_route: sonnet })]);
    expect(sent[0]).not.toHaveProperty("image_route");
  });

  test("fr_e7_a_model_that_is_gone_is_shown_and_not_sent_again", async () => {
    textRoute = { provider: "anthropic", model: "claude-old" };
    mount();
    expect(await screen.findByRole("combobox", { name: "AI for writing" })).toHaveTextContent(
      "claude-old (Anthropic), not available: Standard is used",
    );
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Changes saved")).toBeVisible();
    expect(sent[0]).not.toHaveProperty("text_route");
  });

  test("fr_l4_an_editor_only_reads_them", async () => {
    role = "editor";
    mount();
    expect(await screen.findByRole("textbox", { name: "Workspace name" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
    expect(screen.getByText("Only an owner or admin can change these.")).toBeVisible();
  });
});
