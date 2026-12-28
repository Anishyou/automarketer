import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import * as PageModule from "./page";
import * as LayoutModule from "../../../layout";

const nav = vi.hoisted(() => ({ pathname: "/prototype/posts/post-nori-lanterns/video" }));
vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({ id: nav.pathname.split("/")[3] }),
}));

type Comp<P> = (props: P) => unknown;
type IdProps = { params: Promise<{ id: string }> };
const Page = PageModule.default as unknown as Comp<IdProps>;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;

async function mount(id = "post-nori-lanterns") {
  nav.pathname = `/prototype/posts/${id}/video`;
  const page = (await Page({ params: Promise.resolve({ id }) })) as ReactNode;
  return render(createElement(Layout as ComponentType<{ children: ReactNode }>, null, page));
}

beforeEach(() => {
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
  vi.useRealTimers();
});

const main = () => within(screen.getByRole("main"));
const frame = () => main().getByRole("figure", { name: /^Preview, scene/ });

function show(option: string) {
  fireEvent.click(screen.getByRole("button", { name: "Prototype states" }));
  fireEvent.click(screen.getByRole("combobox", { name: /Show/ }));
  fireEvent.click(screen.getByRole("option", { name: option }));
}

describe("video preview", () => {
  test("video_shows_scenes_and_the_current_scene_in_a_9_16_frame", async () => {
    await mount();
    expect(main().getByRole("heading", { level: 1, name: "Video preview" })).toBeVisible();
    expect(main().getByText("4 scenes, 9:16")).toBeVisible();
    const script = within(main().getByRole("heading", { name: "Script" }).closest("section")!);
    expect(script.getAllByRole("textbox")).toHaveLength(4);
    expect(frame()).toHaveAccessibleName("Preview, scene 1 of 4");
    expect(within(frame()).getByText("Saturday is Halloween ramen night")).toBeInTheDocument();
    fireEvent.click(script.getByRole("button", { name: "Show scene 3" }));
    expect(frame()).toHaveAccessibleName("Preview, scene 3 of 4");
    expect(within(frame()).getByRole("img")).toHaveAttribute(
      "src",
      "/mock/assets/tonkotsu-ramen.jpg",
    );
    fireEvent.click(main().getByRole("button", { name: "Next scene" }));
    expect(frame()).toHaveAccessibleName("Preview, scene 4 of 4");
    expect(main().getByRole("button", { name: "Next scene" })).toBeDisabled();
  });

  test("video_scene_text_and_photo_can_be_changed", async () => {
    await mount();
    fireEvent.change(main().getByRole("textbox", { name: "Scene 1" }), {
      target: { value: "Tonight only" },
    });
    expect(within(frame()).getByText("Tonight only")).toBeInTheDocument();
    fireEvent.click(main().getByRole("button", { name: "Change photo of scene 1" }));
    const picker = within(await screen.findByRole("dialog", { name: "Choose a photo" }));
    const tiles = await picker.findAllByRole("button", { name: /omakase dinner/ });
    fireEvent.click(tiles[0]);
    expect(within(frame()).getByRole("img")).toHaveAttribute(
      "src",
      "/mock/assets/omakase-counter.jpg",
    );
  });

  test("video_template_and_sound_switches_change_local_state", async () => {
    await mount();
    const radios = main().getAllByRole("radio");
    expect(radios.map((r) => r.getAttribute("aria-checked"))).toEqual(["true", "false", "false"]);
    fireEvent.click(main().getByRole("radio", { name: /Bold/ }));
    expect(main().getByRole("radio", { name: /Bold/ })).toHaveAttribute("aria-checked", "true");
    const voice = main().getByRole("switch", { name: "Voice-over" });
    const music = main().getByRole("switch", { name: "Music" });
    expect(voice).toBeChecked();
    fireEvent.click(music);
    expect(music).not.toBeChecked();
  });

  test("video_render_shows_progress_then_rendered", async () => {
    await mount();
    vi.useFakeTimers();
    fireEvent.click(main().getByRole("button", { name: "Render video" }));
    expect(main().getByRole("progressbar", { name: "Rendering the video" })).toBeVisible();
    for (let i = 0; i < 21; i++) act(() => vi.advanceTimersByTime(200));
    expect(main().queryByRole("progressbar")).toBeNull();
    expect(main().getByText("Rendered")).toBeInTheDocument();
    expect(screen.getByText("Video rendered")).toBeInTheDocument();
  });

  test("video_cancel_render_shows_cancelled", async () => {
    await mount();
    fireEvent.click(main().getByRole("button", { name: "Render video" }));
    fireEvent.click(main().getByRole("button", { name: "Cancel render" }));
    expect(main().getByText(/The new video was cancelled/)).toBeInTheDocument();
    expect(main().getByRole("button", { name: "Render again" })).toBeInTheDocument();
  });

  test("video_states_rendering_failed_and_cancelled", async () => {
    await mount();
    show("Rendering");
    expect(main().getByText("35%")).toBeInTheDocument();
    show("Render failed");
    expect(main().getByText("The video wasn't changed")).toBeVisible();
    expect(main().getByRole("button", { name: "Render again" })).toBeInTheDocument();
    show("Render cancelled");
    expect(main().getByText(/The new video was cancelled/)).toBeInTheDocument();
    expect(screen.getByRole("main").textContent).not.toMatch(/[!·]/);
  });

  test("video_photo_post_is_not_designed_yet", async () => {
    await mount("post-nori-fri");
    expect(screen.getByRole("heading", { name: "This screen isn't designed yet" })).toBeVisible();
  });
});
