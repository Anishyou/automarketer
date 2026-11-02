"use client";

import * as React from "react";
import Link from "next/link";
import { formatInTimeZone } from "date-fns-tz";
import { Pencil, Pin, PinOff } from "lucide-react";
import type { BrandLearnings, Learning } from "@/components/insights/types";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { BrandHeader, BrandTitle, type HeaderBrand } from "../brand-header";

type Show = "learnings" | "empty";
const shows: { value: Show; label: string }[] = [
  { value: "learnings", label: "With learnings" },
  { value: "empty", label: "No learnings yet" },
];
const LIMIT = 1500; // FR-I5: the block the AI reads is at most 1,500 characters

export function LearningsScreen({
  brand,
  timezone,
  data,
}: {
  brand: HeaderBrand;
  timezone: string;
  data: BrandLearnings | null;
}) {
  const { show: toast } = useToast();
  const [show, setShow] = React.useState<Show>("learnings");
  const [items, setItems] = React.useState<Learning[]>(data?.current ?? []);
  const [editing, setEditing] = React.useState<string | null>(null);
  const [draft, setDraft] = React.useState("");
  const date = (iso: string, f = "d MMM") => formatInTimeZone(iso, timezone, f);
  const used = items.reduce((s, l) => s + l.text.length, 0);
  const update = (id: string, patch: Partial<Learning>) =>
    setItems((cur) => cur.map((l) => (l.id === id ? { ...l, ...patch } : l)));

  const empty = !data || items.length === 0 || show === "empty";

  return (
    <div className="flex flex-col gap-8">
      <BrandHeader brand={brand} current="learnings" />
      <div className="flex max-w-3xl flex-col gap-6">
        <BrandTitle
          title="Learnings"
          caption={
            !empty &&
            `Updated ${date(data.updatedAt, "EEE d MMM")}. Next update ${date(data.nextUpdate, "EEE d MMM")}.`
          }
        />
        {empty ? (
          <div className="flex flex-col items-start gap-4 rounded-2xl border p-8 lg:p-12">
            <h2 className="text-title">No learnings yet</h2>
            <p className="max-w-prose text-body text-muted-foreground">
              The first ones arrive the Monday after your first week of posts, from what people
              liked and what you turned down.
            </p>
            <Button asChild>
              <Link href={`/prototype/brands/${brand.id}/calendar`}>Open the calendar</Link>
            </Button>
          </div>
        ) : (
          <>
            <p className="text-body text-muted-foreground">
              What we&apos;ve learned from your posts. We use these every time we write a post or
              plan your calendar. Pinned ones stay when the weekly update runs.
            </p>
            <ul aria-label="Current learnings" className="flex flex-col gap-4">
              {items.map((l) => (
                <li key={l.id}>
                  <article
                    aria-labelledby={`${l.id}-text`}
                    className="flex flex-col gap-4 rounded-2xl border p-5 lg:p-6"
                  >
                    <div className="flex flex-wrap items-center gap-2 text-caption text-muted-foreground">
                      {l.pinned && (
                        <Badge variant="accent">
                          <Pin aria-hidden />
                          Pinned
                        </Badge>
                      )}
                      <span>{`Since ${date(l.since)}`}</span>
                    </div>
                    {editing === l.id ? (
                      <form
                        className="flex flex-col gap-3"
                        onSubmit={(e) => {
                          e.preventDefault();
                          update(l.id, { text: draft.trim() });
                          setEditing(null);
                          toast({
                            title: "Learning saved",
                            description: "We use your words from the next post we write.",
                          });
                        }}
                      >
                        <Label htmlFor={`${l.id}-edit`}>Learning</Label>
                        <Textarea
                          id={`${l.id}-edit`}
                          autoFocus
                          rows={3}
                          value={draft}
                          onChange={(e) => setDraft(e.target.value)}
                          onKeyDown={(e) => e.key === "Escape" && setEditing(null)}
                        />
                        <div className="flex gap-2">
                          <Button type="submit" disabled={draft.trim() === ""}>
                            Save changes
                          </Button>
                          <Button
                            type="button"
                            variant="secondary"
                            onClick={() => setEditing(null)}
                          >
                            Cancel
                          </Button>
                        </div>
                      </form>
                    ) : (
                      <h2 id={`${l.id}-text`} className="text-headline text-pretty">
                        {l.text}
                      </h2>
                    )}
                    <div className="flex flex-col gap-3 rounded-xl bg-card p-3">
                      <p className="text-caption font-semibold text-muted-foreground">Evidence</p>
                      <p className="text-body">{l.evidence.summary}</p>
                      {l.evidence.posts.length > 0 && (
                        <ul aria-label="Posts behind this" className="flex flex-wrap gap-3">
                          {l.evidence.posts.map((p) => (
                            <li key={p.src} className="flex w-20 flex-col gap-1">
                              <span className="aspect-[4/5] overflow-hidden rounded-lg bg-muted">
                                {/* eslint-disable-next-line @next/next/no-img-element -- a local fixture image */}
                                <img src={p.src} alt={p.alt} className="size-full object-cover" />
                              </span>
                              <span className="text-caption font-semibold tabular-nums">
                                {p.metric}
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                    {editing !== l.id && (
                      <div className="flex gap-2">
                        <Button
                          variant="secondary"
                          size="sm"
                          aria-describedby={`${l.id}-text`}
                          onClick={() => {
                            update(l.id, { pinned: !l.pinned });
                            toast({
                              title: l.pinned ? "Unpinned" : "Pinned",
                              description: l.pinned
                                ? "The weekly update can change or drop it."
                                : "It stays when the weekly update runs.",
                            });
                          }}
                        >
                          {l.pinned ? <PinOff aria-hidden /> : <Pin aria-hidden />}
                          {l.pinned ? "Unpin" : "Pin"}
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          aria-describedby={`${l.id}-text`}
                          onClick={() => {
                            setDraft(l.text);
                            setEditing(l.id);
                          }}
                        >
                          <Pencil aria-hidden />
                          Edit
                        </Button>
                      </div>
                    )}
                  </article>
                </li>
              ))}
            </ul>
            <p className="text-caption text-muted-foreground tabular-nums">
              {`${used.toLocaleString("en-GB")} of ${LIMIT.toLocaleString("en-GB")} characters used`}
            </p>

            <section aria-labelledby="history" className="flex flex-col gap-2">
              <h2 id="history" className="text-headline">
                Earlier learnings
              </h2>
              {data.history.length === 0 ? (
                <p className="text-body text-muted-foreground">
                  None yet. Learnings that are replaced or removed show here.
                </p>
              ) : (
                <ol>
                  {data.history.map((h) => (
                    <li key={h.id} className="flex flex-col gap-1 border-t py-4 first:border-t-0">
                      <p className="text-body font-medium">{h.text}</p>
                      <p className="text-caption text-muted-foreground tabular-nums">
                        {`${date(h.from)} to ${date(h.to)}`}
                      </p>
                      <p className="text-caption text-muted-foreground">{h.why}</p>
                    </li>
                  ))}
                </ol>
              )}
            </section>
          </>
        )}
      </div>
      <PrototypeStates hint="See the learnings, or the page before the first weekly update.">
        <PrototypeShow value={show} options={shows} onChange={setShow} />
      </PrototypeStates>
    </div>
  );
}
