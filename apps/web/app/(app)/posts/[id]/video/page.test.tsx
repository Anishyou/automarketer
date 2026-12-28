import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Toaster } from "@/components/ui/toast";
import { TooltipProvider } from "@/components/ui/tooltip";
import { ApiVideo } from "./api-video";

vi.mock("next/navigation", () => ({
  usePathname: () => "/posts/p1/video",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

type Call = { method: string; path: string; body: Record<string, unknown> | null };
let calls: Call[] = [];
let post: Record<string, unknown>;
let video: Record<string, unknown> | null;
let job: Record<string, unknown>;
let role: string;
let renderAnswer: () => Response;

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const error = (status: number, code: string) => json({ error: { code, message: code } }, status);
const scene = (n: number, caption: string | null) => ({
  asset_id: `a${n}`,
  caption,
  voice_over: `Line ${n}`,
});
const variant = (assetId: string, reason = "Slideshow video of 3 real photos.") => ({
  platform: "instagram",
  asset_id: assetId,
  video: true,
  visual_reason: reason,
});

beforeEach(() => {
  calls = [];
  role = "owner";
  post = {
    id: "p1",
    brand_id: "b1",
    status: "needs_review",
    version: 3,
    pending_job_id: null,
    variants: [variant("v1")],
  };
  video = {
    platform: "instagram",
    aspect: "9:16",
    template: "clean",
    templates: [
      { id: "clean", label: "Clean", description: "Small" },
      { id: "bold", label: "Bold", description: "Large" },
    ],
    scenes: [scene(1, "First words"), scene(2, "Second words"), scene(3, null)],
  };
  job = { id: "j1", status: "running", progress: 40, result: null };
  renderAnswer = () => {
    post = { ...post, status: "generating", version: 4, pending_job_id: "j1" };
    return json(post, 202);
  };
  window.matchMedia = ((q: string) => ({
    matches: false,
    media: q,
    addEventListener: () => {},
    removeEventListener: () => {},
  })) as unknown as typeof window.matchMedia;
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
  // jsdom's own reader refuses the Blob of Node's Response.
  vi.stubGlobal(
    "FileReader",
    class {
      result = "data:image/png;base64,cG5n";
      onload: () => void = () => {};
      readAsDataURL() {
        this.onload();
      }
    },
  );
  vi.stubGlobal("fetch", async (request: Request) => {
    const { pathname } = new URL(request.url);
    const text = await request.text();
    calls.push({
      method: request.method,
      path: pathname,
      body: text ? (JSON.parse(text) as Record<string, unknown>) : null,
    });
    if (pathname === "/v1/me")
      return json({
        id: "u1",
        email: "a@b.c",
        name: "A",
        memberships: [{ workspace_id: "w1", workspace_name: "W", role }],
      });
    if (pathname === "/v1/workspaces/w1/brands")
      return json({ items: [{ id: "b1", workspace_id: "w1", name: "Nori" }], next_cursor: null });
    if (pathname === "/v1/brands/b1/profile")
      return json({
        fields: {
          name: { value: "Nori" },
          colours: { value: ["#1F3A2E"] },
          website: { value: null },
        },
      });
    if (pathname === "/v1/posts/p1") return json(post);
    if (pathname === "/v1/posts/p1/video/preview")
      return new Response("png", { headers: { "content-type": "image/png" } });
    if (pathname === "/v1/posts/p1/video")
      return request.method === "POST"
        ? renderAnswer()
        : video
          ? json(video)
          : error(409, "not_a_video");
    if (pathname === "/v1/jobs/j1/cancel") {
      job = { ...job, status: "cancelled" };
      return json(job);
    }
    if (pathname === "/v1/jobs/j1") return json(job);
    if (pathname.endsWith("/url")) return json({ url: "https://files.test/a.jpg" });
    return error(404, "not_found");
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const mount = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <Toaster>
          <ApiVideo postId="p1" />
        </Toaster>
      </TooltipProvider>
    </QueryClientProvider>,
  );
const sent = (path: string) => calls.filter((c) => c.method === "POST" && c.path === path);
const first = () => screen.findByRole("textbox", { name: "Scene 1" });

test("fr_f7_the_api_draws_the_scene_after_the_typing_stops", async () => {
  mount();
  fireEvent.change(await first(), { target: { value: "New words" } });
  const figure = screen.getByRole("figure", { name: "Preview, scene 1 of 3" });
  expect(
    await within(figure).findByRole("img", { name: "New words" }, { timeout: 4000 }),
  ).toBeVisible();
  await waitFor(() =>
    expect(sent("/v1/posts/p1/video/preview").at(-1)?.body).toEqual({
      template: "clean",
      scene: { asset_id: "a1", caption: "New words", voice_over: "Line 1" },
    }),
  );
});

test("fr_f3_the_changed_script_is_rendered_and_the_new_video_is_announced", async () => {
  mount();
  fireEvent.change(await first(), { target: { value: "New words" } });
  fireEvent.click(screen.getByRole("radio", { name: /Bold/ }));
  fireEvent.click(screen.getByRole("button", { name: "Render video" }));
  expect(await screen.findByRole("progressbar", { name: "Rendering the video" })).toBeVisible();
  expect(await screen.findByText("40%")).toBeVisible();
  const [{ body }] = sent("/v1/posts/p1/video");
  expect(body).toMatchObject({ base_version: 3, template: "bold" });
  expect((body as { scenes: unknown[] }).scenes[0]).toEqual({
    asset_id: "a1",
    caption: "New words",
    voice_over: "Line 1",
  });
  expect(await first()).toBeDisabled();
  job = { ...job, status: "succeeded" };
  post = { ...post, status: "needs_review", pending_job_id: null, variants: [variant("v2")] };
  expect(await screen.findByText("Video rendered", {}, { timeout: 5000 })).toBeVisible();
  expect(await first()).toHaveValue("New words");
  // Another change isn't in the video yet.
  expect(screen.getByText("Rendered")).toBeVisible();
  fireEvent.click(screen.getByRole("radio", { name: /Clean/ }));
  expect(screen.queryByText("Rendered")).toBeNull();
}, 10_000);

test("fr_f8_a_cancelled_render_says_why_the_earlier_video_stays", async () => {
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "Render video" }));
  fireEvent.click(await screen.findByRole("button", { name: "Cancel render" }));
  await waitFor(() => expect(sent("/v1/jobs/j1/cancel")).toHaveLength(1));
  post = {
    ...post,
    status: "needs_review",
    pending_job_id: null,
    variants: [variant("v1", "The new video was cancelled, so this is the earlier one.")],
  };
  expect(
    await screen.findByText(/The new video was cancelled/, {}, { timeout: 6000 }),
  ).toBeVisible();
  expect(screen.getByRole("button", { name: "Render again" })).toBeEnabled();
}, 12_000);

test("fr_f3_more_than_twelve_words_are_refused_here", async () => {
  mount();
  fireEvent.change(await first(), { target: { value: "a b c d e f g h i j k l m" } });
  expect(screen.getByText("Use at most 12 words.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Render video" }));
  expect(await first()).toHaveFocus();
  expect(sent("/v1/posts/p1/video")).toHaveLength(0);
});

test("fr_f7_a_post_someone_else_changed_is_loaded_again", async () => {
  renderAnswer = () => error(409, "post_version_conflict");
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "Render video" }));
  expect(await screen.findByText("This post changed")).toBeVisible();
  expect(await first()).toBeEnabled();
});

test.each([
  ["viewer", "needs_review"],
  ["owner", "approved"],
])("fr_a3_a_%s_cannot_change_the_video_of_a_post_that_is_%s", async (who, status) => {
  role = who;
  post = { ...post, status };
  mount();
  expect(await first()).toBeDisabled();
  expect(screen.getByRole("button", { name: "Render video" })).toBeDisabled();
});

test("fr_f7_a_post_without_a_video_says_so", async () => {
  video = null;
  mount();
  expect(await screen.findByText("This post has no video to change.")).toBeVisible();
  expect(screen.getByRole("link", { name: "Go to the post" })).toHaveAttribute("href", "/posts/p1");
});
