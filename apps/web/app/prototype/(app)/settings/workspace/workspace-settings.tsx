"use client";

import * as React from "react";
import { BrandMark } from "@/components/brand/brand-mark";
import type { WorkspaceSettings as Settings } from "@/components/settings/types";
import { Button } from "@/components/ui/button";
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
import { SettingsHeader } from "../settings-frame";

const timezones = [
  { value: "Europe/London", label: "London (GMT/BST)" },
  { value: "Europe/Berlin", label: "Berlin (CET/CEST)" },
  { value: "Europe/Paris", label: "Paris (CET/CEST)" },
  { value: "America/New_York", label: "New York (ET)" },
  { value: "America/Los_Angeles", label: "Los Angeles (PT)" },
  { value: "Asia/Tokyo", label: "Tokyo (JST)" },
  { value: "Australia/Sydney", label: "Sydney (AET)" },
];

export function WorkspaceSettings({ workspace }: { workspace: Settings }) {
  const { show: toast } = useToast();
  const [name, setName] = React.useState(workspace.name);
  const [timezone, setTimezone] = React.useState(workspace.timezone);
  const [logo, setLogo] = React.useState(workspace.logo);
  const [showError, setShowError] = React.useState(false);
  const file = React.useRef<HTMLInputElement>(null);
  const nameInput = React.useRef<HTMLInputElement>(null);
  const invalid = name.trim() === "";

  return (
    <>
      <SettingsHeader title="Workspace" lead="How your workspace looks to the people you invite." />
      <form
        noValidate
        className="flex flex-col gap-6 rounded-2xl border p-5 lg:p-7"
        onSubmit={(e) => {
          e.preventDefault();
          if (invalid) {
            setShowError(true);
            nameInput.current?.focus();
            return;
          }
          setShowError(false);
          toast({ title: "Changes saved", variant: "success" });
        }}
      >
        <Field>
          <Label htmlFor="ws-name">Workspace name</Label>
          <Input
            ref={nameInput}
            id="ws-name"
            value={name}
            aria-invalid={showError && invalid}
            aria-describedby={showError && invalid ? "ws-name-error" : undefined}
            onChange={(e) => setName(e.target.value)}
          />
          {showError && invalid && (
            <FieldError id="ws-name-error">Enter a name for the workspace.</FieldError>
          )}
        </Field>

        <div className="flex flex-col gap-2">
          <span id="ws-logo" className="text-caption font-medium">
            Logo
          </span>
          <div className="flex flex-wrap items-center gap-3" role="group" aria-labelledby="ws-logo">
            <BrandMark
              name={name || workspace.name}
              logo={logo}
              size={64}
              className="rounded-full"
            />
            <input
              ref={file}
              type="file"
              accept="image/*"
              className="sr-only"
              tabIndex={-1}
              aria-hidden
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) setLogo(URL.createObjectURL(f));
              }}
            />
            <Button type="button" variant="secondary" onClick={() => file.current?.click()}>
              {logo ? "Change logo" : "Upload logo"}
            </Button>
            {logo && (
              <Button type="button" variant="ghost" onClick={() => setLogo(null)}>
                Remove
              </Button>
            )}
          </div>
          <p className="text-caption text-muted-foreground">
            Shown in the workspace switcher and on invite emails. A square PNG or SVG works best.
          </p>
        </div>

        <Field>
          <Label htmlFor="ws-timezone">Default time zone</Label>
          <Select value={timezone} onValueChange={setTimezone}>
            <SelectTrigger id="ws-timezone" aria-describedby="ws-timezone-help">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {timezones.map((t) => (
                <SelectItem key={t.value} value={t.value}>
                  {t.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <FieldDescription id="ws-timezone-help">
            New brands start in this time zone. Each brand can change its own.
          </FieldDescription>
        </Field>

        <Button type="submit" className="w-full lg:w-max">
          Save changes
        </Button>
      </form>
    </>
  );
}
