/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { act } from "react";
import { createElement, Fragment, useState, type ComponentType, type ReactNode } from "react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
// @ts-ignore module is built by this job
import * as LayoutModule from "../layout";
// @ts-ignore module is built by this job
import * as ProvidersModule from "../../providers";

const nav = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/brands",
  useRouter: () => ({ push: nav.push, replace: nav.replace, prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Comp<P> = (props: P) => unknown;
const Page = PageModule.default as unknown as ComponentType;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;
const Providers = ((ProvidersModule as Record<string, unknown>).Providers ??
  (ProvidersModule as Record<string, unknown>).default) as ComponentType<{ children: ReactNode }>;

const json = (status: number, body: unknown) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const err = (code: string) => ({ error: { code, message: "m", details: null, request_id: "r" } });
const ME = {
  id: "u1",
  email: "ada@example.com",
  memberships: [{ workspace_id: "w1", workspace_name: "Ada workspace", role: "owner" }],
};
const ME2 = {
  ...ME,
  memberships: [
    ...ME.memberships,
    { workspace_id: "w2", workspace_name: "Bob workspace", role: "editor" },
  ],
};

type ApiBrand = {
  id: string;
  website_url: string | null;
  timezone: string;
  name: string | null;
  vertical: string | null;
  colour: string | null;
  next_post: { starts_at: string; platform: string } | null;
  needs_review: number;
  accounts: string[];
  covers: string[];
};
const brand = (id: string, extra: Partial<ApiBrand> = {}): ApiBrand => ({
  id,
  website_url: `https://${id}.example/`,
  timezone: "Europe/London",
  name: `Brand ${id}`,
  vertical: "restaurant",
  colour: "#1F3A2E",
  next_post: null,
  needs_review: 0,
  accounts: [],
  covers: [],
  ...extra,
});
const cover = (id: string, n: number) => `https://files.example/${id}-${n}.jpg?sig=abc`;
const NORI = brand("b1", {
  name: "Nori Kitchen",
  next_post: { starts_at: "2026-10-24T17:30:00Z", platform: "instagram" },
  needs_review: 2,
  accounts: ["instagram", "facebook"],
  covers: [cover("b1", 1), cover("b1", 2), cover("b1", 3)],
});
const PULSE = brand("b2", { name: "Pulse Club", vertical: "shop", covers: [] });
const page = (items: ApiBrand[], next: string | null = null) => ({ items, next_cursor: next });

type Call = { method: string; path: string; search: string };
let calls: Call[];
let routes: Record<string, (c: Call) => Response | Promise<Response>>;
let client: QueryClient;
const brandCalls = () =>
  calls.filter((c) => c.method === "GET" && /^\/v1\/workspaces\/[^/]+\/brands$/.test(c.path));
const serve = (key: string, status: number, body: unknown) => {
  routes[key] = () => json(status, body);
};
const W1 = "GET /v1/workspaces/w1/brands";
const W2 = "GET /v1/workspaces/w2/brands";

beforeEach(() => {
  nav.replace.mockReset();
  calls = [];
  routes = { "GET /v1/me": () => json(200, ME) };
  vi.stubGlobal("fetch", async (input: Request | string, init?: RequestInit) => {
    const req = input instanceof Request ? input : new Request(input, init);
    const url = new URL(req.url);
    const call = { method: req.method, path: url.pathname, search: url.search };
    calls.push(call);
    const h = routes[`${req.method} ${url.pathname}`];
    return h ? h(call) : json(404, err("not_found"));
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
  Element.prototype.setPointerCapture ??= () => {};
  Element.prototype.releasePointerCapture ??= () => {};
  Element.prototype.scrollIntoView ??= () => {};
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const Probe = () => {
  client = useQueryClient();
  return null;
};
const SLOW = { timeout: 6000 };
// The layout renders main once GET /v1/me answered.
const mount = async (child: ReactNode = createElement(Page)) => {
  render(
    createElement(
      Providers,
      null,
      createElement(
        Fragment,
        null,
        createElement(Probe),
        createElement(Layout as ComponentType<{ children: ReactNode }>, null, child),
      ),
    ),
  );
  await screen.findByRole("main", {}, SLOW);
};
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const main = () => within(screen.getByRole("main"));
const rowOf = (name: string) => main().getByRole("link", { name }).closest("li") as HTMLElement;
const refetch = () => client.invalidateQueries({ queryKey: ["brands"] });
const thirteen = () => Array.from({ length: 13 }, (_, i) => brand(`n${i + 1}`));

describe("FR-M1 real brand list", () => {
  test("ac12_the_page_title_is_brands_automarketer", () => {
    expect((PageModule as { metadata?: { title?: unknown } }).metadata?.title).toBe(
      "Brands · AutoMarketer",
    );
  });

  test("ac12_each_brand_shows_its_card_data_from_the_api", async () => {
    serve(W1, 200, page([NORI, PULSE]));
    await mount();
    expect(await main().findByRole("heading", { level: 1, name: "Brands" }, SLOW)).toBeVisible();
    const nori = await main().findByRole("link", { name: "Nori Kitchen" }, SLOW);
    expect(nori).toHaveAttribute("href", "/brands/b1/profile");
    expect(main().getByRole("link", { name: "Pulse Club" })).toHaveAttribute(
      "href",
      "/brands/b2/profile",
    );

    const row = rowOf("Nori Kitchen");
    expect(row).toHaveTextContent("Restaurant, Ada workspace");
    expect(within(row).getByRole("link", { name: /^Next post Sat 24 Oct, 18:30/ })).toHaveAttribute(
      "href",
      "/brands/b1/calendar",
    );
    expect(row).toHaveTextContent("Next post Sat 24 Oct, 18:30 on Instagram");
    expect(within(row).getByRole("link", { name: "2 to review" })).toHaveAttribute(
      "href",
      "/review",
    );
    expect(row).toHaveTextContent(/Connected\s*Instagram, Facebook/);

    const pulse = rowOf("Pulse Club");
    expect(pulse).toHaveTextContent("Shop, Ada workspace");
    expect(within(pulse).getByText("No accounts")).toBeInTheDocument();
    expect(within(pulse).getByRole("link", { name: "Connect accounts" })).toHaveAttribute(
      "href",
      "/settings/social-accounts?brand=b2",
    );
    expect(within(pulse).getByRole("link", { name: "Plan posts" })).toHaveAttribute(
      "href",
      "/brands/b2/strategy",
    );
    expect(within(pulse).queryByText("Token expiring")).toBeNull();

    const srcs = Array.from(row.querySelectorAll("img")).map((i) => i.getAttribute("src"));
    expect(srcs).toEqual([cover("b1", 1), cover("b1", 2), cover("b1", 3)]);
    expect(screen.queryByRole("button", { name: "Prototype states" })).toBeNull();
  });

  test("ac13_wall_tiles_are_plain_photos_with_no_review_ring_chip_or_time", async () => {
    serve(W1, 200, page([NORI]));
    await mount();
    await main().findByRole("link", { name: "Nori Kitchen" }, SLOW);
    const row = rowOf("Nori Kitchen");
    expect(row.querySelectorAll("img")).toHaveLength(3);
    expect(within(row).queryByText("Review", { exact: true })).toBeNull();
    expect(within(row).queryByText("Sat 18:30")).toBeNull();
    expect(row.querySelector(".ring-primary")).toBeNull();
    // The link to the review queue is still there, and Add photos follows the photos.
    expect(within(row).getByRole("link", { name: "2 to review" })).toBeInTheDocument();
    expect(within(row).getByRole("link", { name: "Add photos" })).toHaveAttribute(
      "href",
      "/brands/b1/assets",
    );
  });

  test("ac14_every_page_of_a_workspace_is_requested_with_its_cursor", async () => {
    routes[W1] = (c) =>
      c.search.includes("cursor=b1") ? json(200, page([PULSE])) : json(200, page([NORI], "b1"));
    await mount();
    expect(await main().findByRole("link", { name: "Pulse Club" }, SLOW)).toBeVisible();
    expect(main().getByRole("link", { name: "Nori Kitchen" })).toBeVisible();
    const searches = brandCalls().map((c) => c.search);
    expect(searches).toHaveLength(2);
    expect(searches.some((s) => s.includes("cursor=b1"))).toBe(true);
    expect(main().getByText("2 brands")).toBeInTheDocument();
  });

  test("ac14_each_workspace_is_requested_and_the_list_view_groups_by_workspace", async () => {
    routes["GET /v1/me"] = () => json(200, ME2);
    serve(W1, 200, page([NORI]));
    serve(W2, 200, page([PULSE]));
    await mount();
    expect(await main().findByRole("link", { name: "Pulse Club" }, SLOW)).toBeVisible();
    expect(
      brandCalls()
        .map((c) => c.path)
        .sort(),
    ).toEqual(["/v1/workspaces/w1/brands", "/v1/workspaces/w2/brands"]);
    expect(rowOf("Pulse Club")).toHaveTextContent("Shop, Bob workspace");
    fireEvent.mouseDown(main().getByRole("tab", { name: "List" }));
    const ada = await main().findByRole("heading", { level: 2, name: "Ada workspace" });
    const bob = main().getByRole("heading", { level: 2, name: "Bob workspace" });
    expect(within(ada.closest("section")!).getByText("Nori Kitchen")).toBeInTheDocument();
    expect(within(bob.closest("section")!).getByText("Pulse Club")).toBeInTheDocument();
    expect(within(ada.closest("section")!).queryByText("Pulse Club")).toBeNull();
  });

  test("ac15_more_than_twelve_brands_open_as_a_list_and_a_picked_wall_is_kept", async () => {
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    routes[W1] = async () => {
      await gate;
      return json(200, page(thirteen()));
    };
    await mount();
    await waitFor(() => expect(brandCalls()).toHaveLength(1), SLOW);
    release();
    await waitFor(
      () =>
        expect(main().getByRole("tab", { name: "List" })).toHaveAttribute("aria-selected", "true"),
      SLOW,
    );
    // The List view repeats the count in each workspace section.
    expect(main().getAllByText("13 brands").length).toBeGreaterThan(0);
    fireEvent.mouseDown(main().getByRole("tab", { name: "Wall" }));
    expect(main().getByRole("tab", { name: "Wall" })).toHaveAttribute("aria-selected", "true");

    await refetch();
    await waitFor(() => expect(brandCalls()).toHaveLength(2), SLOW);
    await wait(100);
    expect(main().getByRole("tab", { name: "Wall" })).toHaveAttribute("aria-selected", "true");
  });

  test("ac15_twelve_brands_open_as_a_wall", async () => {
    serve(W1, 200, page(thirteen().slice(0, 12)));
    await mount();
    await main().findByText("12 brands", {}, SLOW);
    expect(main().getByRole("tab", { name: "Wall" })).toHaveAttribute("aria-selected", "true");
  });

  test("ac15_search_narrows_the_list_and_shows_no_match", async () => {
    serve(W1, 200, page([NORI, PULSE, brand("b3", { name: "Fresh Start" })]));
    await mount();
    await main().findByText("3 brands", {}, SLOW);
    const search = main().getByRole("textbox", { name: "Search brands" });
    fireEvent.change(search, { target: { value: "pulse" } });
    expect(main().getByText("1 brand")).toBeInTheDocument();
    expect(main().getByRole("link", { name: "Pulse Club" })).toBeInTheDocument();
    expect(main().queryByRole("link", { name: "Nori Kitchen" })).toBeNull();
    fireEvent.change(search, { target: { value: "zzzz" } });
    expect(await main().findByText('No brands match "zzzz".')).toBeInTheDocument();
  });

  test("ac15_with_brands_add_brand_links_to_onboarding", async () => {
    serve(W1, 200, page([NORI]));
    await mount();
    const add = await main().findByRole("link", { name: "Add brand" }, SLOW);
    expect(add).toHaveAttribute("href", "/onboarding");
  });

  test("ac15_zero_brands_show_the_empty_state_only", async () => {
    serve(W1, 200, page([]));
    await mount();
    expect(await main().findByText("Add a brand to start planning posts.", {}, SLOW)).toBeVisible();
    expect(main().getByRole("link", { name: "Add your first brand" })).toHaveAttribute(
      "href",
      "/onboarding",
    );
    expect(main().queryByRole("textbox", { name: "Search brands" })).toBeNull();
    expect(main().queryByRole("link", { name: "Add brand" })).toBeNull();
    expect(main().queryByRole("tab")).toBeNull();
  });

  test("ac16_a_brand_without_a_profile_is_a_setting_up_row_without_links", async () => {
    serve(
      W1,
      200,
      page([
        brand("b4", {
          name: null,
          vertical: null,
          colour: null,
          website_url: "https://www.example.com/",
        }),
      ]),
    );
    await mount();
    const host = await main().findByText("www.example.com", {}, SLOW);
    expect(main().queryByRole("link", { name: "www.example.com" })).toBeNull();
    expect(host.closest("a")).toBeNull();
    const row = host.closest("li") as HTMLElement;
    expect(within(row).getByText("Setting up")).toBeInTheDocument();
    expect(within(row).queryAllByRole("link")).toHaveLength(0);
    expect(within(row).queryByText("Nothing planned yet")).toBeNull();
    expect(within(row).queryByText("Nothing to review")).toBeNull();
    expect(row.querySelector("img")).toBeNull();
    // It counts, and the empty state does not show.
    expect(main().getByText("1 brand")).toBeInTheDocument();
    expect(main().queryByText("Add a brand to start planning posts.")).toBeNull();
  });

  test("ac16_a_manual_brand_without_a_website_is_called_new_brand", async () => {
    serve(
      W1,
      200,
      page([brand("b5", { name: null, vertical: null, colour: null, website_url: null })]),
    );
    await mount();
    const name = await main().findByText("New brand", {}, SLOW);
    expect(name.closest("a")).toBeNull();
    expect(within(name.closest("li") as HTMLElement).getByText("Setting up")).toBeInTheDocument();
    expect(main().getByText("1 brand")).toBeInTheDocument();
  });

  test("ac16_search_matches_a_setting_up_brands_display_name", async () => {
    serve(
      W1,
      200,
      page([
        NORI,
        brand("b4", { name: null, vertical: null, website_url: "https://www.example.com/" }),
      ]),
    );
    await mount();
    await main().findByText("2 brands", {}, SLOW);
    fireEvent.change(main().getByRole("textbox", { name: "Search brands" }), {
      target: { value: "example.com" },
    });
    expect(main().getByText("1 brand")).toBeInTheDocument();
    expect(main().getByText("www.example.com")).toBeInTheDocument();
  });

  test("ac17_a_pending_request_shows_the_busy_skeletons", async () => {
    routes[W1] = () => new Promise<Response>(() => {});
    await mount();
    await waitFor(() => expect(brandCalls()).toHaveLength(1), SLOW);
    await waitFor(
      () => expect(document.querySelector('main#main [aria-busy="true"]')).not.toBeNull(),
      SLOW,
    );
    expect(main().queryByText("Add a brand to start planning posts.")).toBeNull();
  });

  test("ac17_a_500_shows_the_banner_after_one_request_and_try_again_loads_the_list", async () => {
    serve(W1, 500, err("internal"));
    await mount();
    expect(await main().findByText("Couldn't load your brands", {}, SLOW)).toBeVisible();
    expect(main().getByText("Check your connection and try again.")).toBeVisible();
    await wait(1500); // the query client's first retry would come after one second
    expect(brandCalls()).toHaveLength(1);

    serve(W1, 200, page([NORI]));
    fireEvent.click(main().getByRole("button", { name: "Try again" }));
    expect(await main().findByRole("link", { name: "Nori Kitchen" }, SLOW)).toBeVisible();
    expect(brandCalls()).toHaveLength(2);
    expect(main().queryByText("Couldn't load your brands")).toBeNull();
  });

  test("ac17_one_workspace_failing_fails_the_whole_list", async () => {
    routes["GET /v1/me"] = () => json(200, ME2);
    serve(W1, 200, page([NORI]));
    serve(W2, 500, err("internal"));
    await mount();
    expect(await main().findByText("Couldn't load your brands", {}, SLOW)).toBeVisible();
    expect(main().queryByRole("link", { name: "Nori Kitchen" })).toBeNull();
  });

  test("ac17_a_failed_background_refetch_keeps_the_list_and_shows_no_banner", async () => {
    serve(W1, 200, page([NORI]));
    await mount();
    expect(await main().findByRole("link", { name: "Nori Kitchen" }, SLOW)).toBeVisible();
    serve(W1, 500, err("internal"));
    await refetch();
    await waitFor(() => expect(brandCalls()).toHaveLength(2), SLOW);
    await wait(300);
    expect(main().getByRole("link", { name: "Nori Kitchen" })).toBeVisible();
    expect(main().queryByText("Couldn't load your brands")).toBeNull();
  });

  test("ac19_the_shell_and_the_page_share_one_brands_request", async () => {
    serve(W1, 200, page([NORI]));
    await mount();
    expect(await main().findByRole("link", { name: "Nori Kitchen" }, SLOW)).toBeVisible();
    // The shell switcher is fed by the same data.
    expect(
      await screen.findByRole("button", { name: /^Switch brand, current: ?Nori Kitchen$/ }),
    ).toBeInTheDocument();
    await wait(300);
    expect(brandCalls()).toHaveLength(1);
  });
});

describe("FR-M1 round 2: focus and freshness", () => {
  test("ux1_try_again_keeps_focus_on_the_h1_on_success_and_on_a_repeat_failure", async () => {
    serve(W1, 500, err("internal"));
    await mount();
    fireEvent.click(await main().findByRole("button", { name: "Try again" }, SLOW));
    const h1 = main().getByRole("heading", { level: 1, name: "Brands" });
    expect(document.activeElement).toBe(h1);
    expect(await main().findByRole("button", { name: "Try again" }, SLOW)).toBeVisible();
    expect(document.activeElement).toBe(h1);

    serve(W1, 200, page([NORI]));
    fireEvent.click(main().getByRole("button", { name: "Try again" }));
    expect(await main().findByRole("link", { name: "Nori Kitchen" }, SLOW)).toBeVisible();
    expect(document.activeElement).toBe(h1);
    expect(document.activeElement).not.toBe(document.body);
  });

  test("ux2_clear_search_moves_focus_to_the_search_field", async () => {
    serve(W1, 200, page([NORI]));
    await mount();
    const search = await main().findByRole("textbox", { name: "Search brands" }, SLOW);
    fireEvent.change(search, { target: { value: "zzzz" } });
    fireEvent.click(main().getByRole("button", { name: "Clear search" }));
    expect(main().getByRole("link", { name: "Nori Kitchen" })).toBeVisible();
    expect(document.activeElement).toBe(search);
  });

  test("v2_opening_brands_refetches_the_list_the_shell_already_holds", async () => {
    let n = 0;
    routes[W1] = () => json(200, page([{ ...NORI, needs_review: n++ === 0 ? 2 : 0 }]));
    let open!: () => void;
    const Elsewhere = () => {
      const [on, setOn] = useState(false);
      open = () => setOn(true);
      return on ? createElement(Page) : createElement("p", null, "another page");
    };
    await mount(createElement(Elsewhere));
    // The shell loads the list once; opening /brands within the 5-minute staleTime loads it again.
    await waitFor(() => expect(brandCalls()).toHaveLength(1), SLOW);
    await waitFor(() => expect(client.getQueryState(["brands", "w1"])?.status).toBe("success"));
    act(() => open());
    await waitFor(() => expect(brandCalls()).toHaveLength(2), SLOW);
    const row = await waitFor(() => {
      const r = rowOf("Nori Kitchen");
      expect(r).toHaveTextContent("Nothing to review");
      return r;
    }, SLOW);
    expect(within(row).queryByRole("link", { name: "2 to review" })).toBeNull();
  });
});
