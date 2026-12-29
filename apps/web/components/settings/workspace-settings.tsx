"use client";

import * as React from "react";
import { SettingsHeader } from "@/components/settings/section";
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
import { Textarea } from "@/components/ui/textarea";

export type AiImages = "allowed" | "fallback_only" | "never";
export type WorkspaceValues = {
  name: string;
  timezone: string; // an option's value
  aiImages?: AiImages; // left out: not shown
  bannedWords?: string[]; // left out: not shown
  textModel?: string; // an option's value, as is imageModel
  imageModel?: string;
};
type Option = { value: string; label: string };

const aiOptions: { value: AiImages; label: string }[] = [
  { value: "fallback_only", label: "Only when there is no real photo" },
  { value: "allowed", label: "Whenever they fit the post" },
  { value: "never", label: "Never" },
];
const MAX_WORDS = 200;
const MAX_LENGTH = 60;

// The workspace's own settings (FR-A3, FR-L4). `onSave` answers whether it worked; the caller says
// why when it didn't. Without `canEdit` the values are only read.
export function WorkspaceSettings({
  workspace,
  timezones,
  textModels = [],
  imageModels = [],
  logo,
  canEdit = true,
  onSave,
}: {
  workspace: WorkspaceValues;
  timezones: Option[];
  textModels?: Option[]; // fewer than two: nothing to choose, so not shown; as are imageModels
  imageModels?: Option[];
  logo?: (name: string) => React.ReactNode;
  canEdit?: boolean;
  onSave: (values: WorkspaceValues) => Promise<boolean>;
}) {
  const [name, setName] = React.useState(workspace.name);
  const [timezone, setTimezone] = React.useState(workspace.timezone);
  const [aiImages, setAiImages] = React.useState(workspace.aiImages);
  const [textModel, setTextModel] = React.useState(workspace.textModel);
  const [imageModel, setImageModel] = React.useState(workspace.imageModel);
  const [words, setWords] = React.useState(workspace.bannedWords?.join("\n") ?? "");
  const [errors, setErrors] = React.useState<{ name?: string; words?: string }>({});
  const [saving, setSaving] = React.useState(false);
  const nameInput = React.useRef<HTMLInputElement>(null);
  const wordsInput = React.useRef<HTMLTextAreaElement>(null);

  const save = async () => {
    const bannedWords = words
      .split("\n")
      .map((w) => w.trim())
      .filter(Boolean);
    const found = {
      name: name.trim() === "" ? "Enter a name for the workspace." : undefined,
      words:
        bannedWords.length > MAX_WORDS
          ? `Use at most ${MAX_WORDS} words.`
          : bannedWords.some((w) => Array.from(w).length > MAX_LENGTH)
            ? `Keep each line to ${MAX_LENGTH} characters.`
            : undefined,
    };
    setErrors(found);
    if (found.name) return nameInput.current?.focus();
    if (found.words) return wordsInput.current?.focus();
    setSaving(true);
    await onSave({
      name: name.trim(),
      timezone,
      aiImages,
      bannedWords: workspace.bannedWords && bannedWords,
      textModel,
      imageModel,
    });
    setSaving(false);
  };

  return (
    <>
      <SettingsHeader title="Workspace" lead="What every brand in this workspace shares." />
      <form
        noValidate
        className="rounded-2xl border p-5 lg:p-7"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <fieldset disabled={!canEdit} className="flex flex-col gap-6">
          <legend className="sr-only">Workspace settings</legend>
          <Field>
            <Label htmlFor="ws-name">Workspace name</Label>
            <Input
              ref={nameInput}
              id="ws-name"
              maxLength={100}
              value={name}
              aria-invalid={errors.name !== undefined}
              aria-describedby={errors.name ? "ws-name-error" : undefined}
              onChange={(e) => {
                setName(e.target.value);
                setErrors((x) => ({ ...x, name: undefined }));
              }}
            />
            {errors.name && <FieldError id="ws-name-error">{errors.name}</FieldError>}
          </Field>

          {logo?.(name.trim() || workspace.name)}

          <Field>
            <Label htmlFor="ws-timezone">Default time zone</Label>
            <Select value={timezone} onValueChange={setTimezone} disabled={!canEdit}>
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
              New brands start in this time zone.
            </FieldDescription>
          </Field>

          {aiImages && (
            <Field>
              <Label htmlFor="ws-ai-images">AI images</Label>
              <Select
                value={aiImages}
                onValueChange={(v) => setAiImages(v as AiImages)}
                disabled={!canEdit}
              >
                <SelectTrigger id="ws-ai-images" aria-describedby="ws-ai-images-help">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {aiOptions.map((o) => (
                    <SelectItem key={o.value} value={o.value}>
                      {o.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <FieldDescription id="ws-ai-images-help">
                When a new post may use an image made by AI.
              </FieldDescription>
            </Field>
          )}

          {textModels.length > 1 && (
            <ModelField
              id="ws-text-model"
              label="AI for writing"
              help="Writes captions, ideas and the brand profile. A stronger model costs more of the monthly budget."
              options={textModels}
              value={textModel}
              onChange={setTextModel}
              disabled={!canEdit}
            />
          )}
          {imageModels.length > 1 && (
            <ModelField
              id="ws-image-model"
              label="AI for images"
              help="Makes new images. Your own photos are always improved by OpenAI."
              options={imageModels}
              value={imageModel}
              onChange={setImageModel}
              disabled={!canEdit}
            />
          )}

          {workspace.bannedWords && (
            <Field>
              <Label htmlFor="ws-words">Banned words</Label>
              <Textarea
                ref={wordsInput}
                id="ws-words"
                rows={4}
                value={words}
                aria-invalid={errors.words !== undefined}
                aria-describedby={errors.words ? "ws-words-help ws-words-error" : "ws-words-help"}
                onChange={(e) => {
                  setWords(e.target.value);
                  setErrors((x) => ({ ...x, words: undefined }));
                }}
              />
              <FieldDescription id="ws-words-help">
                One word or phrase per line. A new or edited post that uses one can&apos;t be
                approved.
              </FieldDescription>
              {errors.words && <FieldError id="ws-words-error">{errors.words}</FieldError>}
            </Field>
          )}

          {canEdit ? (
            <Button type="submit" className="w-full lg:w-max" loading={saving}>
              Save changes
            </Button>
          ) : (
            <p className="text-caption text-muted-foreground">
              Only an owner or admin can change these.
            </p>
          )}
        </fieldset>
      </form>
    </>
  );
}

function ModelField({
  id,
  label,
  help,
  options,
  value,
  onChange,
  disabled,
}: {
  id: string;
  label: string;
  help: string;
  options: Option[];
  value?: string;
  onChange: (value: string) => void;
  disabled: boolean;
}) {
  return (
    <Field>
      <Label htmlFor={id}>{label}</Label>
      <Select value={value} onValueChange={onChange} disabled={disabled}>
        <SelectTrigger id={id} aria-describedby={`${id}-help`}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {options.map((o) => (
            <SelectItem key={o.value} value={o.value}>
              {o.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <FieldDescription id={`${id}-help`}>{help}</FieldDescription>
    </Field>
  );
}
