"use client";

import * as React from "react";
import { BrandMark } from "@/components/brand/brand-mark";
import type { WorkspaceSettings as Settings } from "@/components/settings/types";
import { WorkspaceSettings } from "@/components/settings/workspace-settings";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";

const timezones = [
  { value: "Europe/London", label: "London (GMT/BST)" },
  { value: "Europe/Berlin", label: "Berlin (CET/CEST)" },
  { value: "Europe/Paris", label: "Paris (CET/CEST)" },
  { value: "America/New_York", label: "New York (ET)" },
  { value: "America/Los_Angeles", label: "Los Angeles (PT)" },
  { value: "Asia/Tokyo", label: "Tokyo (JST)" },
  { value: "Australia/Sydney", label: "Sydney (AET)" },
];

const textModels = [
  { value: "standard", label: "Standard: gpt-6-luna (OpenAI)" },
  { value: "openai/gpt-6.1-terra", label: "gpt-6.1-terra (OpenAI)" },
  { value: "anthropic/claude-sonnet-5-6", label: "claude-sonnet-5-6 (Anthropic)" },
];
const imageModels = [
  { value: "standard", label: "Standard: gpt-image-2.6-flare (OpenAI)" },
  { value: "stability/stable-image-core", label: "stable-image-core (Stability AI)" },
];

export function PrototypeWorkspace({ workspace }: { workspace: Settings }) {
  const { show: toast } = useToast();
  const [logo, setLogo] = React.useState(workspace.logo);
  const file = React.useRef<HTMLInputElement>(null);
  return (
    <WorkspaceSettings
      workspace={{
        name: workspace.name,
        timezone: workspace.timezone,
        aiImages: "fallback_only",
        bannedWords: ["cheap", "guaranteed"],
        textModel: "standard",
        imageModel: "standard",
      }}
      timezones={timezones}
      textModels={textModels}
      imageModels={imageModels}
      onSave={async () => {
        toast({ title: "Changes saved", variant: "success" });
        return true;
      }}
      logo={(name) => (
        <div className="flex flex-col gap-2">
          <span id="ws-logo" className="text-caption font-medium">
            Logo
          </span>
          <div className="flex flex-wrap items-center gap-3" role="group" aria-labelledby="ws-logo">
            <BrandMark name={name} logo={logo} size={64} className="rounded-full" />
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
      )}
    />
  );
}
