"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { Download } from "lucide-react";
import { SettingsHeader } from "@/components/settings/section";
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
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { DataExport } from "./types";

// FR-L5: a deleted workspace is kept this many days, then deleted for good.
export const GRACE_DAYS = 7;

export const deletionDay = (at: string, timezone: string) =>
  formatInTimeZone(at, timezone, "d MMM yyyy");

const focusTitle = () => document.querySelector<HTMLElement>("main h1")?.focus();

// Shown on every page while a workspace waits to be deleted; only its owner still gets in.
export function DeletionBanner({
  workspaceName,
  deleteAfter,
  timezone,
  onCancel,
}: {
  workspaceName: string;
  deleteAfter: string;
  timezone: string;
  onCancel: () => Promise<void>;
}) {
  const [cancelling, setCancelling] = React.useState(false);
  const pressed = React.useRef(false);
  // Its button goes with it once the deletion is cancelled, so the focus moves to the title.
  React.useEffect(
    () => () => {
      if (pressed.current) focusTitle();
    },
    [],
  );
  return (
    <Banner
      variant="danger"
      title={`${workspaceName} will be deleted on ${deletionDay(deleteAfter, timezone)}`}
      description="Nothing goes out and nothing can be changed until then. Cancel to carry on where you left off."
      action={
        <Button
          variant="secondary"
          size="sm"
          className="w-max"
          loading={cancelling}
          onClick={async () => {
            pressed.current = true;
            setCancelling(true);
            await onCancel();
            setCancelling(false);
          }}
        >
          Cancel deletion
        </Button>
      }
    />
  );
}

function ExportStatus({ file, timezone }: { file: DataExport; timezone: string }) {
  if (file.status === "preparing")
    return "We're preparing your file. You can leave this page; we'll email you when it's ready.";
  if (file.status === "failed") return "We couldn't prepare your file. Try again.";
  const until = file.expiresAt && formatInTimeZone(file.expiresAt, timezone, "d MMM, HH:mm");
  return (
    <>
      <a
        href={file.url!}
        className="mr-3 inline-flex min-h-11 items-center gap-1 font-semibold text-link underline-offset-4 hover:underline lg:min-h-0"
      >
        <Download className="size-4" aria-hidden />
        Download your data
      </a>
      {until && <span className="text-muted-foreground">{`Ready until ${until}`}</span>}
    </>
  );
}

// Export and delete (FR-L5), for the workspace's owner.
export function DataSettings({
  workspaceName,
  brandCount,
  exported,
  timezone,
  deleting,
  onExport,
  onDelete,
}: {
  workspaceName: string;
  brandCount: number | null; // null: not known yet
  exported: DataExport | null;
  timezone: string;
  deleting: boolean; // its deletion is planned already
  onExport: () => Promise<void>;
  onDelete: (typedName: string) => Promise<boolean>; // false keeps the dialog open
}) {
  const [confirmOpen, setConfirmOpen] = React.useState(false);
  const [typed, setTyped] = React.useState("");
  const [busy, setBusy] = React.useState<"export" | "delete" | null>(null);
  const deleteButton = React.useRef<HTMLButtonElement>(null);
  const brands =
    brandCount === null ? "every brand" : `${brandCount} ${brandCount === 1 ? "brand" : "brands"}`;

  return (
    <>
      <SettingsHeader
        title="Export and delete"
        lead={`Take a copy of everything in ${workspaceName}, or delete it.`}
      />

      <section
        aria-labelledby="export-title"
        className="flex flex-col items-start gap-3 rounded-2xl border p-5 lg:p-7"
      >
        <h2 id="export-title" className="text-headline">
          Export your data
        </h2>
        <p className="max-w-prose text-body text-muted-foreground">
          {`One file with every brand, profile, post and result in ${workspaceName}, and a link to download each photo and video. We'll email you when it's ready. The file and its links work for 7 days.`}
        </p>
        <p role="status" className="text-body empty:hidden">
          {exported && <ExportStatus file={exported} timezone={timezone} />}
        </p>
        <Button
          variant="secondary"
          loading={busy === "export"}
          disabled={busy !== null || exported?.status === "preparing"}
          onClick={async () => {
            setBusy("export");
            await onExport();
            setBusy(null);
          }}
        >
          {exported?.status === "ready" ? "Export again" : "Export data"}
        </Button>
      </section>

      {!deleting && (
        <section
          aria-labelledby="delete-title"
          className="flex flex-col items-start gap-3 rounded-2xl border p-5 lg:p-7"
        >
          <h2 id="delete-title" className="text-headline">
            Delete this workspace
          </h2>
          <p className="max-w-prose text-body text-muted-foreground">
            {`Deletes ${brands}, their posts and photos, and disconnects their social accounts. Posts already published stay on your social pages, but their short links stop working. We wait ${GRACE_DAYS} days before deleting for good, so you can change your mind.`}
          </p>
          <Button
            ref={deleteButton}
            variant="destructive"
            onClick={() => {
              setTyped("");
              setConfirmOpen(true);
            }}
          >
            Delete workspace
          </Button>
        </section>
      )}

      <AlertDialog open={confirmOpen} onOpenChange={(open) => busy || setConfirmOpen(open)}>
        <AlertDialogContent
          onCloseAutoFocus={(e) => {
            e.preventDefault();
            if (deleteButton.current?.isConnected) deleteButton.current.focus();
            else focusTitle();
          }}
        >
          <AlertDialogHeader>
            <AlertDialogTitle>{`Delete ${workspaceName}?`}</AlertDialogTitle>
            <AlertDialogDescription>
              {`Everyone but you loses access straight away and nothing more is posted. After ${GRACE_DAYS} days we can't bring anything back. If you're in no other workspace, your sign-in is deleted too, and the same goes for everyone else here.`}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <Field className="max-w-none">
            <Label htmlFor="confirm-name">{`Type ${workspaceName} to confirm`}</Label>
            <Input
              id="confirm-name"
              autoComplete="off"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
            />
          </Field>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={busy !== null}>Cancel</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              disabled={typed.trim() !== workspaceName.trim() || busy !== null}
              onClick={async (e) => {
                e.preventDefault(); // it closes once the server agreed
                setBusy("delete");
                const done = await onDelete(typed.trim());
                setBusy(null);
                if (done) setConfirmOpen(false);
              }}
            >
              Delete workspace
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
