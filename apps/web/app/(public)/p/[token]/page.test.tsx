/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
// @ts-ignore module is built by this job
import * as LayoutModule from "../../layout";

vi.mock("next/navigation", () => ({
  usePathname: () => "/p/tok123",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({ token: "tok123" }),
}));

type Comp<P> = (props: P) => unknown;
type TokenProps = { params: Promise<{ token: string }> };
const Page = PageModule.default as unknown as Comp<TokenProps>;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;

async function node<P extends object>(C: Comp<P>, props: P): Promise<ReactNode> {
  if (C.constructor.name === "AsyncFunction") return (await C(props)) as ReactNode;
  return createElement(C as ComponentType<P>, props);
}
const mount = async () =>
  render(
    await node(Layout, {
      children: await node(Page, { params: Promise.resolve({ token: "tok123" }) }),
    }),
  );

const VIEW = {
  brand_name: "Nori Kitchen",
  shots: [
    { text: "3 dishes you're proud of", icon: "dish" },
    { text: "Your team at work", icon: "team" },
  ],
  sender_name: "Maya Sato",
  sender_email: "maya@example.com",
  expires_at: "2099-10-27T10:00:00Z",
  pin_required: false,
  files_received: 0,
  max_files: 30,
};
const json = (status: number, body: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const gone = (code: string) =>
  json(410, {
    error: {
      code,
      message: "m",
      details: {
        brand_name: "Nori Kitchen",
        sender_name: "Maya Sato",
        sender_email: "maya@example.com",
      },
      request_id: "r",
    },
  });

let reads: () => Response | Promise<Response>;
let pinRoute: (body: { pin?: string }) => Response;
let uploadStatus: (file: string) => number;
const posts: { url: string; file: string; pin: string | null }[] = [];
const fetched: string[] = [];

class FakeXhr {
  status = 0;
  responseText = "";
  upload = { onprogress: null as null | ((e: unknown) => void) };
  onload: null | (() => void) = null;
  onerror: null | (() => void) = null;
  private url = "";
  private listeners: Record<string, (() => void)[]> = {};
  addEventListener(type: string, fn: () => void) {
    (this.listeners[type] ??= []).push(fn);
  }
  open(_method: string, url: string) {
    this.url = url;
  }
  setRequestHeader() {}
  send(form: FormData) {
    const file = (form.get("file") as File).name;
    posts.push({
      url: new URL(this.url, "http://x").pathname,
      file,
      pin: form.get("pin") as string,
    });
    this.upload.onprogress?.({ lengthComputable: true, loaded: 50, total: 100 });
    setTimeout(() => {
      this.status = uploadStatus(file);
      this.responseText = JSON.stringify(
        this.status === 201
          ? { id: "a1", name: file }
          : { error: { code: "boom", message: "m", details: null, request_id: "r" } },
      );
      this.onload?.();
      (this.listeners.load ?? []).forEach((fn) => fn());
    }, 5);
  }
}

beforeEach(() => {
  posts.length = 0;
  fetched.length = 0;
  reads = () => json(200, VIEW);
  pinRoute = () => json(204, undefined);
  uploadStatus = () => 201;
  vi.stubGlobal("XMLHttpRequest", FakeXhr);
  vi.stubGlobal("fetch", async (input: Request | string, init?: RequestInit) => {
    const req = input instanceof Request ? input : new Request(input, init);
    const path = new URL(req.url).pathname;
    fetched.push(`${req.method} ${path}`);
    if (path.endsWith("/pin")) return pinRoute(JSON.parse((await req.clone().text()) || "{}"));
    return reads();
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
  URL.createObjectURL = () => "blob:mock-photo";
  URL.revokeObjectURL = () => {};
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const photo = (name: string) => new File(["x"], name, { type: "image/jpeg" });
const fileInput = () => document.querySelector<HTMLInputElement>('input[type="file"]')!;
const pick = (...names: string[]) =>
  fireEvent.change(fileInput(), { target: { files: names.map(photo) } });
const SLOW = { timeout: 5000 };

describe("FR-N1 real photo request page", () => {
  test("ac16_a_200_read_shows_the_request_and_the_api_shots", async () => {
    await mount();
    expect(
      await screen.findByRole("heading", { level: 1, name: "Send photos to Nori Kitchen" }),
    ).toBeVisible();
    expect(screen.getByText(/Maya Sato is setting up Nori Kitchen/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "What to send" })).toBeInTheDocument();
    expect(screen.getByText("3 dishes you're proud of")).toBeInTheDocument();
    expect(screen.getByText("Your team at work")).toBeInTheDocument();
    expect(fetched[0]).toBe("GET /v1/photo-requests/tok123");
  });

  test("ac16_busy_main_until_the_read_answers", async () => {
    let release: (r: Response) => void = () => {};
    reads = () => new Promise<Response>((res) => (release = res));
    await mount();
    expect(document.querySelector("main")).toHaveAttribute("aria-busy", "true");
    release(json(200, VIEW));
    expect(await screen.findByRole("heading", { level: 1 })).toBeVisible();
  });

  test("ac16_a_410_read_shows_the_expired_page_with_a_mailto", async () => {
    reads = () => gone("photo_request_expired");
    await mount();
    expect(
      await screen.findByRole("heading", { level: 1, name: "This link has expired" }),
    ).toBeVisible();
    expect(screen.getByText(/Ask Maya Sato for a new one/)).toBeInTheDocument();
    const mail = screen.getByRole("link", { name: "Email Maya Sato" });
    expect(mail.getAttribute("href")).toMatch(/^mailto:maya@example\.com/);
    expect(document.querySelector('input[type="file"]')).toBeNull();
  });

  test("ac16_a_404_read_says_the_link_doesnt_work", async () => {
    reads = () => json(404, { error: { code: "photo_request_not_found", message: "m" } });
    await mount();
    expect(
      await screen.findByRole("heading", { level: 1, name: "This link doesn't work" }),
    ).toBeVisible();
  });

  test("ac16_pin_page_wrong_pin_then_right_pin_shows_the_shots", async () => {
    reads = () => json(200, { ...VIEW, pin_required: true });
    pinRoute = (b) =>
      b.pin === "4821"
        ? json(204, undefined)
        : json(422, { error: { code: "wrong_pin", message: "m", details: null, request_id: "r" } });
    await mount();
    expect(await screen.findByRole("heading", { level: 1, name: "Enter your PIN" })).toBeVisible();
    fireEvent.change(screen.getByLabelText("PIN"), { target: { value: "1111" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(
      await screen.findByText(
        "That PIN isn't right. Check the message from Nori Kitchen and try again.",
      ),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("PIN"), { target: { value: "4821" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText("3 dishes you're proud of")).toBeInTheDocument();
    pick("a.jpg");
    await waitFor(() => expect(posts).toHaveLength(1), SLOW);
    expect(posts[0].pin).toBe("4821");
  });

  test("ac16_picking_two_files_posts_each_shows_sent_and_done", async () => {
    await mount();
    await screen.findByRole("heading", { level: 1 });
    pick("a.jpg", "b.jpg");
    expect(screen.getByText("a.jpg")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText("Sent")).toHaveLength(2), SLOW);
    expect(posts.map((p) => p.url)).toEqual([
      "/v1/photo-requests/tok123/files",
      "/v1/photo-requests/tok123/files",
    ]);
    expect(posts.map((p) => p.file).sort()).toEqual(["a.jpg", "b.jpg"]);
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(
      await screen.findByRole("heading", { name: "Thanks, Nori Kitchen has your photos" }),
    ).toBeInTheDocument();
  });

  test("ac16_a_500_on_a_file_shows_the_error_and_retry_for_that_file", async () => {
    uploadStatus = () => 500;
    await mount();
    await screen.findByRole("heading", { level: 1 });
    pick("bad.jpg");
    expect(await screen.findByText("Couldn't send this photo.", {}, SLOW)).toBeInTheDocument();
    uploadStatus = () => 201;
    fireEvent.click(screen.getByRole("button", { name: "Retry bad.jpg" }));
    await waitFor(() => expect(screen.getByText("Sent")).toBeInTheDocument(), SLOW);
  });

  test("ac16_a_410_on_upload_swaps_to_the_expired_page", async () => {
    uploadStatus = () => 410;
    await mount();
    await screen.findByRole("heading", { level: 1 });
    pick("a.jpg");
    expect(
      await screen.findByRole("heading", { level: 1, name: "This link has expired" }, SLOW),
    ).toBeVisible();
  });

  test("ac16_with_29_received_picking_two_adds_one_and_shows_the_cap", async () => {
    reads = () => json(200, { ...VIEW, files_received: 29 });
    await mount();
    await screen.findByRole("heading", { level: 1 });
    pick("x1.jpg", "x2.jpg");
    expect(await screen.findByText("You can send up to 30 photos")).toBeInTheDocument();
    expect(screen.getByText(/We added the first 1 you picked/)).toBeInTheDocument();
    await waitFor(() => expect(posts).toHaveLength(1), SLOW);
  });
});
