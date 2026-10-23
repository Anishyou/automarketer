"use client";

import * as React from "react";
import { Minus, Plus } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { fieldLabels } from "./profile-form";
import { industryLabel, type ProfileFields } from "./types";

export type DiffVersion = { id: string; label: string; fields: ProfileFields };

// Every field value as display lines, so scalars and lists diff the same way.
function lines(key: keyof ProfileFields, fields: ProfileFields): string[] {
  const f = fields;
  switch (key) {
    case "industry":
      return [`${industryLabel(f.industry.value.vertical)}, ${f.industry.value.speciality}`];
    case "tone":
      return [
        f.tone.value.words,
        ...f.tone.value.dos.map((d) => `Do: ${d}`),
        ...f.tone.value.donts.map((d) => `Don't: ${d}`),
      ];
    case "logo":
      return [f.logo.value ?? "No logo"];
    default: {
      const value = f[key].value as string | (string | Record<string, string>)[];
      if (!Array.isArray(value)) return [value];
      return value.map((item) =>
        typeof item === "string" ? item : Object.values(item).join(": "),
      );
    }
  }
}

export function ProfileDiff({
  versions,
  from,
  to,
  onFromChange,
  onToChange,
}: {
  versions: DiffVersion[];
  from: string;
  to: string;
  onFromChange: (id: string) => void;
  onToChange: (id: string) => void;
}) {
  const id = React.useId();
  const a = versions.find((v) => v.id === from)!;
  const b = versions.find((v) => v.id === to)!;
  const changes = (Object.keys(fieldLabels) as (keyof ProfileFields)[])
    .map((key) => {
      const before = lines(key, a.fields);
      const after = lines(key, b.fields);
      return {
        key,
        removed: before.filter((x) => !after.includes(x)),
        added: after.filter((x) => !before.includes(x)),
      };
    })
    .filter((c) => c.removed.length || c.added.length);

  const picker = (label: string, value: string, onChange: (id: string) => void) => (
    <div className="flex flex-col gap-2">
      <Label htmlFor={`${id}-${label}`}>{label}</Label>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger id={`${id}-${label}`} className="w-full lg:w-52">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {versions.map((v) => (
            <SelectItem key={v.id} value={v.id}>
              {v.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );

  const side = (caption: string, items: string[], kind: "removed" | "added") => (
    <div className="flex min-w-0 flex-col gap-2">
      <p className="text-caption text-muted-foreground">{caption}</p>
      {items.length === 0 && (
        <p className="text-body text-muted-foreground">
          {kind === "removed" ? "Nothing removed" : "Nothing added"}
        </p>
      )}
      {items.map((item) => (
        <p
          key={item}
          className={cn(
            "flex items-start gap-2 rounded-md p-3 text-body break-words text-foreground",
            kind === "removed" ? "bg-destructive-subtle" : "bg-success-subtle",
          )}
        >
          {kind === "removed" ? (
            <Minus className="mt-1 size-4 shrink-0" aria-hidden />
          ) : (
            <Plus className="mt-1 size-4 shrink-0" aria-hidden />
          )}
          <span className="sr-only">{kind === "removed" ? "Removed" : "Added"}</span>
          <span className="min-w-0">{item}</span>
        </p>
      ))}
    </div>
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-4 lg:flex lg:items-end">
        {picker("From", from, onFromChange)}
        {picker("To", to, onToChange)}
        <p className="col-span-2 text-caption text-muted-foreground lg:pb-2">
          {from === to
            ? ""
            : `${changes.length} ${changes.length === 1 ? "field" : "fields"} changed`}
        </p>
      </div>
      {from === to ? (
        <p className="text-body text-muted-foreground">
          These are the same version. Pick another one to compare.
        </p>
      ) : (
        changes.map((c) => (
          <Card key={c.key} className="lg:p-4">
            <h3 className="text-headline">{fieldLabels[c.key]}</h3>
            <div className="grid gap-4 lg:grid-cols-2">
              {side(a.label, c.removed, "removed")}
              {side(b.label, c.added, "added")}
            </div>
          </Card>
        ))
      )}
    </div>
  );
}
