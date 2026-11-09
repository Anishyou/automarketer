import type { ProfileFields } from "@/components/brand/types";
import type { components } from "./schema";

type Version = components["schemas"]["ProfileVersionOut"];
type Key = keyof ProfileFields;

const split = (s: string, by: RegExp) =>
  s
    .split(by)
    .map((x) => x.trim())
    .filter(Boolean);
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

// The API profile as the view's fields. The API has no logo and no source; a field without
// evidence was typed in, so it is manual. Tone words and hashtags are lists in the API and one
// text input each in the view.
export function toFields(version: Version): ProfileFields {
  const f = version.fields;
  const view = Object.fromEntries(
    Object.entries(f).map(([k, field]) => [
      k,
      { ...field, source: field.evidence ? "crawl" : "manual" },
    ]),
  ) as unknown as ProfileFields;
  return {
    ...view,
    tone: { ...view.tone, value: { ...f.tone.value, words: f.tone.value.words.join(", ") } },
    hashtags: { ...view.hashtags, value: f.hashtags.value.join(" ") },
    logo: { value: null, confidence: 1, evidence: null, source: "manual" },
  };
}

// The PATCH `fields` object: only the keys whose value changed, as API values. Never `logo`.
export function toPatch(fields: ProfileFields, saved: ProfileFields): Record<string, unknown> {
  const patch: Record<string, unknown> = {};
  for (const key of Object.keys(fields) as Key[]) {
    if (key === "logo" || same(fields[key].value, saved[key].value)) continue;
    patch[key] =
      key === "tone"
        ? { ...fields.tone.value, words: split(fields.tone.value.words, /,/) }
        : key === "hashtags"
          ? split(fields.hashtags.value, /[\s,]+/)
          : fields[key].value;
  }
  return patch;
}
