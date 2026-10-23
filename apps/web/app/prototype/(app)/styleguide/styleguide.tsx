"use client";

import * as React from "react";
import { Copy, Ellipsis, Pencil, Trash2 } from "lucide-react";
import { BrandMark } from "@/components/brand/brand-mark";
import { BrandSheet, type SheetPhoto } from "@/components/brand/brand-sheet";
import {
  PrototypeAction,
  PrototypeStates,
  PrototypeSwitch,
} from "@/components/prototype/prototype-states";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Field, FieldDescription, FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Progress } from "@/components/ui/progress";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { inkOn } from "@/lib/brand-ink";
import { cn } from "@/lib/utils";

export type StyleguideBrand = {
  name: string;
  tagline: string;
  logo: string | null;
  colours: string[];
  fonts: string[];
  photos: SheetPhoto[];
};

const sections = ["Colours", "Type", "Spacing", "Radii", "Shadows", "Motion", "Components"];

const colourGroups: [string, string[]][] = [
  ["Surfaces", ["background", "card", "popover", "muted", "secondary", "accent"]],
  [
    "Text",
    [
      "foreground",
      "card-foreground",
      "popover-foreground",
      "muted-foreground",
      "secondary-foreground",
      "accent-foreground",
      "primary-foreground",
    ],
  ],
  ["Accent", ["primary", "primary-subtle", "link", "ring"]],
  [
    "Status",
    ["success", "success-subtle", "warning", "warning-subtle", "destructive", "destructive-subtle"],
  ],
  ["Lines", ["border", "input"]],
  ["Overlay", ["scrim"]],
  ["Charts", ["chart-1", "chart-2", "chart-3", "chart-4", "chart-5"]],
  [
    "Sidebar",
    [
      "sidebar",
      "sidebar-foreground",
      "sidebar-primary",
      "sidebar-primary-foreground",
      "sidebar-accent",
      "sidebar-accent-foreground",
      "sidebar-border",
      "sidebar-ring",
    ],
  ],
  ["On brand colour", ["on-brand-light", "on-brand-dark"]],
];
// Monograms on fixture brand colours, inked by the ink rule.
const sampleMonograms = [
  { name: "Nori Kitchen", colour: "#1F3A2E" },
  { name: "Paper Lane", colour: "#E9E2D0" },
  { name: "Pulse Club", colour: "#7B61FF" },
];

const typeScale = [
  {
    className: "text-display",
    sample: "Your week is planned",
    spec: "34 / 40 px, 700, -0.022em, display stack",
  },
  {
    className: "text-title",
    sample: "Needs review",
    spec: "24 / 30 px, 600, -0.016em, display stack",
  },
  {
    className: "text-headline",
    sample: "Nori Kitchen",
    spec: "20 / 26 px, 600, -0.01em, display stack",
  },
  {
    className: "text-body",
    sample: "Fresh yuzu ramen is back this weekend. Come early, it sells out.",
    spec: "16 / 24 px, 400 (500 for buttons, nav, menu items)",
  },
  {
    className: "text-caption",
    sample: "Instagram, Thu 22 Oct, 12:00",
    spec: "13 / 18 px, 400 (500 for labels, badges)",
  },
];

const tabularValues = ["1,204", "38.2%", "09:41", "111"];
const spacingSteps = [1, 2, 3, 4, 6, 8, 10, 12, 16];
// Radius by role: capsules mean press me, 10 px means type here, 20 px means a thing.
const radii = [
  {
    name: "full",
    className: "rounded-full",
    label: "full",
    use: "Buttons, chips, segments, badges",
  },
  { name: "sm", className: "rounded-sm", label: "sm, 6 px", use: "Checkbox, tooltip, small marks" },
  { name: "md", className: "rounded-md", label: "md, 10 px", use: "Fields, menu and nav items" },
  { name: "lg", className: "rounded-lg", label: "lg, 14 px", use: "Tiles, popovers, toasts" },
  { name: "xl", className: "rounded-xl", label: "xl, 20 px", use: "Cards, dialogs, sheets" },
];
const durations = [
  { label: "Fast 150 ms", className: "duration-(--duration-fast)" },
  { label: "Base 200 ms", className: "duration-(--duration-base)" },
  { label: "Slow 250 ms", className: "duration-(--duration-slow)" },
];

