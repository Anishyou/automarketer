import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, describe, expect, test, vi } from "vitest";
import * as PageModule from "./page";
import * as LayoutModule from "../../layout";
import { approvalTokens, digestLinks } from "@/mocks/approvals";
import { reviewPosts } from "@/mocks/review";

vi.mock("next/navigation", () => ({
  usePathname: () => "/prototype/email/digest",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Comp<P> = (props: P) => unknown;
const Page = PageModule.default as unknown as Comp<object>;
const Layout = LayoutModule.default as unknown as Comp<{ children: ReactNode }>;
const node = <P extends object>(C: Comp<P>, props: P) =>
  createElement(C as ComponentType<P>, props) as ReactNode;
const mount = () => render(node(Layout, { children: node(Page, {}) }));

afterEach(cleanup);

describe("FR-G7 approval email digest", () => {
  test("fr_g7_digest_shows_the_subject_greeting_and_no_shell", () => {
    mount();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "3 posts are ready for your OK",
    );
    expect(screen.getByText("Hi Maya,")).toBeInTheDocument();
    const header = within(screen.getByRole("banner", { name: "Email details" }));
    expect(header.getByText("AutoMarketer <approvals@automarketer.example>")).toBeInTheDocument();
    expect(header.getByText("3 posts are ready for your OK")).toBeInTheDocument();
    expect(document.querySelector('[data-slot="sidebar-nav"]')).toBeNull();
    expect(document.body.textContent).not.toMatch(/[!·]/);
  });

  test("fr_g7_each_post_shows_its_photo_caption_when_and_where", () => {
    mount();
    const cards = screen.getAllByRole("article");
    expect(cards).toHaveLength(3);
    for (const [i, p] of reviewPosts.entries()) {
      const card = within(cards[i]);
      expect(card.getByRole("img", { name: p.photo.alt })).toHaveAttribute("src", p.photo.src);
      expect(card.getByText(p.caption)).toBeInTheDocument();
    }
    expect(within(cards[0]).getByText("Fri 23 Oct, 18:00")).toBeInTheDocument();
    expect(within(cards[0]).getByText("Facebook")).toBeInTheDocument();
    expect(within(cards[2]).getByText("Fri 23 Oct, 21:00")).toBeInTheDocument();
    expect(within(cards[2]).getByText("LinkedIn")).toBeInTheDocument();
  });

  test("fr_g7_approve_and_skip_link_to_the_matching_token_pages", () => {
    mount();
    const cards = screen.getAllByRole("article");
    for (const [i, p] of reviewPosts.entries()) {
      const card = within(cards[i]);
      const { approve, skip } = digestLinks[p.id];
      expect(card.getByRole("link", { name: /^Approve/ })).toHaveAttribute(
        "href",
        `/prototype/a/${approve}`,
      );
      expect(card.getByRole("link", { name: /^Skip/ })).toHaveAttribute(
        "href",
        `/prototype/a/${skip}`,
      );
      // Every link the email holds is a fixture token for that post.
      for (const t of [approve, skip])
        expect(approvalTokens.find((x) => x.token === t)?.postId).toBe(p.id);
    }
    // The link names say which post they act on.
    expect(
      screen.getByRole("link", { name: "Approve Nori Kitchen, Sat 24 Oct, 18:30" }),
    ).toBeInTheDocument();
  });

  test("fr_g6_review_all_and_footer_links", () => {
    mount();
    expect(screen.getByRole("link", { name: "Review them all in AutoMarketer" })).toHaveAttribute(
      "href",
      "/prototype/review",
    );
    for (const name of ["Manage notifications", "Unsubscribe"])
      expect(screen.getByRole("link", { name })).toHaveAttribute(
        "href",
        "/prototype/settings/notifications",
      );
    expect(screen.getByText(/You get this email because you approve posts for/)).toBeVisible();
    expect(
      screen.getByText("Each Approve and Skip link works once, until Mon 26 Oct."),
    ).toBeVisible();
  });
});
