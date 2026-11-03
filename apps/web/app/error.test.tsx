/* eslint-disable @typescript-eslint/ban-ts-comment */
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, test, vi } from "vitest";
// @ts-ignore module is built by this job
import ErrorBoundary from "./error";

afterEach(cleanup);

describe("FR-M1 error boundary", () => {
  test("ac15_shows_generic_copy_and_retries_without_leaking_the_error", () => {
    const reset = vi.fn();
    const Boundary = ErrorBoundary as (p: { error: Error; reset: () => void }) => ReactNode;
    render(<Boundary error={new Error("secret-detail")} reset={reset} />);
    expect(screen.getByText("This page didn't load")).toBeInTheDocument();
    expect(
      screen.getByText("Something went wrong on our side. Try again, or come back later."),
    ).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("secret-detail");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(reset).toHaveBeenCalledTimes(1);
  });
});
