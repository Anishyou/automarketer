/* eslint-disable @typescript-eslint/ban-ts-comment */
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, test } from "vitest";
import * as brandsMod from "./brands";
// @ts-ignore module is built by this job
import * as agencyMod from "./agency-brands";
// @ts-ignore module is built by this job
import * as assetsMod from "./assets";
// @ts-ignore module is built by this job
import * as calendarMod from "./calendar";
// @ts-ignore module is built by this job
import * as crawlMod from "./crawl";
// @ts-ignore module is built by this job
import * as invitesMod from "./invites";
// @ts-ignore module is built by this job
import * as photoMod from "./photo-requests";
// @ts-ignore module is built by this job
import * as profilesMod from "./profiles";
// @ts-ignore module is built by this job
import * as socialMod from "./social-accounts";
// @ts-ignore module is built by this job
import * as strategiesMod from "./strategies";
import * as usersMod from "./users";
import * as postsMod from "./posts";

// The tests find fixtures by shape, not by export name, so the builder is free to name exports.
type Rec = Record<string, unknown>;
type Hit = { o: Rec; path: string[] };
const BRAND_IDS = ["nori-kitchen", "pulse-club", "fresh-start"];
const isRec = (v: unknown): v is Rec => typeof v === "object" && v !== null && !Array.isArray(v);

function walk(root: unknown, path: string[] = [], out: Hit[] = []): Hit[] {
  if (Array.isArray(root)) root.forEach((v, i) => walk(v, [...path, String(i)], out));
  else if (isRec(root)) {
    out.push({ o: root, path });
    for (const [k, v] of Object.entries(root)) walk(v, [...path, k], out);
  }
  return out;
}
const hits = (mod: object) => walk({ ...mod });
const brandOf = (h: Hit) =>
  (typeof h.o.brandId === "string" ? h.o.brandId : undefined) ??
  h.path.find((p) => BRAND_IDS.includes(p));
const json = (v: unknown) => JSON.stringify({ ...(v as object) });
const arraysOfLength = (mod: object, n: number) =>
  Object.values(mod).filter((v): v is unknown[] => Array.isArray(v) && v.length === n);
const mockPublic = join(process.cwd(), "public", "mock");

