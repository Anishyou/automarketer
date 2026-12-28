"use client";

import * as React from "react";
import Link from "next/link";
import { formatInTimeZone } from "date-fns-tz";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";

export type VoicePost = {
  id: string;
  caption: string; // "" for a post without text
  url: string | null;
  postedAt: string | null;
  likes: number | null;
  comments: number | null;
  used: boolean;
  example: boolean; // shown to the writer as one of the best
};
export type VoiceReading = {
  words: string[];
  emoji: "rarely" | "sometimes" | "often";
  emojis: string[];
  hashtags: string[];
  typicalLength: number;
  themes: { name: string; posts: number }[]; // best first
  posts: number;
};
export type Voice = {
  connected: boolean;
  example: string | null; // the caption the user picked or wrote (FR-N4)
  learnedAt: string | null;
  reading: VoiceReading | null;
  posts: VoicePost[]; // newest first
};

const FEW = 5;
const emojiUse = { rarely: "Rarely", sometimes: "Sometimes", often: "Often" };
const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

// What the brand's own Instagram says about how it writes (FR-N3): connect, read, look, leave
// posts out, read again; and the caption the user picked during setup (FR-N4). Without the
// callbacks (a viewer) there is nothing to press.
export function VoicePanel({
  voice,
  progress,
  timezone,
  connectHref,
  onImport,
  onUse,
  onExample,
  onRetry,
}: {
  voice: Voice | "loading" | "error";
  progress: number | null; // percent while an import runs
  timezone: string;
  connectHref: string;
  onImport?: () => void;
  onUse?: (id: string, used: boolean) => void;
  onExample?: (example: string | null) => Promise<boolean>; // false when it failed (and said so)
  onRetry: () => void;
}) {
  const id = React.useId();
  const [all, setAll] = React.useState(false);
  const ready = typeof voice === "object" ? voice : null;
  const day = (iso: string) => formatInTimeZone(iso, timezone, "d MMM yyyy");
  const reading = ready?.reading ?? null;
  const shown = ready ? (all ? ready.posts : ready.posts.slice(0, FEW)) : [];

  return (
    <section
      aria-labelledby={`${id}-title`}
      aria-busy={voice === "loading"}
      className="flex flex-col gap-4"
    >
      <div className="flex min-h-9 items-center justify-between gap-4">
        <h2 id={`${id}-title`} className="text-title">
          Voice on Instagram
        </h2>
        {reading && ready?.connected && onImport && (
          <Button size="sm" variant="secondary" loading={progress !== null} onClick={onImport}>
            Read again
          </Button>
        )}
      </div>

      {voice === "loading" && <Skeleton className="h-20 w-full" />}
      {voice === "error" && (
        <Banner
          variant="danger"
          title="Couldn't load the voice"
          description="Check your connection and try again."
          action={
            <Button variant="secondary" size="sm" onClick={onRetry}>
              Try again
            </Button>
          }
        />
      )}
      {progress !== null && (
        <Banner
          title="Reading your Instagram posts"
          description="This takes about a minute. You can keep editing."
          action={<Progress value={progress} aria-label="Reading progress" className="lg:w-40" />}
        />
      )}

      {ready && !reading && progress === null && (
        <div className="flex flex-col items-start gap-3">
          <p className="max-w-prose text-body text-muted-foreground">
            {ready.connected
              ? "We can read your last 50 Instagram posts to learn how you write, so new posts sound like you."
              : "Connect Instagram and we can learn how you write from your last 50 posts."}
          </p>
          {onImport &&
            (ready.connected ? (
              <Button variant="secondary" onClick={onImport}>
                Read my posts
              </Button>
            ) : (
              <Button variant="secondary" asChild>
                <Link href={connectHref}>Connect Instagram</Link>
              </Button>
            ))}
        </div>
      )}

      {ready && reading && (
        <>
          <p className="text-caption text-muted-foreground">
            {`Read from ${plural(reading.posts, "post")}${ready.learnedAt ? ` on ${day(ready.learnedAt)}` : ""}. New posts follow it.`}
          </p>
          <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
            <Fact term="Sounds">{reading.words.join(", ")}</Fact>
            <Fact term="Usual length">{plural(reading.typicalLength, "character")}</Fact>
            <Fact term="Emoji">{[emojiUse[reading.emoji], ...reading.emojis].join(" ")}</Fact>
            <Fact term="Hashtags">{reading.hashtags.join(" ") || "None used often"}</Fact>
            {reading.themes.length > 0 && (
              <Fact term="What does best">
                {reading.themes
                  .slice(0, 3)
                  .map((t) => t.name)
                  .join(", ")}
              </Fact>
            )}
          </dl>
        </>
      )}

      {ready && ready.posts.length > 0 && (
        <div className="flex flex-col gap-2">
          <h3 className="text-headline">Posts we learn from</h3>
          {onUse && (
            <p className="max-w-prose text-caption text-muted-foreground">
              Turn off a post that doesn&apos;t sound like you, then read again.
            </p>
          )}
          <ul className="flex flex-col">
            {shown.map((p) => (
              <li key={p.id} className="flex items-start gap-4 border-b py-3 last:border-0">
                <div className="flex min-w-0 flex-1 flex-col gap-1">
                  <p id={`${id}-${p.id}`} className="line-clamp-2 text-body break-words">
                    {p.caption || "No text"}
                  </p>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-muted-foreground tabular-nums">
                    {p.postedAt &&
                      (p.url ? (
                        <a
                          href={p.url}
                          target="_blank"
                          rel="noreferrer"
                          className="underline underline-offset-4"
                        >
                          {day(p.postedAt)}
                          <span className="sr-only"> on Instagram, opens in a new tab</span>
                        </a>
                      ) : (
                        <span>{day(p.postedAt)}</span>
                      ))}
                    {p.likes !== null && <span>{plural(p.likes, "like")}</span>}
                    {p.comments !== null && <span>{plural(p.comments, "comment")}</span>}
                    {p.example && <Badge variant="accent">Example</Badge>}
                    {!p.used && !onUse && <Badge>Not used</Badge>}
                  </div>
                </div>
                {onUse && (
                  <Switch
                    aria-label="Learn from this post"
                    aria-describedby={`${id}-${p.id}`}
                    checked={p.used}
                    onCheckedChange={(used) => onUse(p.id, used)}
                  />
                )}
              </li>
            ))}
          </ul>
          {!all && ready.posts.length > FEW && (
            <Button
              variant="ghost"
              size="sm"
              className="w-fit"
              onClick={() => setAll(true)}
            >{`Show all ${ready.posts.length} posts`}</Button>
          )}
        </div>
      )}

      {ready && (onExample || ready.example) && (
        <Example example={ready.example} onSave={onExample} />
      )}
    </section>
  );
}

