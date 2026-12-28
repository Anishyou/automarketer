"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { Check, Copy } from "lucide-react";
import { Rows, SettingsHeader } from "@/components/settings/section";
import { roleLabel, roles, type ApiKey, type Role } from "@/components/settings/types";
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
import { Banner } from "@/components/ui/banner";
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

type Step = "name" | "secret" | null;

export const API_KEYS_LEAD =
  "Let your own tools and scripts plan, read and approve posts. Each key acts with the role you give it.";

const assignable = roles.filter((r) => r.value !== "owner");

// API keys (FR-A4): the list, Create key (its secret shown this once) and Revoke. `onCreate`
// answers the new key's id and secret, or null when it failed; `onRevoke` whether it worked. The
// caller shows why a call failed and gives the changed list.
export function ApiKeysSettings({
  keys,
  timezone,
  workspaceName,
  created,
  onCreate,
  onRevoke,
}: {
  keys: ApiKey[];
  timezone: string;
  workspaceName?: string; // whose keys these are, for someone in several workspaces
  created?: { id: string; secret: string }; // opens on the moment right after a key is created
  onCreate: (name: string, role: Role) => Promise<{ id: string; secret: string } | null>;
  onRevoke: (key: ApiKey) => Promise<boolean>;
}) {
  const { show: toast } = useToast();
  const [step, setStep] = React.useState<Step>(created ? "secret" : null);
  const [name, setName] = React.useState("");
  const [role, setRole] = React.useState<Role>("editor");
  const [nameError, setNameError] = React.useState(false);
  const [creating, setCreating] = React.useState(false);
  const [copied, setCopied] = React.useState(false);
  const [secret, setSecret] = React.useState(created?.secret ?? "");
  const [newId, setNewId] = React.useState(created?.id ?? null);
  const [revoking, setRevoking] = React.useState<ApiKey | null>(null);
  const createButton = React.useRef<HTMLButtonElement>(null);

  const day = (at: string) => formatInTimeZone(at, timezone, "d MMM yyyy");
  const time = (at: string) => formatInTimeZone(at, timezone, "d MMM yyyy, HH:mm");

  const openCreate = () => {
    setName("");
    setRole("editor");
    setNameError(false);
    setStep("name");
  };
  const create = async (keyName: string) => {
    setCreating(true);
    const made = await onCreate(keyName, role);
    setCreating(false);
    if (!made) return; // the dialog keeps what was typed
    setSecret(made.secret);
    setNewId(made.id);
    setCopied(false);
    setStep("secret");
  };
  // The secret leaves the page with the dialog. A key being created can't be dismissed: its
  // secret would be lost.
  const close = () => {
    if (creating) return;
    setStep(null);
    setSecret("");
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(secret);
    } catch {
      toast({
        variant: "error",
        title: "Couldn't copy the key",
        description: "Select it and copy it yourself.",
      });
      return;
    }
    setCopied(true);
    toast({ title: "Key copied" });
  };
  const revoke = async (key: ApiKey) => {
    if (await onRevoke(key)) toast({ title: `${key.name} revoked` });
  };

  return (
    <>
      <SettingsHeader
        title="API keys"
        lead={workspaceName ? `${API_KEYS_LEAD} These are ${workspaceName}'s keys.` : API_KEYS_LEAD}
        action={
          keys.length > 0 && (
            <Button ref={createButton} className="w-full lg:w-auto" onClick={openCreate}>
              Create key
            </Button>
          )
        }
      />

      {keys.length === 0 ? (
        <div className="flex flex-col items-start gap-4 rounded-2xl border p-8">
          <p className="text-body">No API keys yet.</p>
          <Button ref={createButton} onClick={openCreate}>
            Create key
          </Button>
        </div>
      ) : (
        <Rows label="API keys">
          {keys.map((k) => (
            <li key={k.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
              <div className="flex min-w-0 flex-1 flex-col gap-1">
                <span className="flex items-center gap-2">
                  <span className="truncate text-body font-medium">{k.name}</span>
                  {k.id === newId && <Badge variant="accent">New</Badge>}
                </span>
                <span className="font-mono text-caption break-all text-muted-foreground">
                  {`${k.prefix}${"•".repeat(8)}`}
                </span>
                <span className="text-caption text-muted-foreground">
                  {`${roleLabel(k.role)} access. Created ${day(k.createdAt)} by ${k.createdBy}. `}
                  {k.lastUsedAt ? `Last used ${time(k.lastUsedAt)}.` : "Never used."}
                </span>
              </div>
              <Button
                variant="destructive"
                size="sm"
                className="self-start sm:self-center"
                aria-label={`Revoke ${k.name}`}
                onClick={() => setRevoking(k)}
              >
                Revoke
              </Button>
            </li>
          ))}
        </Rows>
      )}

      <Dialog open={step !== null} onOpenChange={(o) => !o && close()}>
        <DialogContent
          aria-describedby={undefined}
          onCloseAutoFocus={(e) => {
            e.preventDefault();
            createButton.current?.focus();
          }}
          // The secret must not vanish on a stray click outside or Escape.
          onInteractOutside={(e) => step === "secret" && e.preventDefault()}
          onEscapeKeyDown={(e) => step === "secret" && e.preventDefault()}
        >
          {step === "name" && (
            <>
              <DialogHeader>
                <DialogTitle>Create an API key</DialogTitle>
              </DialogHeader>
              <form
                noValidate
                className="flex flex-col gap-4"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (name.trim() === "") return setNameError(true);
                  void create(name.trim());
                }}
              >
                <Field className="max-w-none">
                  <Label htmlFor="key-name">Name</Label>
                  <Input
                    id="key-name"
                    value={name}
                    maxLength={100}
                    autoComplete="off"
                    aria-invalid={nameError}
                    aria-describedby={nameError ? "key-name-error" : "key-name-help"}
                    onChange={(e) => {
                      setName(e.target.value);
                      setNameError(false);
                    }}
                  />
                  {nameError ? (
                    <FieldError id="key-name-error">Give the key a name.</FieldError>
                  ) : (
                    <FieldDescription id="key-name-help">
                      Say what uses it, like &quot;Booking system&quot;, so you know what stops if
                      you revoke it.
                    </FieldDescription>
                  )}
                </Field>
                <Field className="max-w-none">
                  <Label htmlFor="key-role">Access</Label>
                  <Select value={role} onValueChange={(v) => setRole(v as Role)}>
                    <SelectTrigger id="key-role" aria-describedby="key-role-help">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {assignable.map((r) => (
                        <SelectItem key={r.value} value={r.value}>
                          {r.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <FieldDescription id="key-role-help">
                    {roles.find((r) => r.value === role)!.description}.
                  </FieldDescription>
                </Field>
                <DialogFooter>
                  <DialogClose asChild>
                    <Button type="button" variant="secondary" disabled={creating}>
                      Cancel
                    </Button>
                  </DialogClose>
                  <Button type="submit" loading={creating}>
                    Create key
                  </Button>
                </DialogFooter>
              </form>
            </>
          )}
          {step === "secret" && (
            <>
              <DialogHeader>
                <DialogTitle>Copy your new key</DialogTitle>
              </DialogHeader>
              <Banner
                variant="warning"
                title="You won't see this key again"
                description="Store it somewhere safe, like a password manager. If you lose it, revoke it and create a new one."
              />
              <Field className="max-w-none">
                <Label htmlFor="key-secret">API key</Label>
                <div className="flex gap-2">
                  <Input
                    id="key-secret"
                    readOnly
                    value={secret}
                    className="font-mono"
                    onFocus={(e) => e.currentTarget.select()}
                  />
                  <Button type="button" variant="secondary" onClick={() => void copy()}>
                    {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
                    {copied ? "Copied" : "Copy"}
                  </Button>
                </div>
              </Field>
              <DialogFooter>
                <Button onClick={close}>Done</Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      <AlertDialog open={revoking !== null} onOpenChange={(o) => !o && setRevoking(null)}>
        {revoking && (
          <AlertDialogContent
            onCloseAutoFocus={(e) => {
              e.preventDefault();
              createButton.current?.focus();
            }}
          >
            <AlertDialogHeader>
              <AlertDialogTitle>{`Revoke ${revoking.name}?`}</AlertDialogTitle>
              <AlertDialogDescription>
                Anything using this key stops working straight away. You can&apos;t undo this.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Keep key</AlertDialogCancel>
              <AlertDialogAction variant="destructive" onClick={() => void revoke(revoking)}>
                Revoke key
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        )}
      </AlertDialog>
    </>
  );
}
