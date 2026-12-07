import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, test } from "vitest";

const web = process.cwd(); // vitest runs from apps/web
const root = join(web, "..", "..");

function files(dir: string): string[] {
  if (!existsSync(dir)) return [];
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return name === "node_modules" ? [] : files(p);
    return /\.(tsx?|css|md)$/.test(name) && !/\.test\./.test(name) ? [p] : [];
  });
}

function tokens(selector: string): Map<string, string> {
  const css = readFileSync(join(web, "app", "globals.css"), "utf8");
  const out = new Map<string, string>();
  const block = new RegExp(`(?:^|\n)\\s*${selector}\\s*\\{([^}]*)\\}`, "g");
  for (const m of css.matchAll(block)) {
    for (const d of m[1].matchAll(/(--[\w-]+)\s*:\s*(#[0-9a-fA-F]{6,8})\s*;/g)) out.set(d[1], d[2]);
  }
  return out;
}

describe("FR-M5 ac14 shell is data-in only", () => {
  test("ac14_shell_folder_has_no_import_from_mocks", () => {
    const shell = files(join(web, "components", "shell"));
    expect(shell.length).toBeGreaterThan(0);
    for (const f of shell) expect(readFileSync(f, "utf8"), f).not.toMatch(/mocks/);
  });
});

describe("NFR-U3 ac16 copy", () => {
  test("ac16_no_lorem_ipsum_in_prototype_components_or_mocks", () => {
    const dirs = ["app/prototype", "components", "mocks"].map((d) => join(web, d));
    const word = new RegExp(["lo", "rem"].join(""), "i");
    for (const f of dirs.flatMap(files)) expect(readFileSync(f, "utf8"), f).not.toMatch(word);
  });
});

describe("FR-M5 ac15 docs", () => {
  const docPath = join(root, "docs", "DESIGN.md");

  test("ac15_design_md_has_the_required_sections", () => {
    expect(existsSync(docPath)).toBe(true);
    const doc = readFileSync(docPath, "utf8");
    const headings = [...doc.matchAll(/^#{1,4}\s+(.+)$/gm)].map((m) => m[1].toLowerCase());
    for (const section of [
      "principles",
      "tokens",
      "components",
      "app shell",
      "accessibility",
      "copy",
      "prototype conventions",
      "screens",
      "checklist",
    ]) {
      // prettier-ignore
      expect(
        headings.some((h) => h.includes(section)),
        `section "${section}"`,
      ).toBe(true);
    }
    for (const word of [
      "styleguide",
      "not designed yet",
      "dropdown",
      "alert",
      "sheet",
      "toast",
      "banner",
    ]) {
      expect(doc.toLowerCase(), word).toContain(word);
    }
  });

  test("ac15_design_md_token_values_match_globals_css", () => {
    const doc = readFileSync(docPath, "utf8").toLowerCase();
    const light = tokens(":root");
    const dark = tokens("\\.dark");
    expect(light.size).toBeGreaterThan(30);
    for (const theme of [light, dark]) {
      for (const [name, hex] of theme) {
        expect(doc, name).toContain(name);
        expect(doc, `${name} ${hex}`).toContain(hex.toLowerCase());
      }
    }
  });

  test("ac15_claude_md_lists_the_shell_and_styleguide", () => {
    const claude = readFileSync(join(root, "CLAUDE.md"), "utf8");
    expect(
      claude
        .split("\n")
        .some(
          (l) => l.includes("apps/web/components/shell/") && l.includes("/prototype/styleguide"),
        ),
    ).toBe(true);
  });
});

describe("FR-D4 ac21 docs", () => {
  const flat = (text: string) => text.replace(/\s+/g, " ");
  const bullet = (doc: string, start: string) => {
    const from = doc.indexOf(start);
    expect(from, start).toBeGreaterThanOrEqual(0);
    const next = doc.indexOf("\n- ", from + start.length);
    return flat(doc.slice(from, next === -1 ? undefined : next));
  };
  const design = readFileSync(join(root, "docs", "DESIGN.md"), "utf8");
  const claude = readFileSync(join(root, "CLAUDE.md"), "utf8");
  const calendar = () => bullet(design, "- `/brands/[id]/calendar` (in the shell");

  test("ac21_the_real_calendar_bullet_has_every_move_toast_verbatim", () => {
    const text = calendar();
    for (const t of [
      "Post moved",
      "It now goes out {EEE d MMM, HH:mm}.",
      "It's now planned for {EEE d MMM, HH:mm}.",
      "This post is written or being written",
      "Change its time in Review.",
      "Too close to another post",
      "Posts on one platform need at least 2 hours between them.",
      "This post's time has passed",
      "Only upcoming posts can move.",
      "Pick a later day",
      "Posts can move to a day from now to a year ahead.",
      "This post isn't on the calendar any more",
      "We loaded the calendar again.",
      "You can't move posts for this brand",
      "Ask someone who can edit it.",
      "Couldn't move the post",
      "Check your connection and try again.",
    ])
      expect(text.includes(t), t).toBe(true);
  });

  test("ac21_the_real_calendar_bullet_has_the_locked_slot_and_reason_texts", () => {
    const text = calendar();
    for (const t of [
      "Wait until the calendar is planned",
      "This post is written.",
      "Change its time in Review",
      "This time has passed.",
      "post written",
      "time passed",
      "Drag a post to another day to move it, or open it to see more.",
      "Open a post to see it or move it.",
    ])
      expect(text.includes(t), t).toBe(true);
  });

  test("ac21_the_old_unavailable_copy_is_gone", () => {
    expect(design.includes("Moving posts isn't available yet")).toBe(false);
    expect(design.includes("Moving is not available yet")).toBe(false);
    const file = join(web, "app", "(app)", "brands", "[id]", "calendar", "api-calendar.tsx");
    expect(readFileSync(file, "utf8").includes("No slot API exists")).toBe(false);
  });

  test("ac21_the_empty_why_now_is_documented", () => {
    const near = (text: string, what: string) =>
      new RegExp(
        String.raw`${what}[\s\S]{0,200}(hidden|empty)|(hidden|empty)[\s\S]{0,200}${what}`,
        "i",
      ).test(text);
    expect(near(calendar(), "Why now")).toBe(true);
    expect(near(bullet(design, "- `/review` (in the shell"), "Why this slot")).toBe(true);
    expect(near(bullet(design, "- **First calendar:**"), "Why now:")).toBe(true);
  });

  test("ac21_claude_md_calendar_entry_names_the_routes_the_job_and_post_id", () => {
    const entry = bullet(claude, "- Calendar (FR-D3/D6/H7)");
    for (const t of [
      "PATCH /v1/calendar-slots/{calendar_slot_id}",
      "POST /v1/brands/{brand_id}/calendar/slots",
      "DELETE /v1/calendar-slots/{calendar_slot_id}",
      "slot_idea",
      "post_id",
    ])
      expect(entry.includes(t), t).toBe(true);
    expect(claude.includes("no moving")).toBe(false);
  });
});

describe("FR-F1 video posts docs", () => {
  const flat = (text: string) => text.replace(/\s+/g, " ");
  const design = readFileSync(join(root, "docs", "DESIGN.md"), "utf8");
  const claude = readFileSync(join(root, "CLAUDE.md"), "utf8");
  const HEADING = "### Video posts (job 053)";
  const section = () => {
    const from = design.indexOf(HEADING);
    expect(from, HEADING).toBeGreaterThanOrEqual(0);
    const next = design.indexOf("\n### ", from + HEADING.length);
    return flat(design.slice(from, next === -1 ? undefined : next));
  };

  test("ac23_the_section_sits_before_journeys", () => {
    const at = design.indexOf(HEADING);
    expect(at).toBeGreaterThanOrEqual(0);
    expect(design.indexOf(HEADING, at + 1)).toBe(-1);
    const journeys = design.indexOf("### Journeys (D2)");
    expect(journeys).toBeGreaterThan(at);
  });

  test("ac23_the_section_states_every_item", () => {
    const text = section();
    for (const t of [
      "muted",
      "controls",
      "poster",
      "9:16",
      "16:9",
      "square",
      "Instagram",
      "Facebook",
      "LinkedIn",
      "Google Business",
      "VIDEO_ASPECT",
      "PLATFORM_RULES",
      "60svh",
      "Couldn't load the video",
      "No photo",
      "This photo was deleted",
      "Change photo",
      "the browser decides what to show",
      "thumbnail",
      "edit form",
      "This post is a video. Choosing a photo replaces the video.",
      "Video description",
      "Slideshow video of {n} photos",
      "Film",
      "does not play",
      "post-nori-lanterns",
      "A video post",
      "Video post",
    ])
      expect(text.includes(t), t).toBe(true);
    expect(text).toMatch(/alt[ -]text/i);
    expect(text).toMatch(/["`\u201c]Video["`\u201d]/);
    expect(text).toMatch(/loading/i);
    expect(text).toMatch(/empty/i);
    expect(text).toMatch(/tokens only/i);
  });

  test("ac23_brand_components_mention_the_video_prop_and_video_note", () => {
    const from = design.indexOf("### Brand components");
    expect(from).toBeGreaterThanOrEqual(0);
    const next = design.indexOf("\n### ", from + 10);
    const blocks = design.slice(from, next === -1 ? undefined : next).split(/\n\s*\n/);
    const about = (name: string) => blocks.filter((b) => b.includes(`\`${name}\``));
    expect(about("PlatformPreview").some((b) => b.includes("`video`"))).toBe(true);
    expect(about("PostPreview").some((b) => b.includes("`videoNote`"))).toBe(true);
  });

  test("ac24_claude_md_names_the_new_fields", () => {
    for (const t of ["poster_asset_id", "video_note"])
      expect(
        claude.split("\n").some((l) => l.includes(t)),
        t,
      ).toBe(true);
  });
});
