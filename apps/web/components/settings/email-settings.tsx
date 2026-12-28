"use client";

import * as React from "react";
import { roleLabel, type Digest, type Member } from "@/components/settings/types";
import { Field, FieldDescription } from "@/components/ui/field";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";

const digests: { value: Digest; label: string }[] = [
  { value: "daily", label: "Every morning" },
  { value: "weekly", label: "Monday mornings" },
  { value: "off", label: "Off" },
];
export const digestToast: Record<Digest, string> = {
  daily: "We'll send the digest every morning",
  weekly: "We'll send the digest on Monday mornings",
  off: "Digest turned off",
};

// The review digest (FR-G6) and who gets it (FR-L4). The caller holds the values, so a change that
// fails goes back.
export function EmailSettings({
  digest,
  digestLabel = "Review digest",
  onDigest,
  members,
  approvers,
  onApprover,
}: {
  digest?: Digest; // left out: there is no brand to set it for
  digestLabel?: string;
  onDigest?: (d: Digest) => void; // left out: only read
  members: Member[];
  approvers: string[]; // member ids
  onApprover?: (member: Member, on: boolean) => void; // left out: only read
}) {
  return (
    <section aria-labelledby="email-title" className="flex flex-col gap-3">
      <h2 id="email-title" className="text-headline">
        Email
      </h2>
      <div className="flex flex-col gap-6 rounded-2xl border p-5 lg:p-7">
        {digest && (
          <Field>
            <Label htmlFor="digest">{digestLabel}</Label>
            <Select
              value={digest}
              onValueChange={(v) => onDigest?.(v as Digest)}
              disabled={!onDigest}
            >
              <SelectTrigger id="digest" aria-describedby="digest-help">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {digests.map((d) => (
                  <SelectItem key={d.value} value={d.value}>
                    {d.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <FieldDescription id="digest-help">
              One email listing every post waiting for review, with Approve and Skip buttons.
            </FieldDescription>
          </Field>
        )}

        <fieldset className="flex flex-col gap-1">
          <legend className="text-caption font-medium">Approval emails</legend>
          <p className="mb-2 text-caption text-muted-foreground">
            Who gets the digest and can approve from it.
            {!onApprover && " Only an owner or admin can change this."}
          </p>
          {members.map((m) => (
            <div key={m.id} className="flex min-h-11 items-center justify-between gap-3">
              <Label
                htmlFor={`approver-${m.id}`}
                className="flex min-w-0 flex-col items-start gap-0"
              >
                <span className="max-w-full truncate text-body font-medium">{m.name}</span>
                <span className="text-caption font-normal text-muted-foreground">
                  {m.name === m.email ? roleLabel(m.role) : `${roleLabel(m.role)}, ${m.email}`}
                </span>
              </Label>
              <Switch
                id={`approver-${m.id}`}
                checked={approvers.includes(m.id)}
                disabled={!onApprover}
                onCheckedChange={(on) => onApprover?.(m, on)}
              />
            </div>
          ))}
        </fieldset>
      </div>
    </section>
  );
}
