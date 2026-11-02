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
  usePathname: () => "/prototype/p/nori-kitchen-photos",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Comp<P> = (props: P) => unknown;
type TokenProps = { params: Promise<{ token: string }> };
const Page = PageModule.default as unknown as Comp<TokenProps>;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;

async function node<P extends object>(C: Comp<P>, props: P): Promise<ReactNode> {
  if (C.constructor.name === "AsyncFunction") return (await C(props)) as ReactNode;
  return createElement(C as ComponentType<P>, props);
}
const mount = async (token: string) =>
  render(
    await node(Layout, {
      children: await node(Page, { params: Promise.resolve({ token }) }),
    }),
  );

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
  URL.createObjectURL = () => "blob:mock-photo";
  URL.revokeObjectURL = () => {};
});
afterEach(cleanup);

const photo = (name: string) => new File(["x"], name, { type: "image/jpeg" });
const fileInput = () => document.querySelector<HTMLInputElement>('input[type="file"]')!;
const pick = (...names: string[]) =>
  fireEvent.change(fileInput(), { target: { files: names.map(photo) } });
const pickButton = () => screen.getByRole("button", { name: /Choose photos|Add more photos/ });
const SLOW = { timeout: 9000 };
// The states live in the Prototype states pill. Switches leave it open, so Escape closes it.
const pill = () => screen.getByRole("button", { name: "Prototype states" });
async function failNextFile() {
  if (!screen.queryByRole("switch", { name: "Fail the next file" })) fireEvent.click(pill());
  fireEvent.click(await screen.findByRole("switch", { name: "Fail the next file" }));
  fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
  await waitFor(() =>
    expect(screen.queryByRole("switch", { name: "Fail the next file" })).toBeNull(),
  );
}
async function addSamplePhotos() {
  if (!screen.queryByRole("button", { name: "Add 29 sample photos" })) fireEvent.click(pill());
  fireEvent.click(await screen.findByRole("button", { name: "Add 29 sample photos" }));
}

describe("FR-M1 ac3 photo request page renders without the shell", () => {
  test("ac3_a_valid_token_shows_the_h1_and_the_page_has_no_shell", async () => {
    await mount("nori-kitchen-photos");
    const h1 = screen.getByRole("heading", { level: 1 });
    expect(h1).toHaveTextContent("Send photos to Nori Kitchen");
    expect(h1).not.toHaveTextContent(/designed yet/);
    expect(screen.getByText(/Maya Sato is setting up Nori Kitchen/)).toBeInTheDocument();
    expect(document.querySelector('[data-slot="sidebar-nav"]')).toBeNull();
    expect(document.querySelector('[data-slot="tab-bar"]')).toBeNull();
  });
});

