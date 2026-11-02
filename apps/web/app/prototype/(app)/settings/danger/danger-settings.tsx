"use client";

import * as React from "react";
import { addDays } from "date-fns";
import { formatInTimeZone } from "date-fns-tz";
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
import { useToast } from "@/components/ui/toast";
import { SettingsHeader } from "../settings-frame";

// FR-L5: a deleted workspace is kept this many days, then deleted for good.
const GRACE_DAYS = 7;

export function DangerSettings({
  workspaceName,
  brandCount,
  email,
  now,
  timezone,
}: {
  workspaceName: string;
  brandCount: number;
  email: string;
  now: string;
  timezone: string;
}) {
  const { show: toast } = useToast();
  const [confirmOpen, setConfirmOpen] = React.useState(false);
  const [typed, setTyped] = React.useState("");
  const [scheduled, setScheduled] = React.useState(false);
  const deleteButton = React.useRef<HTMLButtonElement>(null);
  const goneOn = formatInTimeZone(addDays(new Date(now), GRACE_DAYS), timezone, "d MMM yyyy");
  const brands = `${brandCount} ${brandCount === 1 ? "brand" : "brands"}`;

  return (
    <>
      <SettingsHeader
        title="Export and delete"
        lead={`Take a copy of everything in ${workspaceName}, or delete it.`}
      />

      {scheduled && (
        <Banner
          variant="danger"
          title={`${workspaceName} will be deleted on ${goneOn}`}
          description="Nothing new goes out until then. Cancel to keep everything as it was."
          action={
            <Button
              variant="secondary"
              size="sm"
              className="w-max"
              onClick={() => {
                setScheduled(false);
                toast({ title: "Deletion cancelled", variant: "success" });
              }}
            >
              Cancel deletion
            </Button>
          }
        />
      )}

      <section
        aria-labelledby="export-title"
        className="flex flex-col items-start gap-3 rounded-2xl border p-5 lg:p-7"
      >
        <h2 id="export-title" className="text-headline">
          Export your data
        </h2>
        <p className="max-w-prose text-body text-muted-foreground">
          {`One file with every brand, profile, post and photo in ${workspaceName}. We'll email you a link to download it.`}
        </p>
        <Button
          variant="secondary"
          onClick={() =>
            toast({
              title: "Export started",
              description: `We'll email ${email} a link when it's ready, usually within an hour.`,
            })
          }
        >
          Export data
        </Button>
      </section>

      {!scheduled && (
        <section
          aria-labelledby="delete-title"
          className="flex flex-col items-start gap-3 rounded-2xl border p-5 lg:p-7"
        >
          <h2 id="delete-title" className="text-headline">
            Delete this workspace
          </h2>
          <p className="max-w-prose text-body text-muted-foreground">
            {`Deletes ${brands}, their posts and photos, and disconnects their social accounts. We wait ${GRACE_DAYS} days before deleting for good, so you can change your mind.`}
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

      <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <AlertDialogContent
          onCloseAutoFocus={(e) => {
            e.preventDefault();
            (deleteButton.current?.isConnected
              ? deleteButton.current
              : document.querySelector<HTMLElement>("main h1")
            )?.focus();
          }}
        >
          <AlertDialogHeader>
            <AlertDialogTitle>{`Delete ${workspaceName}?`}</AlertDialogTitle>
            <AlertDialogDescription>
              {`Everyone loses access straight away and nothing more is posted. After ${GRACE_DAYS} days we can't bring anything back.`}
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
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              disabled={typed.trim() !== workspaceName}
              onClick={() => {
                setScheduled(true);
                toast({
                  title: "Workspace deletion scheduled",
                  description: `You can cancel until ${goneOn}.`,
                });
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