// Re-renders when the theme class on <html> changes; null while server rendering.
function subscribeToHtmlClass(onChange: () => void) {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
  return () => observer.disconnect();
}

function useIsDark() {
  return React.useSyncExternalStore(
    subscribeToHtmlClass,
    () => document.documentElement.classList.contains("dark"),
    () => null,
  );
}

function scrollToSection(event: React.MouseEvent<HTMLAnchorElement>, id: string) {
  event.preventDefault();
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.getElementById(id)?.scrollIntoView({ behavior: reduce ? "auto" : "smooth" });
  history.replaceState(null, "", `#${id}`);
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section id={title.toLowerCase()} className="flex scroll-mt-20 flex-col gap-4">
      <h2 className="text-title">{title}</h2>
      {children}
    </section>
  );
}

function Demo({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-4">
      <h3 className="text-headline">{title}</h3>
      <div className="flex flex-wrap items-start gap-6">{children}</div>
    </div>
  );
}

function State({
  label,
  className,
  children,
}: {
  label: string;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <div className={cn("flex min-w-0 flex-col gap-2", className)}>
      <p className="text-caption text-muted-foreground">{label}</p>
      {children}
    </div>
  );
}

// The production CSS minifier shortens hex (#000000 -> #000); show the full form DESIGN.md uses.
export function fullHex(value: string) {
  const v = value.trim().toUpperCase();
  return /^#[0-9A-F]{3,4}$/.test(v) ? `#${[...v.slice(1)].map((c) => c + c).join("")}` : v;
}

