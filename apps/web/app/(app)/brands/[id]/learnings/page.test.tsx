import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { Providers } from "@/app/providers";
import AppLayout from "../../../layout";
import LearningsPage from "./page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/brands/b1/learnings",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({ id: "b1" }),
}));

type Json = Record<string, unknown>;
type Call = { method: string; path: string; body: Json | undefined };
const json = (status: number, body: unknown) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const err = (code: string, message = "m") => ({
  error: { code, message, details: null, request_id: "r" },
});
const learning = (id: string, text: string, extra: Json = {}): Json => ({
  id,
  text,
  evidence: "Your last 3 close-ups averaged 536 saves.",
  pinned: false,
  since: "2026-10-05T05:00:00Z",
  posts: [],
  ...extra,
});
const PAGE = {
  brand_id: "b1",
  timezone: "Europe/London",
  updated_at: "2026-10-19T05:00:00Z",
  next_update_at: "2026-10-26T06:00:00Z",
  limit: 1500,
};
const LEARNINGS = "/v1/brands/b1/learnings";
const SLOW = { timeout: 12000 };

let role: string;
let items: Json[];
let history: Json[];
let calls: Call[];
let routes: Record<string, (c: Call) => Response>;

beforeEach(() => {
  role = "editor";
  calls = [];
  items = [
    learning("l1", "Show the food close up.", {
      posts: [
        {
          post_id: "p1",
          platform: "instagram",
          metric: "saves",
          value: 1612,
          image_url: "https://media.test/ramen.jpg",
          alt_text: "A bowl of ramen",
        },
        {
          post_id: "p2",
          platform: "instagram",
          metric: null,
          value: null,
          image_url: null,
          alt_text: "Gone",
        },
      ],
    }),
    learning("l2", "Post at 6pm."),
  ];
  const ended = { from: "2026-08-10T05:00:00Z", to: "2026-09-14T05:00:00Z" };
  history = [
    { id: "h1", text: "Old one.", ...ended, reason: "replaced", removed_by: null },
    { id: "h2", text: "Bad one.", ...ended, reason: "removed", removed_by: "ada@example.com" },
    { id: "h3", text: "Lost one.", ...ended, reason: "removed", removed_by: null },
  ];
  routes = {
    "GET /v1/me": () =>
      json(200, {
        id: "u1",
        email: "ada@example.com",
        memberships: [{ workspace_id: "w1", workspace_name: "Ada workspace", role }],
      }),
    [`GET ${LEARNINGS}`]: () => json(200, { ...PAGE, items, history }),
    "PATCH /v1/learnings/l2": (c) => {
      items = items.map((l) => (l.id === "l2" ? { ...l, ...c.body } : l));
      const { id, text, pinned } = items.find((l) => l.id === "l2")!;
      return json(200, { id, text, pinned });
    },
    "DELETE /v1/learnings/l2": () => {
      items = items.filter((l) => l.id !== "l2");
      return json(204, null);
    },
  };
  vi.stubGlobal("fetch", async (input: Request | string, init?: RequestInit) => {
    const req = input instanceof Request ? input : new Request(input, init);
    const text = req.method === "GET" ? "" : await req.clone().text();
    const call = {
      method: req.method,
      path: new URL(req.url).pathname,
      body: text ? (JSON.parse(text) as Json) : undefined,
    };
    calls.push(call);
    const h = routes[`${call.method} ${call.path}`];
    return h ? h(call) : json(404, err("not_found"));
  });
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
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const mount = async () => {
  const page = await LearningsPage({ params: Promise.resolve({ id: "b1" }) });
  render(
    <Providers>
      <AppLayout>{page}</AppLayout>
    </Providers>,
  );
};
const card = async (name: string) =>
  within(await screen.findByRole("article", { name }, { timeout: 6000 }));
const press = async (name: string, button: RegExp) =>
  fireEvent.click(await (await card(name)).findByRole("button", { name: button }));

describe("FR-I5 learnings", () => {
  test("fr_i5_the_learnings_with_their_evidence_and_the_history", async () => {
    await mount();
    const first = await card("Show the food close up.");
    expect(first.getByText("1,612 saves")).toBeInTheDocument();
    expect(first.getAllByRole("img", { name: "A bowl of ramen" })).toHaveLength(1);
    expect(screen.getByText("Updated Mon 19 Oct. Next update Mon 26 Oct.")).toBeInTheDocument();
    expect(screen.getByText("35 of 1,500 characters used")).toBeInTheDocument();
    const earlier = within(screen.getByRole("region", { name: "Earlier learnings" }));
    for (const why of ["Replaced by a weekly update.", "Removed by ada@example.com.", "Removed."])
      expect(earlier.getByText(why)).toBeInTheDocument();
  });

  test("fr_i5_edit_pin_and_remove_reach_the_api", async () => {
    await mount();
    await press("Post at 6pm.", /^Edit/);
    fireEvent.change(screen.getByRole("textbox", { name: "Learning" }), {
      target: { value: " Post\nat\t5pm. " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Learning saved")).toBeInTheDocument();
    await press("Post at 5pm.", /^Pin/);
    expect(await (await card("Post at 5pm.")).findByText("Pinned")).toBeInTheDocument();
    await press("Post at 5pm.", /^Remove/);
    fireEvent.click(screen.getByRole("button", { name: "Remove learning" }));
    await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(1));
    expect(calls.filter((c) => c.method !== "GET").map((c) => [c.method, c.body])).toEqual([
      ["PATCH", { text: "Post at 5pm." }],
      ["PATCH", { pinned: true }],
      ["DELETE", undefined],
    ]);
  });

  test("fr_i5_a_refused_edit_says_why_and_keeps_what_was_typed", async () => {
    routes["PATCH /v1/learnings/l2"] = () =>
      json(422, err("learnings_too_long", "The learnings may have 1500 characters together."));
    await mount();
    await press("Post at 6pm.", /^Edit/);
    const box = screen.getByRole("textbox", { name: "Learning" });
    fireEvent.change(box, { target: { value: "Longer" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(
      await screen.findByText("The learnings may have 1500 characters together."),
    ).toBeInTheDocument();
    expect(box).toHaveValue("Longer");
  });

  test("fr_i5_focus_comes_back_after_the_edit_and_the_question", async () => {
    routes["DELETE /v1/learnings/l2"] = () => json(500, err("internal_error"));
    await mount();
    await press("Post at 6pm.", /^Edit/);
    fireEvent.keyDown(screen.getByRole("textbox", { name: "Learning" }), { key: "Escape" });
    const button = async (name: RegExp) =>
      (await card("Post at 6pm.")).getByRole("button", { name });
    expect(await button(/^Edit/)).toHaveFocus();
    for (const answer of ["Keep learning", "Remove learning"]) {
      const remove = await button(/^Remove/);
      remove.focus();
      fireEvent.click(remove);
      fireEvent.click(screen.getByRole("button", { name: answer }));
      await waitFor(async () => expect(await button(/^Remove/)).toHaveFocus());
    }
    expect(await screen.findByText("Couldn't remove the learning")).toBeInTheDocument();
    expect(await button(/^Remove/)).toHaveFocus();
  });

  test("fr_i5_one_that_ended_meanwhile_leaves_the_list", async () => {
    routes["PATCH /v1/learnings/l2"] = () => {
      items = items.filter((l) => l.id !== "l2");
      return json(404, err("learning_not_found"));
    };
    await mount();
    await press("Post at 6pm.", /^Pin/);
    expect(await screen.findByText("It was replaced or removed meanwhile.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(1));
  });

  test("fr_i5_a_viewer_only_reads", async () => {
    role = "viewer";
    await mount();
    const first = await card("Show the food close up.");
    await waitFor(() => expect(calls.some((c) => c.path === "/v1/me")).toBe(true));
    expect(first.queryAllByRole("button")).toHaveLength(0);
  });

  test("fr_i5_before_the_first_ones_the_page_says_when_they_arrive", async () => {
    items = [];
    history = [];
    await mount();
    expect(
      await screen.findByRole("heading", { name: "No learnings yet" }, { timeout: 6000 }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the calendar" })).toHaveAttribute(
      "href",
      "/brands/b1/calendar",
    );
  });

  test("fr_i5_a_failed_read_offers_try_again", async () => {
    const works = routes[`GET ${LEARNINGS}`];
    routes[`GET ${LEARNINGS}`] = () => json(403, err("forbidden"));
    await mount();
    expect(await screen.findByText("Couldn't load the learnings", {}, SLOW)).toBeInTheDocument();
    routes[`GET ${LEARNINGS}`] = works;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await card("Show the food close up.");
  });
});
