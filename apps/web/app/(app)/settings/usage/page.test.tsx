import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { Providers } from "@/app/providers";
import AppLayout from "../../layout";
import UsagePage, { metadata } from "./page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/settings/usage",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const cap = (used: number, limit: number) => ({ used, limit });

let role: string;
let usage: ReturnType<typeof answer>;
let sent: unknown[];
let usageStatus: number;
const answer = () => ({
  budget: { used_usd: 12.5, limit_usd: 50, max_usd: 50, resets_at: "2026-11-01T00:00:00Z" },
  today: {
    posts: cap(3, 50),
    renders: cap(0, 20),
    requests: cap(120, 1000),
    resets_at: "2026-10-23T00:00:00Z",
  },
});

beforeEach(() => {
  role = "owner";
  usage = answer();
  usageStatus = 200;
  sent = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const route = `${request.method} ${new URL(request.url).pathname}`;
    if (route === "GET /v1/me")
      return json(200, {
        id: "u1",
        email: "ada@example.com",
        memberships: [{ workspace_id: "w1", workspace_name: "Sato", role }],
      });
    if (route === "GET /v1/workspaces/w1/usage") return json(usageStatus, usage);
    if (route === "PATCH /v1/workspaces/w1") {
      const body = (await request.json()) as { monthly_budget_usd: number };
      sent.push(body);
      usage.budget.limit_usd = body.monthly_budget_usd;
      return json(200, { id: "w1" });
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
        <UsagePage />
      </AppLayout>
    </Providers>,
  );

describe("FR-L3 usage", () => {
  test("fr_l3_usage_shows_the_month_and_today_against_their_limits", async () => {
    expect(metadata.title).toBe("Usage · AutoMarketer");
    mount();
    expect(await screen.findByRole("list", { name: "Usage this month" })).toHaveTextContent(
      "Spend$12.50 of $50",
    );
    const today = screen.getByRole("list", { name: "Usage today" });
    expect(today).toHaveTextContent("Posts written3 of 50");
    expect(today).toHaveTextContent("AI requests120 of 1,000");
    expect(screen.getAllByRole("progressbar")).toHaveLength(4);
    expect(screen.queryByText(/limit/, { selector: "[role=alert] *" })).toBeNull();
  });

  test("fr_l3_a_spent_budget_says_when_it_starts_again", async () => {
    usage.budget.used_usd = 20.2;
    usage.budget.limit_usd = 20;
    mount();
    expect(await screen.findByText("You've reached this month's limit for spend")).toBeVisible();
    expect(screen.getByText(/waits until 1 Nov\. Raise the monthly budget/)).toBeVisible();
  });

  test("fr_l3_a_budget_that_cannot_be_raised_does_not_say_to_raise_it", async () => {
    usage.budget.used_usd = 50.2; // at the instance's cap
    mount();
    expect(await screen.findByText(/waits until 1 Nov\.$/)).toBeVisible();
  });

  test("fr_l3_the_budget_is_checked_then_saved", async () => {
    mount();
    const input = await screen.findByRole("textbox", { name: "Monthly budget in US dollars" });
    const save = screen.getByRole("button", { name: "Save budget" });
    for (const bad of ["0", "51", "ten", "5.001"]) {
      fireEvent.change(input, { target: { value: bad } });
      fireEvent.click(save);
      expect(await screen.findByText("Enter an amount from $1 to $50.")).toBeVisible();
    }
    expect(sent).toEqual([]);
    fireEvent.change(input, { target: { value: "20" } });
    fireEvent.click(save);
    expect(await screen.findByText("The monthly budget is $20.00")).toBeVisible();
    expect(sent).toEqual([{ monthly_budget_usd: 20 }]);
    await waitFor(() =>
      expect(screen.getByRole("list", { name: "Usage this month" })).toHaveTextContent("of $20"),
    );
  });

  test("fr_l3_an_editor_sees_usage_without_the_budget_form", async () => {
    role = "editor";
    mount();
    await screen.findByRole("list", { name: "Usage today" });
    expect(screen.queryByRole("button", { name: "Save budget" })).toBeNull();
  });

  test("fr_l3_usage_that_fails_offers_try_again", async () => {
    usageStatus = 404;
    mount();
    expect(await screen.findByText("Couldn't load the usage")).toBeVisible();
    usageStatus = 200;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("list", { name: "Usage today" })).toBeVisible();
  });
});
