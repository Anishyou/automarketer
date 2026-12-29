"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { Copy } from "lucide-react";
import { Rows, SettingsHeader } from "@/components/settings/section";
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
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Field, FieldDescription, FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useToast } from "@/components/ui/toast";

export type ClientLink = {
  id: string;
  name: string;
  url: string;
  expiresAt: string;
  lastOpenedAt: string | null;
};

export const CLIENT_LINKS_LEAD =
  "Let a client approve and comment on a brand's posts without an account.";
const lifetimes = [7, 30, 90];

// Client review links for one brand (FR-G5): the list with Copy link, Create link and Remove.
// `onCreate` answers the new link, or null when it failed; `onRemove` whether it worked. The
// caller shows why a call failed and gives the changed list.
export function ClientLinksSettings({
  brandName,
  links,
  timezone,
  now,
  onCreate,
  onRemove,
}: {
  brandName: string;
  links: ClientLink[];
  timezone: string;
  now: string;
  onCreate: (name: string, days: number) => Promise<ClientLink | null>;
  onRemove: (link: ClientLink) => Promise<boolean>;
}) {
  const { show: toast } = useToast();
  const [open, setOpen] = React.useState(false);
  const [name, setName] = React.useState("");
  const [days, setDays] = React.useState("30");
  const [nameError, setNameError] = React.useState(false);
  const [creating, setCreating] = React.useState(false);
  const [removing, setRemoving] = React.useState<ClientLink | null>(null);
  const createButton = React.useRef<HTMLButtonElement>(null);
  const when = (at: string) => formatInTimeZone(at, timezone, "d MMM yyyy, HH:mm");

  const copy = async (link: ClientLink) => {
    try {
      await navigator.clipboard.writeText(link.url);
      toast({ title: "Link copied", description: `Send it to ${link.name}.` });
    } catch {
      toast({ variant: "error", title: "Couldn't copy the link", description: link.url });
    }
  };
  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return setNameError(true);
    setCreating(true);
    const made = await onCreate(name.trim(), Number(days));
    setCreating(false);
    if (!made) return; // the dialog keeps what was typed
    setOpen(false);
    toast({ title: "Link created", description: `Copy it and send it to ${made.name}.` });
  };
  const start = () => {
    setName("");
    setDays("30");
    setNameError(false);
    setOpen(true);
  };
  const button = (
    <Button ref={createButton} className="w-full sm:w-auto" onClick={start}>
      Create link
    </Button>
  );

  return (
    <>
      <SettingsHeader
        title="Client links"
        lead={`${CLIENT_LINKS_LEAD} These are for ${brandName}.`}
        action={links.length > 0 && button}
      />
      {links.length === 0 ? (
        <div className="flex flex-col items-start gap-4 rounded-2xl border p-8">
          <p className="text-body">No client links yet.</p>
          {button}
        </div>
      ) : (
        <Rows label="Client links">
          {links.map((l) => {
            const expired = l.expiresAt <= now;
            return (
              <li key={l.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
                <div className="flex min-w-0 flex-1 flex-col gap-1">
                  <span className="flex items-center gap-2">
                    <span className="truncate text-body font-medium">{l.name}</span>
                    {expired && <Badge variant="warning">Expired</Badge>}
                  </span>
                  <span className="text-caption text-muted-foreground">
                    {expired
                      ? `Stopped working ${when(l.expiresAt)}. `
                      : `Works until ${when(l.expiresAt)}. `}
                    {l.lastOpenedAt ? `Last opened ${when(l.lastOpenedAt)}.` : "Never opened."}
                  </span>
                </div>
                <div className="flex gap-2">
                  {!expired && (
                    <Button
                      variant="secondary"
                      size="sm"
                      aria-label={`Copy the link for ${l.name}`}
                      onClick={() => void copy(l)}
                    >
                      <Copy aria-hidden />
                      Copy link
                    </Button>
                  )}
                  <Button
                    variant="destructive"
                    size="sm"
                    aria-label={`Remove the link for ${l.name}`}
                    onClick={() => setRemoving(l)}
                  >
                    Remove
                  </Button>
                </div>
              </li>
            );
          })}
        </Rows>
      )}

      <Dialog open={open} onOpenChange={(o) => !creating && setOpen(o)}>
        <DialogContent aria-describedby={undefined}>
          <DialogHeader>
            <DialogTitle>Create a client link</DialogTitle>
          </DialogHeader>
          <form noValidate className="flex flex-col gap-6" onSubmit={(e) => void create(e)}>
            <Field data-invalid={nameError || undefined}>
              <Label htmlFor="client-name">Who is it for?</Label>
              <Input
                id="client-name"
                value={name}
                maxLength={80}
                aria-invalid={nameError || undefined}
                aria-describedby={nameError ? "client-name-error" : "client-name-help"}
                onChange={(e) => {
                  setName(e.target.value);
                  setNameError(false);
                }}
              />
              {nameError ? (
                <FieldError id="client-name-error">Enter a name.</FieldError>
              ) : (
                <FieldDescription id="client-name-help">
                  Their approvals and comments show this name.
                </FieldDescription>
              )}
            </Field>
            <Field>
              <Label htmlFor="client-days">Works for</Label>
              <Select value={days} onValueChange={setDays}>
                <SelectTrigger id="client-days">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {lifetimes.map((d) => (
                    <SelectItem key={d} value={String(d)}>
                      {`${d} days`}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <FieldDescription>
                Anyone who has the link can approve posts, so send it only to them.
              </FieldDescription>
            </Field>
            <DialogFooter>
              <DialogClose asChild>
                <Button type="button" variant="secondary" disabled={creating}>
                  Cancel
                </Button>
              </DialogClose>
              <Button type="submit" loading={creating}>
                Create link
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <AlertDialog open={removing !== null} onOpenChange={(o) => !o && setRemoving(null)}>
        {removing && (
          <AlertDialogContent
            onCloseAutoFocus={(e) => {
              e.preventDefault();
              createButton.current?.focus();
            }}
          >
            <AlertDialogHeader>
              <AlertDialogTitle>{`Remove the link for ${removing.name}?`}</AlertDialogTitle>
              <AlertDialogDescription>
                It stops working straight away. Their comments stay.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Keep link</AlertDialogCancel>
              <AlertDialogAction
                variant="destructive"
                onClick={() =>
                  void onRemove(removing).then((ok) => ok && toast({ title: "Link removed" }))
                }
              >
                Remove link
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        )}
      </AlertDialog>
    </>
  );
}
