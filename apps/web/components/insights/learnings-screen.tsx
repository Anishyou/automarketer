"use client";

import * as React from "react";
import Link from "next/link";
import { formatInTimeZone } from "date-fns-tz";
import { Pencil, Pin, PinOff, Trash2 } from "lucide-react";
import type { BrandLearnings, Learning } from "@/components/insights/types";
import { useReturnFocus } from "@/components/brand/return-focus";
import { BrandHeader, BrandTitle, type HeaderBrand } from "@/components/brand/brand-header";
import { focusHeading, TryAgainBanner } from "@/components/post/post-detail";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";

const LIMIT = 1500; // FR-I5: the block the AI reads is at most 1,500 characters
const TEXT_MAX = 300; // of one learning

// What a brand's posts taught (FR-I5). `onChange` and `onRemove` answer whether it worked; the
// caller shows why not and gives the changed data.
export function LearningsScreen({
  basePath,
  brand,
  timezone,
  data,
  canEdit,
  onChange,
  onRemove,
  onReload,
}: {
  basePath: string;
  brand: HeaderBrand;
  timezone: string;
  data: BrandLearnings | null; // null: still loading
  canEdit: boolean;
  onChange: (id: string, patch: { text?: string; pinned?: boolean }) => Promise<boolean>;
  onRemove: (id: string) => Promise<boolean>;
  onReload?: () => Promise<boolean>; // they couldn't be read
}) {
  const { show: toast } = useToast();
  const [busy, setBusy] = React.useState<string | null>(null);
  const [removing, setRemoving] = React.useState<Learning | null>(null);
  const [editing, setEditing] = React.useState<string | null>(null);
  const [draft, setDraft] = React.useState("");
  const date = (iso: string, f = "d MMM") => formatInTimeZone(iso, timezone, f);
  const items = data?.current ?? [];
  const used = items.reduce((s, l) => s + l.text.length, 0);
  // One change at a time. The buttons stay enabled, so they keep the focus meanwhile.
  const running = React.useRef(false);
  const run = async (id: string, action: () => Promise<boolean>) => {
    if (running.current) return false;
    running.current = true;
    setBusy(id);
    const ok = await action();
    running.current = false;
    setBusy(null);
    return ok;
  };
  const removeFocus = useReturnFocus();
  // The form is gone after an edit, so its Edit button gets the focus back.
  const edited = React.useRef<string | null>(null);
  const stopEditing = (id: string) => {
    edited.current = id;
    setEditing(null);
  };
  React.useEffect(() => {
    if (editing === null && edited.current !== null) {
      document.getElementById(`${edited.current}-edit-button`)?.focus();
      edited.current = null;
    }
  }, [editing]);
  const save = async (l: Learning) => {
    // A learning is one line, but Enter and a paste can put breaks in the field.
    const text = draft.trim().replace(/\s+/g, " ");
    if (!(await run(l.id, () => onChange(l.id, { text })))) return;
    stopEditing(l.id);
    toast({
      title: "Learning saved",
      description: "We use your words from the next post we write.",
    });
  };
  const pin = async (l: Learning) => {
    if (!(await run(l.id, () => onChange(l.id, { pinned: !l.pinned })))) return;
    toast({
      title: l.pinned ? "Unpinned" : "Pinned",
      description: l.pinned
        ? "The weekly update can change or drop it."
        : "It stays when the weekly update runs.",
    });
  };
  const remove = async (l: Learning) => {
    if (!(await run(l.id, () => onRemove(l.id)))) return;
    toast({ title: "Learning removed", description: "We stop using it from the next post." });
    focusHeading();
  };

  // Nothing now and nothing before: the weekly update hasn't found anything yet.
  const empty = data !== null && items.length === 0 && data.history.length === 0;

  return (
    <div className="flex flex-col gap-8">
      <BrandHeader basePath={basePath} brand={brand} current="learnings" />
      <div className="flex max-w-3xl flex-col gap-6">
        <BrandTitle
          title="Learnings"
          caption={
            data &&
            !empty &&
            `${data.updatedAt ? `Updated ${date(data.updatedAt, "EEE d MMM")}. ` : ""}Next update ${date(data.nextUpdate, "EEE d MMM")}.`
          }
        />
        {onReload ? (
          <TryAgainBanner
            title="Couldn't load the learnings"
            description="Check your connection and try again."
            onRetry={onReload}
            onRecovered={() => focusHeading()}
          />
        ) : !data ? (
          <div aria-busy="true" className="flex flex-col gap-4">
            <span className="sr-only">Loading</span>
            <Skeleton className="h-48 rounded-2xl" />
            <Skeleton className="h-48 rounded-2xl" />
          </div>
        ) : empty ? (
          <div className="flex flex-col items-start gap-4 rounded-2xl border p-8 lg:p-12">
            <h2 className="text-title">No learnings yet</h2>
            <p className="max-w-prose text-body text-muted-foreground">
              The first ones arrive the Monday after your first week of posts, from what people
              liked and what you turned down.
            </p>
            <Button asChild>
              <Link href={`${basePath}/brands/${brand.id}/calendar`}>Open the calendar</Link>
            </Button>
          </div>
        ) : (
          <>
            <p className="text-body text-muted-foreground">
              What we&apos;ve learned from your posts. We use these every time we write a post or
              plan your calendar. Pinned ones stay when the weekly update runs.
            </p>
            {items.length === 0 && <p className="text-body">No learnings at the moment.</p>}
            <ul
              hidden={items.length === 0}
              aria-label="Current learnings"
              className="flex flex-col gap-4"
            >
              {items.map((l) => (
                <li key={l.id}>
                  <article
                    aria-label={l.text}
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
                          void save(l);
                        }}
                      >
                        <Label htmlFor={`${l.id}-edit`}>Learning</Label>
                        <Textarea
                          id={`${l.id}-edit`}
                          autoFocus
                          rows={3}
                          maxLength={TEXT_MAX}
                          value={draft}
                          onChange={(e) => setDraft(e.target.value)}
                          onKeyDown={(e) => e.key === "Escape" && stopEditing(l.id)}
                        />
                        <div className="flex gap-2">
                          <Button
                            type="submit"
                            disabled={draft.trim() === ""}
                            loading={busy === l.id}
                          >
                            Save changes
                          </Button>
                          <Button
                            type="button"
                            variant="secondary"
                            onClick={() => stopEditing(l.id)}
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
                          {l.evidence.posts.map((p, i) => (
                            <li key={i} className="flex w-20 flex-col gap-1">
                              {p.src !== null && (
                                <span className="aspect-[4/5] overflow-hidden rounded-lg bg-muted">
                                  {/* eslint-disable-next-line @next/next/no-img-element -- a signed storage URL */}
                                  <img src={p.src} alt={p.alt} className="size-full object-cover" />
                                </span>
                              )}
                              {p.metric !== null && (
                                <span className="text-caption font-semibold tabular-nums">
                                  {p.metric}
                                </span>
                              )}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                    {canEdit && editing !== l.id && (
                      <div className="flex flex-wrap gap-2">
                        <Button
                          variant="secondary"
                          size="sm"
                          aria-describedby={`${l.id}-text`}
                          onClick={() => void pin(l)}
                        >
                          {l.pinned ? <PinOff aria-hidden /> : <Pin aria-hidden />}
                          {l.pinned ? "Unpin" : "Pin"}
                        </Button>
                        <Button
                          id={`${l.id}-edit-button`}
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
                        <Button
                          variant="ghost"
                          size="sm"
                          aria-describedby={`${l.id}-text`}
                          onClick={() => {
                            removeFocus.remember();
                            setRemoving(l);
                          }}
                        >
                          <Trash2 aria-hidden />
                          Remove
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
      <AlertDialog open={removing !== null} onOpenChange={(o) => !o && setRemoving(null)}>
        {removing && (
          <AlertDialogContent onCloseAutoFocus={removeFocus.onCloseAutoFocus}>
            <AlertDialogHeader>
              <AlertDialogTitle>Remove this learning?</AlertDialogTitle>
              <AlertDialogDescription>
                {`“${removing.text}” moves to Earlier learnings, and we stop using it.`}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Keep learning</AlertDialogCancel>
              <AlertDialogAction variant="destructive" onClick={() => void remove(removing)}>
                Remove learning
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        )}
      </AlertDialog>
    </div>
  );
}
