/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";
// @ts-ignore module is built by this job
import * as LayoutModule from "../../../layout";
// @ts-ignore module is built by this job
import * as ProvidersModule from "../../../../providers";

const nav = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/brands/b1/assets",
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
const err = (code: string, message = "m") => ({
  error: { code, message, details: null, request_id: "r" },
});
const ME = {
  id: "u1",
  email: "ada@example.com",
  memberships: [{ workspace_id: "w1", workspace_name: "Ada workspace", role: "owner" }],
};
const fld = (value: unknown) => ({ value, confidence: 0.9, evidence: null });
const PROFILE = {
  version: 1,
  created_at: "2026-10-14T10:00:00Z",
  created_by: "u1",
  note: null,
  job_id: null,
  edited: [],
  fields: {
    name: fld("Nori Kitchen"),
    tagline: fld("t"),
    description: fld("d"),
    industry: fld({ vertical: "restaurant", speciality: "sushi" }),
    products: fld([]),
    usps: fld([]),
    audiences: fld([]),
    tone: fld({ words: [], dos: [], donts: [] }),
    colours: fld(["#1F3A2E"]),
    fonts: fld([]),
    locations: fld([]),
    languages: fld([]),
    offers: fld([]),
    hashtags: fld([]),
    competitors: fld([]),
  },
};
const asset = (id: string, alt: string, source = "uploaded") => ({
  id,
  brand_id: "b1",
  parent_id: null,
  version_of: null as string | null,
  variant: "original",
  type: "image",
  source,
  name: `${id}.jpg`,
  content_type: "image/jpeg",
  size_bytes: 1000,
  width: 100,
  height: 100,
  colours: [],
  focal: null,
  tags: [],
  alt_text: alt,
  origin_url: null,
  rights_confirmed_at: "2026-10-14T10:00:00Z",
  rights_confirmed_by: "u1",
  created_by: "u1",
  created_at: "2026-10-14T10:00:00Z",
  updated_at: "2026-10-14T10:00:00Z",
  derived: [
    {
      id: `${id}-t`,
      variant: "thumbnail",
      content_type: "image/jpeg",
      width: 10,
      height: 10,
      size_bytes: 10,
    },
  ],
});
const page = (items: unknown[], next_cursor: string | null = null) => ({ items, next_cursor });

type Call = { method: string; path: string; search: string; body: unknown };
let calls: Call[];
let routes: Record<string, (c: Call) => Response | Promise<Response>>;
const count = (key: string) => calls.filter((c) => `${c.method} ${c.path}` === key).length;
const find = (key: string) => calls.find((c) => `${c.method} ${c.path}` === key);

class FakeXhr {
  static instances: FakeXhr[] = [];
  static outcome: "201" | "415" | "error" | "hold" = "201";
  aborted = false;
  onabort: null | (() => void) = null;
  status = 0;
  responseText = "";
  withCredentials = false;
  upload = { onprogress: null as null | ((e: unknown) => void) };
  onload: null | (() => void) = null;
  onerror: null | (() => void) = null;
  url = "";
  open(_m: string, url: string) {
    this.url = new URL(url, "http://x").pathname;
  }
  setRequestHeader() {}
  addEventListener() {}
  abort() {
    this.aborted = true;
    this.onabort?.();
  }
  send() {
    FakeXhr.instances.push(this);
    setTimeout(() => {
      // "hold": half sent, then nothing until it is aborted.
      if (FakeXhr.outcome === "hold")
        return this.upload.onprogress?.({ lengthComputable: true, loaded: 50, total: 100 });
      if (FakeXhr.outcome === "error") return this.onerror?.();
      this.status = FakeXhr.outcome === "201" ? 201 : 415;
      this.responseText = JSON.stringify(
        this.status === 201
          ? asset("new", "new one")
          : err(
              "unsupported_media_type",
              "We can't use this file type. Upload images, videos, logos or fonts.",
            ),
      );
      this.onload?.();
    }, 5);
  }
}

