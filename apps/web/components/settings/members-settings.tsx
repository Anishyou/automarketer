"use client";

import * as React from "react";
import { Mail, Trash2 } from "lucide-react";
import { Rows, SettingsHeader } from "@/components/settings/section";
import { roleLabel, roles, type Member, type Role } from "@/components/settings/types";
import { isEmail } from "@/components/brand/photo-request-form";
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
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Field, FieldError } from "@/components/ui/field";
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
import { cn, initials } from "@/lib/utils";

const assignable = roles.filter((r) => r.value !== "owner");
const aRole = (r: Role) => `${r === "admin" || r === "editor" ? "an" : "a"} ${r}`;

// Members and invites (FR-A3, FR-A5): the people and open invites, Invite member, a role Select and
// Remove. `onInvite` answers the error to show at the email, or null when it was sent; `onRole` and
// `onRemove` whether they worked. The caller shows why those failed and gives the changed list.
// Without `canManage` the list is only read.
export function MembersSettings({
  members,
  workspaceName,
  meId,
  canManage = true,
  onInvite,
  onRole,
  onRemove,
}: {
  members: Member[];
  workspaceName: string;
  meId: string;
  canManage?: boolean;
  onInvite: (email: string, role: Role) => Promise<string | null>;
  onRole: (member: Member, role: Role) => Promise<boolean>;
  onRemove: (member: Member) => Promise<boolean>;
}) {
  const { show: toast } = useToast();
  const [inviteOpen, setInviteOpen] = React.useState(false);
  const [email, setEmail] = React.useState("");
  const [inviteRole, setInviteRole] = React.useState<Role>("editor");
  const [emailError, setEmailError] = React.useState<string | null>(null);
  const [sending, setSending] = React.useState(false);
  const [removing, setRemoving] = React.useState<Member | null>(null);
  const inviteButton = React.useRef<HTMLButtonElement>(null);
  const removeFrom = React.useRef<HTMLElement | null>(null);

  const setRole = async (m: Member, role: Role) => {
    if (!(await onRole(m, role))) return;
    toast({
      title: `${m.name} is now ${aRole(role)}`,
      // Someone who lowered their own role can't raise it again.
      action:
        m.id === meId
          ? undefined
          : { label: "Undo", altText: "Undo", onClick: () => void onRole(m, m.role) },
    });
  };

  const sendInvite = async () => {
    const e = email.trim().toLowerCase();
    if (!isEmail(e)) return setEmailError("Enter an email address, like ken@example.com.");
    if (members.some((m) => m.email === e && !m.invited))
      return setEmailError(`${e} is already in this workspace.`);
    setSending(true);
    const error = await onInvite(e, inviteRole);
    setSending(false);
    if (error) return setEmailError(error);
    setInviteOpen(false);
    toast({
      title: "Invite sent",
      description: `We emailed ${e} a link to join. It works for 7 days.`,
      variant: "success",
    });
  };

  const self = removing?.id === meId;

  return (
    <>
      <SettingsHeader
        title="Members"
        lead={`Everyone who can see ${workspaceName}, and what they can do.`}
        action={
          canManage && (
            <Button
              ref={inviteButton}
              className="w-full lg:w-auto"
              onClick={() => {
                setEmail("");
                setInviteRole("editor");
                setEmailError(null);
                setInviteOpen(true);
              }}
            >
              Invite member
            </Button>
          )
        }
      />

      <Rows label="Members">
        {members.map((m) => {
          const me = m.id === meId;
          return (
            <li key={m.id} className="flex flex-col gap-2 p-4 sm:flex-row sm:items-center sm:gap-3">
              <div className="flex min-w-0 flex-1 items-center gap-3">
                <Avatar aria-hidden>
                  <AvatarFallback>
                    {m.invited ? <Mail className="size-4" /> : initials(m.name)}
                  </AvatarFallback>
                </Avatar>
                <div className="flex min-w-0 flex-col">
                  <span className="truncate text-body font-medium">
                    {m.name}
                    {me && <span className="text-muted-foreground"> (you)</span>}
                  </span>
                  {(m.invited || m.name !== m.email) && (
                    <span className="truncate text-caption text-muted-foreground">
                      {m.expired
                        ? "The invite expired. Invite them again to send a new link."
                        : m.invited
                          ? "Invite sent, not accepted yet"
                          : m.email}
                    </span>
                  )}
                </div>
                {m.invited && <Badge className="ml-auto sm:ml-0">Invited</Badge>}
              </div>
              {m.role === "owner" || !canManage ? (
                <span
                  className={cn(
                    "pl-11 text-body text-muted-foreground sm:w-36 sm:px-3",
                    canManage && "sm:mr-11",
                  )}
                >
                  {roleLabel(m.role)}
                </span>
              ) : (
                <div className="flex items-center gap-2 pl-11 sm:pl-0">
                  <Select value={m.role} onValueChange={(v) => void setRole(m, v as Role)}>
                    <SelectTrigger aria-label={`Role for ${m.name}`} className="w-36">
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
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={
                      m.invited
                        ? `Cancel invite for ${m.name}`
                        : me
                          ? `Leave ${workspaceName}`
                          : `Remove ${m.name}`
                    }
                    onClick={(e) => {
                      removeFrom.current = e.currentTarget;
                      setRemoving(m);
                    }}
                  >
                    <Trash2 aria-hidden />
                  </Button>
                </div>
              )}
            </li>
          );
        })}
      </Rows>

      <section aria-labelledby="roles-title" className="rounded-xl bg-card p-4">
        <h2 id="roles-title" className="text-body font-semibold">
          What each role can do
        </h2>
        <dl className="mt-2 grid gap-2 sm:grid-cols-2">
          {roles.map((r) => (
            <div key={r.value}>
              <dt className="text-body font-medium">{r.label}</dt>
              <dd className="text-caption text-muted-foreground">{r.description}</dd>
            </div>
          ))}
        </dl>
      </section>

      <Dialog open={inviteOpen} onOpenChange={setInviteOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Invite a member</DialogTitle>
            <DialogDescription>
              {`We'll email them a link to join ${workspaceName}. It works for 7 days.`}
            </DialogDescription>
          </DialogHeader>
          <form
            noValidate
            className="flex flex-col gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              void sendInvite();
            }}
          >
            <Field className="max-w-none">
              <Label htmlFor="invite-email">Email</Label>
              <Input
                id="invite-email"
                type="email"
                autoComplete="off"
                value={email}
                aria-invalid={emailError !== null}
                aria-describedby={emailError ? "invite-email-error" : undefined}
                onChange={(e) => {
                  setEmail(e.target.value);
                  setEmailError(null);
                }}
              />
              {emailError && <FieldError id="invite-email-error">{emailError}</FieldError>}
            </Field>
            <Field className="max-w-none">
              <Label htmlFor="invite-role">Role</Label>
              <Select value={inviteRole} onValueChange={(v) => setInviteRole(v as Role)}>
                <SelectTrigger id="invite-role" aria-describedby="invite-role-help">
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
              <p id="invite-role-help" className="text-caption text-muted-foreground">
                {roles.find((r) => r.value === inviteRole)!.description}.
              </p>
            </Field>
            <DialogFooter>
              <DialogClose asChild>
                <Button type="button" variant="secondary">
                  Cancel
                </Button>
              </DialogClose>
              <Button type="submit" loading={sending}>
                Send invite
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
              // The row may be gone; then land on Invite member.
              const from = removeFrom.current;
              (from?.isConnected ? from : inviteButton.current)?.focus();
            }}
          >
            <AlertDialogHeader>
              <AlertDialogTitle>
                {removing.invited
                  ? "Cancel this invite?"
                  : self
                    ? `Leave ${workspaceName}?`
                    : `Remove ${removing.name}?`}
              </AlertDialogTitle>
              <AlertDialogDescription>
                {removing.invited
                  ? `The link we sent to ${removing.email} stops working.`
                  : self
                    ? "You lose access straight away. Posts you made stay."
                    : `They lose access to ${workspaceName} straight away. Posts they made stay.`}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>{removing.invited ? "Keep invite" : "Cancel"}</AlertDialogCancel>
              <AlertDialogAction
                variant="destructive"
                onClick={async () => {
                  if (!(await onRemove(removing))) return;
                  toast({
                    title: removing.invited
                      ? "Invite cancelled"
                      : self
                        ? `You left ${workspaceName}`
                        : `${removing.name} removed`,
                  });
                }}
              >
                {removing.invited ? "Cancel invite" : self ? "Leave" : "Remove member"}
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        )}
      </AlertDialog>
    </>
  );
}
