/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { Providers } from "@/app/providers";
import AppLayout from "../../layout";
// @ts-ignore module is built by this job
import * as PageModule from "./page";

// ---- harness ----
const nav = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/settings/social-accounts",
  useRouter: () => ({ push: nav.push, replace: nav.replace, prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Search = { brand?: string | string[] };
type Comp<P> = (props: P) => unknown;
type Json = Record<string, unknown>;
type Call = { method: string; path: string; search: string; body: Json | undefined };
const Page = (PageModule as { default: unknown }).default as Comp<{
  searchParams: Promise<Search>;
}>;

const BRAND = "3f2b8c1e-5d4a-4e6b-9c7d-1a2b3c4d5e6f";
const LIST = `GET /v1/brands/${BRAND}/social-accounts`;
const SYNC = `POST /v1/brands/${BRAND}/social-accounts/sync`;
const CONNECT = `POST /v1/brands/${BRAND}/social-accounts/connect`;

const json = (status: number, body: unknown) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const err = (code: string, message = "m", details: unknown = null) => ({
  error: { code, message, details, request_id: "r" },
});
const ME = (role = "owner") => ({
  id: "u1",
  email: "ada@example.com",
  memberships: [{ workspace_id: "w1", workspace_name: "Ada workspace", role }],
});
const PROFILE = {
  version: 1,
  created_at: "2026-10-14T10:00:00Z",
  created_by: "u1",
  note: null,
  job_id: null,
  edited: [],
  fields: {
    name: { value: "Nori Kitchen", confidence: 0.9, evidence: null },
    colours: { value: ["#1F3A2E"], confidence: 0.9, evidence: null },
  },
};
const item = (platform: string, status: string, handle: string | null) => ({
  platform,
  status,
  handle,
  connected_at: status === "not_connected" ? null : "2026-10-01T10:00:00Z",
});
const ACCOUNTS = {
  items: [
    item("instagram", "connected", "@nori"),
    item("facebook", "disconnected", "Nori Kitchen"),
    item("gbp", "not_connected", null),
  ],
};
const hold = () => {
  let release!: () => void;
  const gate = new Promise<void>((r) => (release = r));
  return { gate, release };
};

let calls: Call[];
let routes: Record<string, (c: Call) => Response | Promise<Response>>;
let assign: ReturnType<typeof vi.fn>;
const count = (key: string) => calls.filter((c) => `${c.method} ${c.path}` === key).length;
const given = (key: string, status: number, body: unknown) => {
  routes[key] = () => json(status, body);
};

beforeEach(() => {
  nav.replace.mockReset();
  nav.push.mockReset();
  calls = [];
  routes = {
    "GET /v1/me": () => json(200, ME()),
    [`GET /v1/brands/${BRAND}/profile`]: () => json(200, PROFILE),
    [LIST]: () => json(200, ACCOUNTS),
    [SYNC]: () => json(200, ACCOUNTS),
    [CONNECT]: () => json(200, { url: "https://partner.example/connect" }),
  };
  vi.stubGlobal("fetch", async (input: Request | string, init?: RequestInit) => {
    const req = input instanceof Request ? input : new Request(input, init);
    const url = new URL(req.url);
    const text = req.method === "GET" ? "" : await req.clone().text();
    const call = {
      method: req.method,
      path: url.pathname,
      search: url.search,
      body: text ? (JSON.parse(text) as Json) : undefined,
    };
    calls.push(call);
    const h = routes[`${req.method} ${url.pathname}`];
    return h ? h(call) : json(404, err("not_found"));
  });
  // jsdom's location.assign cannot be spied on; a stand-in location can be stubbed.
  assign = vi.fn();
  vi.stubGlobal("location", { ...window.location, assign });
  window.matchMedia = ((q: string) => ({
    matches: q === "(min-width: 1024px)",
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
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const mount = async (searchParams: Search = { brand: BRAND }) => {
  const props = { searchParams: Promise.resolve(searchParams) };
  const page =
    Page.constructor.name === "AsyncFunction"
      ? ((await Page(props)) as ReactNode)
      : createElement(Page as ComponentType<typeof props>, props);
  return render(
    <Providers>
      <AppLayout>{page}</AppLayout>
    </Providers>,
  );
};
const SLOW = { timeout: 6000 };
// A failed query may be retried by the app's query client (three times, with back-off) first.
const LONG = { timeout: 12000 };
const tick = (ms = 150) => new Promise((r) => setTimeout(r, ms));
const main = () => within(screen.getByRole("main"));
const rowsList = () => screen.findByRole("list", { name: /accounts$/ }, SLOW);
const rows = async () => within(await rowsList()).getAllByRole("listitem");
const label = (b: HTMLElement) => b.getAttribute("aria-label") ?? b.textContent ?? "";
const connectButtons = () =>
  screen.getAllByRole("button").filter((b) => /^(Connect|Reconnect)\b/.test(label(b)));
// A disabled button cannot be focused, so its tooltip sits on a wrapping span.
async function tooltipOn(button: HTMLElement) {
  const wrapper = button.parentElement!;
  fireEvent.focus(wrapper);
  fireEvent.pointerMove(wrapper);
  return (await screen.findByRole("tooltip")).textContent;
}
const pageshow = () =>
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));

describe("FR-H8 social accounts settings", () => {
  test("ac19_rows_come_in_api_order_and_the_sync_answer_replaces_them", async () => {
    expect((PageModule as { metadata?: { title?: unknown } }).metadata?.title).toBe(
      "Social accounts · AutoMarketer",
    );
    const gate = hold();
    routes[SYNC] = async () => {
      await gate.gate;
      return json(200, {
        items: [
          item("instagram", "connected", "@nori"),
          item("facebook", "connected", "Nori Kitchen"),
          item("gbp", "connected", "@nori.gbp"),
        ],
      });
    };
    await mount();
    const list = await rows();
    expect(list).toHaveLength(3);
    expect(list[0]).toHaveTextContent("@nori");
    expect(list[0]).toHaveTextContent("Connected");
    expect(list[1]).toHaveTextContent("Disconnected");
    expect(within(list[1]).getByRole("button", { name: /^Reconnect/ })).toBeInTheDocument();
    expect(list[2]).toHaveTextContent("Not connected");
    expect(within(list[2]).getByRole("button", { name: /^Connect/ })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Nori Kitchen" })).toBeInTheDocument();
    expect(screen.getByText(/is disconnected/)).toBeInTheDocument();
    expect(screen.queryByText(/Token expiring/)).not.toBeInTheDocument();
    await waitFor(() => expect(count(SYNC)).toBe(1), SLOW);
    gate.release();
    await waitFor(() => expect(list[2]).toHaveTextContent("@nori.gbp"), SLOW);
    expect(screen.queryByText(/is disconnected/)).not.toBeInTheDocument();
    await tick(300);
    expect(count(SYNC)).toBe(1);
  });

  test("ac19_the_page_shows_a_busy_container_while_loading", async () => {
    const gate = hold();
    routes[LIST] = async () => {
      await gate.gate;
      return json(200, ACCOUNTS);
    };
    await mount();
    await waitFor(
      () => expect(screen.getByRole("main").querySelector('[aria-busy="true"]')).not.toBeNull(),
      SLOW,
    );
    gate.release();
    await rowsList();
  });

  test("ac20_a_403_sync_changes_and_shows_nothing", async () => {
    routes[SYNC] = () => json(403, err("forbidden"));
    await mount();
    const list = await rows();
    await waitFor(() => expect(count(SYNC)).toBe(1), SLOW);
    await tick(300);
    expect(
      screen.queryByText(/Couldn't check with our publishing partner/),
    ).not.toBeInTheDocument();
    expect(await rows()).toHaveLength(3);
    expect(list[0]).toHaveTextContent("@nori");
  });

  test("ac20_a_502_sync_offers_try_again_which_syncs_again", async () => {
    routes[SYNC] = () => json(502, err("aggregator_unavailable", "Partner is down."));
    await mount();
    await rows();
    expect(
      await screen.findByText("Couldn't check with our publishing partner", {}, LONG),
    ).toBeInTheDocument();
    expect(
      screen.getByText("These may be out of date. Try again in a minute."),
    ).toBeInTheDocument();
    const syncs = count(SYNC);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(count(SYNC)).toBeGreaterThan(syncs), SLOW);
  });

  test("ac20_a_409_sync_shows_the_api_message", async () => {
    routes[SYNC] = () =>
      json(409, err("profile_key_unreadable", "We can't read the partner key for this brand."));
    await mount();
    await rows();
    expect(
      await screen.findByText("Couldn't check with our publishing partner", {}, LONG),
    ).toBeInTheDocument();
    expect(screen.getByText("We can't read the partner key for this brand.")).toBeInTheDocument();
    expect(screen.queryByText(/in a minute/)).not.toBeInTheDocument();
  });

  test("ac21_connect_posts_the_return_to_body_and_disables_the_other_buttons_while_pending", async () => {
    const gate = hold();
    routes[CONNECT] = async () => {
      await gate.gate;
      return json(200, { url: "https://partner.example/connect" });
    };
    await mount();
    const list = await rows();
    const press = within(list[2]).getByRole("button", { name: /^Connect/ });
    expect(label(press)).toContain("Google Business");
    fireEvent.click(press);
    await waitFor(() => expect(count(CONNECT)).toBe(1), SLOW);
    expect(calls.find((c) => `${c.method} ${c.path}` === CONNECT)!.body).toEqual({
      return_to: "settings",
    });
    expect(press).toHaveAttribute("aria-busy", "true");
    const others = connectButtons().filter((b) => b !== press);
    expect(others.length).toBeGreaterThanOrEqual(2); // the row's Reconnect and the Banner's
    others.forEach((b) => expect(b).toBeDisabled());
    gate.release();
    await waitFor(
      () => expect(assign).toHaveBeenCalledWith("https://partner.example/connect"),
      SLOW,
    );
  });

  test("ac21_a_non_http_url_is_not_followed_and_toasts_couldnt_connect", async () => {
    routes[CONNECT] = () => json(200, { url: "javascript:x" });
    await mount();
    const list = await rows();
    fireEvent.click(within(list[2]).getByRole("button", { name: /^Connect/ }));
    expect(await screen.findByText("Couldn't connect", {}, SLOW)).toBeInTheDocument();
    expect(assign).not.toHaveBeenCalled();
  });

  test("ac21_a_403_toasts_you_cant_connect_accounts", async () => {
    routes[CONNECT] = () => json(403, err("forbidden"));
    await mount();
    const list = await rows();
    fireEvent.click(within(list[2]).getByRole("button", { name: /^Connect/ }));
    expect(await screen.findByText("You can't connect accounts", {}, SLOW)).toBeInTheDocument();
    expect(screen.getByText("Ask an owner, admin or editor to connect them.")).toBeInTheDocument();
  });

  test("ac21_a_502_toasts_the_api_message_and_frees_the_buttons", async () => {
    routes[CONNECT] = () => json(502, err("aggregator_unavailable", "Partner is down."));
    await mount();
    const list = await rows();
    fireEvent.click(within(list[2]).getByRole("button", { name: /^Connect/ }));
    expect(await screen.findByText("Couldn't connect", {}, SLOW)).toBeInTheDocument();
    expect(screen.getByText("Partner is down.")).toBeInTheDocument();
    await waitFor(() => connectButtons().forEach((b) => expect(b).not.toBeDisabled()));
  });

  test("ac21_a_bfcache_return_clears_pending_and_syncs_again", async () => {
    const gate = hold();
    routes[CONNECT] = async () => {
      await gate.gate;
      return json(200, { url: "https://partner.example/connect" });
    };
    await mount();
    const list = await rows();
    fireEvent.click(within(list[2]).getByRole("button", { name: /^Connect/ }));
    await waitFor(() => expect(count(CONNECT)).toBe(1), SLOW);
    await waitFor(() => expect(count(SYNC)).toBe(1), SLOW);
    gate.release();
    await waitFor(() => expect(assign).toHaveBeenCalled(), SLOW);
    pageshow();
    await waitFor(() => expect(count(SYNC)).toBe(2), SLOW);
    await waitFor(() => connectButtons().forEach((b) => expect(b).toBeEnabled()), SLOW);
  });

  test("ac21_a_viewer_gets_disabled_buttons_with_the_reason", async () => {
    routes["GET /v1/me"] = () => json(200, ME("viewer"));
    routes[SYNC] = () => json(403, err("forbidden"));
    await mount();
    const list = await rows();
    const connect = within(list[2]).getByRole("button", { name: /^Connect/ });
    expect(connect).toBeDisabled();
    expect(await tooltipOn(connect)).toContain("Ask an owner, admin or editor to connect accounts");
    connectButtons().forEach((b) => expect(b).toBeDisabled());
    fireEvent.click(connect);
    expect(count(CONNECT)).toBe(0);
  });

  test.each([
    ["no brand", {}],
    ["two brands", { brand: ["a", "b"] }],
    ["a brand that is not a uuid", { brand: "not-a-uuid" }],
  ])("ac22_%s shows the open-a-brand state and sends no request", async (_name, search) => {
    await mount(search as Search);
    expect(
      await screen.findByText("Open a brand to see its social accounts.", {}, SLOW),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Social accounts" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to brands" })).toHaveAttribute("href", "/brands");
    await tick(300);
    expect(calls.filter((c) => c.path.startsWith("/v1/brands"))).toEqual([]);
  });

  test.each([404, 422])("ac22_a_%i_on_the_list_shows_the_open_a_brand_state", async (status) => {
    given(LIST, status, err("brand_not_found"));
    await mount();
    expect(
      await screen.findByText("Open a brand to see its social accounts.", {}, LONG),
    ).toBeInTheDocument();
    expect(main().getByRole("link", { name: "Go to brands" })).toHaveAttribute("href", "/brands");
  });

  test("ac22_a_500_on_the_list_shows_a_banner_with_try_again", async () => {
    let broken = true;
    routes[LIST] = () => (broken ? json(500, err("internal_error")) : json(200, ACCOUNTS));
    await mount();
    expect(await screen.findByText("Couldn't load social accounts", {}, LONG)).toBeInTheDocument();
    expect(screen.getByText("Check your connection and try again.")).toBeInTheDocument();
    broken = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await rows()).toHaveLength(3);
  });

  // ---- Round 2: every Try again moves focus on success and re-announces a repeat failure ----
  test("ac22_try_again_on_the_list_moves_focus_to_the_h1_once_the_rows_show", async () => {
    let broken = true;
    routes[LIST] = () => (broken ? json(500, err("internal_error")) : json(200, ACCOUNTS));
    await mount();
    expect(await screen.findByText("Couldn't load social accounts", {}, LONG)).toBeInTheDocument();
    broken = false;
    const button = screen.getByRole("button", { name: "Try again" });
    button.focus();
    fireEvent.click(button);
    await rows();
    await waitFor(
      () =>
        expect(document.activeElement).toBe(
          screen.getByRole("heading", { level: 1, name: "Social accounts" }),
        ),
      SLOW,
    );
  });

  test("ac20_a_repeat_502_sync_mounts_the_banner_again_and_success_focuses_the_h1", async () => {
    let answer = 502;
    routes[SYNC] = () =>
      answer === 200
        ? json(200, ACCOUNTS)
        : json(502, err("aggregator_unavailable", "Partner is down."));
    await mount();
    await rows();
    const status = () =>
      screen
        .queryAllByRole("status")
        .find((b) => b.textContent?.includes("Couldn't check with our publishing partner"));
    await waitFor(() => expect(status()).toBeDefined(), LONG);
    const first = status()!;
    const button = within(first).getByRole("button", { name: "Try again" });
    button.focus();
    fireEvent.click(button);
    // A new Banner element is announced again, and focus is back on its Try again.
    await waitFor(() => expect(status()).not.toBe(first), SLOW);
    const again = within(status()!).getByRole("button", { name: "Try again" });
    await waitFor(() => expect(document.activeElement).toBe(again), SLOW);
    answer = 200;
    fireEvent.click(again);
    await waitFor(() => expect(status()).toBeUndefined(), SLOW);
    await waitFor(
      () =>
        expect(document.activeElement).toBe(
          screen.getByRole("heading", { level: 1, name: "Social accounts" }),
        ),
      SLOW,
    );
  });
});
