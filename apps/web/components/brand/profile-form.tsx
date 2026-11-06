"use client";

import * as React from "react";
import { Check, Plus, TriangleAlert, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FieldDescription, FieldError } from "@/components/ui/field";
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
import { DisabledReason } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { BrandMark } from "./brand-mark";
import { ConfidenceNote } from "./evidence-popover";
import { industries, industryLabel, type ProfileFields } from "./types";

type Key = keyof ProfileFields;
export type ProfileErrors = { name?: string; colours?: (string | undefined)[] };

export const fieldLabels: Record<Key, string> = {
  name: "Name",
  tagline: "Tagline",
  description: "Description",
  industry: "Industry",
  products: "Products and services",
  usps: "Unique selling points",
  audiences: "Audiences",
  tone: "Tone",
  colours: "Colours",
  logo: "Logo",
  fonts: "Fonts",
  locations: "Locations",
  languages: "Languages",
  offers: "Offers and events",
  hashtags: "Hashtags",
  competitors: "Competitors",
};

export const profileSections: { id: string; title: string; keys: Key[] }[] = [
  { id: "basics", title: "Basics", keys: ["name", "tagline", "description", "industry"] },
  { id: "products", title: "Products and services", keys: ["products", "usps"] },
  { id: "audiences", title: "Audiences", keys: ["audiences"] },
  { id: "tone", title: "Tone of voice", keys: ["tone"] },
  { id: "look", title: "Look and feel", keys: ["colours", "logo", "fonts"] },
  { id: "places", title: "Places and languages", keys: ["locations", "languages"] },
  { id: "offers", title: "Offers and events", keys: ["offers"] },
  { id: "social", title: "Social", keys: ["hashtags", "competitors"] },
];

const HEX = /^#[0-9a-fA-F]{6}$/;

export function profileErrors(fields: ProfileFields): ProfileErrors {
  const colours = fields.colours.value.map((c) =>
    HEX.test(c) ? undefined : "Use a hex colour like #1F3A2E.",
  );
  return {
    name: fields.name.value.trim() ? undefined : "Enter the brand name.",
    colours: colours.some(Boolean) ? colours : undefined,
  };
}
export const hasProfileErrors = (e: ProfileErrors) => Boolean(e.name || e.colours);

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
export const isLow = (fields: ProfileFields, saved: ProfileFields, key: Key) =>
  fields[key].source === "crawl" &&
  fields[key].confidence < 0.5 &&
  same(fields[key].value, saved[key].value);

// Which sections hold a low-confidence field still as crawled: they need a look.
export const lowSections = (fields: ProfileFields, saved: ProfileFields) =>
  profileSections.filter((s) => s.keys.some((k) => isLow(fields, saved, k))).map((s) => s.id);

const SECTION_OF: Partial<Record<Key, string>> = { name: "basics", colours: "look" };
const firstControl = (sectionId: string) => {
  const section = document.getElementById(`section-${sectionId}`);
  return (
    section?.querySelector<HTMLElement>("[aria-invalid=true]") ??
    section?.querySelector<HTMLElement>("input, textarea, button[role=combobox]")
  );
};

