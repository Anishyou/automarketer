"use client";

import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { Alternative, Answer } from "./types";

const copy = {
  caption: {
    ask: "Write 3 other captions",
    again: "Write 3 more",
    list: "Other captions",
    none: "Couldn't write others.",
  },
  image: {
    ask: "Show 3 other photos",
    again: "Show more",
    list: "Other photos",
    none: "There are no other photos to show. Add some in Assets.",
  },
};

// Three other captions or photos for the open edit form (FR-E6). Using one only fills the form;
// nothing changes until it is saved.
export function Alternatives({
  kind,
  ask,
  inForm,
  onUse,
  photos = {},
}: {
  kind: "caption" | "image";
  ask: () => Promise<Answer<Alternative[]>>;
  inForm: (a: Alternative) => boolean;
  onUse: (a: Alternative) => void;
  photos?: Record<string, string | null>;
}) {
  const [items, setItems] = React.useState<Alternative[]>([]);
  const [asking, setAsking] = React.useState(false);
  const [note, setNote] = React.useState("");
  const words = copy[kind];

  const load = async () => {
    setAsking(true);
    setNote("");
    const r = await ask();
    setAsking(false);
    if (!r.ok)
      return setNote(
        r.code === "quota_exceeded" || r.code === "post_not_in_review"
          ? (r.message ?? "")
          : `Couldn't ${kind === "caption" ? "write" : "find"} others. Try again.`,
      );
    if (r.value.length === 0) return setNote(words.none);
    setItems(r.value);
    setNote(`${r.value.length} others are ready.`);
  };

  return (
    <div className="flex flex-col gap-2">
      <Button
        type="button"
        variant="secondary"
        size="sm"
        className="w-fit"
        loading={asking}
        onClick={() => void load()}
      >
        {items.length ? words.again : words.ask}
      </Button>
      <p role="status" className="text-caption text-muted-foreground empty:hidden">
        {note}
      </p>
      {items.length > 0 && (
        <ul
          aria-label={words.list}
          className={kind === "caption" ? "flex flex-col gap-2" : "grid grid-cols-3 gap-2"}
        >
          {items.map((a, i) => {
            const src = a.assetId ? photos[a.assetId] : null;
            const what = kind === "caption" ? "caption" : "photo";
            return (
              <li key={a.id} className="flex flex-col gap-2 rounded-xl border p-3">
                {kind === "caption" ? (
                  <p className="text-body whitespace-pre-line">{a.text}</p>
                ) : (
                  <span className="relative aspect-square overflow-hidden rounded-lg bg-muted">
                    {src && (
                      // eslint-disable-next-line @next/next/no-img-element -- a signed URL or a fixture
                      <img src={src} alt={a.altText} className="size-full object-cover" />
                    )}
                    {a.ai && (
                      <Badge className="absolute top-1 left-1 border bg-popover text-popover-foreground">
                        AI image
                      </Badge>
                    )}
                  </span>
                )}
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  className="w-fit"
                  aria-pressed={inForm(a)}
                  aria-label={`Use ${what} ${i + 1}`}
                  onClick={() => onUse(a)}
                >
                  {inForm(a) ? "In use" : "Use this"}
                </Button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
