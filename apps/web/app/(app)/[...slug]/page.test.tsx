/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, describe, expect, test } from "vitest";
// @ts-ignore module is built by this job
import * as PageModule from "./page";

type Props = { params: Promise<{ slug: string[] }> };
type Comp<P> = (props: P) => unknown;
const Page = PageModule.default as unknown as Comp<Props>;

afterEach(cleanup);

describe("FR-M1 not built yet", () => {
  test("ac13_renders_the_not_built_yet_heading_without_a_button", async () => {
    const props: Props = { params: Promise.resolve({ slug: ["brands"] }) };
    const ui =
      Page.constructor.name === "AsyncFunction"
        ? ((await Page(props)) as ReactNode)
        : createElement(Page as ComponentType<Props>, props);
    render(ui);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "This screen isn't built yet",
    );
    expect(screen.queryByRole("button")).toBeNull();
  });

  test("ac13_document_title", () => {
    expect((PageModule as { metadata?: { title?: string } }).metadata?.title).toBe(
      "Not built yet · AutoMarketer",
    );
  });
});