function Colours() {
  const dark = useIsDark();
  const value = (token: string) =>
    dark === null
      ? ""
      : fullHex(getComputedStyle(document.documentElement).getPropertyValue(`--${token}`));

  return (
    <Section title="Colours">
      <p className="text-body text-muted-foreground">
        {dark
          ? "Showing the dark theme. Change it from the theme menu."
          : "Showing the light theme. Change it from the theme menu."}
      </p>
      {colourGroups.map(([group, tokens]) => (
        <div key={group} className="flex flex-col gap-4">
          <h3 className="text-headline">{group}</h3>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-[repeat(auto-fill,minmax(160px,1fr))]">
            {tokens.map((token) => (
              <div key={token} className="flex min-w-0 flex-col gap-2">
                <div
                  className="h-16 rounded-sm border"
                  style={{ background: `var(--${token})` }}
                  aria-hidden
                />
                <p className="font-mono text-caption break-all">{`--${token}`}</p>
                <p className="text-caption text-muted-foreground tabular-nums">{value(token)}</p>
              </div>
            ))}
          </div>
          {group === "On brand colour" && (
            <div className="flex flex-col gap-3">
              <p className="max-w-2xl text-body text-muted-foreground">
                The ink rule: initials on a brand colour use whichever of the two inks contrasts
                more, so they always pass AA (4.58:1 at worst). Brand colours are content, never
                tokens.
              </p>
              <div className="flex flex-wrap gap-6">
                {sampleMonograms.map((m) => (
                  <div key={m.colour} className="flex flex-col items-center gap-2">
                    <BrandMark name={m.name} colour={m.colour} size={64} alt={m.name} />
                    <p className="text-caption tabular-nums">{m.colour}</p>
                    <p className="font-mono text-caption text-muted-foreground">{`--${inkOn(m.colour)}`}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      ))}
    </Section>
  );
}

function TypeScale() {
  return (
    <Section title="Type">
      <div className="flex flex-col gap-6">
        {typeScale.map((t) => (
          <div key={t.className} className="flex flex-col gap-1">
            <p className={t.className}>{t.sample}</p>
            <p className="text-caption text-muted-foreground">
              <span className="font-mono">{t.className}</span>, {t.spec}
            </p>
          </div>
        ))}
      </div>
      <div className="flex max-w-2xl flex-col gap-2">
        <h3 className="text-headline">Families</h3>
        <p className="text-body text-muted-foreground">
          Headings, and the display, title and headline sizes, use{" "}
          <span className="font-mono">--font-display</span>: SF Pro Display on Apple devices and
          Segoe UI Variable Display on Windows 11. Everything else uses{" "}
          <span className="font-mono">--font-sans</span>, their Text cuts. Both are system fonts, so
          nothing is downloaded.
        </p>
      </div>
      <div className="flex flex-col gap-2">
        <h3 className="text-headline">Tabular numerals</h3>
        <p className="text-body text-muted-foreground">
          Use <span className="font-mono">tabular-nums</span> for metrics, so digits line up.
        </p>
        <div className="grid w-fit grid-cols-2 gap-x-8 gap-y-1 text-body">
          <p className="text-caption text-muted-foreground">Proportional</p>
          <p className="text-caption text-muted-foreground">Tabular</p>
          {tabularValues.map((v) => (
            <React.Fragment key={v}>
              <p className="text-right">{v}</p>
              <p className="text-right tabular-nums">{v}</p>
            </React.Fragment>
          ))}
        </div>
      </div>
    </Section>
  );
}

function Spacing() {
  return (
    <Section title="Spacing">
      <p className="text-body text-muted-foreground">
        8-pt grid. Steps 1 and 3 are for inside components only.
      </p>
      <div className="flex flex-col gap-3">
        {spacingSteps.map((step) => (
          <div key={step} className="flex items-center gap-4">
            <p className="w-20 shrink-0 text-caption text-muted-foreground tabular-nums">
              {`${step}, ${step * 4} px`}
            </p>
            <div className="h-2 rounded-full bg-primary" style={{ width: step * 4 }} />
          </div>
        ))}
      </div>
    </Section>
  );
}

function Radii() {
  return (
    <Section title="Radii">
      <div className="grid grid-cols-2 gap-6 sm:grid-cols-[repeat(auto-fill,minmax(160px,1fr))]">
        {radii.map((r) => (
          <div key={r.name} className="flex flex-col gap-2">
            <div className={cn("h-16 w-24 bg-card", r.className)} />
            <p className="text-caption font-medium">{r.label}</p>
            <p className="text-caption text-muted-foreground">{r.use}</p>
          </div>
        ))}
      </div>
    </Section>
  );
}

function Shadows() {
  return (
    <Section title="Shadows">
      <p className="text-body text-muted-foreground">Only floating layers get a shadow.</p>
      <div className="flex flex-wrap gap-8">
        <div className="flex h-24 w-40 items-end rounded-lg border bg-popover p-3 shadow-popover">
          <p className="text-caption font-medium">Popover</p>
        </div>
        <div className="flex h-24 w-40 items-end rounded-xl border bg-popover p-3 shadow-overlay">
          <p className="text-caption font-medium">Overlay</p>
        </div>
      </div>
    </Section>
  );
}

function Motion() {
  const [moved, setMoved] = React.useState(false);
  return (
    <Section title="Motion">
      <div className="flex flex-col gap-3">
        {durations.map((d) => (
          <div key={d.label} className="flex flex-wrap items-center gap-4">
            <p className="w-24 shrink-0 text-body tabular-nums">{d.label}</p>
            <div className="relative h-4 w-50 rounded-full bg-secondary" aria-hidden>
              <div
                className={cn(
                  "absolute top-0 left-0 size-4 rounded-full bg-primary transition-transform ease-standard",
                  d.className,
                  moved && "translate-x-46",
                )}
              />
            </div>
          </div>
        ))}
        <div className="flex flex-wrap items-center gap-4">
          <p className="w-24 shrink-0 text-body">Easing</p>
          <p className="font-mono text-caption break-all">cubic-bezier(0.32, 0.72, 0, 1)</p>
        </div>
      </div>
      <Button
        variant="secondary"
        className="w-fit"
        aria-pressed={moved}
        onClick={() => setMoved((m) => !m)}
      >
        Play
      </Button>
    </Section>
  );
}

function Components({ brand }: { brand: StyleguideBrand }) {
  const { show } = useToast();
  const [source, setSource] = React.useState("all");
  const [goal, setGoal] = React.useState("conversions");
  const [failNext, setFailNext] = React.useState(false);
  const [infoOpen, setInfoOpen] = React.useState(true);
  const tryAgain = (
    <Button variant="secondary" size="sm" className="w-fit">
      Try again
    </Button>
  );

  return (
    <Section title="Components">
      <div className="flex flex-col gap-12">
        <Demo title="Button">
          <State label="Default">
            <Button>Approve</Button>
          </State>
          <State label="Secondary">
            <Button variant="secondary">Edit</Button>
          </State>
          <State label="Outline">
            <Button variant="outline">Preview</Button>
          </State>
          <State label="Ghost">
            <Button variant="ghost">Skip</Button>
          </State>
          <State label="Destructive">
            <Button variant="destructive">Delete</Button>
          </State>
          <State label="Link">
            <Button variant="link">Learn more</Button>
          </State>
          <State label="Small">
            <Button size="sm">Approve</Button>
          </State>
          <State label="Large">
            <Button size="lg">Approve</Button>
          </State>
          <State label="Icon">
            <Button variant="outline" size="icon" aria-label="Copy link">
              <Copy aria-hidden />
            </Button>
          </State>
          <State label="Disabled">
            <Button disabled>Approve</Button>
          </State>
          <State label="Loading">
            <Button loading>Saving</Button>
          </State>
        </Demo>

        <Demo title="Input">
          <State label="Default" className="w-full max-w-sm">
            <Field>
              <Label htmlFor="sg-website">Website</Label>
              <Input
                id="sg-website"
                type="url"
                placeholder="https://example.com"
                aria-describedby="sg-website-help"
              />
              <FieldDescription id="sg-website-help">
                We read your public pages to build the brand profile.
              </FieldDescription>
            </Field>
          </State>
          <State label="Invalid" className="w-full max-w-sm">
            <Field>
              <Label htmlFor="sg-website-invalid">Brand website</Label>
              <Input
                id="sg-website-invalid"
                defaultValue="nori kitchen"
                aria-invalid
                aria-describedby="sg-website-error"
              />
              <FieldError id="sg-website-error">
                Enter a full web address, like https://norikitchen.example.
              </FieldError>
            </Field>
          </State>
          <State label="Disabled" className="w-full max-w-sm">
            <Field disabled>
              <Label htmlFor="sg-workspace">Workspace ID</Label>
              <Input id="sg-workspace" defaultValue="ws-sato" disabled />
            </Field>
          </State>
        </Demo>

        <Demo title="Textarea">
          <State label="Default" className="w-full max-w-sm">
            <Field>
              <Label htmlFor="sg-caption">Caption</Label>
              <Textarea
                id="sg-caption"
                defaultValue="Fresh yuzu ramen is back this weekend. Come early, it sells out."
              />
            </Field>
          </State>
          <State label="Invalid" className="w-full max-w-sm">
            <Field>
              <Label htmlFor="sg-caption-invalid">Caption</Label>
              <Textarea id="sg-caption-invalid" aria-invalid aria-describedby="sg-caption-error" />
              <FieldError id="sg-caption-error">Add a caption.</FieldError>
            </Field>
          </State>
          <State label="Disabled" className="w-full max-w-sm">
            <Field disabled>
              <Label htmlFor="sg-caption-disabled">Caption</Label>
              <Textarea
                id="sg-caption-disabled"
                defaultValue="Yuzu shio ramen is back for the weekend."
                disabled
              />
            </Field>
          </State>
        </Demo>

        <Demo title="Label">
          <State label="With a field" className="w-full max-w-sm">
            <p className="text-body text-muted-foreground">
              Every field above and below has a label, 8 px above its control.
            </p>
          </State>
        </Demo>

        <Demo title="Select">
          {(["Default", "Invalid", "Disabled"] as const).map((state) => (
            <State key={state} label={state} className="w-full max-w-sm">
              <Field disabled={state === "Disabled"}>
                <Label htmlFor={`sg-timezone-${state}`}>Timezone</Label>
                <Select disabled={state === "Disabled"}>
                  <SelectTrigger
                    id={`sg-timezone-${state}`}
                    aria-invalid={state === "Invalid" || undefined}
                    aria-describedby={state === "Invalid" ? "sg-timezone-error" : undefined}
                  >
                    <SelectValue placeholder="Choose a timezone" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="Europe/London">Europe/London</SelectItem>
                    <SelectItem value="America/New_York">America/New_York</SelectItem>
                    <SelectItem value="Asia/Tokyo">Asia/Tokyo</SelectItem>
                  </SelectContent>
                </Select>
                {state === "Invalid" && (
                  <FieldError id="sg-timezone-error">Choose a timezone.</FieldError>
                )}
              </Field>
            </State>
          ))}
        </Demo>

        <Demo title="Checkbox">
          <State label="Off">
            <div className="flex min-h-11 items-center gap-3">
              <Checkbox id="sg-hashtags" />
              <Label htmlFor="sg-hashtags" className="text-body font-normal">
                Include hashtags
              </Label>
            </div>
          </State>
          <State label="On">
            <div className="flex min-h-11 items-center gap-3">
              <Checkbox id="sg-location" defaultChecked />
              <Label htmlFor="sg-location" className="text-body font-normal">
                Include location
              </Label>
            </div>
          </State>
          <State label="Invalid">
            <div className="flex flex-col gap-1">
              <div className="flex min-h-11 items-center gap-3">
                <Checkbox id="sg-rights" aria-invalid aria-describedby="sg-rights-error" />
                <Label htmlFor="sg-rights" className="text-body font-normal">
                  I have the right to post these photos
                </Label>
              </div>
              <FieldError id="sg-rights-error">
                Confirm you have the right to post these photos.
              </FieldError>
            </div>
          </State>
          <State label="Disabled">
            <div className="flex min-h-11 items-center gap-3">
              <Checkbox id="sg-instagram" disabled />
              <Label htmlFor="sg-instagram" className="text-body font-normal">
                Post to Instagram
              </Label>
            </div>
          </State>
        </Demo>

        <Demo title="Switch">
          <State label="Off">
            <div className="flex min-h-11 items-center gap-3">
              <Switch id="sg-review-email" />
              <Label htmlFor="sg-review-email" className="text-body font-normal">
                Email me when posts need review
              </Label>
            </div>
          </State>
          <State label="On">
            <div className="flex min-h-11 items-center gap-3">
              <Switch id="sg-summary-email" defaultChecked />
              <Label htmlFor="sg-summary-email" className="text-body font-normal">
                Email me a weekly summary
              </Label>
            </div>
          </State>
          <State label="Disabled">
            <div className="flex min-h-11 items-center gap-3">
              <Switch id="sg-autopilot" disabled />
              <Label htmlFor="sg-autopilot" className="text-body font-normal">
                Autopilot
              </Label>
            </div>
          </State>
        </Demo>

        <Demo title="Tabs">
          <State label="Default">
            <Tabs defaultValue="week">
              <TabsList>
                <TabsTrigger value="week">Week</TabsTrigger>
                <TabsTrigger value="month">Month</TabsTrigger>
              </TabsList>
              <TabsContent value="week">Week view</TabsContent>
              <TabsContent value="month">Month view</TabsContent>
            </Tabs>
          </State>
          <State label="Disabled tab">
            <Tabs defaultValue="week">
              <TabsList>
                <TabsTrigger value="week">Week</TabsTrigger>
                <TabsTrigger value="month">Month</TabsTrigger>
                <TabsTrigger value="year" disabled>
                  Year
                </TabsTrigger>
              </TabsList>
              <TabsContent value="week">Week view</TabsContent>
              <TabsContent value="month">Month view</TabsContent>
            </Tabs>
          </State>
        </Demo>

        <Demo title="Toggle group">
          <State label="Single (filter chips)">
            <ToggleGroup
              type="single"
              aria-label="Source"
              value={source}
              onValueChange={(v) => v && setSource(v)}
            >
              <ToggleGroupItem value="all">All sources</ToggleGroupItem>
              <ToggleGroupItem value="owner">From the owner</ToggleGroupItem>
              <ToggleGroupItem value="generated">AI generated</ToggleGroupItem>
            </ToggleGroup>
          </State>
          <State label="Multiple (days)">
            <ToggleGroup type="multiple" aria-label="Days" defaultValue={["thu", "fri"]}>
              <ToggleGroupItem value="wed" aria-label="Wednesday">
                Wed
              </ToggleGroupItem>
              <ToggleGroupItem value="thu" aria-label="Thursday">
                Thu
              </ToggleGroupItem>
              <ToggleGroupItem value="fri" aria-label="Friday">
                Fri
              </ToggleGroupItem>
              <ToggleGroupItem value="sat" aria-label="Saturday" disabled>
                Sat
              </ToggleGroupItem>
            </ToggleGroup>
          </State>
        </Demo>

        <Demo title="Radio group">
          <State label="Choice cards" className="w-full max-w-2xl">
            <RadioGroup
              aria-label="Main goal"
              value={goal}
              onValueChange={setGoal}
              className="sm:grid-cols-3"
            >
              <RadioGroupItem
                value="awareness"
                title="Awareness"
                description="Get known by more people nearby."
              />
              <RadioGroupItem
                value="conversions"
                title="Conversions"
                description="Get bookings or orders."
              />
              <RadioGroupItem
                value="sales"
                title="Sales"
                description="Sell products online."
                disabled
              />
            </RadioGroup>
          </State>
        </Demo>

        <Demo title="Brand mark">
          {([24, 32, 40, 64, 96] as const).map((size) => (
            <State key={size} label={`Logo, ${size} px`}>
              <BrandMark name={brand.name} logo={brand.logo} size={size} alt={brand.name} />
            </State>
          ))}
          <State label="Monogram on the brand colour">
            <BrandMark name={brand.name} colour={brand.colours[0]} size={64} alt={brand.name} />
          </State>
          <State label="No logo or colour">
            <BrandMark name="Fresh Start" size={64} alt="Fresh Start" />
          </State>
        </Demo>

        <Demo title="Brand sheet">
          <State label="Complete" className="w-full">
            <BrandSheet {...brand} />
          </State>
          <State label="Forming, nothing found yet" className="w-full">
            <BrandSheet
              {...brand}
              forming={{
                name: false,
                tagline: false,
                colours: false,
                logo: false,
                fonts: false,
                photos: 0,
              }}
            />
          </State>
        </Demo>

        <Demo title="Prototype states">
          <State label="The floating pill, bottom right of this page" className="max-w-xl">
            <p className="text-body text-muted-foreground">
              Every prototype screen has one. It opens a popover on desktop and a sheet on a phone,
              with the states clicks can&apos;t reach. It is the last Tab stop and never covers the
              primary action.
            </p>
          </State>
          <PrototypeStates hint="A sample of the controls a screen puts here.">
            <PrototypeSwitch label="Fail the next file" checked={failNext} onChange={setFailNext} />
            <PrototypeAction onClick={() => show({ title: "Sample state shown" })}>
              Show a sample state
            </PrototypeAction>
          </PrototypeStates>
        </Demo>

        <Demo title="Badge">
          <State label="Neutral">
            <Badge>Draft</Badge>
          </State>
          <State label="Accent">
            <Badge variant="accent">Scheduled</Badge>
          </State>
          <State label="Success">
            <Badge variant="success">Published</Badge>
          </State>
          <State label="Warning">
            <Badge variant="warning">Needs review</Badge>
          </State>
          <State label="Danger">
            <Badge variant="danger">Failed</Badge>
          </State>
        </Demo>

        <Demo title="Card">
          <State label="Default" className="w-full max-w-80">
            <Card>
              <CardHeader>
                <CardTitle>Next post</CardTitle>
                <CardDescription>Instagram, Thu 22 Oct, 12:00</CardDescription>
              </CardHeader>
              <CardContent>Yuzu shio ramen is back for the weekend.</CardContent>
              <CardFooter>
                <Button variant="secondary">Open</Button>
              </CardFooter>
            </Card>
          </State>
          <State label="Loading" className="w-full max-w-80">
            <Card aria-busy="true">
              <span className="sr-only">Loading</span>
              <CardHeader className="gap-2">
                <Skeleton className="h-6 w-32" />
                <Skeleton className="h-5 w-48" />
              </CardHeader>
              <Skeleton className="h-5 w-full" />
              <Skeleton className="h-11 w-20 lg:h-9" />
            </Card>
          </State>
        </Demo>

        <Demo title="Avatar">
          <State label="User, 24 px">
            <Avatar size="sm">
              <AvatarFallback>MS</AvatarFallback>
            </Avatar>
          </State>
          <State label="User, 32 px">
            <Avatar>
              <AvatarFallback>MS</AvatarFallback>
            </Avatar>
          </State>
          <State label="User, 40 px">
            <Avatar size="lg">
              <AvatarFallback>MS</AvatarFallback>
            </Avatar>
          </State>
          <State label="Brand">
            <Avatar size="sm" shape="square">
              <AvatarFallback>NK</AvatarFallback>
            </Avatar>
          </State>
          <State label="Fallback (no photo)">
            <Avatar size="lg" shape="square">
              <AvatarFallback>NK</AvatarFallback>
            </Avatar>
          </State>
        </Demo>

        <Demo title="Separator">
          <State label="Horizontal">
            <div className="flex w-48 flex-col gap-2 text-body">
              <span>Calendar</span>
              <Separator />
              <span>Assets</span>
            </div>
          </State>
          <State label="Vertical">
            <div className="flex h-6 items-center gap-3 text-body">
              <span>Calendar</span>
              <Separator orientation="vertical" />
              <span>Assets</span>
            </div>
          </State>
        </Demo>

        <Demo title="Skeleton">
          <State label="Line" className="w-full max-w-64">
            <div aria-busy="true" className="flex flex-col gap-2">
              <span className="sr-only">Loading</span>
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-4 w-2/3" />
            </div>
          </State>
          <State label="Block" className="w-full max-w-64">
            <div aria-busy="true">
              <span className="sr-only">Loading</span>
              <Skeleton className="aspect-video w-full" />
            </div>
          </State>
        </Demo>

        <Demo title="Progress">
          {[
            { value: 0, label: "0 of 30 pages" },
            { value: 40, label: "12 of 30 pages" },
            { value: 100, label: "30 of 30 pages" },
          ].map((p) => (
            <State key={p.value} label={`${p.value} %`} className="w-full max-w-72">
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between gap-4">
                  <p className="text-caption font-medium">Reading your website</p>
                  <p className="text-caption text-muted-foreground tabular-nums">{p.label}</p>
                </div>
                <Progress value={p.value} aria-label="Reading your website" />
              </div>
            </State>
          ))}
        </Demo>

        <Demo title="Tooltip">
          <State label="Opened by trigger">
            <Tooltip>
              <TooltipTrigger asChild>
                <Button variant="outline" size="icon" aria-label="Copy link">
                  <Copy aria-hidden />
                </Button>
              </TooltipTrigger>
              <TooltipContent>Copy link</TooltipContent>
            </Tooltip>
          </State>
        </Demo>

        <Demo title="Popover">
          <State label="Opened by trigger">
            <Popover>
              <PopoverTrigger asChild>
                <Button variant="outline">What is a pillar?</Button>
              </PopoverTrigger>
              <PopoverContent>
                A content pillar is a theme your posts return to, like Behind the scenes or New
                dishes.
              </PopoverContent>
            </Popover>
          </State>
        </Demo>

        <Demo title="Dropdown menu">
          <State label="Opened by trigger">
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="outline">
                  <Ellipsis aria-hidden />
                  Post actions
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start">
                <DropdownMenuItem>
                  <Pencil aria-hidden />
                  Edit
                </DropdownMenuItem>
                <DropdownMenuItem>
                  <Copy aria-hidden />
                  Duplicate
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem variant="destructive">
                  <Trash2 aria-hidden />
                  Delete
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </State>
        </Demo>

        <Demo title="Dialog">
          <State label="Opened by trigger">
            <Dialog>
              <DialogTrigger asChild>
                <Button variant="outline">Rename brand</Button>
              </DialogTrigger>
              <DialogContent>
                <DialogHeader>
                  <DialogTitle>Rename brand</DialogTitle>
                  <DialogDescription>
                    This name shows across the app and in emails.
                  </DialogDescription>
                </DialogHeader>
                <Field className="max-w-none">
                  <Label htmlFor="sg-brand-name">Brand name</Label>
                  <Input id="sg-brand-name" defaultValue="Nori Kitchen" />
                </Field>
                <DialogFooter>
                  <DialogClose asChild>
                    <Button variant="secondary">Cancel</Button>
                  </DialogClose>
                  <DialogClose asChild>
                    <Button>Save</Button>
                  </DialogClose>
                </DialogFooter>
              </DialogContent>
            </Dialog>
          </State>
        </Demo>

        <Demo title="Alert dialog">
          <State label="Opened by trigger">
            <AlertDialog>
              <AlertDialogTrigger asChild>
                <Button variant="destructive">Delete draft</Button>
              </AlertDialogTrigger>
              <AlertDialogContent>
                <AlertDialogHeader>
                  <AlertDialogTitle>Delete this draft?</AlertDialogTitle>
                  <AlertDialogDescription>
                    The draft and its images are removed. This can&apos;t be undone.
                  </AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                  <AlertDialogCancel>Cancel</AlertDialogCancel>
                  <AlertDialogAction variant="destructive">Delete draft</AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
          </State>
        </Demo>

        <Demo title="Sheet">
          <State label="Side">
            <Sheet>
              <SheetTrigger asChild>
                <Button variant="outline">Open side sheet</Button>
              </SheetTrigger>
              <SheetContent side="right">
                <SheetHeader>
                  <SheetTitle>Details</SheetTitle>
                  <SheetDescription>
                    Side sheets show details next to the page you&apos;re on.
                  </SheetDescription>
                </SheetHeader>
              </SheetContent>
            </Sheet>
          </State>
          <State label="Bottom">
            <Sheet>
              <SheetTrigger asChild>
                <Button variant="outline">Open bottom sheet</Button>
              </SheetTrigger>
              <SheetContent side="bottom">
                <SheetHeader>
                  <SheetTitle>Details</SheetTitle>
                  <SheetDescription>
                    Bottom sheets hold short lists and actions on a phone.
                  </SheetDescription>
                </SheetHeader>
              </SheetContent>
            </Sheet>
          </State>
        </Demo>

        <Demo title="Toast">
          <State label="Default">
            <Button
              variant="outline"
              onClick={() =>
                show({
                  title: "Post moved to Tuesday",
                  action: { label: "Undo", altText: "Undo the move" },
                })
              }
            >
              Show toast
            </Button>
          </State>
          <State label="Success">
            <Button
              variant="outline"
              onClick={() => show({ title: "Changes saved", variant: "success" })}
            >
              Show success toast
            </Button>
          </State>
          <State label="Error">
            <Button
              variant="outline"
              onClick={() =>
                show({
                  title: "Couldn't save changes",
                  description: "Check your connection and try again.",
                  variant: "error",
                })
              }
            >
              Show error toast
            </Button>
          </State>
        </Demo>

        <Demo title="Banner">
          <div className="flex w-full flex-col gap-4">
            <State label="Info">
              {infoOpen ? (
                <Banner
                  title="Sample data"
                  description="Everything in the prototype is sample data. Nothing is saved."
                  onDismiss={() => setInfoOpen(false)}
                />
              ) : (
                <Button variant="link" className="w-fit px-0" onClick={() => setInfoOpen(true)}>
                  Show the info banner again
                </Button>
              )}
            </State>
            <State label="Warning, offline">
              <Banner
                variant="warning"
                title="You're offline"
                description="Check your connection, then try again."
                action={tryAgain}
              />
            </State>
            <State label="Warning, timeout">
              <Banner
                variant="warning"
                title="This is taking longer than usual"
                description="The server didn't answer in time. Try again in a moment."
                action={tryAgain}
              />
            </State>
            <State label="Danger">
              <Banner
                variant="danger"
                title="Couldn't load brands"
                description="Something went wrong on our side. Try again, or come back later."
                action={tryAgain}
              />
            </State>
          </div>
        </Demo>
      </div>
    </Section>
  );
}

export function Styleguide({ brand }: { brand: StyleguideBrand }) {
  return (
    <div className="flex flex-col gap-12">
      <div className="flex flex-col gap-4">
        <div className="flex flex-col gap-2">
          <h1 className="text-display">Styleguide</h1>
          <p className="text-body text-muted-foreground">
            The tokens and components every screen is built from.
          </p>
        </div>
        <div className="flex flex-wrap gap-x-4 gap-y-2">
          {sections.map((s) => (
            <a
              key={s}
              href={`#${s.toLowerCase()}`}
              onClick={(e) => scrollToSection(e, s.toLowerCase())}
              className="text-body text-link underline-offset-4 hover:underline"
            >
              {s}
            </a>
          ))}
        </div>
      </div>
      <Colours />
      <TypeScale />
      <Spacing />
      <Radii />
      <Shadows />
      <Motion />
      <Components brand={brand} />
    </div>
  );
}
