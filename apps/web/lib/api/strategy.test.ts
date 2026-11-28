/* eslint-disable @typescript-eslint/ban-ts-comment */
import { describe, expect, test } from "vitest";
// @ts-ignore module is built by this job
import * as Strategy from "./strategy";

type Json = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
const m = Strategy as Record<string, unknown>;
const toStrategy = m.toStrategy as (out: Json) => Json;
const toStrategyIn = m.toStrategyIn as (view: Json, out: Json) => Json;
const toSlot = m.toSlot as (s: Json) => Json;

const out = {
  brand_id: "b1",
  objective: "awareness",
  cadence: {
    gbp: { per_week: 3, auto: false, days: ["mon", "thu"], time: "09:00" },
    instagram: { per_week: 2, auto: true, days: [], time: "18:00" },
  },
  pillars: [
    { name: "Menu", angles: ["Dish of the day"] },
    { name: "Team", angles: ["Meet the chef", "Behind the pass"] },
  ],
  languages: ["en", "de-AT"],
  mix: { images: 60, carousels: 20, videos: 20 },
  campaign_starts_on: "2026-11-01",
  campaign_ends_on: null,
  autopilot: true,
  proposed: true,
  saved_at: "2026-11-05T12:00:00Z",
  pillars_job_id: null,
};
const { brand_id, proposed, saved_at, pillars_job_id, ...strategyIn } = out; // eslint-disable-line @typescript-eslint/no-unused-vars

describe("FR-M1 strategy mapping", () => {
  test("ac13_to_strategy_maps_platform_per_week_and_language_names", () => {
    const v = toStrategy(out);
    expect(v.cadence.google_business).toEqual({
      perWeek: 3,
      auto: false,
      days: ["mon", "thu"],
      time: "09:00",
    });
    expect(v.cadence.gbp).toBeUndefined();
    expect(v.cadence.instagram.perWeek).toBe(2);
    const names = new Intl.DisplayNames(["en"], { type: "language" });
    expect(v.languages).toEqual([
      { name: names.of("en"), on: true },
      { name: names.of("de-AT"), on: true },
    ]);
    expect(v.savedAt).toBe("2026-11-05T12:00:00Z");
    expect(v.brandId).toBe("b1");
  });

  test("ac13_round_trip_returns_the_strategy_in_part_of_out", () => {
    expect(toStrategyIn(toStrategy(out), out)).toEqual(strategyIn);
  });

  test("ac13_unchecking_a_language_drops_its_tag", () => {
    const v = toStrategy(out);
    v.languages[1].on = false;
    expect(toStrategyIn(v, out).languages).toEqual(["en"]);
  });

  test("ac13_blank_angles_are_dropped_and_names_trimmed", () => {
    const v = toStrategy(out);
    v.pillars = [{ name: "  Menu ", angles: [" Dish ", "   ", ""] }, ...v.pillars.slice(1)];
    const r = toStrategyIn(v, out) as Json;
    expect(r.pillars[0]).toEqual({ name: "Menu", angles: ["Dish"] });
    expect(Object.keys(r)).not.toContain("brand_id");
    expect(Object.keys(r)).not.toContain("proposed");
  });

  test("ac13_to_slot_maps_platform_format_and_dates", () => {
    const s = toSlot({
      id: "s1",
      platform: "gbp",
      starts_at: "2026-10-26T18:00:00Z",
      pillar: "Menu",
      format: "carousel",
      idea: "Idea",
      why_now: "Because",
      cites: [],
    });
    expect(s).toMatchObject({
      platform: "google_business",
      format: "Carousel",
      at: "2026-10-26T18:00:00Z",
      whyNow: "Because",
      idea: "Idea",
      pillar: "Menu",
    });
  });

  test("fr_d4_ac13_to_slot_maps_the_post_id", () => {
    const base = {
      id: "s1",
      platform: "instagram",
      starts_at: "2026-10-26T18:00:00Z",
      pillar: "Menu",
      format: "image",
      idea: "Idea",
      why_now: "",
      cites: { kind: "season", label: "autumn" },
    };
    expect(toSlot({ ...base, post_id: "post-1" })).toMatchObject({ id: "s1", postId: "post-1" });
    expect(toSlot({ ...base, post_id: null }).postId ?? null).toBeNull();
    expect(toSlot({ ...base, post_id: null })).toMatchObject({ whyNow: "" });
  });
});
