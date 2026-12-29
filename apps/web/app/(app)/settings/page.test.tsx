/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { AppShell } from "@/components/shell/app-shell";
// @ts-ignore module is built by this job
import * as PageModule from "./page";

const nav = vi.hoisted(() => ({ pathname: "/settings", push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
  useRouter: () => ({
    push: nav.push,
    replace: nav.push,
    prefetch: vi.fn(),
    back: vi.fn(),
    refresh: vi.fn(),
  }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

const A = "3f2b8c1e-5d4a-4e6b-9c7d-1a2b3c4d5e6f";
const B = "7a9d2e4f-1b3c-4d5e-8f60-2b3c4d5e6f70";
const brand = (id: string, name: string) => ({
  id,
  workspaceId: "w1",
  name,
  vertical: "restaurant",
});
const BRANDS = [brand(A, "Nori Kitchen"), brand(B, "Pulse Club")];
const Page = PageModule.default as unknown as ComponentType;

beforeEach(() => {
  nav.pathname = "/settings";
  localStorage.clear();
  window.matchMedia = ((q: string) => ({
    matches: false,
    media: q,
    onchange: null,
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
afterEach(cleanup);

const shell = (props: Record<string, unknown>, child = createElement(Page)) =>
  createElement(
    AppShell as ComponentType<Record<string, unknown>>,
    {
      user: { email: "ada@example.com", role: "owner" },
      workspaces: [{ id: "w1", name: "Ada workspace" }],
      brands: BRANDS,
      basePath: "",
      ...props,
    },
    child,
  );
const link = () => {
  const list = within(screen.getByRole("navigation", { name: "Settings" }));
  return list.getByRole("link", { name: /Social accounts/ });
};

describe("FR-M1 settings index", () => {
  test("ac12_exports_the_title_and_shows_the_h1_and_the_links_in_the_shells_brand", () => {
    expect((PageModule as { metadata?: { title?: unknown } }).metadata?.title).toBe(
      "Settings · AutoMarketer",
    );
    render(shell({}));
    expect(screen.getByRole("heading", { level: 1, name: "Settings" })).toBeVisible();
    const navigation = screen.getByRole("navigation", { name: "Settings" });
    const links = within(navigation).getAllByRole("link");
    expect(links).toHaveLength(8);
    expect(links[0]).toHaveTextContent("WorkspaceName, time zone and banned words");
    expect(links[0]).toHaveAttribute("href", "/settings/workspace");
    expect(links[6]).toHaveTextContent("NotificationsThe review digest and who gets it");
    expect(links[6]).toHaveAttribute("href", "/settings/notifications");
    expect(links[7]).toHaveTextContent("Export and deleteTake your data, or delete the workspace");
    expect(links[7]).toHaveAttribute("href", "/settings/data");
    expect(links[1]).toHaveTextContent("Social accounts");
    expect(links[1]).toHaveTextContent("The accounts we post to");
    expect(links[1]).toHaveAttribute("href", `/settings/social-accounts?brand=${A}`);
    expect(links[2]).toHaveTextContent("MembersWho can see this workspace");
    expect(links[2]).toHaveAttribute("href", "/settings/members");
    expect(links[3]).toHaveTextContent("Client links");
    expect(links[3]).toHaveAttribute("href", "/settings/client-links");
    expect(links[4]).toHaveTextContent("API keysKeys for your own tools");
    expect(links[4]).toHaveAttribute("href", "/settings/api-keys");
    expect(links[5]).toHaveTextContent("UsageWhat you've used, and the monthly budget");
    expect(links[5]).toHaveAttribute("href", "/settings/usage");
    expect(screen.queryByText("This screen isn't built yet")).toBeNull();
  });

  test("ac12_choosing_another_brand_in_the_switcher_moves_the_link", async () => {
    render(shell({}));
    fireEvent.keyDown(screen.getByRole("button", { name: /Switch brand, current:/ }), {
      key: "Enter",
    });
    fireEvent.click(await screen.findByRole("menuitemradio", { name: "Pulse Club" }));
    await waitFor(() =>
      expect(link()).toHaveAttribute("href", `/settings/social-accounts?brand=${B}`),
    );
  });

  test("ac12_the_brand_last_seen_in_the_url_is_kept_on_settings", () => {
    nav.pathname = `/brands/${B}/calendar`;
    const view = render(shell({}, createElement("p", null, "calendar")));
    nav.pathname = "/settings";
    view.rerender(shell({}));
    expect(link()).toHaveAttribute("href", `/settings/social-accounts?brand=${B}`);
  });

  test("ac12_with_no_brands_the_link_has_no_brand", () => {
    render(shell({ brands: [] }));
    expect(link()).toHaveAttribute("href", "/settings/social-accounts");
  });

  test("ac12_while_the_brands_load_a_busy_block_replaces_the_list", () => {
    render(shell({ brands: [], brandsLoading: true }));
    const busy = within(screen.getByRole("main"))
      .getByText("Loading")
      .closest('[aria-busy="true"]');
    expect(busy).not.toBeNull();
    expect(screen.getByRole("heading", { level: 1, name: "Settings" })).toBeVisible();
    expect(screen.queryByRole("link", { name: /Social accounts/ })).toBeNull();
  });
});
