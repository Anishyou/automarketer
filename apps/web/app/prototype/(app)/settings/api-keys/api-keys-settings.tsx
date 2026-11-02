"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { Check, Copy } from "lucide-react";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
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
import { Rows, SettingsHeader } from "../settings-frame";

type Show = "keys" | "none" | "created";
type Step = "name" | "secret" | null;

const assignable = roles.filter((r) => r.value !== "owner");

export function ApiKeysSettings({
  keys: initial,
  secret,
  now,
  timezone,
  me,
}: {
  keys: ApiKey[];
  secret: string; // what the next created key "is"
  now: string;
  timezone: string;
  me: string;
}) {
  const { show: toast } = useToast();
  const [show, setShow] = React.useState<Show>("keys");
  const [keys, setKeys] = React.useState(initial);
  const [step, setStep] = React.useState<Step>(null);
  const [name, setName] = React.useState("");
  const [role, setRole] = React.useState<Role>("editor");
  const [nameError, setNameError] = React.useState(false);
  const [copied, setCopied] = React.useState(false);
  const [newId, setNewId] = React.useState<string | null>(null);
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
  const create = (keyName: string, keyRole: Role) => {
    const key: ApiKey = {
      id: `key-${keys.length + 1}`,
      name: keyName,
      prefix: secret.slice(0, 12),
      role: keyRole,
      createdAt: now,
      createdBy: me,
      lastUsedAt: null,
    };
    setKeys((list) => [key, ...list]);
    setNewId(key.id);
    setCopied(false);
    setStep("secret");
  };

  return (
    <>
      <SettingsHeader
        title="API keys"
        lead="Let your own tools and scripts plan, read and approve posts. Each key acts with the role you give it."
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

      <Dialog open={step !== null} onOpenChange={(o) => !o && setStep(null)}>
        <DialogContent
          aria-describedby={undefined}
          onCloseAutoFocus={(e) => {
            e.preventDefault();
            createButton.current?.focus();
          }}
          // The secret must not vanish on a stray click outside.
          onInteractOutside={(e) => step === "secret" && e.preventDefault()}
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
                  create(name.trim(), role);
                }}
              >
                <Field className="max-w-none">
                  <Label htmlFor="key-name">Name</Label>
                  <Input
                    id="key-name"
                    value={name}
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
                    <Button type="button" variant="secondary">
                      Cancel
                    </Button>
                  </DialogClose>
                  <Button type="submit">Create key</Button>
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
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={() => {
                      void navigator.clipboard?.writeText(secret);
                      setCopied(true);
                      toast({ title: "Key copied" });
                    }}
                  >
                    {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
                    {copied ? "Copied" : "Copy"}
                  </Button>
                </div>
              </Field>
              <DialogFooter>
                <Button onClick={() => setStep(null)}>Done</Button>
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
              <AlertDialogAction
                variant="destructive"
                onClick={() => {
                  setKeys((list) => list.filter((k) => k.id !== revoking.id));
                  toast({ title: `${revoking.name} revoked` });
                }}
              >
                Revoke key
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        )}
      </AlertDialog>

      <PrototypeStates hint="See the keys list, the empty state, or the moment right after a key is created.">
        <PrototypeShow
          value={show}
          options={[
            { value: "keys", label: "2 keys" },
            { value: "none", label: "No keys" },
            { value: "created", label: "Key just created" },
          ]}
          onChange={(v) => {
            setShow(v);
            setNewId(null);
            setStep(null);
            setKeys(v === "none" ? [] : initial);
            if (v === "created") {
              setKeys(initial);
              // After the layer closes, so the dialog isn't dismissed with it.
              setTimeout(() => create("Booking system", "editor"));
            }
          }}
        />
      </PrototypeStates>
    </>
  );
}
