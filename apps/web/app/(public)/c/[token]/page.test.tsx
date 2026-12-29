import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import PublicLayout from "../../layout";
import ClientReviewPage, { metadata } from "./page";

const URL_ = "/v1/client-reviews/tok";
const GET = `GET ${URL_}`;
const APPROVE = `POST ${URL_}/posts/p1/approve`;
const COMMENT = `POST ${URL_}/posts/p1/comments`;
const post = (id: string, extra = {}) => ({
  id,
  version: 2,
  approved: false,
  can_approve: true,
  comments: [],
  caption: `Caption ${id}\n\n#ramen`,
  hashtags: ["ramen"],
  starts_at: "2026-10-23T17:00:00Z", // Fri 23 Oct, 18:00 in London
  platforms: ["instagram", "gbp"],
  photo_url: "https://cdn.example.test/ramen.jpg",
  photo_alt: "A bowl of ramen",
  more_photos: [],
  video_note: null,
  ...extra,
});
const page = (posts: unknown[]) => ({
  name: "Hana",
  brand: "Nori Kitchen",
  timezone: "Europe/London",
  expires_at: "2026-11-18T09:00:00Z",
  posts,
});
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const err = (code: string) => ({ error: { code, message: "m", details: null, request_id: "r" } });

let routes: Record<string, () => Response>;
let sent: { route: string; body: unknown }[];

beforeEach(() => {
  sent = [];
  routes = { [GET]: () => json(200, page([post("p1")])) };
  vi.stubGlobal("fetch", async (request: Request) => {
    const route = `${request.method} ${new URL(request.url).pathname}`;
    sent.push({ route, body: request.method === "GET" ? null : await request.clone().json() });
    return routes[route]?.() ?? json(500, err("boom"));
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const mount = async () => {
  const node = await ClientReviewPage({ params: Promise.resolve({ token: "tok" }) });
  render(<PublicLayout>{node}</PublicLayout>);
};
const reads = () => sent.filter((s) => s.route === GET).length;

describe("FR-G5 client review page", () => {
  test("fr_g5_never_indexed_and_never_a_referrer", () => {
    expect(metadata.robots).toEqual({ index: false });
    expect(metadata.referrer).toBe("no-referrer");
  });

  test("fr_g5_shows_the_posts_and_approves_the_version_on_screen", async () => {
    routes[APPROVE] = () => json(200, post("p1", { version: 3, approved: true }));
    await mount();
    expect(
      await screen.findByRole("heading", { level: 1, name: "Review Nori Kitchen's posts" }),
    ).toBeInTheDocument();
    const waiting = within(screen.getByRole("region", { name: "Waiting for you" }));
    expect(waiting.getByText("Caption p1")).toBeInTheDocument();
    expect(screen.getByText(/This link works until Wed 18 Nov, 09:00/)).toBeInTheDocument();
    fireEvent.click(
      waiting.getByRole("button", { name: "Approve the post for Fri 23 Oct, 18:00" }),
    );
    const done = within(await screen.findByRole("region", { name: "Approved" }));
    expect(done.getByText("Caption p1")).toBeInTheDocument();
    expect(sent.at(-1)).toEqual({ route: APPROVE, body: { base_version: 2 } });
    expect(screen.queryByRole("region", { name: "Waiting for you" })).toBeNull();
  });

  test("fr_g5_sends_a_comment_and_keeps_what_was_typed_when_it_fails", async () => {
    await mount();
    fireEvent.click(await screen.findByRole("button", { name: /^Comment on/ }));
    fireEvent.click(screen.getByRole("button", { name: "Send comment" }));
    expect(screen.getByText("Write a comment first.")).toBeInTheDocument();
    const box = screen.getByLabelText("What should change?");
    fireEvent.change(box, { target: { value: "Use the red bowl" } });
    fireEvent.click(screen.getByRole("button", { name: "Send comment" }));
    expect(await screen.findByText("Couldn't send the comment")).toBeInTheDocument();
    expect(box).toHaveValue("Use the red bowl");

    routes[COMMENT] = () =>
      json(201, { author: "Hana", body: "Use the red bowl", created_at: "2026-10-21T18:24:00Z" });
    fireEvent.click(screen.getByRole("button", { name: "Send comment" }));
    const said = within(await screen.findByRole("list", { name: "Your comments" }));
    expect(said.getByText("You, Wed 21 Oct, 19:24")).toBeInTheDocument();
    expect(sent.at(-1)?.body).toEqual({ base_version: 2, body: "Use the red bowl" });
    expect(screen.queryByLabelText("What should change?")).toBeNull();
    expect(screen.getByRole("button", { name: /^Comment on/ })).toHaveFocus();
  });

  test("fr_g5_the_focus_moves_to_the_next_post_then_to_the_heading", async () => {
    routes[GET] = () => json(200, page([post("p1"), post("p2")]));
    routes[APPROVE] = () => json(200, post("p1", { version: 3, approved: true }));
    routes[APPROVE.replace("p1", "p2")] = () =>
      json(200, post("p2", { version: 3, approved: true }));
    await mount();
    fireEvent.click((await screen.findAllByRole("button", { name: /^Approve/ }))[0]);
    await waitFor(() => expect(screen.getByRole("button", { name: /^Comment on/ })).toHaveFocus());
    fireEvent.click(screen.getByRole("button", { name: /^Approve/ }));
    await waitFor(() => expect(screen.getByRole("heading", { level: 1 })).toHaveFocus());
  });

  test("fr_g5_a_removed_post_says_so_even_when_the_reload_fails", async () => {
    routes[APPROVE] = () => json(404, err("post_not_found"));
    await mount();
    const button = await screen.findByRole("button", { name: /^Approve/ });
    routes[GET] = () => json(500, err("internal"));
    fireEvent.click(button);
    expect(
      await screen.findByText(
        "The team removed this post. Reload the page to see the latest posts.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("Caption p1")).toBeInTheDocument();
  });

  test("fr_g5_a_post_changed_meanwhile_is_loaded_again", async () => {
    routes[APPROVE] = () => json(409, err("post_version_conflict"));
    await mount();
    const button = await screen.findByRole("button", { name: /^Approve/ });
    routes[GET] = () => json(200, page([post("p1", { version: 3, caption: "New words" })]));
    fireEvent.click(button);
    expect(await screen.findByText("New words")).toBeInTheDocument();
    expect(screen.getByText(/The team changed this post/)).toBeInTheDocument();
  });

  test("fr_g5_a_post_being_fixed_can_only_be_commented_on", async () => {
    routes[GET] = () => json(200, page([post("p1", { can_approve: false })]));
    await mount();
    expect(await screen.findByText(/still working on this post/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Approve/ })).toBeNull();
    expect(screen.getByRole("button", { name: /^Comment on/ })).toBeInTheDocument();
  });

  test.each([
    [404, "client_link_not_found", "This link doesn't work"],
    [410, "client_link_expired", "This link has expired"],
  ])("fr_g5_says_why_a_link_stopped_%s", async (status, code, title) => {
    routes[GET] = () => json(status, err(code));
    await mount();
    expect(await screen.findByRole("heading", { level: 1, name: title })).toBeInTheDocument();
  });

  test("fr_g5_says_when_nothing_waits_and_tries_again_after_a_failure", async () => {
    delete routes[GET];
    await mount();
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }, { timeout: 5000 }));
    await waitFor(() => expect(reads()).toBeGreaterThan(1));
    routes[GET] = () => json(200, page([]));
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/Nothing is waiting for you right now/)).toBeInTheDocument();
  });
});