describe("FR-N1 ac16 photo request page", () => {
  test("ac16_the_page_shows_what_to_send_the_expiry_and_who_sent_it", async () => {
    await mount("nori-kitchen-photos");
    expect(screen.getByRole("heading", { level: 2, name: "What to send" })).toBeInTheDocument();
    expect(screen.getByText("Phone photos are fine. Daylight works best.")).toBeInTheDocument();
    expect(screen.getByText("This link works until 27 Oct.")).toBeInTheDocument();
    expect(screen.getByText("Sent with AutoMarketer")).toBeInTheDocument();
    // The brand's mark heads the page so the owner recognises their own business.
    expect(document.querySelector('img[src*="nori-kitchen-logo"]')).not.toBeNull();
    expect(document.body.textContent).not.toContain("·");
  });

  test("ac16_the_pill_is_the_last_tab_stop_and_there_is_no_inline_strip", async () => {
    await mount("nori-kitchen-photos");
    expect(screen.queryByRole("complementary", { name: "Prototype states" })).toBeNull();
    const els = Array.from(
      document.querySelectorAll<HTMLElement>(
        'a[href], button:not([disabled]), input:not([type="hidden"]), select, textarea',
      ),
    );
    expect(els[els.length - 1]).toBe(pill());
  });

  test("ac16_shot_list_follows_the_brands_vertical", async () => {
    await mount("nori-kitchen-photos");
    for (const t of ["3 dishes you're proud of", "The room, with the lights on"]) {
      expect(screen.getByText(t)).toBeInTheDocument();
    }
    cleanup();
    await mount("pulse-club-photos");
    expect(screen.getByText("The room when it's full")).toBeInTheDocument();
    expect(screen.queryByText("3 dishes you're proud of")).toBeNull();
    cleanup();
    await mount("fresh-start-photos");
    expect(screen.getByText("A finished look or two")).toBeInTheDocument();
  });

  test("ac16_the_picker_is_a_multiple_image_file_input", async () => {
    await mount("nori-kitchen-photos");
    expect(fileInput()).toHaveAttribute("multiple");
    expect(fileInput().getAttribute("accept")).toMatch(/image\//);
    expect(pickButton()).toHaveTextContent("Choose photos");
    // Before any file the bar holds one action.
    expect(screen.queryByRole("button", { name: "Done" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Add more photos" })).toBeNull();
  });

  test("ac16_picked_files_show_per_file_progress_then_sent_and_done_leads_to_the_thanks_screen", async () => {
    await mount("nori-kitchen-photos");
    pick("a.jpg", "b.jpg");
    expect(screen.getByText("a.jpg")).toBeInTheDocument();
    expect(screen.getByText("b.jpg")).toBeInTheDocument();
    expect(screen.getAllByRole("progressbar").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("2 of 30 photos")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText("Sent")).toHaveLength(2), SLOW);
    // Once a file is sent the bar offers more photos or Done.
    expect(screen.getByRole("button", { name: "Add more photos" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(
      await screen.findByRole("heading", { name: "Thanks, Nori Kitchen has your photos" }),
    ).toBeInTheDocument();
    expect(screen.getByText("2 photos sent. You can close this page.")).toBeInTheDocument();
    // The thanks screen shows the sent thumbnails, without progress.
    expect(screen.queryAllByRole("progressbar")).toHaveLength(0);
    expect(document.querySelectorAll('img[src^="blob:"]')).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "Done" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Send more photos" }));
    expect(screen.getByRole("button", { name: "Choose photos" })).toBeInTheDocument();
  }, 20000);

  test("ac16_upload_error_on_a_file_can_be_retried_for_that_file_only", async () => {
    await mount("nori-kitchen-photos");
    await failNextFile();
    pick("bad.jpg");
    expect(await screen.findByText("Couldn't send this photo.", {}, SLOW)).toBeInTheDocument();
    // The retry names the file it retries.
    fireEvent.click(screen.getByRole("button", { name: "Retry bad.jpg" }));
    await waitFor(() => expect(screen.getByText("Sent")).toBeInTheDocument(), SLOW);
    expect(screen.queryByText("Couldn't send this photo.")).toBeNull();
  }, 20000);

  test("ac16_picking_past_30_adds_only_the_ones_that_fit_and_shows_the_cap", async () => {
    await mount("nori-kitchen-photos");
    await addSamplePhotos();
    expect(await screen.findByText("29 of 30 photos")).toBeInTheDocument();
    pick("x1.jpg", "x2.jpg", "x3.jpg");
    expect(await screen.findByText("You can send up to 30 photos")).toBeInTheDocument();
    expect(screen.getByText(/We added the first 1 you picked/)).toBeInTheDocument();
    expect(screen.getByText("30 of 30 photos")).toBeInTheDocument();
    expect(pickButton()).toBeDisabled();
  });

  test("ac16_expired_link_shows_the_410_page_with_a_way_to_ask_for_a_new_one", async () => {
    await mount("nori-kitchen-sept");
    expect(screen.getByRole("heading", { level: 1, name: "This link has expired" })).toBeVisible();
    expect(screen.getByText(/Ask Maya Sato for a new one/)).toBeInTheDocument();
    const mail = screen.getByRole("link", { name: "Email Maya Sato" });
    expect(mail.getAttribute("href")).toMatch(/^mailto:maya@example\.com/);
    expect(document.querySelector('input[type="file"]')).toBeNull();
    expect(screen.queryByRole("button", { name: "Choose photos" })).toBeNull();
  });

  test("ac16_an_unknown_token_says_the_link_doesnt_work", async () => {
    await mount("not-a-real-token");
    expect(screen.getByRole("heading", { level: 1, name: "This link doesn't work" })).toBeVisible();
    expect(screen.getByText(/Check you opened the whole link/)).toBeInTheDocument();
  });

  test("ac16_pin_link_asks_for_the_pin_rejects_a_wrong_one_and_accepts_4821", async () => {
    await mount("nori-kitchen-pin");
    expect(screen.getByRole("heading", { level: 1, name: "Enter your PIN" })).toBeVisible();
    expect(screen.getByText("Nori Kitchen gave you a 4-digit PIN with this link.")).toBeVisible();
    const pin = screen.getByLabelText("PIN");
    expect(pin).toHaveAttribute("inputmode", "numeric");
    expect(pin).toHaveAttribute("maxlength", "4");
    expect(pin).toHaveAttribute("autocomplete", "one-time-code");
    expect(screen.queryByText("3 dishes you're proud of")).toBeNull();

    fireEvent.change(pin, { target: { value: "1111" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(
      await screen.findByText(
        "That PIN isn't right. Check the message from Nori Kitchen and try again.",
      ),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("PIN"), { target: { value: "4821" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText("3 dishes you're proud of")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Send photos to Nori Kitchen",
    );
  });
});

describe("NFR-U3 ac18 photo request copy", () => {
  test("ac18_copy_has_no_exclamation_marks_on_any_state", async () => {
    for (const token of ["nori-kitchen-photos", "nori-kitchen-pin", "nori-kitchen-sept", "nope"]) {
      await mount(token);
      expect(document.body.textContent, token).not.toContain("!");
      cleanup();
    }
  });
});
