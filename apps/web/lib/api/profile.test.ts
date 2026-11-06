/* eslint-disable @typescript-eslint/ban-ts-comment */
import { describe, expect, test } from "vitest";
// @ts-ignore module is built by this job
import * as Profile from "./profile";

type Json = Record<string, unknown>;
const toFields = (Profile as Record<string, unknown>).toFields as (v: Json) => Json;
const toPatch = (Profile as Record<string, unknown>).toPatch as (f: Json, saved: Json) => Json;

const ev = { url: "https://x.example/", snippet: "s" };
const f = (value: unknown, evidence: unknown = ev) => ({ value, confidence: 0.8, evidence });
const version = {
  version: 1,
  created_at: "2026-10-14T10:00:00Z",
  created_by: "u1",
  note: null,
  job_id: null,
  edited: [],
  fields: {
    name: f("Nori"),
    tagline: f("t", null),
    description: f("d"),
    industry: f({ vertical: "restaurant", speciality: "sushi" }),
    products: f([]),
    usps: f([]),
    audiences: f([]),
    tone: f({ words: ["Warm", "plain"], dos: [], donts: [] }),
    colours: f(["#1F3A2E"]),
    fonts: f([]),
    locations: f([]),
    languages: f([]),
    offers: f([]),
    hashtags: f(["#a", "#b"]),
    competitors: f([]),
  },
};

describe("FR-M1 profile mapping", () => {
  test("ac21_to_fields_joins_tone_words_and_hashtags", () => {
    const out = toFields(version) as Record<string, { value: unknown; source: string }>;
    expect((out.tone.value as { words: string }).words).toBe("Warm, plain");
    expect(out.hashtags.value).toBe("#a #b");
  });

  test("ac21_to_fields_marks_null_evidence_manual_and_adds_an_empty_logo", () => {
    const out = toFields(version) as Record<string, { value: unknown; source: string }>;
    expect(out.tagline.source).toBe("manual");
    expect(out.name.source).toBe("crawl");
    expect(out.logo).toEqual({ value: null, confidence: 1, evidence: null, source: "manual" });
  });

  test("ac21_to_patch_returns_only_changed_keys_split_back_to_lists", () => {
    const saved = toFields(version);
    expect(toPatch(saved, saved)).toEqual({});
    const edited = {
      ...saved,
      hashtags: { ...(saved.hashtags as Json), value: " #a  #c ," },
      tone: {
        ...(saved.tone as Json),
        value: { words: "Warm, , bold ", dos: [], donts: [] },
      },
      logo: { value: "x", confidence: 1, evidence: null, source: "manual" },
    };
    const patch = toPatch(edited, saved) as Record<string, { value: unknown } | unknown>;
    expect(Object.keys(patch).sort()).toEqual(["hashtags", "tone"]);
    expect(JSON.stringify(patch)).toContain('"#a"');
    expect(JSON.stringify(patch)).toContain('"#c"');
    expect(JSON.stringify(patch)).toContain('"bold"');
    expect("logo" in patch).toBe(false);
  });
});