beforeEach(() => {
  nav.replace.mockReset();
  calls = [];
  FakeXhr.instances = [];
  FakeXhr.outcome = "201";
  routes = {
    "GET /v1/me": () => json(200, ME),
    "GET /v1/brands/b1/profile": () => json(200, PROFILE),
    "GET /v1/brands/b1/assets": () =>
      json(200, page([asset("a1", "Front door"), asset("a2", "Menu", "crawled")])),
  };
  vi.stubGlobal("XMLHttpRequest", FakeXhr);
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
    let h = routes[`${req.method} ${url.pathname}`];
    const m = /^\/v1\/assets\/([^/]+)\/url$/.exec(url.pathname);
    if (!h && m && req.method === "GET")
      h = () =>
        json(200, { url: `https://files.example/${m[1]}.jpg`, expires_at: "2099-01-01T00:00:00Z" });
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
  URL.createObjectURL = () => "blob:mock";
  URL.revokeObjectURL = () => {};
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
const tile = (name: string) => screen.findByRole("button", { name }, SLOW);
const fileInput = () => document.querySelector<HTMLInputElement>('input[type="file"]')!;
const pick = (file: File) => fireEvent.change(fileInput(), { target: { files: [file] } });

describe("FR-M1 real asset library", () => {
  test("ac16_lists_assets_filters_and_pages", async () => {
    await mount();
    await tile("Front door, Uploaded");
    expect(find("GET /v1/brands/b1/assets")?.search).toBe("?limit=100");
    expect(screen.getByText("2 assets")).toBeVisible();
    const img = document.querySelector<HTMLImageElement>('img[src*="a1-t"]');
    expect(img?.getAttribute("src")).toBe("https://files.example/a1-t.jpg");
    expect(find("GET /v1/assets/a1-t/url")).toBeDefined();
    // A single-choice ToggleGroup's items are radios.
    fireEvent.click(screen.getByRole("radio", { name: "Uploaded" }));

    await waitFor(() => expect(screen.queryByRole("button", { name: /^Menu,/ })).toBeNull());
  });

  test("ac16_show_more_assets_requests_the_next_cursor", async () => {
    routes["GET /v1/brands/b1/assets"] = (c) =>
      c.search.includes("cursor=c1")
        ? json(200, page([asset("a3", "Terrace")]))
        : json(200, page([asset("a1", "Front door")], "c1"));
    await mount();
    await tile("Front door, Uploaded");
    click("Show more assets");
    await tile("Terrace, Uploaded");
    expect(
      calls.some((c) => c.search.includes("limit=100") && c.search.includes("cursor=c1")),
    ).toBe(true);
  });

  test("ac17_upload_progress_success_and_errors", async () => {
    await mount();
    await tile("Front door, Uploaded");
    pick(new File(["x"], "new.png", { type: "image/png" }));
    await waitFor(() => expect(FakeXhr.instances).toHaveLength(1), SLOW);
    expect(FakeXhr.instances[0].url).toBe("/v1/brands/b1/assets");
    expect(FakeXhr.instances[0].withCredentials).toBe(true);
    await tile("new one, Uploaded");

    FakeXhr.outcome = "415";
    pick(new File(["x"], "bad.png", { type: "image/png" }));
    expect(
      await screen.findByText(
        "We can't use this file type. Upload images, videos, logos or fonts.",
        {},
        SLOW,
      ),
    ).toBeVisible();

    FakeXhr.outcome = "error";
    pick(new File(["x"], "net.png", { type: "image/png" }));
    expect(
      await screen.findByText("Couldn't upload. Check your connection and try again.", {}, SLOW),
    ).toBeVisible();
    expect(screen.getAllByRole("button", { name: /Retry/ }).length).toBeGreaterThan(0);
  });

  test("ac17_progress_shows_and_remove_aborts_a_running_upload", async () => {
    FakeXhr.outcome = "hold";
    await mount();
    await tile("Front door, Uploaded");
    pick(new File(["x"], "slow.png", { type: "image/png" }));
    const bar = await screen.findByRole("progressbar", { name: "Uploading slow.png" }, SLOW);
    await waitFor(() => expect(bar).toHaveAttribute("aria-valuenow", "50"), SLOW);
    click("Remove slow.png");
    expect(FakeXhr.instances[0].aborted).toBe(true);
    await waitFor(() => expect(screen.queryByText("slow.png")).toBeNull());
    expect(screen.queryByText(/Couldn't upload/)).toBeNull();
  });

  test("ac17_a_26mb_jpg_is_refused_without_a_request", async () => {
    await mount();
    await tile("Front door, Uploaded");
    const big = new File(["x"], "big.jpg", { type: "image/jpeg" });
    Object.defineProperty(big, "size", { value: 26 * 1024 * 1024 });
    pick(big);
    expect(
      await screen.findByText("Too large. Images can be up to 25 MB.", {}, SLOW),
    ).toBeVisible();
    expect(FakeXhr.instances).toHaveLength(0);
  });

  test("ac18_alt_text_delete_and_undo", async () => {
    routes["PATCH /v1/assets/a1"] = () => json(200, asset("a1", "Entrance"));
    routes["DELETE /v1/assets/a1"] = () => json(204, null);
    routes["POST /v1/assets/a1/restore"] = () => json(200, asset("a1", "Front door"));
    await mount();
    fireEvent.click(await tile("Front door, Uploaded"));
    const sheet = await screen.findByRole("dialog");
    fireEvent.change(within(sheet).getByLabelText("Alt text"), { target: { value: "Entrance" } });
    fireEvent.click(within(sheet).getByRole("button", { name: "Save alt text" }));
    await waitFor(() => expect(count("PATCH /v1/assets/a1")).toBe(1), SLOW);
    expect(find("PATCH /v1/assets/a1")?.body).toEqual({ alt_text: "Entrance" });
    fireEvent.click(within(sheet).getByRole("button", { name: "Delete asset" }));
    const confirm = await screen.findAllByRole("button", { name: "Delete asset" });
    fireEvent.click(confirm[confirm.length - 1]);
    expect(await screen.findByText("Asset deleted", {}, SLOW)).toBeVisible();
    expect(count("DELETE /v1/assets/a1")).toBe(1);
    await waitFor(() => expect(screen.queryByRole("button", { name: /^Front door,/ })).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(count("POST /v1/assets/a1/restore")).toBe(1), SLOW);
    await screen.findByRole("button", { name: /^Front door,/ }, SLOW);
  });

  test("fr_c4_an_improved_photo_joins_the_library_once_its_job_ends", async () => {
    let polls = 0;
    const job = (status: string, result: unknown = null) => json(200, { id: "j1", status, result });
    routes["POST /v1/assets/a1/improve"] = () => json(202, { asset_id: "a1", job_id: "j1" });
    routes["GET /v1/jobs/j1"] = () =>
      ++polls < 2 ? job("running") : job("succeeded", { outcome: "improved", asset_id: "v1" });
    routes["GET /v1/assets/v1"] = () =>
      json(200, {
        ...asset("v1", "Front door at dusk", "generated"),
        version_of: "a1",
        created_at: "2026-10-15T10:00:00Z",
      });
    await mount();
    fireEvent.click(await tile("Front door, Uploaded"));
    const sheet = await screen.findByRole("dialog");
    fireEvent.change(within(sheet).getByLabelText("What should change?"), {
      target: { value: " Make it dusk " },
    });
    fireEvent.click(within(sheet).getByLabelText("Where?"));
    fireEvent.click(await screen.findByRole("option", { name: "Only the top half" }));
    fireEvent.click(within(sheet).getByRole("button", { name: "Make a new version" }));
    expect(await screen.findByText("New version ready", {}, SLOW)).toBeVisible();
    expect(find("POST /v1/assets/a1/improve")?.body).toEqual({
      instruction: "Make it dusk",
      area: { x: 0, y: 0, width: 1, height: 0.5 },
    });
    expect(within(sheet).getByLabelText("Alt text")).toHaveValue("Front door at dusk");
    expect(within(sheet).getByRole("button", { name: "Open Original" })).toBeVisible();
  });

  test.each([
    [409, "ai_images_off", "AI images are turned off for this workspace."],
    [500, "internal", "Couldn't improve the photo. Try again, or ask for something else."],
  ])("fr_c4_a_refused_improve_says_why_%s", async (status, code, message) => {
    routes["POST /v1/assets/a1/improve"] = () => json(status, err(code));
    await mount();
    fireEvent.click(await tile("Front door, Uploaded"));
    const sheet = await screen.findByRole("dialog");
    fireEvent.change(within(sheet).getByLabelText("What should change?"), {
      target: { value: "Make it dusk" },
    });
    fireEvent.click(within(sheet).getByRole("button", { name: "Make a new version" }));
    expect(await screen.findByText(message, {}, SLOW)).toBeVisible();
    expect(within(sheet).getByLabelText("What should change?")).toHaveValue("Make it dusk");
  });

  test("fr_c3_opening_a_photo_reads_the_alt_text_written_meanwhile", async () => {
    routes["GET /v1/brands/b1/assets"] = () => json(200, page([asset("a9", "")]));
    routes["GET /v1/assets/a9"] = () => json(200, asset("a9", "A bowl of ramen"));
    await mount();
    fireEvent.click(await screen.findByRole("button", { name: /, Uploaded$/ }, SLOW));
    const field = within(await screen.findByRole("dialog")).getByLabelText("Alt text");
    await waitFor(() => expect(field).toHaveValue("A bowl of ramen"), SLOW);
  });

  test("ac19_photo_request_row_with_status_badge", async () => {
    routes["POST /v1/brands/b1/photo-requests"] = () =>
      json(201, {
        id: "r1",
        url: "http://localhost:5111/p/tok1",
        pin: "4821",
        expires_at: "2099-10-27T10:00:00Z",
      });
    routes["GET /v1/photo-requests/tok1"] = () =>
      json(200, { files_received: 3, expires_at: "2099-10-27T10:00:00Z" });
    await mount();
    await tile("Front door, Uploaded");
    click("Request photos");
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Send to"), {
      target: { value: "owner@example.com" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Send link" }));
    await waitFor(() => expect(count("POST /v1/brands/b1/photo-requests")).toBe(1), SLOW);
    fireEvent.click(await within(dialog).findByRole("button", { name: "Done" }, SLOW));
    expect(await screen.findByText("owner@example.com", {}, SLOW)).toBeVisible();
    expect(screen.getByText(/PIN 4821/)).toBeVisible();
    expect(await screen.findByText("3 files received", {}, SLOW)).toBeVisible();
  });

  test("ac19_status_badge_sent_when_no_files_are_in", async () => {
    routes["POST /v1/brands/b1/photo-requests"] = () =>
      json(201, {
        id: "r1",
        url: "http://x/p/tok1",
        pin: null,
        expires_at: "2099-10-27T10:00:00Z",
      });
    routes["GET /v1/photo-requests/tok1"] = () =>
      json(200, { files_received: 0, expires_at: "2099-10-27T10:00:00Z" });
    await mount();
    await tile("Front door, Uploaded");
    click("Request photos");
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Send to"), {
      target: { value: "owner@example.com" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Send link" }));
    fireEvent.click(await within(dialog).findByRole("button", { name: "Done" }, SLOW));
    await waitFor(() => expect(count("GET /v1/photo-requests/tok1")).toBeGreaterThan(0), SLOW);
    expect(await screen.findByText("Sent", {}, SLOW)).toBeVisible();
    expect(screen.queryByText(/files? received/)).toBeNull();
  });

  test("ac19_a_request_sent_from_the_empty_library_gets_a_row", async () => {
    routes["GET /v1/brands/b1/assets"] = () => json(200, page([]));
    routes["POST /v1/brands/b1/photo-requests"] = () =>
      json(201, {
        id: "r1",
        url: "http://x/p/tok1",
        pin: "4821",
        expires_at: "2099-10-27T10:00:00Z",
      });
    routes["GET /v1/photo-requests/tok1"] = () =>
      json(200, { files_received: 0, expires_at: "2099-10-27T10:00:00Z" });
    await mount();
    await screen.findByText(
      "No photos yet. Ask the owner to send some from their phone.",
      {},
      SLOW,
    );
    fireEvent.click(screen.getAllByRole("button", { name: "Request photos" })[0]);
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Send to"), {
      target: { value: "owner@example.com" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Send link" }));
    fireEvent.click(await within(dialog).findByRole("button", { name: "Done" }, SLOW));
    expect(await screen.findByText("owner@example.com", {}, SLOW)).toBeVisible();
    expect(screen.getByText(/PIN 4821/)).toBeVisible();
  });

  test("ac19_send_waits_for_the_profile_and_sends_its_name", async () => {
    let answer: (r: Response) => void = () => {};
    routes["GET /v1/brands/b1/profile"] = () => new Promise<Response>((r) => (answer = r));
    routes["POST /v1/brands/b1/photo-requests"] = () =>
      json(201, {
        id: "r1",
        url: "http://x/p/tok1",
        pin: null,
        expires_at: "2099-10-27T10:00:00Z",
      });
    await mount();
    await tile("Front door, Uploaded");
    click("Request photos");
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Send to"), {
      target: { value: "owner@example.com" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Send link" }));
    await new Promise((r) => setTimeout(r, 50));
    expect(count("POST /v1/brands/b1/photo-requests")).toBe(0);
    answer(json(200, PROFILE));
    await waitFor(() => expect(count("POST /v1/brands/b1/photo-requests")).toBe(1), SLOW);
    expect(find("POST /v1/brands/b1/photo-requests")?.body).toMatchObject({
      brand_name: "Nori Kitchen",
      vertical: "restaurant",
    });
  });

  test("ac19_status_badge_expired_on_410", async () => {
    routes["POST /v1/brands/b1/photo-requests"] = () =>
      json(201, {
        id: "r1",
        url: "http://x/p/tok1",
        pin: "4821",
        expires_at: "2099-10-27T10:00:00Z",
      });
    routes["GET /v1/photo-requests/tok1"] = () => json(410, err("photo_request_expired"));
    await mount();
    await tile("Front door, Uploaded");
    click("Request photos");
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Send to"), {
      target: { value: "owner@example.com" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Send link" }));
    fireEvent.click(await within(dialog).findByRole("button", { name: "Done" }, SLOW));
    expect(await screen.findByText("Expired", {}, SLOW)).toBeVisible();
  });

  test("ac20_empty_state_and_load_failure", async () => {
    routes["GET /v1/brands/b1/assets"] = () => json(200, page([]));
    await mount();
    expect(
      await screen.findByText(
        "No photos yet. Ask the owner to send some from their phone.",
        {},
        SLOW,
      ),
    ).toBeVisible();
    expect(screen.getAllByRole("button", { name: "Request photos" }).length).toBeGreaterThan(0);
    cleanup();
    routes["GET /v1/brands/b1/assets"] = () => json(500, err("internal"));
    await mount();
    expect(
      await screen.findByText("Couldn't load your assets", {}, { timeout: 15000 }),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Try again" })).toBeVisible();
  }, 30000);
});
