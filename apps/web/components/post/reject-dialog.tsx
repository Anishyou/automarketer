"use client";

import * as React from "react";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { FieldError } from "@/components/ui/field";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { RejectReason } from "./types";

const REASONS: { value: RejectReason; label: string }[] = [
  { value: "off_brand", label: "Off brand" },
  { value: "wrong_facts", label: "Wrong facts" },
  { value: "bad_image", label: "Bad image" },
  { value: "tone", label: "Wrong tone" },
  { value: "other", label: "Other" },
];

export type RejectFailure = { title: string; description?: string };

// Reject with reasons (FR-G3). `onReject` answers null when the dialog is done (it closes),
// or the Banner to show with the values kept.
export function RejectDialog({
  open,
  onOpenChange,
  onReject,
  sending,
  onCloseAutoFocus,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onReject: (reasons: RejectReason[], note: string | null) => Promise<RejectFailure | null>;
  sending: boolean;
  onCloseAutoFocus: (e: Event) => void;
}) {
  const id = React.useId();
  const [reasons, setReasons] = React.useState<RejectReason[]>([]);
  const [note, setNote] = React.useState("");
  const [errors, setErrors] = React.useState<{ reasons?: string; note?: string }>({});
  const [failure, setFailure] = React.useState<RejectFailure | null>(null);
  const chips = React.useRef<HTMLDivElement>(null);
  const noteBox = React.useRef<HTMLTextAreaElement>(null);
  const first = () => chips.current?.querySelector<HTMLElement>("button");

  React.useEffect(() => {
    if (!open) return;
    setReasons([]);
    setNote("");
    setErrors({});
    setFailure(null);
  }, [open]);

  const submit = async () => {
    if (reasons.length === 0) {
      setErrors({ reasons: "Pick at least one reason." });
      return first()?.focus();
    }
    if (reasons.includes("other") && note.trim() === "") {
      setErrors({ note: "Tell us what to change." });
      return noteBox.current?.focus();
    }
    setErrors({});
    setFailure(null);
    // Chips keep the order they are listed in.
    const picked = REASONS.map((r) => r.value).filter((r) => reasons.includes(r));
    setFailure(await onReject(picked, note.trim() === "" ? null : note));
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        onOpenAutoFocus={(e) => {
          e.preventDefault();
          first()?.focus();
        }}
        onCloseAutoFocus={onCloseAutoFocus}
      >
        <DialogHeader>
          <DialogTitle>Reject this post</DialogTitle>
          <DialogDescription>We&apos;ll write a new version for this slot.</DialogDescription>
        </DialogHeader>
        <form
          className="flex flex-col gap-4"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
        >
          <div className="flex flex-col gap-2">
            <p id={`${id}-reasons`} className="text-caption font-medium">
              What&apos;s wrong?
            </p>
            <ToggleGroup
              ref={chips}
              type="multiple"
              value={reasons}
              onValueChange={(v) => setReasons(v as RejectReason[])}
              aria-labelledby={`${id}-reasons`}
              aria-describedby={errors.reasons ? `${id}-reasons-error` : undefined}
              className="flex-wrap"
            >
              {REASONS.map((r) => (
                <ToggleGroupItem key={r.value} value={r.value}>
                  {r.label}
                </ToggleGroupItem>
              ))}
            </ToggleGroup>
            {errors.reasons && (
              <FieldError>
                <span id={`${id}-reasons-error`}>{errors.reasons}</span>
              </FieldError>
            )}
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor={`${id}-note`}>What should change?</Label>
            <Textarea
              ref={noteBox}
              id={`${id}-note`}
              rows={3}
              maxLength={1000}
              value={note}
              aria-invalid={errors.note ? true : undefined}
              aria-describedby={errors.note ? `${id}-note-error` : undefined}
              onChange={(e) => setNote(e.target.value)}
            />
            {errors.note && (
              <FieldError>
                <span id={`${id}-note-error`}>{errors.note}</span>
              </FieldError>
            )}
          </div>
          {failure && (
            <Banner variant="danger" title={failure.title} description={failure.description} />
          )}
          <DialogFooter>
            <Button type="button" variant="secondary" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="destructive" loading={sending}>
              Reject post
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
