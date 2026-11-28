import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";
import { CalendarPreview } from "./calendar-preview";
import type { CalendarSlot } from "./types";

afterEach(cleanup);

const slot = (id: string, whyNow: string): CalendarSlot => ({
  id,
  brandId: "b1",
  at: "2026-10-27T18:00:00Z",
  platform: "instagram",
  pillar: "Menu hero",
  format: "Image",
  idea: `Idea ${id}`,
  whyNow,
});
const show = (slots: CalendarSlot[]) =>
  render(<CalendarPreview slots={slots} start="2026-10-26T00:00:00Z" timezone="UTC" />);

describe("FR-D4 empty why now", () => {
  test("ac19_a_slot_with_no_why_now_shows_no_why_now_line", () => {
    show([slot("a", "")]);
    expect(screen.getByText("Idea a")).toBeVisible();
    expect(screen.queryByText(/Why now:/)).toBeNull();
  });

  test("ac19_a_slot_with_a_why_now_still_shows_it", () => {
    show([slot("a", ""), slot("b", "First cold week")]);
    expect(screen.getAllByText(/Why now:/)).toHaveLength(1);
    expect(screen.getByText("Why now: First cold week")).toBeVisible();
  });
});
