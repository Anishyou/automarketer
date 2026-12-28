/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, Fragment, type ComponentType, type ReactNode } from "react";
import { focusManager, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
// @ts-ignore module is built by this job
import * as LayoutModule from "../../../layout";
// @ts-ignore module is built by this job
import * as ProvidersModule from "../../../../providers";

const nav = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/brands/b1/profile",
  useRouter: () => ({ push: nav.push, replace: nav.replace, prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({ id: "b1" }),
}));

type Comp<P> = (props: P) => unknown;
const Page = PageModule.default as unknown as Comp<{ params: Promise<{ id: string }> }>;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;
const Providers = ((ProvidersModule as Record<string, unknown>).Providers ??
  (ProvidersModule as Record<string, unknown>).default) as ComponentType<{ children: ReactNode }>;

const json = (status: number, body: unknown) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const err = (code: string, details: unknown = null) => ({
  error: { code, message: "m", details, request_id: "r" },
});
const ME = {
  id: "u1",
  email: "ada@example.com",
  memberships: [{ workspace_id: "w1", workspace_name: "Ada workspace", role: "owner" }],
};
const field = (value: unknown, confidence = 0.9) => ({
  value,
  confidence,
  evidence: { url: "https://norikitchen.example/", snippet: "Nori Kitchen" },
});
const fields = (tagline = "Fresh sushi daily") => ({
  name: field("Nori Kitchen"),
  tagline: { ...field(tagline, 0.3), evidence: { url: "https://n.example/", snippet: "Sushi!" } },
  description: field("A small sushi restaurant."),
  industry: field({ vertical: "restaurant", speciality: "sushi" }),
  products: field([]),
  usps: field([]),
  audiences: field([]),
  tone: field({ words: ["Warm", "plain"], dos: [], donts: [] }),
  colours: field(["#1F3A2E"]),
  fonts: field([]),
  locations: field([]),
  languages: field(["English"]),
  offers: field([]),
  hashtags: field(["#sushi"]),
  competitors: field([]),
});
const version = (n: number, tagline?: string) => ({
  version: n,
  created_at: "2026-10-14T10:00:00Z",
  created_by: "u1",
  note: `note ${n}`,
  job_id: null,
  edited: [],
  fields: fields(tagline),
});

type Call = { method: string; path: string; search: string; body: unknown };
let calls: Call[];
let routes: Record<string, (c: Call) => Response | Promise<Response>>;
const count = (key: string) => calls.filter((c) => `${c.method} ${c.path}` === key).length;
const find = (key: string) => calls.find((c) => `${c.method} ${c.path}` === key);