// One section per group of BrandProfile fields (FR-B4), read as content with an Edit button
// each; Edit shows that section's inputs. Controlled: `saved` is the version the edits started
// from, so edited fields read "Edited by you", and `open` lists the sections being edited.
export function ProfileForm({
  fields,
  saved,
  errors,
  onChange,
  open,
  onOpenChange,
  hideLogo = false,
}: {
  fields: ProfileFields;
  saved: ProfileFields;
  errors: ProfileErrors;
  onChange: (fields: ProfileFields) => void;
  open: string[];
  onOpenChange: (open: string[]) => void;
  hideLogo?: boolean; // the API profile has no logo field yet
}) {
  const id = React.useId();
  // Sections whose Done found an error show it until they validate.
  const [checked, setChecked] = React.useState<string[]>([]);
  const set = <K extends Key>(key: K, value: ProfileFields[K]["value"]) =>
    onChange({ ...fields, [key]: { ...fields[key], value } });

  const live = profileErrors(fields);
  const shown: ProfileErrors = {
    name: errors.name ?? (checked.includes("basics") ? live.name : undefined),
    colours: errors.colours ?? (checked.includes("look") ? live.colours : undefined),
  };

  const edit = (sectionId: string) => {
    onOpenChange([...open, sectionId]);
    setTimeout(() => firstControl(sectionId)?.focus());
  };
  const done = (sectionId: string) => {
    const bad = (Object.keys(SECTION_OF) as (keyof ProfileErrors)[]).some(
      (k) => SECTION_OF[k] === sectionId && live[k],
    );
    if (bad) {
      setChecked([...checked, sectionId]);
      setTimeout(() => firstControl(sectionId)?.focus());
      return;
    }
    setChecked(checked.filter((c) => c !== sectionId));
    onOpenChange(open.filter((o) => o !== sectionId));
    setTimeout(() => document.getElementById(`${id}-edit-${sectionId}`)?.focus());
  };

  const block = (key: Key, editing: boolean, control: React.ReactNode, labelFor?: string) => {
    const f = fields[key];
    const low = isLow(fields, saved, key);
    const state = !same(f.value, saved[key].value)
      ? "edited"
      : f.source === "manual"
        ? "manual"
        : low
          ? "low"
          : "crawled";
    return (
      <div
        key={key}
        id={`field-${key}`}
        className="flex flex-col gap-2"
        // In edit mode single controls take the label directly; lists are labelled as a group.
        role={editing && !labelFor ? "group" : undefined}
        aria-labelledby={editing && !labelFor ? `${id}-${key}` : undefined}
      >
        <div className="flex min-h-8 items-center justify-between gap-2">
          {editing ? (
            <Label id={`${id}-${key}`} htmlFor={labelFor}>
              {fieldLabels[key]}
            </Label>
          ) : (
            <p className="text-caption font-medium text-muted-foreground">{fieldLabels[key]}</p>
          )}
          <ConfidenceNote
            field={fieldLabels[key]}
            state={state}
            confidence={f.confidence}
            evidence={f.evidence}
          />
        </div>
        {editing ? control : <ReadValue fieldKey={key} fields={fields} />}
        {low && (
          <p className="flex items-start gap-1.5 text-caption text-muted-foreground">
            <TriangleAlert className="mt-px size-4 shrink-0 text-warning" aria-hidden />
            We weren&apos;t sure about this. Check it before you rely on it.
          </p>
        )}
      </div>
    );
  };

  const v = Object.fromEntries(Object.entries(fields).map(([k, f]) => [k, f.value])) as {
    [K in Key]: ProfileFields[K]["value"];
  };
  const inputId = (key: string) => `${id}-${key}-input`;

  const controls: Record<Key, React.ReactNode> = {
    name: (
      <div className="flex max-w-xl flex-col gap-2">
        <Input
          id={inputId("name")}
          value={v.name}
          aria-invalid={Boolean(shown.name) || undefined}
          aria-describedby={shown.name ? `${id}-name-error` : undefined}
          onChange={(e) => set("name", e.target.value)}
        />
        {shown.name && <FieldError id={`${id}-name-error`}>{shown.name}</FieldError>}
      </div>
    ),
    tagline: (
      <Input
        id={inputId("tagline")}
        className="max-w-xl"
        value={v.tagline}
        onChange={(e) => set("tagline", e.target.value)}
      />
    ),
    description: (
      <Textarea
        id={inputId("description")}
        className="max-w-xl"
        value={v.description}
        onChange={(e) => set("description", e.target.value)}
      />
    ),
    industry: (
      <div className="flex max-w-xl flex-col gap-2 lg:flex-row">
        <Select
          value={v.industry.vertical}
          onValueChange={(vertical) => set("industry", { ...v.industry, vertical })}
        >
          <SelectTrigger id={inputId("industry")} className="lg:w-56">
            <SelectValue placeholder="Choose an industry" />
          </SelectTrigger>
          <SelectContent>
            {industries.map((i) => (
              <SelectItem key={i.value} value={i.value}>
                {i.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Input
          aria-label="Speciality"
          placeholder="Speciality"
          value={v.industry.speciality}
          onChange={(e) => set("industry", { ...v.industry, speciality: e.target.value })}
        />
      </div>
    ),
    products: (
      <Rows
        items={v.products}
        onChange={(items) => set("products", items)}
        blank={{ name: "", description: "" }}
        addLabel="Add product or service"
        removeLabel={(item) => `Remove ${item.name || "this product"}`}
        render={(item, update) => (
          <>
            <Input
              aria-label="Name"
              placeholder="Name"
              value={item.name}
              onChange={(e) => update({ ...item, name: e.target.value })}
            />
            <Input
              aria-label="Short description"
              placeholder="Short description"
              value={item.description}
              onChange={(e) => update({ ...item, description: e.target.value })}
            />
          </>
        )}
      />
    ),
    usps: (
      <TextList
        items={v.usps}
        onChange={(items) => set("usps", items)}
        addLabel="Add a selling point"
        itemLabel="Selling point"
      />
    ),
    audiences: (
      <Rows
        items={v.audiences}
        onChange={(items) => set("audiences", items)}
        blank={{ who: "", wants: "" }}
        addLabel="Add audience"
        removeLabel={(item) => `Remove ${item.who || "this audience"}`}
        min={2}
        max={4}
        minNote="Keep at least 2 audiences"
        maxNote="Up to 4 audiences"
        render={(item, update) => (
          <>
            <Input
              aria-label="Who"
              placeholder="Who"
              value={item.who}
              onChange={(e) => update({ ...item, who: e.target.value })}
            />
            <Textarea
              aria-label="What they want"
              placeholder="What they want"
              className="min-h-11"
              value={item.wants}
              onChange={(e) => update({ ...item, wants: e.target.value })}
            />
          </>
        )}
      />
    ),
    tone: (
      <div className="flex max-w-xl flex-col gap-4">
        <div className="flex flex-col gap-2">
          <Input
            id={inputId("tone")}
            placeholder="Three or four words"
            aria-describedby={`${id}-tone-help`}
            value={v.tone.words}
            onChange={(e) => set("tone", { ...v.tone, words: e.target.value })}
          />
          <FieldDescription id={`${id}-tone-help`}>Separate with commas.</FieldDescription>
        </div>
        <div className="flex flex-col gap-2" role="group" aria-labelledby={`${id}-dos`}>
          <Label id={`${id}-dos`}>Do</Label>
          <TextList
            items={v.tone.dos}
            onChange={(dos) => set("tone", { ...v.tone, dos })}
            addLabel="Add a do"
            itemLabel="Do"
          />
        </div>
        <div className="flex flex-col gap-2" role="group" aria-labelledby={`${id}-donts`}>
          <Label id={`${id}-donts`}>Don&apos;t</Label>
          <TextList
            items={v.tone.donts}
            onChange={(donts) => set("tone", { ...v.tone, donts })}
            addLabel="Add a don't"
            itemLabel="Don't"
          />
        </div>
      </div>
    ),
    colours: (
      <div className="flex max-w-xl flex-col gap-2">
        {v.colours.map((hex, i) => (
          <div key={i} className="flex flex-col gap-2">
            <div className="flex items-center gap-2">
              <span
                aria-hidden
                className="size-6 shrink-0 rounded-sm border border-border"
                style={{ background: HEX.test(hex) ? hex : undefined }}
              />
              <Input
                aria-label={`Colour ${i + 1}`}
                className="lg:w-40"
                value={hex}
                aria-invalid={Boolean(shown.colours?.[i]) || undefined}
                onChange={(e) =>
                  set(
                    "colours",
                    v.colours.map((c, j) => (j === i ? e.target.value : c)),
                  )
                }
              />
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label={`Remove ${hex}`}
                onClick={() =>
                  set(
                    "colours",
                    v.colours.filter((_, j) => j !== i),
                  )
                }
              >
                <X aria-hidden />
              </Button>
            </div>
            {shown.colours?.[i] && <FieldError>{shown.colours[i]}</FieldError>}
          </div>
        ))}
        <AddButton onClick={() => set("colours", [...v.colours, "#"])}>Add colour</AddButton>
      </div>
    ),
    logo: <LogoControl logo={v.logo} onChange={(logo) => set("logo", logo)} />,
    fonts: (
      <TextList
        items={v.fonts}
        onChange={(items) => set("fonts", items)}
        addLabel="Add font"
        itemLabel="Font"
        empty="No fonts found."
      />
    ),
    locations: (
      <TextList
        items={v.locations}
        onChange={(items) => set("locations", items)}
        addLabel="Add location"
        itemLabel="Location"
      />
    ),
    languages: (
      <TextList
        items={v.languages}
        onChange={(items) => set("languages", items)}
        addLabel="Add language"
        itemLabel="Language"
      />
    ),
    offers: (
      <Rows
        items={v.offers}
        onChange={(items) => set("offers", items)}
        blank={{ what: "", when: "" }}
        addLabel="Add offer or event"
        removeLabel={(item) => `Remove ${item.what || "this offer"}`}
        render={(item, update) => (
          <>
            <Input
              aria-label="What"
              placeholder="What"
              value={item.what}
              onChange={(e) => update({ ...item, what: e.target.value })}
            />
            <Input
              aria-label="When"
              placeholder="When"
              value={item.when}
              onChange={(e) => update({ ...item, when: e.target.value })}
            />
          </>
        )}
      />
    ),
    hashtags: (
      <div className="flex max-w-xl flex-col gap-2">
        <Input
          id={inputId("hashtags")}
          aria-describedby={`${id}-hashtags-help`}
          value={v.hashtags}
          onChange={(e) => set("hashtags", e.target.value)}
        />
        <FieldDescription id={`${id}-hashtags-help`}>Separate with spaces.</FieldDescription>
      </div>
    ),
    competitors: (
      <TextList
        items={v.competitors}
        onChange={(items) => set("competitors", items)}
        addLabel="Add competitor"
        itemLabel="Competitor"
        empty={
          fields.competitors.source === "manual" ? "None added yet." : "None mentioned on the site."
        }
      />
    ),
  };

  const single: Key[] = ["name", "tagline", "description", "industry", "tone", "hashtags"];

  return (
    <div className="flex min-w-0 flex-col gap-12">
      {profileSections.map((s) => {
        const editing = open.includes(s.id);
        const blocks = s.keys
          .filter((key) => !(hideLogo && key === "logo"))
          .map((key) =>
            block(key, editing, controls[key], single.includes(key) ? inputId(key) : undefined),
          );
        return (
          <section
            key={s.id}
            id={`section-${s.id}`}
            aria-labelledby={`${id}-${s.id}`}
            className="flex scroll-mt-20 flex-col gap-4"
          >
            <div className="flex items-center justify-between gap-4">
              <h2 id={`${id}-${s.id}`} className="text-title">
                {s.title}
              </h2>
              {editing ? (
                <Button type="button" size="sm" onClick={() => done(s.id)}>
                  Done
                </Button>
              ) : (
                <Button
                  type="button"
                  id={`${id}-edit-${s.id}`}
                  variant="secondary"
                  size="sm"
                  aria-label={`Edit ${s.title}`}
                  onClick={() => edit(s.id)}
                >
                  Edit
                </Button>
              )}
            </div>
            {editing ? (
              <Card className="gap-6 lg:p-6">{blocks}</Card>
            ) : (
              <div className="flex flex-col gap-6">{blocks}</div>
            )}
          </section>
        );
      })}
    </div>
  );
}

const none = <p className="text-body text-muted-foreground">None added yet.</p>;

// A field as content: text, badges, two-line items, do and don't, swatches or the logo.
function ReadValue({ fieldKey, fields }: { fieldKey: Key; fields: ProfileFields }) {
  const twoLine = (items: [string, string][]) =>
    items.length === 0 ? (
      none
    ) : (
      <ul className="flex flex-col gap-3">
        {items.map(([title, detail], i) => (
          <li key={i} className="flex flex-col">
            <span className="text-body font-medium">{title}</span>
            <span className="text-body text-muted-foreground">{detail}</span>
          </li>
        ))}
      </ul>
    );
  const badges = (items: string[]) =>
    items.length === 0 ? (
      none
    ) : (
      <ul className="flex flex-wrap gap-2">
        {items.map((it, i) => (
          <li key={i}>
            <Badge>{it}</Badge>
          </li>
        ))}
      </ul>
    );
  const lines = (items: string[], empty = none) =>
    items.length === 0 ? (
      empty
    ) : (
      <ul className="flex flex-col gap-1">
        {items.map((it, i) => (
          <li key={i} className="text-body">
            {it}
          </li>
        ))}
      </ul>
    );
  const muted = (text: string) => <p className="text-body text-muted-foreground">{text}</p>;

  switch (fieldKey) {
    case "name":
    case "tagline":
    case "description":
      return <p className="text-body">{fields[fieldKey].value}</p>;
    case "industry": {
      const { vertical, speciality } = fields.industry.value;
      return (
        <p className="text-body">
          {[industryLabel(vertical), speciality].filter(Boolean).join(", ")}
        </p>
      );
    }
    case "products":
      return twoLine(fields.products.value.map((p) => [p.name, p.description]));
    case "audiences":
      return twoLine(fields.audiences.value.map((a) => [a.who, a.wants]));
    case "offers":
      return twoLine(fields.offers.value.map((o) => [o.what, o.when]));
    case "usps":
      return badges(fields.usps.value);
    case "languages":
      return badges(fields.languages.value);
    case "hashtags":
      return badges(fields.hashtags.value.split(/\s+/).filter(Boolean));
    case "locations":
      return lines(fields.locations.value);
    case "competitors":
      return lines(
        fields.competitors.value,
        fields.competitors.source === "manual" ? none : muted("None mentioned on the site."),
      );
    case "fonts":
      return lines(fields.fonts.value, muted("No fonts found."));
    case "tone": {
      const t = fields.tone.value;
      const lists = [
        { title: "Do", items: t.dos, Icon: Check, tint: "text-success" },
        { title: "Don't", items: t.donts, Icon: X, tint: "text-destructive" },
      ];
      return (
        <div className="flex flex-col gap-4">
          <p className="text-body">{t.words}</p>
          <div className="grid gap-4 md:grid-cols-2">
            {lists.map(({ title, items, Icon, tint }) => (
              <div key={title} className="flex flex-col gap-2">
                <p className="text-caption font-medium text-muted-foreground">{title}</p>
                <ul className="flex flex-col gap-2">
                  {items.map((it, i) => (
                    <li key={i} className="flex items-start gap-2 text-body">
                      <Icon className={cn("mt-1 size-4 shrink-0", tint)} aria-hidden />
                      {it}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </div>
      );
    }
    case "colours":
      return (
        <ul className="flex flex-wrap gap-4">
          {fields.colours.value.map((hex, i) => (
            <li key={i} className="flex flex-col items-center gap-1">
              <span
                aria-hidden
                className="size-10 rounded-full ring-1 ring-border ring-inset"
                style={{ backgroundColor: HEX.test(hex) ? hex : undefined }}
              />
              <span className="text-caption tabular-nums">{hex}</span>
            </li>
          ))}
        </ul>
      );
    case "logo":
      return (
        <BrandMark
          name={fields.name.value}
          logo={fields.logo.value}
          colour={fields.colours.value.find((c) => HEX.test(c))}
          size={64}
          alt={`${fields.name.value} logo`}
        />
      );
  }
}

function AddButton({
  onClick,
  disabled,
  children,
}: {
  onClick: () => void;
  disabled?: boolean;
  children: React.ReactNode;
}) {
  return (
    <Button
      type="button"
      variant="secondary"
      size="sm"
      className="w-fit"
      onClick={onClick}
      disabled={disabled}
    >
      <Plus aria-hidden />
      {children}
    </Button>
  );
}

function TextList({
  items,
  onChange,
  addLabel,
  itemLabel,
  empty,
}: {
  items: string[];
  onChange: (items: string[]) => void;
  addLabel: string;
  itemLabel: string;
  empty?: string;
}) {
  return (
    <div className="flex max-w-xl flex-col gap-2">
      {items.length === 0 && empty && <p className="text-body text-muted-foreground">{empty}</p>}
      {items.map((item, i) => (
        <div key={i} className="flex items-center gap-2">
          <Input
            aria-label={`${itemLabel} ${i + 1}`}
            value={item}
            onChange={(e) => onChange(items.map((x, j) => (j === i ? e.target.value : x)))}
          />
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={`Remove ${item || itemLabel.toLowerCase()}`}
            onClick={() => onChange(items.filter((_, j) => j !== i))}
          >
            <X aria-hidden />
          </Button>
        </div>
      ))}
      <AddButton onClick={() => onChange([...items, ""])}>{addLabel}</AddButton>
    </div>
  );
}

function Rows<T>({
  items,
  onChange,
  blank,
  addLabel,
  removeLabel,
  render,
  min = 0,
  max = Infinity,
  minNote,
  maxNote,
}: {
  items: T[];
  onChange: (items: T[]) => void;
  blank: T;
  addLabel: string;
  removeLabel: (item: T) => string;
  render: (item: T, update: (item: T) => void) => React.ReactNode;
  min?: number;
  max?: number;
  minNote?: string;
  maxNote?: string;
}) {
  return (
    <div className="flex max-w-xl flex-col gap-2">
      {items.map((item, i) => (
        <div key={i} className="flex items-start gap-2">
          <div className="grid min-w-0 flex-1 gap-2 lg:grid-cols-2">
            {render(item, (next) => onChange(items.map((x, j) => (j === i ? next : x))))}
          </div>
          <DisabledReason reason={items.length <= min ? minNote : undefined}>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label={removeLabel(item)}
              disabled={items.length <= min}
              onClick={() => onChange(items.filter((_, j) => j !== i))}
            >
              <X aria-hidden />
            </Button>
          </DisabledReason>
        </div>
      ))}
      <div className="flex flex-wrap items-center gap-2">
        <AddButton onClick={() => onChange([...items, blank])} disabled={items.length >= max}>
          {addLabel}
        </AddButton>
        {items.length >= max && maxNote && (
          <span className="text-caption text-muted-foreground">{maxNote}</span>
        )}
      </div>
    </div>
  );
}

function LogoControl({
  logo,
  onChange,
}: {
  logo: string | null;
  onChange: (logo: string) => void;
}) {
  const input = React.useRef<HTMLInputElement>(null);
  return (
    <div className="flex items-center gap-4">
      <div className="flex size-24 shrink-0 items-center justify-center overflow-hidden rounded-md bg-background">
        {logo ? (
          // eslint-disable-next-line @next/next/no-img-element -- a local or just-picked file
          <img src={logo} alt="Current logo" className="size-full object-contain" />
        ) : (
          <span className="text-caption text-muted-foreground">No logo yet</span>
        )}
      </div>
      <Button type="button" variant="secondary" size="sm" onClick={() => input.current?.click()}>
        Replace logo
      </Button>
      <input
        ref={input}
        type="file"
        accept="image/*"
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) onChange(URL.createObjectURL(file));
        }}
      />
    </div>
  );
}
