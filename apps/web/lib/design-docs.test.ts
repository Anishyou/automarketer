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
