"use client";

import * as React from "react";
import { Plus, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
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
import { EvidencePopover, confidenceLevel } from "./evidence-popover";
import { industries, type ProfileFields } from "./types";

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

// One block per BrandProfile field (FR-B4), each with its confidence and evidence. Controlled:
// `saved` is the version the edits started from, so edited fields read "Edited by you".
export function ProfileForm({
  fields,
  saved,
  errors,
  onChange,
}: {
  fields: ProfileFields;
  saved: ProfileFields;
  errors: ProfileErrors;
  onChange: (fields: ProfileFields) => void;
}) {
  const id = React.useId();
  const set = <K extends Key>(key: K, value: ProfileFields[K]["value"]) =>
    onChange({ ...fields, [key]: { ...fields[key], value } });

  const block = (key: Key, control: React.ReactNode, labelFor?: string) => {
    const f = fields[key];
    const edited = !same(f.value, saved[key].value);
    const low = isLow(fields, saved, key);
    return (
      <div
        key={key}
        id={`field-${key}`}
        className="flex flex-col gap-2"
        // Single controls take the label directly; lists are labelled as a group.
        role={labelFor ? undefined : "group"}
        aria-labelledby={labelFor ? undefined : `${id}-${key}`}
      >
        <div className="flex flex-wrap items-center gap-2">
          <Label id={`${id}-${key}`} htmlFor={labelFor}>
            {fieldLabels[key]}
          </Label>
          {edited ? (
            <span className="text-caption text-muted-foreground">Edited by you</span>
          ) : f.source === "manual" ? (
            <span className="text-caption text-muted-foreground">Added by you</span>
          ) : low ? (
            <Badge variant="warning">Low confidence</Badge>
          ) : (
            <span className="text-caption text-muted-foreground">
              {`${confidenceLevel(f.confidence)} confidence`}
            </span>
          )}
          {f.source === "crawl" && f.evidence && (
            <EvidencePopover
              field={fieldLabels[key]}
              evidence={f.evidence}
              confidence={f.confidence}
            />
          )}
        </div>
        {control}
        {low && (
          <FieldDescription>
            We weren&apos;t sure about this. Check it before you rely on it.
          </FieldDescription>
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
          aria-invalid={Boolean(errors.name) || undefined}
          aria-describedby={errors.name ? `${id}-name-error` : undefined}
          onChange={(e) => set("name", e.target.value)}
        />
        {errors.name && <FieldError id={`${id}-name-error`}>{errors.name}</FieldError>}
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
                aria-invalid={Boolean(errors.colours?.[i]) || undefined}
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
            {errors.colours?.[i] && <FieldError>{errors.colours[i]}</FieldError>}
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
      {profileSections.map((s) => (
        <section
          key={s.id}
          id={`section-${s.id}`}
          aria-labelledby={`${id}-${s.id}`}
          className="flex scroll-mt-20 flex-col gap-6"
        >
          <h2 id={`${id}-${s.id}`} className="text-title">
            {s.title}
          </h2>
          {s.keys.map((key) =>
            block(key, controls[key], single.includes(key) ? inputId(key) : undefined),
          )}
        </section>
      ))}
    </div>
  );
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
  maxNote?: string;
}) {
  return (
    <div className="flex max-w-xl flex-col gap-2">
      {items.map((item, i) => (
        <div key={i} className="flex items-start gap-2">
          <div className="grid min-w-0 flex-1 gap-2 lg:grid-cols-2">
            {render(item, (next) => onChange(items.map((x, j) => (j === i ? next : x))))}
          </div>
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