describe("FR-M6 mock data", () => {
  test("req10_three_shell_brands_with_the_facts_from_the_spec", () => {
    const list = brandsMod.brands as unknown as Rec[];
    expect(list.map((b) => b.id)).toEqual(BRAND_IDS);
    const [nori, pulse, fresh] = list;
    expect(String(nori.website)).toMatch(/norikitchen\.example/);
    expect(nori).toMatchObject({
      vertical: "restaurant",
      timezone: "Europe/London",
      postCount: 40,
      needsReview: 2,
      ownerEmail: "owner@norikitchen.example",
    });
    expect((nori.nextPost as Rec).platform).toBe("instagram");
    expect(String(pulse.website)).toMatch(/pulseclub\.example/);
    expect(pulse).toMatchObject({ vertical: "nightlife", timezone: "Europe/Berlin", postCount: 3 });
    expect((pulse.nextPost as Rec).platform).toBe("linkedin");
    expect(fresh).toMatchObject({ vertical: "salon", postCount: 0, website: null, nextPost: null });
    expect(fresh.needsReview).toBe(0);
  });

  test("req10_health_is_visible_in_social_accounts_nori_connected_pulse_expiring_fresh_none", () => {
    const accounts = hits(socialMod).filter((h) => typeof h.o.platform === "string");
    const by = (id: string) => accounts.filter((h) => brandOf(h) === id).map((h) => h.o);
    expect(by("nori-kitchen").map((a) => a.platform)).toEqual(
      expect.arrayContaining(["instagram", "facebook"]),
    );
    expect(by("nori-kitchen").every((a) => a.status === "connected")).toBe(true);
    expect(by("pulse-club").map((a) => [a.platform, a.status])).toEqual([["linkedin", "expiring"]]);
    expect(by("fresh-start")).toHaveLength(0);
  });

  test("req11_agency_fixture_has_40_brands_and_is_separate_from_the_shell_brands", () => {
    const list = arraysOfLength(agencyMod, 40)[0] as Rec[];
    expect(list).toBeDefined();
    expect(new Set(list.map((b) => b.id)).size).toBe(40);
    for (const b of list) {
      expect(typeof b.name).toBe("string");
      expect(typeof b.vertical).toBe("string");
    }
    expect(brandsMod.brands).toHaveLength(3);
    const health = list.map((b) => JSON.stringify(b)).join("\n");
    expect(health).toMatch(/expiring/);
  });

  test("req12_every_fr_b4_field_has_confidence_and_evidence_for_each_brand", () => {
    const profiles = hits(profilesMod).filter((h) => isRec(h.o.fields) && brandOf(h));
    const fieldMatchers = [
      /name/i, /tagline/i, /desc/i, /industr|vertical/i, /product|service/i, /usp/i, /audience/i,
      /tone/i, /colou?r/i, /logo/i, /font/i, /location/i, /language/i, /offer|event/i,
      /hashtag/i, /competitor/i,
    ]; // prettier-ignore
    for (const id of BRAND_IDS) {
      const mine = profiles.filter((h) => brandOf(h) === id);
      expect(mine.length, id).toBeGreaterThan(0);
      for (const h of mine) {
        const fields = h.o.fields as Rec;
        const keys = Object.keys(fields);
        for (const m of fieldMatchers)
          expect(
            keys.some((k) => m.test(k)),
            `${id} ${m}`,
          ).toBe(true);
        for (const f of Object.values(fields)) {
          expect(isRec(f), id).toBe(true);
          const field = f as Rec;
          expect(typeof field.confidence).toBe("number");
          expect(["crawl", "manual"]).toContain(field.source);
          expect("evidence" in field).toBe(true);
        }
      }
    }
  });

  test("req12_nori_has_three_versions_with_evidence_and_at_least_three_low_confidence_fields", () => {
    const nori = hits(profilesMod).filter(
      (h) => isRec(h.o.fields) && brandOf(h) === "nori-kitchen",
    );
    const versions = new Set(nori.map((h) => h.o.version));
    expect(versions.size).toBeGreaterThanOrEqual(3);
    const v1 = nori.find((h) => h.o.version === 1)!.o.fields as Rec;
    for (const f of Object.values(v1) as Rec[]) {
      const ev = f.evidence as Rec;
      expect(typeof ev.url).toBe("string");
      expect(typeof ev.snippet).toBe("string");
    }
    const v3 = nori.find((h) => h.o.version === 3)!.o.fields as Rec;
    const low = Object.values(v3).filter((f) => ((f as Rec).confidence as number) < 0.5);
    expect(low.length).toBeGreaterThanOrEqual(3);
    expect(String(nori.find((h) => h.o.version === 3)!.o.savedBy)).toMatch(/Ken/);
  });

  test("req12_pulse_has_a_pending_draft_and_one_low_confidence_field_and_fresh_start_is_manual", () => {
    const profiles = hits(profilesMod).filter((h) => isRec(h.o.fields) && brandOf(h));
    const pulse = profiles.filter((h) => brandOf(h) === "pulse-club");
    expect(JSON.stringify(pulse.map((h) => h.o))).toMatch(/draft/i);
    expect(pulse.length).toBeGreaterThanOrEqual(3);
    const lowInPulse = pulse.some((h) =>
      Object.values(h.o.fields as Rec).some((f) => ((f as Rec).confidence as number) < 0.5),
    );
    expect(lowInPulse).toBe(true);
    const fresh = profiles.filter((h) => brandOf(h) === "fresh-start");
    expect(fresh.length).toBeGreaterThan(0);
    for (const h of fresh) {
      for (const f of Object.values(h.o.fields as Rec) as Rec[]) {
        expect(f).toMatchObject({ source: "manual", evidence: null, confidence: 1 });
      }
    }
  });

  test("req13_crawl_success_is_a_sequence_of_steps_and_there_are_three_failures", () => {
    const steps = crawlMod.crawlSteps as unknown[];
    expect(Array.isArray(steps)).toBe(true);
    expect(steps.length).toBeGreaterThanOrEqual(5);
    expect(JSON.stringify(steps[steps.length - 1])).toMatch(/Nori Kitchen/);
    const failures = JSON.stringify(crawlMod.crawlFailures);
    for (const [url, kind] of [
      ["norikitchen.exmaple", "bad_url"],
      ["members-only.example", "blocked"],
      ["slow-site.example", "timeout"],
    ]) {
      expect(failures).toContain(url);
      expect(failures).toContain(kind);
    }
  });

  test("req14_strategy_has_four_to_six_pillars_and_autopilot_off_for_each_brand", () => {
    const strategies = hits(strategiesMod).filter((h) => Array.isArray(h.o.pillars));
    for (const id of BRAND_IDS) {
      const mine = strategies.filter((h) => brandOf(h) === id);
      expect(mine.length, id).toBeGreaterThan(0);
      for (const h of mine) {
        const n = (h.o.pillars as unknown[]).length;
        expect(n).toBeGreaterThanOrEqual(4);
        expect(n).toBeLessThanOrEqual(6);
        const auto = h.o.autopilot;
        expect(auto === false || (isRec(auto) && auto.enabled === false)).toBe(true);
      }
    }
    expect(JSON.stringify(strategiesMod)).toMatch(/Menu hero/);
  });

  test("req14_first_calendar_has_16_slots_for_nori_and_12_for_fresh_start_over_four_weeks", () => {
    const [nori] = arraysOfLength(calendarMod, 16) as Rec[][];
    const [fresh] = arraysOfLength(calendarMod, 12) as Rec[][];
    expect(nori).toBeDefined();
    expect(fresh).toBeDefined();
    for (const [slots, platforms] of [
      [nori, ["instagram", "facebook", "google_business"]],
      [fresh, ["instagram", "google_business"]],
    ] as const) {
      const weeks = new Set<number>();
      for (const s of slots) {
        const at = new Date(String(s.at));
        expect(Number.isNaN(at.getTime())).toBe(false);
        expect(at >= new Date("2026-10-26T00:00:00Z")).toBe(true);
        expect(at <= new Date("2026-11-23T00:00:00Z")).toBe(true);
        weeks.add(Math.floor((at.getTime() - Date.parse("2026-10-26T00:00:00Z")) / (7 * 864e5)));
        expect(platforms).toContain(s.platform);
        for (const k of ["pillar", "format", "idea", "whyNow"])
          expect(typeof s[k], k).toBe("string");
      }
      expect(weeks.size).toBe(4);
    }
  });

  test("req16_nori_assets_cover_every_source_type_and_rights_state", () => {
    const assets = hits(assetsMod).filter(
      (h) => typeof h.o.source === "string" && typeof h.o.type === "string",
    );
    const nori = assets.filter((h) => brandOf(h) === "nori-kitchen").map((h) => h.o);
    expect(nori).toHaveLength(14);
    const bySource = new Map<string, Rec[]>();
    for (const a of nori)
      bySource.set(String(a.source), [...(bySource.get(String(a.source)) ?? []), a]);
    expect([...bySource.values()].map((v) => v.length).sort()).toEqual([1, 4, 4, 5]);
    const types = nori.map((a) => String(a.type)).join(" ");
    for (const t of [/image/i, /video/i, /logo/i, /font/i]) expect(types).toMatch(t);
    expect([...bySource.keys()].some((s) => /generat|ai/i.test(s))).toBe(true);

    const crawled = [...bySource.values()].find((v) => v.length === 4)!;
    const rightsKey = Object.keys(crawled[0]).find((k) => /rights/i.test(k));
    expect(rightsKey).toBeDefined();
    const unconfirmed = crawled.filter((a) =>
      /false|unconfirmed|pending|null/i.test(JSON.stringify(a[rightsKey!])),
    );
    expect(unconfirmed).toHaveLength(2);
  });

  test("req16_assets_carry_tags_alt_text_crops_and_versions_and_fresh_start_has_none", () => {
    const assets = hits(assetsMod).filter(
      (h) => typeof h.o.source === "string" && typeof h.o.type === "string",
    );
    const nori = assets.filter((h) => brandOf(h) === "nori-kitchen").map((h) => h.o);
    const tags = new Set(nori.flatMap((a) => Object.entries(a))
      .filter(([k]) => /^tags$/i.test(k))
      .flatMap(([, v]) => (Array.isArray(v) ? v : []))); // prettier-ignore
    for (const t of ["dish", "room", "team", "entrance", "drinks", "offer", "logo", "brand"]) {
      expect(tags.has(t), t).toBe(true);
    }
    for (const a of nori) {
      const keys = Object.keys(a);
      expect(
        keys.some((k) => /^version/i.test(k)),
        String(a.name),
      ).toBe(true);
      expect(keys.some((k) => /size/i.test(k))).toBe(true);
      if (/image/i.test(String(a.type))) {
        expect(keys.some((k) => /^alt/i.test(k))).toBe(true);
        expect(keys.some((k) => /crop/i.test(k))).toBe(true);
      }
    }
    expect(assets.filter((h) => brandOf(h) === "fresh-start")).toHaveLength(0);
    expect(assets.filter((h) => brandOf(h) === "pulse-club")).toHaveLength(3);
  });

  test("req16_images_are_local_files_that_exist_under_public_mock", () => {
    const refs = hits(assetsMod)
      .flatMap((h) => Object.entries(h.o))
      .filter(
        ([k, v]) => /^(src|image|poster|thumb\w*|preview|file)$/i.test(k) && typeof v === "string",
      )
      .map(([, v]) => v as string);
    expect(refs.length).toBeGreaterThan(10);
    for (const r of refs) {
      expect(r, r).toMatch(/^\/mock\//);
      expect(existsSync(join(process.cwd(), "public", r)), r).toBe(true);
    }
    expect(
      readdirSync(join(mockPublic, "assets")).filter((f) => f.endsWith(".svg")).length,
    ).toBeGreaterThanOrEqual(10);
    expect(existsSync(join(mockPublic, "nori-kitchen-logo.svg"))).toBe(true);
    expect(existsSync(join(mockPublic, "pulse-club-logo.svg"))).toBe(true);
  });

  test("req17_photo_requests_have_shot_lists_and_the_four_listed_tokens", () => {
    const lists = photoMod.shotLists as Rec;
    for (const vertical of ["restaurant", "nightlife", "salon"]) {
      expect((lists[vertical] as unknown[]).length, vertical).toBeGreaterThanOrEqual(3);
    }
    expect(JSON.stringify(lists.restaurant)).toContain("3 dishes you're proud of");
    const requests = hits(photoMod).filter((h) => typeof h.o.token === "string");
    const byToken = (t: string) => requests.find((h) => h.o.token === t)?.o;
    for (const t of [
      "nori-kitchen-photos",
      "nori-kitchen-pin",
      "nori-kitchen-sept",
      "pulse-club-photos",
    ]) {
      expect(byToken(t), t).toBeDefined();
    }
    expect(byToken("nori-kitchen-pin")).toMatchObject({ pin: "4821" });
    expect(JSON.stringify(byToken("nori-kitchen-pin"))).toMatch(/12/);
    expect(JSON.stringify(byToken("nori-kitchen-sept"))).toMatch(/expired/i);
    expect(JSON.stringify(byToken("nori-kitchen-photos"))).toMatch(/sent/i);
  });

  test("req18_invite_fixture_names_workspace_inviter_and_role", () => {
    const s = json(invitesMod);
    for (const part of ["Night Owl Group", "Ken Ito", "editor", "maya@example.com"]) {
      expect(s).toContain(part);
    }
  });

  test("req18_users_keep_maya_and_add_ken", () => {
    expect((usersMod.user as Rec).name).toBe("Maya Sato");
    expect(json(usersMod)).toContain("Ken Ito");
  });

  // Rework 2: brand colour is fixture data, covers feed the brand cards, shots carry an icon.
  test("rework2_brands_have_a_colour_the_first_profile_colour", () => {
    const [nori, pulse, fresh] = brandsMod.brands as unknown as Rec[];
    expect(nori.colour).toBe("#1F3A2E");
    expect(pulse.colour).toBe("#111111");
    expect(fresh.colour).toBe("#2F5D50");
  });

  test("rework2_agency_brands_cycle_eight_colours_and_have_no_logo_files", () => {
    const list = arraysOfLength(agencyMod, 40)[0] as Rec[];
    const cycle = [
      "#8A3B12", "#1E4D6B", "#5B3A8C", "#2E6B3A", "#B8862B", "#9C2E4B", "#2F5D50", "#4A4A6A",
    ]; // prettier-ignore
    const extras = list.filter((b) => !BRAND_IDS.includes(String(b.id)));
    expect(extras).toHaveLength(37);
    for (const b of extras) {
      expect(cycle, String(b.name)).toContain(b.colour);
      expect(b.logo ?? null, String(b.name)).toBeNull();
    }
    expect(new Set(extras.map((b) => b.colour)).size).toBe(8);
    // Neighbours differ, so a list of monograms looks varied.
    for (let i = 1; i < extras.length; i++) expect(extras[i].colour).not.toBe(extras[i - 1].colour);
  });

  test("rework2_brand_covers_are_the_first_three_confirmed_images_owner_photos_first", () => {
    const covers = (assetsMod as unknown as Rec).brandCovers as (id: string) => unknown[];
    expect(typeof covers).toBe("function");
    expect(covers("nori-kitchen")).toHaveLength(3);
    expect(covers("pulse-club")).toHaveLength(2);
    expect(covers("fresh-start")).toHaveLength(0);
    const all = hits(assetsMod).filter(
      (h) => typeof h.o.source === "string" && typeof h.o.type === "string",
    );
    const srcOf = (c: unknown) => (typeof c === "string" ? c : String((c as Rec).src));
    const asset = (src: string) => all.find((h) => h.o.src === src)?.o;
    const nori = covers("nori-kitchen").map(srcOf);
    for (const src of nori) {
      const a = asset(src);
      expect(a, src).toBeDefined();
      expect(a!.type).toBe("image");
      expect(a!.brandId).toBe("nori-kitchen");
      expect(a!.rights, src).toBe("confirmed");
      expect(src).toMatch(/^\/mock\//);
    }
    // Owner photos come first.
    expect(asset(nori[0])!.source).toBe("owner");
    expect(nori.some((src) => /sake-shelf/.test(src))).toBe(false);
  });

  test("rework2_crawl_steps_say_how_many_photos_are_found_so_far", () => {
    const steps = crawlMod.crawlSteps as Rec[];
    expect(steps.map((st) => st.photosFound)).toEqual([0, 0, 1, 1, 2, 2, 3, 3, 3]);
    expect(steps.map((st) => st.groupsReady).slice(1, 3)).toEqual([1, 2]);
  });

  test("rework2_every_shot_in_a_shot_list_has_text_and_an_icon_key", () => {
    const lists = photoMod.shotLists as Record<string, unknown[]>;
    for (const [vertical, shots] of Object.entries(lists)) {
      for (const shot of shots) {
        expect(isRec(shot), vertical).toBe(true);
        const sh = shot as Rec;
        expect(typeof sh.icon, `${vertical} icon`).toBe("string");
        expect(String(sh.icon).length).toBeGreaterThan(0);
        expect(JSON.stringify(sh)).toMatch(/[a-z]/i);
      }
    }
    expect(JSON.stringify(lists.restaurant)).toContain("3 dishes you're proud of");
  });
});

describe("FR-F1 video fixture", () => {
  const assets = join(process.cwd(), "public", "mock", "assets");
  const mp4 = join(assets, "ramen-slideshow.mp4");

  test("ac22_the_slideshow_is_an_mp4_of_at_most_500_kb", () => {
    expect(existsSync(mp4)).toBe(true);
    expect(statSync(mp4).size).toBeLessThanOrEqual(500 * 1024);
    expect(readFileSync(mp4).subarray(4, 8).toString("latin1")).toBe("ftyp");
  });

  test("ac22_credits_name_the_clip_and_the_four_photos_it_was_made_from", () => {
    const credits = readFileSync(join(assets, "CREDITS.md"), "utf8");
    const at = credits.indexOf("ramen-slideshow.mp4");
    expect(at).toBeGreaterThanOrEqual(0);
    const near = credits.slice(at, at + 400);
    for (const photo of [
      "tonkotsu-ramen.jpg",
      "gyoza-close-up.jpg",
      "lunch-set.jpg",
      "salmon-nigiri.jpg",
    ])
      expect(near, photo).toContain(photo);
  });

  test("ac22_slideshow_clip_points_at_the_mp4_and_the_first_photo", () => {
    expect((postsMod as unknown as Rec).slideshowClip).toEqual({
      src: "/mock/assets/ramen-slideshow.mp4",
      poster: "/mock/assets/tonkotsu-ramen.jpg",
    });
  });
});
