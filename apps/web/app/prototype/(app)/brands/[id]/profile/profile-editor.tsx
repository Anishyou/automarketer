"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import type { SheetPhoto } from "@/components/brand/brand-sheet";
import {
  ProfileEditor as Editor,
  type EditorLoad,
  type SaveResult,
} from "@/components/brand/profile-editor";
import type { BrandProfile, ProfileFields } from "@/components/brand/types";
import { type Voice, VoicePanel } from "@/components/brand/voice-panel";
import {
  PrototypeShow,
  PrototypeStates,
  PrototypeSwitch,
} from "@/components/prototype/prototype-states";
import { useToast } from "@/components/ui/toast";
import { type HeaderBrand } from "../brand-header";

const RECRAWL_MS = 4000;
const SAVE_MS = 400;
const TIMEZONE = "Europe/London";
const shows: { value: EditorLoad; label: string }[] = [
  { value: "ready", label: "Ready" },
  { value: "loading", label: "Loading" },
  { value: "error", label: "Load error" },
];

// The profile editor on simulated answers: saves make the next version after a moment, a
// re-crawl finds nothing, and the Prototype states switch makes the next save meet `conflict`.
export function ProfileEditor({
  brand,
  photos,
  versions: initialVersions,
  draft: initialDraft,
  conflict,
  voice: initialVoice,
  userName,
  now,
}: {
  brand: HeaderBrand;
  photos: SheetPhoto[];
  versions: BrandProfile[];
  draft: BrandProfile | null;
  conflict: BrandProfile | null;
  voice: Voice;
  userName: string;
  now: string;
}) {
  const { show: toast } = useToast();
  const [show, setShow] = React.useState<EditorLoad>("ready");
  const [versions, setVersions] = React.useState(initialVersions);
  const [draft, setDraft] = React.useState(initialDraft);
  const [othersSave, setOthersSave] = React.useState(false);
  const [voice, setVoice] = React.useState(initialVoice);
  const [reading, setReading] = React.useState<number | null>(null);
  const [recrawl, setRecrawl] = React.useState<number | null>(null); // percent while running
  const current = versions[versions.length - 1];

  React.useEffect(() => {
    if (recrawl === null) return;
    if (recrawl >= 100) {
      setRecrawl(null);
      toast({ title: "No changes found. Your profile is up to date." });
      return;
    }
    const timer = window.setTimeout(() => setRecrawl(recrawl + 10), RECRAWL_MS / 10);
    return () => window.clearTimeout(timer);
  }, [recrawl, toast]);

  React.useEffect(() => {
    if (reading === null) return;
    if (reading >= 100) {
      setReading(null);
      setVoice((v) => ({ ...v, learnedAt: now }));
      toast({
        title: "We read your posts. There's nothing to change in your profile.",
        variant: "success",
      });
      return;
    }
    const timer = window.setTimeout(() => setReading(reading + 10), RECRAWL_MS / 10);
    return () => window.clearTimeout(timer);
  }, [reading, now, toast]);

  const mine = (version: number, fields: ProfileFields): BrandProfile => ({
    brandId: brand.id,
    version,
    savedAt: now,
    savedBy: userName,
    note: "Edited by you",
    fields,
  });

  const save = (fields: ProfileFields, _saved: ProfileFields, base: number) =>
    new Promise<SaveResult>((resolve) =>
      window.setTimeout(() => {
        const pending =
          othersSave && conflict && !versions.some((v) => v.version === conflict.version);
        if (pending && base < conflict.version)
          return resolve({
            conflict: {
              version: conflict.version,
              title: `${conflict.savedBy} saved a newer version`,
              lead: `Version ${conflict.version} was saved at ${formatInTimeZone(conflict.savedAt, TIMEZONE, "HH:mm")} while you were editing. Compare first so you don't undo their changes.`,
              fields: conflict.fields,
            },
          });
        if (pending) setOthersSave(false);
        setVersions([...versions, ...(pending ? [conflict] : []), mine(base + 1, fields)]);
        resolve({ saved: base + 1 });
      }, SAVE_MS),
    );

  return (
    <Editor
      brand={brand}
      basePath="/prototype"
      photos={photos}
      timezone={TIMEZONE}
      load={show}
      onRetry={() => setShow("ready")}
      current={current}
      versions={versions}
      draft={draft}
      save={save}
      acceptDraft={async () => {
        const accepted = { ...draft!, draft: false, version: current.version + 1 };
        setDraft(null);
        setVersions([...versions, accepted]);
        return accepted.version;
      }}
      discardDraft={async () => {
        setDraft(null);
        return true;
      }}
      recrawl={recrawl}
      onRecrawl={
        brand.website
          ? () =>
              draft
                ? toast({ title: "A draft is already waiting. Accept or discard it first." })
                : setRecrawl(0)
          : undefined
      }
      voice={
        <VoicePanel
          voice={voice}
          progress={reading}
          timezone={TIMEZONE}
          connectHref="/prototype/settings/social-accounts"
          onImport={() => setReading(0)}
          onUse={(id, used) =>
            setVoice({
              ...voice,
              posts: voice.posts.map((p) => (p.id === id ? { ...p, used } : p)),
            })
          }
          onExample={async (example) => {
            setVoice((v) => ({ ...v, example }));
            return true;
          }}
          onRetry={() => {}}
        />
      }
    >
      <PrototypeStates hint="Pick a state, or make your next save meet a newer version.">
        <PrototypeShow value={show} options={shows} onChange={setShow} />
        {conflict && (
          <PrototypeSwitch
            label="Someone else saves first"
            checked={othersSave}
            onChange={setOthersSave}
          />
        )}
      </PrototypeStates>
    </Editor>
  );
}
