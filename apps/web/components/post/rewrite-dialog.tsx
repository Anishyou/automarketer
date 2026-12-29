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
import type { RejectFailure } from "./reject-dialog";

// Ask for changes (FR-E8): the post is written again with these notes. `onAsk` answers null when
// the dialog is done (it closes), or the Banner to show with the notes kept.
export function RewriteDialog({
  open,
  onOpenChange,
  onAsk,
  sending,
  onCloseAutoFocus,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onAsk: (feedback: string) => Promise<RejectFailure | null>;
  sending: boolean;
  onCloseAutoFocus: (e: Event) => void;
}) {
  const id = React.useId();
  const [text, setText] = React.useState("");
  const [error, setError] = React.useState(false);
  const [failure, setFailure] = React.useState<RejectFailure | null>(null);
  const box = React.useRef<HTMLTextAreaElement>(null);

  React.useEffect(() => {
    if (!open) return;
    setText("");
    setError(false);
    setFailure(null);
  }, [open]);

  const submit = async () => {
    setError(!text.trim());
    if (!text.trim()) return box.current?.focus();
    setFailure(null);
    setFailure(await onAsk(text));
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent onCloseAutoFocus={onCloseAutoFocus}>
        <DialogHeader>
          <DialogTitle>Ask for changes</DialogTitle>
          <DialogDescription>
            We&apos;ll write the post again with your notes and keep its photos.
          </DialogDescription>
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
            <Label htmlFor={`${id}-text`}>What should change?</Label>
            <Textarea
              ref={box}
              id={`${id}-text`}
              rows={4}
              maxLength={1000}
              placeholder="Shorter, and mention the counter seats"
              value={text}
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? `${id}-error` : undefined}
              onChange={(e) => setText(e.target.value)}
            />
            {error && (
              <FieldError>
                <span id={`${id}-error`}>Tell us what to change.</span>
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
            <Button type="submit" loading={sending}>
              Write it again
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