// The caption new posts take their tone from; emptied and saved, there is none.
function Example({
  example,
  onSave,
}: {
  example: string | null;
  onSave?: (example: string | null) => Promise<boolean>;
}) {
  const id = React.useId();
  const [text, setText] = React.useState<string | null>(null); // null: not editing
  const [saving, setSaving] = React.useState(false);
  const [closed, setClosed] = React.useState(false); // focus then goes back to the button
  const close = () => {
    setText(null);
    setClosed(true);
  };
  return (
    <div className="flex flex-col items-start gap-2">
      <h3 id={id} className="text-headline">
        A caption that sounds like you
      </h3>
      {text === null ? (
        <>
          <p className="max-w-prose text-body whitespace-pre-line">
            {example ?? "None yet. Write one, and new posts take their tone from it."}
          </p>
          {onSave && (
            <Button
              variant="secondary"
              size="sm"
              autoFocus={closed}
              onClick={() => setText(example ?? "")}
            >
              {example ? "Edit caption" : "Write a caption"}
            </Button>
          )}
        </>
      ) : (
        <>
          <Textarea
            autoFocus
            rows={3}
            maxLength={1000}
            aria-labelledby={id}
            aria-describedby={`${id}-help`}
            value={text}
            disabled={saving}
            onChange={(e) => setText(e.target.value)}
          />
          <p id={`${id}-help`} className="text-caption text-muted-foreground">
            New posts take their tone from it. Leave it empty for none.
          </p>
          <div className="flex gap-2">
            <Button
              size="sm"
              loading={saving}
              onClick={async () => {
                setSaving(true);
                const ok = await onSave!(text.trim() || null);
                setSaving(false);
                if (ok) close();
              }}
            >
              Save caption
            </Button>
            <Button variant="ghost" size="sm" disabled={saving} onClick={close}>
              Cancel
            </Button>
          </div>
        </>
      )}
    </div>
  );
}

function Fact({ term, children }: { term: string; children: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <dt className="text-caption font-medium text-muted-foreground">{term}</dt>
      <dd className="text-body break-words">{children}</dd>
    </div>
  );
}
