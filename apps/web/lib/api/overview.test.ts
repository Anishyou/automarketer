import { describe, expect, test } from "vitest";
import { overviewTiles, windows, type OverviewOut } from "./overview";

const out = (extra: Partial<OverviewOut> = {}): OverviewOut => ({
  brand_id: "b1",
  timezone: "Europe/London",
  from: "2026-10-16",
  to: "2026-11-13",
  posts_published: 3,
  impressions: 2000,
  reach: 1000,
  engagements: 50,
  engagement_rate: 0.05,
  link_clicks: 40,
  cost_usd: 0.6,
  ...extra,
});
const byLabel = (tiles: ReturnType<typeof overviewTiles>) =>
  Object.fromEntries(tiles.map((t) => [t.label, t]));

describe("FR-I2 overview windows", () => {
  test("windows_end_with_the_servers_today_and_the_previous_one_comes_right_before", () => {
    expect(windows("2026-11-13", 28)).toEqual({
      current: { from: "2026-10-16", to: "2026-11-13" },
      previous: { from: "2026-09-18", to: "2026-10-16" },
    });
    expect(windows("2026-11-13", 7).current.from).toBe("2026-11-06");
    expect(windows("2026-11-13", 90)).toEqual({
      current: { from: "2026-08-15", to: "2026-11-13" },
      previous: { from: "2026-05-17", to: "2026-08-15" },
    });
    // Across the October clock change and a month end.
    expect(windows("2026-11-01", 7).current.from).toBe("2026-10-25");
  });

  test("changes_are_percent_for_counts_and_points_for_the_rate", () => {
    const prev = out({ posts_published: 2, reach: 800, engagement_rate: 0.04, link_clicks: 40 });
    const t = byLabel(overviewTiles(out(), prev));
    expect(t["Posts published"].change?.text).toBe("Up 50%");
    expect(t["Reach"].change?.text).toBe("Up 25%");
    expect(t["Engagement rate"].format).toBe("percent");
    expect(t["Engagement rate"].value).toBeCloseTo(5);
    expect(t["Engagement rate"].change?.text).toBe("Up 1.0 points");
    expect(t["Link clicks"].change?.text).toBe("No change");
    expect(t["Cost per post"]).toMatchObject({ format: "money", change: { text: "Down 33%" } });
    expect(t["Cost per post"].value).toBeCloseTo(0.2);
    expect(t["Cost per click"].value).toBeCloseTo(0.015);
  });

  test("nulls_zeros_and_a_failed_previous_window", () => {
    const none = overviewTiles(out(), null);
    expect(none.map((x) => x.change?.text)).toEqual(Array(6).fill("No earlier numbers"));
    const zero = byLabel(overviewTiles(out(), out({ reach: 0, link_clicks: 0 })));
    expect(zero["Reach"].change?.text).toBe("No earlier numbers");
    const empty = byLabel(overviewTiles(out({ reach: null, engagement_rate: null }), out()));
    expect(empty["Reach"]).toMatchObject({ value: null, change: null });
    expect(empty["Engagement rate"].value).toBeNull();
    const bothNull = byLabel(overviewTiles(out({ reach: null }), out({ reach: null })));
    expect(bothNull["Reach"].change?.text).toBe("No earlier numbers");
    expect(byLabel(overviewTiles(out({ reach: 0 }), null))["Reach"].value).toBe(0);
    const quiet = byLabel(overviewTiles(out({ posts_published: 0, link_clicks: 0 }), null));
    expect([quiet["Cost per post"].value, quiet["Cost per click"].value]).toEqual([null, null]);
  });
});