beforeEach(() => {
  nav.replace.mockReset();
  calls = [];
  routes = {
    "GET /v1/me": () => json(200, ME),
    "GET /v1/brands/b1/profile": () => json(200, version(3)),
    "GET /v1/brands/b1/profile/versions": () =>
      json(
        200,
        [3, 2, 1].map((n) => ({
          version: n,
          created_at: "2026-10-14T10:00:00Z",
          created_by: "u1",
          note: `note ${n}`,
        })),
      ),
    "GET /v1/brands/b1/profile/draft": () => json(404, err("draft_not_found")),
  };
  vi.stubGlobal("fetch", async (input: Request | string, init?: RequestInit) => {
    const req = input instanceof Request ? input : new Request(input, init);
    const url = new URL(req.url);
    const text = req.method === "GET" ? "" : await req.clone().text();
    const call = {
      method: req.method,
      path: url.pathname,
      search: url.search,
      body: text ? JSON.parse(text) : undefined,
    };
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

async function node<P extends object>(C: Comp<P>, props: P): Promise<ReactNode> {
  if (C.constructor.name === "AsyncFunction") return (await C(props)) as ReactNode;
  return createElement(C as ComponentType<P>, props);
}
const mount = async () =>
  render(
    createElement(
      Providers,
      null,
      await node(Layout, {
        children: await node(Page, { params: Promise.resolve({ id: "b1" }) }),
      }),
    ),
  );
const SLOW = { timeout: 6000 };
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
// The h1 shows while loading too (as designed); the Versions action only once the profile is in.
const loaded = async () => {
  await screen.findByRole("button", { name: "Versions" }, SLOW);
  return screen.getByRole("heading", { level: 1, name: "Brand profile" });
};
const editTagline = async (value: string) => {
  fireEvent.click(await screen.findByRole("button", { name: "Edit Basics" }));
  fireEvent.change(screen.getByLabelText("Tagline"), { target: { value } });
};

describe("FR-M5 real profile matches the design", () => {
  test("ac10_renders_the_profile_in_the_shell", async () => {
    await mount();
    await loaded();
    // The shell has two: the desktop sidebar and the phone tab bar.
    expect(screen.getAllByRole("navigation", { name: "Main" }).length).toBeGreaterThan(0);

    const brandNav = screen.getByRole("navigation", { name: "Brand" });
    expect(within(brandNav).getByRole("link", { name: "Profile" })).toHaveAttribute(
      "href",
      "/brands/b1/profile",
    );
    expect(within(brandNav).getByRole("link", { name: "Profile" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getAllByText("Nori Kitchen").length).toBeGreaterThan(0);
    expect(screen.queryByText("No website")).toBeNull();
    expect(screen.getByText("Version 3, saved 14 Oct by you")).toBeVisible();
    for (const t of [
      "Basics",
      "Products and services",
      "Audiences",
      "Tone of voice",
      "Look and feel",
      "Places and languages",
      "Offers and events",
      "Social",
    ])
      expect(screen.getAllByRole("heading", { name: t }).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Low confidence").length).toBeGreaterThan(0);
    fireEvent.click(screen.getAllByRole("button", { name: "Evidence for Tagline" })[0]);
    const pop = await screen.findByRole("dialog");
    expect(within(pop).getByText(/Sushi!/)).toBeInTheDocument();
    expect(within(pop).getByText(/https:\/\/n\.example\//)).toBeInTheDocument();
    fireEvent.keyDown(pop, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.queryByText("Logo")).toBeNull();
    expect(screen.queryByRole("button", { name: /Prototype states/ })).toBeNull();
  });
});

describe("FR-M1 real brand profile editor", () => {
  test("ac11_save_patches_with_base_version_and_toasts", async () => {
    routes["PATCH /v1/brands/b1/profile"] = () => json(200, version(4, "New line"));
    await mount();
    await loaded();
    await editTagline("New line");
    click("Save changes");
    expect(await screen.findByText("Saved as version 4", {}, SLOW)).toBeInTheDocument();
    expect(find("PATCH /v1/brands/b1/profile")?.body).toEqual({
      base_version: 3,
      fields: { tagline: expect.anything() },
    });
  });

  test("ac11_conflict_dialog_resaves_on_the_newer_version", async () => {
    let n = 0;
    routes["PATCH /v1/brands/b1/profile"] = () =>
      n++ === 0
        ? json(409, err("profile_version_conflict", { current_version: 4 }))
        : json(200, version(5, "New line"));
    await mount();
    await loaded();
    await editTagline("New line");
    click("Save changes");
    expect(await screen.findByText("Someone saved a newer version", {}, SLOW)).toBeVisible();
    click("Save my changes as version 5");
    await waitFor(() => expect(count("PATCH /v1/brands/b1/profile")).toBe(2), SLOW);
    const patches = calls.filter((c) => c.method === "PATCH");
    expect((patches[1].body as { base_version: number }).base_version).toBe(4);
  });

  test("ac11_a_refetch_while_editing_keeps_the_base_version_and_diff", async () => {
    routes["PATCH /v1/brands/b1/profile"] = () =>
      json(409, err("profile_version_conflict", { current_version: 4 }));
    await mount();
    await loaded();
    await editTagline("New line");
    // Someone else saves version 4 (a new name); a window refocus refetches it mid-edit.
    routes["GET /v1/brands/b1/profile"] = () =>
      json(200, { ...version(4), fields: { ...fields(), name: field("Nori Kitchen Two") } });
    const before = count("GET /v1/brands/b1/profile");
    focusManager.setFocused(false);
    focusManager.setFocused(true);
    await waitFor(() => expect(count("GET /v1/brands/b1/profile")).toBeGreaterThan(before), SLOW);
    focusManager.setFocused(undefined);
    expect(screen.getByLabelText("Tagline")).toHaveValue("New line");
    click("Save changes");
    expect(await screen.findByText("Someone saved a newer version", {}, SLOW)).toBeVisible();
    const patch = find("PATCH /v1/brands/b1/profile")?.body as {
      base_version: number;
      fields: Record<string, unknown>;
    };
    // The edit started from version 3: it is the base, and the newer name is not sent back as an undo.
    expect(patch.base_version).toBe(3);
    expect(Object.keys(patch.fields)).toEqual(["tagline"]);
  });

  test("ac12_versions_list_and_compare_with_current", async () => {
    routes["GET /v1/brands/b1/profile"] = (c) =>
      json(200, c.search.includes("version=2") ? version(2, "Older line") : version(3));
    await mount();
    await loaded();
    click("Versions");
    const sheet = await screen.findByRole("dialog");
    expect(within(sheet).getByText("Current")).toBeVisible();
    expect(within(sheet).getAllByRole("button", { name: "Compare with current" }).length).toBe(2);
    expect(within(sheet).getByText("note 3")).toBeVisible();
    const text = sheet.textContent ?? "";
    const at = ["Version 3", "Version 2", "Version 1"].map((v) => text.indexOf(v));
    expect(at.every((i) => i >= 0)).toBe(true);
    expect(at).toEqual([...at].sort((a, b) => a - b));
    fireEvent.click(within(sheet).getAllByRole("button", { name: "Compare with current" })[0]);
    await waitFor(() =>
      expect(
        calls.some((c) => c.path === "/v1/brands/b1/profile" && c.search === "?version=2"),
      ).toBe(true),
    );
    expect(await screen.findByText("Compare versions", {}, SLOW)).toBeVisible();
    expect(await screen.findByText(/\d+ fields? changed/, {}, SLOW)).toBeVisible();
  });

  test("ac13_draft_banner_and_accept", async () => {
    routes["GET /v1/brands/b1/profile/draft"] = () => json(200, { ...version(4), version: null });
    routes["POST /v1/brands/b1/profile/draft/accept"] = () => json(200, version(4));
    await mount();
    await loaded();
    expect(await screen.findByText("A re-crawl found changes", {}, SLOW)).toBeVisible();
    // As designed, Accept draft sits in the compare view that Review draft opens.
    click("Review draft");
    fireEvent.click(await screen.findByRole("button", { name: "Accept draft" }, SLOW));

    expect(await screen.findByText("Draft accepted. It's now version 4.", {}, SLOW)).toBeVisible();
    expect(count("POST /v1/brands/b1/profile/draft/accept")).toBe(1);
  });

  test("ac13_no_draft_shows_no_banner", async () => {
    await mount();
    await loaded();
    await waitFor(() => expect(count("GET /v1/brands/b1/profile/draft")).toBeGreaterThan(0));
    expect(screen.queryByText("A re-crawl found changes")).toBeNull();
  });

  test("ac15_loading_is_aria_busy_and_a_500_offers_try_again", async () => {
    routes["GET /v1/brands/b1/profile"] = () => new Promise(() => {});
    await mount();
    await waitFor(() => expect(document.querySelector('[aria-busy="true"]')).not.toBeNull());
    cleanup();
    calls = [];
    routes["GET /v1/brands/b1/profile"] = () => json(500, err("internal"));
    await mount();
    expect(
      await screen.findByText("Couldn't load the profile", {}, { timeout: 15000 }),
    ).toBeVisible();
    const before = count("GET /v1/brands/b1/profile");
    click("Try again");
    await waitFor(() => expect(count("GET /v1/brands/b1/profile")).toBeGreaterThan(before), {
      timeout: 15000,
    });
  }, 40000);
});

describe("FR-K2 re-crawl progress", () => {
  test("ac14_recrawl_shows_progress_then_no_changes_toast", async () => {
    let polls = 0;
    routes["POST /v1/brands/b1/recrawl"] = () => json(202, { brand_id: "b1", job_id: "j9" });
    routes["GET /v1/jobs/j9"] = () =>
      json(200, {
        id: "j9",
        type: "crawl",
        status: polls++ === 0 ? "running" : "succeeded",
        progress: polls === 1 ? 40 : 100,
        result: null,
        error: null,
      });
    await mount();
    await loaded();
    click("Re-crawl website");
    await waitFor(
      () => expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "40"),
      SLOW,
    );

    expect(
      await screen.findByText("No changes found. Your profile is up to date.", {}, SLOW),
    ).toBeVisible();
  }, 20000);

  test("ac14_409_draft_pending_toast", async () => {
    routes["POST /v1/brands/b1/recrawl"] = () => json(409, err("draft_pending"));
    await mount();
    await loaded();
    click("Re-crawl website");
    expect(
      await screen.findByText("A draft is already waiting. Accept or discard it first.", {}, SLOW),
    ).toBeVisible();
  });
});

describe("FR-M1 profile save refreshes the brand list", () => {
  test("ac20_a_saved_profile_marks_the_brands_queries_stale", async () => {
    let client!: QueryClient;
    const Probe = () => {
      client = useQueryClient();
      return null;
    };
    // The shell's own brands request stays pending, so only an invalidation can mark the seed stale.
    routes["GET /v1/workspaces/w1/brands"] = () => new Promise<Response>(() => {});
    routes["PATCH /v1/brands/b1/profile"] = () => json(200, version(4, "New line"));
    render(
      createElement(
        Providers,
        null,
        createElement(
          Fragment,
          null,
          createElement(Probe),
          await node(Layout, {
            children: await node(Page, { params: Promise.resolve({ id: "b1" }) }),
          }),
        ),
      ),
    );
    await loaded();
    client.setQueryData(["brands", "w1"], []);
    expect(client.getQueryState(["brands", "w1"])?.isInvalidated).toBe(false);
    await editTagline("New line");
    click("Save changes");
    expect(await screen.findByText("Saved as version 4", {}, SLOW)).toBeInTheDocument();
    await waitFor(
      () => expect(client.getQueryState(["brands", "w1"])?.isInvalidated).toBe(true),
      SLOW,
    );
  });
});

describe("FR-N3 the voice from Instagram", () => {
  const post = (n: number, changes: object = {}) => ({
    id: `p${n}`,
    caption: `Caption ${n}`,
    url: `https://www.instagram.com/p/${n}/`,
    media_type: "image",
    posted_at: "2026-10-14T10:00:00Z",
    likes: 10,
    comments: 1,
    excluded: false,
    ...changes,
  });
  const voice = (changes: object = {}) => ({
    connected: true,
    example: null,
    job_id: null,
    learned_at: null,
    reading: null,
    examples: [],
    posts: [],
    ...changes,
  });
  const read = (changes: object = {}) =>
    voice({
      learned_at: "2026-10-15T10:00:00Z",
      reading: {
        words: ["warm", "proud"],
        dos: [],
        donts: [],
        emoji: "often",
        emojis: ["🍜"],
        hashtags: ["#ramen"],
        typical_length: 64,
        themes: [{ name: "The team", posts: 2, engagement: 9.5 }],
        posts: 6,
      },
      examples: ["p2"],
      posts: [1, 2, 3, 4, 5, 6].map((n) => post(n)),
      ...changes,
    });
  const VOICE = "GET /v1/brands/b1/voice";

  test("fr_n3_without_instagram_it_offers_to_connect_it", async () => {
    routes[VOICE] = () => json(200, voice({ connected: false }));
    await mount();
    const link = await screen.findByRole("link", { name: "Connect Instagram" }, SLOW);
    expect(link).toHaveAttribute("href", "/settings/social-accounts?brand=b1");
  });

  test("fr_n3_reading_shows_progress_then_points_to_the_draft", async () => {
    let polls = 0;
    let state: object = voice();
    routes[VOICE] = () => json(200, state);
    routes["POST /v1/brands/b1/voice/import"] = () => {
      state = voice({ job_id: "j5" });
      return json(202, { brand_id: "b1", job_id: "j5" });
    };
    routes["GET /v1/jobs/j5"] = () => {
      const done = polls++ > 0;
      if (done) {
        state = read();
        routes["GET /v1/brands/b1/profile/draft"] = () =>
          json(200, { ...version(4), version: null, note: "From your Instagram posts" });
      }
      return json(200, {
        id: "j5",
        type: "voice_import",
        status: done ? "succeeded" : "running",
        progress: done ? 100 : 40,
        result: done ? { outcome: "draft" } : null,
        error: null,
      });
    };
    await mount();
    fireEvent.click(await screen.findByRole("button", { name: "Read my posts" }, SLOW));
    await waitFor(
      () => expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "40"),
      SLOW,
    );
    expect(await screen.findByText("Your Instagram suggests changes", {}, SLOW)).toBeVisible();
    expect(
      screen.getByText("We read your posts. Review the draft for your profile."),
    ).toBeVisible();
    const section = within(await screen.findByRole("region", { name: "Voice on Instagram" }));
    expect(section.getByText("warm, proud")).toBeVisible();
    expect(section.getByText("Often 🍜")).toBeVisible();
    expect(
      section.getByText("Read from 6 posts on 15 Oct 2026. New posts follow it."),
    ).toBeVisible();
  }, 20000);

  test.each([
    ["too_few_posts", "We need at least 3 posts with text to learn how you write."],
    ["unchanged", "We read your posts. There's nothing to change in your profile."],
    ["failed", "Couldn't read your Instagram posts"],
  ])("fr_n3_an_import_that_ends_%s_says_so", async (outcome, message) => {
    let state: object = voice({ job_id: "j5" });
    routes[VOICE] = () => json(200, state);
    routes["GET /v1/jobs/j5"] = () => {
      state = voice();
      return json(200, { id: "j5", status: "succeeded", progress: 100, result: { outcome } });
    };
    await mount();
    expect(await screen.findByText(message, {}, SLOW)).toBeVisible();
    expect(await screen.findByRole("button", { name: "Read my posts" }, SLOW)).toBeEnabled();
  });

  test("fr_n3_a_post_can_be_left_out_and_comes_back_when_that_fails", async () => {
    let status = 200;
    let excluded = false;
    routes[VOICE] = () =>
      json(200, read({ posts: [post(1, { excluded }), ...[2, 3, 4, 5, 6].map((n) => post(n))] }));
    routes["PATCH /v1/voice-posts/p1"] = (c) => {
      if (status !== 200) return json(status, err("internal"));
      excluded = (c.body as { excluded: boolean }).excluded;
      return json(200, post(1, { excluded }));
    };
    await mount();
    const [first] = await screen.findAllByRole("switch", { name: "Learn from this post" }, SLOW);
    expect(screen.queryByText("Caption 6")).toBeNull();
    click("Show all 6 posts");
    expect(screen.getByText("Caption 6")).toBeVisible();
    fireEvent.click(first);
    await waitFor(() => expect(find("PATCH /v1/voice-posts/p1")?.body).toEqual({ excluded: true }));
    await waitFor(() => expect(first).not.toBeChecked());
    status = 500;
    fireEvent.click(first);
    expect(await screen.findByText("Couldn't save changes", {}, SLOW)).toBeVisible();
    expect(first).not.toBeChecked();
  });

  test("fr_a3_a_viewer_sees_the_voice_and_no_controls", async () => {
    routes["GET /v1/me"] = () =>
      json(200, { ...ME, memberships: [{ ...ME.memberships[0], role: "viewer" }] });
    routes[VOICE] = () => json(200, read());
    await mount();
    const section = within(await screen.findByRole("region", { name: "Voice on Instagram" }, SLOW));
    expect(await section.findByText("warm, proud", {}, SLOW)).toBeVisible();
    expect(section.queryByRole("switch")).toBeNull();
    expect(section.queryByRole("button", { name: "Read again" })).toBeNull();
  });

  test("fr_n4_the_caption_can_be_written_and_emptied", async () => {
    routes[VOICE] = () => json(200, voice());
    routes["PATCH /v1/brands/b1"] = (c) => json(200, { id: "b1", ...(c.body as object) });
    await mount();
    fireEvent.click(await screen.findByRole("button", { name: "Write a caption" }, SLOW));
    const field = () => screen.getByLabelText("A caption that sounds like you");
    fireEvent.change(field(), { target: { value: " Broth on. " } });
    click("Save caption");
    expect(await screen.findByRole("button", { name: "Edit caption" }, SLOW)).toHaveFocus();
    expect(screen.getByText("Broth on.")).toBeVisible();
    expect(find("PATCH /v1/brands/b1")?.body).toEqual({ voice_example: "Broth on." });
    click("Edit caption");
    fireEvent.change(field(), { target: { value: "" } });
    click("Save caption");
    await screen.findByText(/^None yet/, {}, SLOW);
    expect(calls.at(-1)?.body).toEqual({ voice_example: null });
  });

  test("fr_n3_a_failed_load_offers_another_try", async () => {
    routes[VOICE] = () => json(500, err("internal"));
    await mount();
    expect(
      await screen.findByText("Couldn't load the voice", {}, { timeout: 15000 }),
    ).toBeVisible();
    routes[VOICE] = () => json(200, voice());
    click("Try again");
    expect(await screen.findByRole("button", { name: "Read my posts" }, SLOW)).toBeVisible();
  }, 20000);
});
