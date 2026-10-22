# AutoMarketer design system

Binding for every web change (see `CLAUDE.md` and `docs/PRODUCT.md` §12). The living version is
the styleguide at `/prototype/styleguide`; this file and `apps/web/app/globals.css` must agree.
Design jobs (D2–D4) append their screens under [Screens](#screens).

## Principles

From PRODUCT.md §12.2: modern, calm, clear.

1. **Content first.** The shell is quiet (neutral surfaces, no colour except the current item), so
   posts, images and numbers carry the page. One primary (filled accent) button per view.
2. **Hierarchy by type and space.** Five type sizes, an 8-pt grid, surface shifts (`card` on
   `background`) before borders. Borders only for controls, separators and floating layers.
3. **One accent.** The `#0A84FF` family (token `--primary`) for primary actions, links, the current
   destination and focus. Green, amber and red only for status. No gradients.
4. **AA by construction.** Every foreground/background pair the components use is listed under
   [Contrast](#contrast) and asserted by a test, in both themes.
5. **Calm motion.** 150–250 ms, one easing, only for state changes and overlays; off under reduced
   motion. 44 px touch targets at phone width and a visible 2 px focus ring everywhere.
6. **Dark mode is designed**, not inverted: a black page, `#1C1C1E` cards and lighter popovers.

## Tokens

All tokens live in `apps/web/app/globals.css`. Raw values go in `:root` (light) and `.dark`;
`@theme` / `@theme inline` map them to Tailwind utilities (`bg-card`, `text-link`,
`shadow-popover`, `text-title`, `ease-standard`, …). Dark mode is the `dark` class on `<html>`.
`:root` sets `color-scheme: light` and `.dark` sets `color-scheme: dark`, so scrollbars and native
controls match. Use tokens only: no one-off colours, sizes or shadows.

Naming trap: shadcn's `--accent` is the neutral hover/selected surface. The brand accent colour is
`--primary` (fill) with `--link` (accent text) and `--ring` (focus).

### Colour

| Token | Light | Dark | Used for |
|---|---|---|---|
| `--background` | `#FFFFFF` | `#000000` | page, top bar, tab bar, input fill |
| `--foreground` | `#1D1D1F` | `#F5F5F7` | body text, headings, icons |
| `--card` | `#F5F5F7` | `#1C1C1E` | grouped surfaces (Card, sidebar) |
| `--card-foreground` | `#1D1D1F` | `#F5F5F7` | text on card |
| `--popover` | `#FFFFFF` | `#2C2C2E` | Popover, DropdownMenu, Select, Dialog, Sheet, Toast |
| `--popover-foreground` | `#1D1D1F` | `#F5F5F7` | text on popover |
| `--primary` | `#0066CC` | `#0071E3` | accent fill: primary Button, Progress, Switch on, Checkbox on |
| `--primary-foreground` | `#FFFFFF` | `#FFFFFF` | text and icons on `--primary` |
| `--primary-subtle` | `#E8F1FB` | `#0A2540` | accent Badge, info Banner |
| `--link` | `#0066CC` | `#409CFF` | accent text: links, current tab-bar item, current sidebar icon |
| `--secondary` | `#E8E8ED` | `#3A3A3C` | secondary Button, Tabs track, Skeleton, Progress track, neutral Badge, avatar fallback |
| `--secondary-foreground` | `#1D1D1F` | `#F5F5F7` | text on secondary |
| `--muted` | `#F5F5F7` | `#1C1C1E` | quiet fills (same as card) |
| `--muted-foreground` | `#636366` | `#AEAEB2` | secondary text, helper text, placeholders, inactive tab-bar items |
| `--accent` | `#E8E8ED` | `#3A3A3C` | hover/selected surface: menu item highlight, ghost hover |
| `--accent-foreground` | `#1D1D1F` | `#F5F5F7` | text on accent |
| `--destructive` | `#D70015` | `#FF6961` | danger text and icons, invalid borders, error text |
| `--destructive-subtle` | `#FCE8EA` | `#3A1214` | destructive Button fill, danger Badge and Banner, highlighted destructive menu item |
| `--success` | `#1E7B34` | `#30D158` | success text and icons |
| `--success-subtle` | `#E8F5EC` | `#0F2E19` | success Badge |
| `--warning` | `#B25000` | `#FF9F0A` | warning text and icons |
| `--warning-subtle` | `#FDF0E3` | `#33240A` | warning Badge, warning Banner |
| `--border` | `#E8E8ED` | `#38383A` | separators, bar hairlines, popover edges (decorative) |
| `--input` | `#86868B` | `#7C7C80` | control borders: Input, Textarea, Select, Checkbox off, Switch off |
| `--ring` | `#0066CC` | `#0A84FF` | focus ring |
| `--scrim` | `#0000004D` | `#00000099` | backdrop behind Dialog, AlertDialog, Sheet |
| `--chart-1` | `#0066CC` | `#0A84FF` | reserved for D4 data-viz |
| `--chart-2` | `#636366` | `#AEAEB2` | reserved for D4 |
| `--chart-3` | `#86868B` | `#7C7C80` | reserved for D4 |
| `--chart-4` | `#AEAEB2` | `#636366` | reserved for D4 |
| `--chart-5` | `#D2D2D7` | `#48484A` | reserved for D4 |
| `--sidebar` | `#F5F5F7` | `#1C1C1E` | sidebar surface (= card) |
| `--sidebar-foreground` | `#1D1D1F` | `#F5F5F7` | sidebar text |
| `--sidebar-primary` | `#0066CC` | `#0071E3` | (= primary) |
| `--sidebar-primary-foreground` | `#FFFFFF` | `#FFFFFF` | (= primary-foreground) |
| `--sidebar-accent` | `#E8E8ED` | `#3A3A3C` | current and hovered nav item (= accent) |
| `--sidebar-accent-foreground` | `#1D1D1F` | `#F5F5F7` | (= accent-foreground) |
| `--sidebar-border` | `#E8E8ED` | `#38383A` | (= border) |
| `--sidebar-ring` | `#0066CC` | `#0A84FF` | (= ring) |

The accent family: `#0A84FF` itself fails AA with white text (3.65:1) and as text on the dark
popover, so light mode uses `#0066CC` for fill, link and ring; dark mode uses `#0071E3` for fill
(white on it 4.70:1), keeps `#0A84FF` for the focus ring (5.76:1 on black) and `#409CFF` for accent
text. All are the same blue family. Light `--muted-foreground` is `#636366` because `#6E6E73` fails
on `#E8E8ED`. In dark, `--accent` and `--secondary` (`#3A3A3C`) are one step lighter than
`--popover` (`#2C2C2E`), so menu highlights, the current More-sheet row and secondary buttons
stay visible on floating layers; dark `--muted-foreground` is `#AEAEB2` so it still passes on that
highlight. Never give a fill the same value as the surface it sits on. Destructive buttons are tinted (`--destructive-subtle` fill, red text), never solid
red: white on dark red fails AA.

The production CSS minifier may shorten hex values (`#000000` → `#000`); the styleguide shows the
full form used here.

### Contrast

Text pairs need 4.5:1; the focus ring and control borders (`--input`) need 3:1.
`apps/web/app/globals.test.ts` asserts every pair below in both themes.

| Pair | Light | Dark |
|---|---|---|
| foreground on background / card / popover | 16.83 / 15.46 / 16.83 | 19.29 / 15.63 / 12.80 |
| muted-foreground on background / card / popover / accent | 5.99 / 5.50 / 5.99 / 4.90 | 9.50 / 7.69 / 6.30 / 5.13 |
| primary-foreground on primary | 5.57 | 4.70 |
| secondary-foreground on secondary | 13.78 | 10.42 |
| link on background / card / popover / primary-subtle | 5.57 / 5.11 / 5.57 / 4.88 | 7.42 / 6.01 / 4.92 / 5.49 |
| destructive on background / card / destructive-subtle | 5.38 / 4.94 / 4.58 | 7.45 / 6.03 / 5.83 |
| success on background / card / success-subtle | 5.33 / 4.90 / 4.75 | 10.39 / 8.42 / 7.29 |
| warning on background / card / warning-subtle | 5.20 / 4.77 / 4.64 | 10.22 / 8.28 / 7.31 |
| background on foreground (Tooltip) | 16.83 | 19.29 |
| ring on background / card / popover (≥ 3) | 5.57 / 5.11 / 5.57 | 5.76 / 4.66 / 3.82 |
| input on background / card / popover (≥ 3) | 3.62 / 3.33 / 3.62 | 5.05 / 4.09 / 3.35 |

Rules that keep it true:
- Status colours (`success`, `warning`, `destructive`) appear as text only on background, card,
  popover or their own `-subtle` fill, never on `accent` or `secondary`.
- Accent text is always `--link`, never `--primary` (in dark, `#0071E3` text fails).
- Banner text is `foreground`; only the icon is coloured.
- Disabled controls (50 % opacity) are exempt per WCAG.

### Type

Font stack (`--font-sans`): `-apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI",
Roboto, Inter, "Helvetica Neue", Arial, sans-serif`. Mono (`--font-mono`, token names only):
`ui-monospace, "SF Mono", "Cascadia Mono", Menlo, monospace`. Each size is defined in `@theme`
with its line height, tracking and weight, so one class sets all four.

| Utility | Size / line height | Tracking | Weight | Used for |
|---|---|---|---|---|
| `text-display` | 34 / 40 px | -0.022em | 700 | page title (one `h1` per page) |
| `text-title` | 24 / 30 px | -0.016em | 600 | section heading (`h2`), not-designed-yet heading |
| `text-headline` | 20 / 26 px | -0.01em | 600 | card, dialog, sheet and sub-section titles (`h3`) |
| `text-body` | 16 / 24 px (1.5) | 0 | 400 (500 for buttons, nav, menu items) | everything else, inputs (16 px stops iOS zoom) |
| `text-caption` | 13 / 18 px | 0 | 400 (500 for labels, badges) | labels, helper and error text, badges, tab-bar labels, metadata |

Same sizes at phone and desktop. Metrics use Tailwind's `tabular-nums` (the tabular-numerals
utility). New code uses only these five `text-*` sizes; Tailwind's defaults (`text-sm`, `text-xs`,
…) remain only for the root `/` page, and `components/` and `app/prototype/` must not use them.
`lib/utils.ts` teaches `cn` these sizes so `text-body` is not merged away as a colour.

### Spacing

Tailwind's default 4 px `--spacing`. Allowed steps: `2` 8 px, `4` 16, `6` 24, `8` 32, `10` 40,
`12` 48, `16` 64, plus `1` 4 px and `3` 12 px inside components only. Page gutter 16 px on a phone,
32 px on desktop; 48 px between sections; 16 px between a heading and its content.

### Radii

`--radius-sm: 6px`, `--radius-md: 10px`, `--radius-lg: 14px`, `--radius-xl: 20px`;
`--radius-2xl/3xl/4xl` are capped at 20px; `--radius: 10px`.

| Radius | Used for |
|---|---|
| `rounded-sm` 6 | Checkbox, Tooltip, Tabs trigger, brand avatar, swatch chips |
| `rounded-md` 10 | Button, Input, Textarea, Select trigger, menu items, nav items, Tabs track |
| `rounded-lg` 14 | Card, Popover, DropdownMenu, Select content, Toast, Banner |
| `rounded-xl` 20 | Dialog, AlertDialog, bottom Sheet top corners |
| `rounded-full` | user Avatar, Badge, Switch, Progress |

### Elevation

Only floating layers get a shadow. Values are `--elevation-popover` and `--elevation-overlay` in
`:root`/`.dark`, mapped to `shadow-popover` and `shadow-overlay`.

| Utility | Light | Dark | Used for |
|---|---|---|---|
| `shadow-popover` | `0 1px 3px rgb(0 0 0 / .06), 0 8px 24px rgb(0 0 0 / .10)` | `0 1px 3px rgb(0 0 0 / .5), 0 8px 24px rgb(0 0 0 / .5)` | Popover, DropdownMenu, Select, Tooltip, Toast |
| `shadow-overlay` | `0 2px 8px rgb(0 0 0 / .08), 0 24px 64px rgb(0 0 0 / .18)` | `0 24px 64px rgb(0 0 0 / .7)` | Dialog, AlertDialog, Sheet |

Floating layers also get a 1 px `--border` edge. Bars (top bar, tab bar) are translucent instead
of shadowed: `bg-background/80 backdrop-blur-xl` where `backdrop-filter` is supported, solid
`bg-background` otherwise, plus a 1 px `--border` hairline.

### Motion

- Durations: `--duration-fast: 150ms` (hover, press, toggles), `--duration-base: 200ms` (Popover,
  DropdownMenu, Select, Tooltip, Toast), `--duration-slow: 250ms` (Dialog, AlertDialog, Sheet,
  Progress fill). Easing: `--ease-standard: cubic-bezier(0.32, 0.72, 0, 1)` for enter and exit.
  Components use `duration-(--duration-base) ease-standard`.
- Popover, menus, tooltip: fade + scale from 95 %. Dialog: fade + scale from 98 %. Side sheet:
  slide from the right. Bottom sheet: slide up. Toast: slide up + fade. Scrim: fade.
- No colour transition when the theme changes; the switch applies at once.
- The only looping motion is the Button loading spinner and the Skeleton pulse.
- Reduced motion: `@media (prefers-reduced-motion: reduce)` sets `animation: none`,
  `transition: none` and `scroll-behavior: auto` on everything. `animation: none` (not a tiny
  duration) makes Radix mount and unmount overlays at once.

### Focus

One global rule: `:focus-visible { outline: 2px solid var(--ring); outline-offset: 2px; }`.
Components do not add their own rings. Exceptions: menu and select items inside a floating layer
show focus as the `bg-accent` highlight; `main` receiving focus from the skip link shows no outline.

### Breakpoint

One shell breakpoint: `lg` (1024 px). Below it, the phone layout (top bar + tab bar); at and above
it, the desktop layout (top bar + sidebar). Base controls are 44 px tall below `lg` and 36 px at
`lg+`.

## Components

All in `apps/web/components/ui/`, following the shadcn `radix-nova` pattern (`cva`, `cn` from
`@/lib/utils`, `radix-ui` primitives, `data-slot`), tokens only, no extra packages. Every
interactive component shows the focus ring, has a disabled state (50 % opacity, no pointer
events) and, where it takes input, an invalid state through `aria-invalid` (`border-destructive`).

| Component | Use it for | Variants | States |
|---|---|---|---|
| Button | actions; one primary per view | default (primary), secondary, outline, ghost, destructive (tinted), link; sizes sm, default, lg, icon (44 px phone, 32/36/44 desktop) | default, hover, focus, disabled, loading (`loading` prop: disabled, `aria-busy`, spinner) |
| Input | single-line text | — | default, invalid, disabled |
| Textarea | multi-line text (`min-h-24`) | — | default, invalid, disabled |
| Label | names every control, 8 px above it (`text-caption font-medium`) | — | dims with a disabled field |
| Field, FieldDescription, FieldError | a label, its control and helper or error text, linked by `aria-describedby`; errors show `CircleAlert` in `text-destructive` | — | — |
| Select | choose one of a short list (Radix Select) | — | default, invalid, disabled |
| Checkbox | on/off choice in a list or form; always in a 44 px row with its Label | — | off, on, invalid, disabled |
| Switch | settings that apply at once; always in a 44 px row with its Label | — | off, on, disabled |
| Tabs | switch views; also the segmented control (Week / Month) | — | default, active, disabled tab |
| Badge | status labels, not interactive | neutral, accent, success, warning, danger | — |
| Card | grouped content on `bg-card`, no border or shadow; CardHeader, CardTitle, CardDescription, CardContent, CardFooter | — | default, loading (Skeletons) |
| Avatar | people (round) and brands (square), initials fallback | sizes sm 24, md 32, lg 40; shape round, square | image, fallback |
| Separator | divide groups (1 px `bg-border`) | horizontal, vertical | — |
| Skeleton | loading placeholders; put them in a container with `aria-busy="true"` and a visually hidden "Loading" | line, block | — |
| Progress | known progress (crawl pages, uploads), with a label row above and a tabular value | — | 0–100 % |
| Tooltip | short name for an icon button; 500 ms delay, opens on hover and focus; never the only label | — | open, closed |
| Popover | a short explanation or small form next to its trigger | — | open, closed |
| DropdownMenu | actions on an item, choosers (brand, theme, account); items, labels, separators, radio items with a check | default item, destructive item | open, closed, highlighted item |
| Dialog | a short focused task (rename); Close button top right; footer secondary then primary, stacked with the primary on top on a phone | — | open, closed |
| AlertDialog | confirm a destructive or irreversible action; Cancel focused first; no Close button | default, destructive action | open, closed |
| Sheet | details next to the page (side) or short lists and actions on a phone (bottom, with a grabber); built on the Radix dialog | side right, bottom, auto (bottom below `lg`, right at `lg+`) | open, closed |
| Toast | confirm an outcome after the fact (Radix Toast); `useToast().show({ title, description?, variant?, action? })`; 5 s, pauses on hover or focus, swipe right, F8 to jump | default, success, error | open, closed |
| Banner | inline alert the user must act on: offline, timeout, load errors, notices; `role="alert"` for danger, `role="status"` otherwise; optional action and dismiss | info, warning, danger | — |

Toasts confirm outcomes; anything the user must act on is a Banner.

## App shell

`apps/web/components/shell/AppShell` is the frame every signed-in screen sits in. It takes its
data as props (`user`, `workspaces`, `brands`, `basePath`, `children`) and never imports from
`mocks/`; the prototype passes fixtures, V0-10 passes API data and `basePath=""`. It needs at least
one brand. It mounts the Tooltip provider and the Toast provider and viewport once.

### Regions

- Skip link "Skip to content": the first Tab stop, visible when focused, moves focus to `main`.
- `header` (sticky, 56 px, translucent): wordmark "AutoMarketer" (desktop only), brand switcher,
  theme menu, account menu. One instance at every width.
- Sidebar `nav "Main"` (`data-slot="sidebar-nav"`, 240 px, `bg-sidebar`, `lg` and up).
- `main#main` (`tabIndex=-1`): gutter 16 px phone / 32 px desktop, content `max-w-6xl`.
- Tab bar `nav "Main"` (`data-slot="tab-bar"`, fixed bottom, 56 px + safe area, below `lg`).

### Destinations

Same order everywhere; `{id}` is the current brand.

| Label | Icon | href | Current when the path starts with |
|---|---|---|---|
| Review | `Inbox` | `{basePath}/review` | `{basePath}/review` |
| Calendar | `CalendarDays` | `{basePath}/brands/{id}/calendar` | `{basePath}/brands/*/calendar` |
| Assets | `Images` | `{basePath}/brands/{id}/assets` | `{basePath}/brands/*/assets` |
| Analytics | `ChartColumn` | `{basePath}/brands/{id}/analytics` | `{basePath}/brands/*/analytics` |
| Brands | `Store` | `{basePath}/brands` | any other `{basePath}/brands` path |
| Settings | `Settings` | `{basePath}/settings` | `{basePath}/settings` |

The current item has `aria-current="page"`, `bg-sidebar-accent` and a `text-link` icon in the
sidebar; `text-link` icon and label in the tab bar. Settings sits at the bottom of the sidebar.

### Phone navigation

Tab bar: Review, Calendar, Assets, Analytics, More. More opens a bottom Sheet "More" with Brands
and Settings (48 px rows); choosing one closes it; Close, Escape or the scrim close it too. More is
shown in `text-link` when Brands or Settings is current.

### Brand switcher

A DropdownMenu. The trigger shows the brand avatar and name, accessible name "Switch brand,
current: {brand}". The menu lists brands grouped under their workspace names (workspaces without
brands are left out), with a check on the current one. Keyboard: Enter, Space or ArrowDown opens,
arrows move, typing jumps, Enter chooses, Escape closes and returns focus to the trigger.
On `{basePath}/brands/{id}/…` the brand in the URL is current (the first brand if the id is
unknown), and choosing another brand goes to the same section for it. Elsewhere the current brand
is the last one picked in this session, initially the first brand; picking only changes the
brand-scoped links. Not persisted across reloads until V0-10.

### Theme

Light, Dark or System; System (follows `prefers-color-scheme`) is the default. The theme menu
(icon button "Theme", Sun / Moon / Monitor) stores the choice in `localStorage["theme"]` and sets
the `dark` class on `<html>`; on System it follows OS changes live. An inline script in the root
layout `<head>` applies the stored choice before first paint, so a reload never flashes the wrong
theme. Blocked storage (private mode) still applies the choice until reload, with no error.

### Account menu

Icon button "Account" (user avatar). The menu shows the user name and email, then Settings
(`{basePath}/settings`) and Sign out (`{basePath}/auth` in the prototype; V0-10 signs out).

## Accessibility

- Contrast: every token pair in [Contrast](#contrast) meets WCAG 2.1 AA in both themes (4.5:1 text,
  3:1 focus ring and control borders), asserted by `apps/web/app/globals.test.ts`.
- Focus: a visible 2 px `--ring` outline on every focusable element via `:focus-visible`.
- Targets: at least 44×44 px below `lg` (tab-bar items, header buttons, controls, checkbox and
  switch rows).
- Landmarks: `header`, `nav` (labelled "Main"), `main`; skip link first; `aria-current="page"` on the
  current destination.
- Keyboard: everything works without a mouse; menus and overlays open from their trigger, move
  with arrows, close with Escape and return focus to the trigger.
- Icon-only buttons have an `aria-label`; decorative icons are `aria-hidden`.
- Reduced motion: transitions and animations are off.

## Copy rules

- Sentence case everywhere, plain and short. No jargon, no exclamation marks, no lorem ipsum.
- Empty states are one line and one button.
- Errors say what happened and what to do ("Couldn't save changes. Check your connection and try
  again.").
- British spelling in copy ("colour").
- Name buttons after the action ("Delete draft", not "OK").

## Prototype conventions

- Screens live under `apps/web/app/prototype/`. Screens inside the app shell go in the
  `app/prototype/(app)/` route group, whose `layout.tsx` passes the fixtures to the shell. Public
  pages (auth, onboarding, the photo request page, approval landing pages) go in the
  `app/prototype/(public)/` group, whose `layout.tsx` mounts only the Tooltip and Toast providers.
- Fixtures live in `apps/web/mocks/`, typed, no network, with fixed dates ("today" is `NOW` in
  `now.ts`, Thu 22 Oct 2026): `types.ts`, `now.ts`, `users.ts`, `workspaces.ts`, `brands.ts`,
  `agency-brands.ts` (the 40-brand list, not passed to the shell), `social-accounts.ts`,
  `profiles.ts`, `crawl.ts`, `strategies.ts`, `calendar.ts`, `assets.ts`, `photo-requests.ts`,
  `invites.ts`. Mock images are local SVGs under `apps/web/public/mock/`. Extend these files
  rather than adding data inside pages.
- Screen-level view types live with the components that render them
  (`components/brand/types.ts`, `components/assets/types.ts`); `mocks/types.ts` re-exports them.
  Components under `components/` take data as props and never import the fixtures.
- A state normal clicks can't reach (loading, load error, a conflict, a failed upload) is reached
  from one labelled `PrototypeStates` strip per screen (`components/prototype/prototype-states.tsx`:
  a "Prototype" badge, a "Show" Select, Switch rows or outline buttons). It never holds the
  screen's primary action.
- Uploads are simulated in local state (`app/prototype/simulated-uploads.ts`): about 2 s per file,
  staggered; nothing leaves the browser.
- Add your screen to the list on `/prototype` (`app/prototype/(app)/page.tsx`).
- Any `/prototype/...` route not built yet shows the not designed yet state through the catch-all
  `app/prototype/(app)/[...slug]/page.tsx`; a specific route takes precedence.
- How a human runs it: `docker compose up web` → http://localhost:5111/prototype.

## Screens

D2–D4 append their screens here.

### Prototype index (`/prototype`)

Title "Prototype", intro "Clickable screens on sample data. Pick one to review.", then "Screens":
a grid of link cards (two columns on desktop, one on a phone). Each card is one link with a title,
a description and a chevron; hovering turns the title `text-link`. Cards, in order: Styleguide,
Not designed yet, Auth, Onboarding, Brands, Brand profile (Nori Kitchen), Assets (Nori Kitchen),
Strategy (Nori Kitchen) and Photo request page (`/prototype/p/nori-kitchen-photos`).

### Styleguide (`/prototype/styleguide`)

The living reference every later web job is checked against. Title, intro, a row of section links,
then sections Colours, Type, Spacing, Radii, Shadows, Motion and Components, each with an `h2`.

- Colours: "Showing the light theme. Change it from the theme menu." (or the dark one); 39 swatches
  grouped Surfaces, Text, Accent, Status, Lines, Overlay, Charts, Sidebar. Each swatch shows a chip,
  the token name and its hex value read live from the page, so it always matches `globals.css`.
- Type: one row per size with a sample and its spec, and a proportional versus tabular numerals demo.
- Spacing: one bar per allowed step. Radii: one square per radius. Shadows: popover and overlay tiles.
- Motion: Fast, Base and Slow rows with a dot each, the easing, and a "Play" button that moves the
  dots (they jump under reduced motion).
- Components: one `h3` per component with each state labelled; every overlay (Tooltip, Popover,
  Dropdown menu, Dialog, Alert dialog, both Sheets, three Toasts) opens from a trigger.

### Not designed yet (any other `/prototype/...` route)

Inside the shell, centred: a `PencilRuler` icon, "This screen isn't designed yet" (`text-title`)
and a primary "Back to prototype" button to `/prototype`. Document title "Not designed yet ·
AutoMarketer".

### Brand screen pieces (D2)

Shared by the screens below; all take data as props.

| Component | File | Used by |
|---|---|---|
| `PrototypeStates`, `PrototypeShow`, `PrototypeSwitch` | `components/prototype/prototype-states.tsx` | every D2 screen |
| `BrandNav` | `components/brand/brand-nav.tsx` | profile, strategy, assets |
| `BrandCard` | `components/brand/brand-card.tsx` | brand list |
| `ProfileForm`, `EvidencePopover`, `ProfileDiff` | `components/brand/profile-form.tsx`, `evidence-popover.tsx`, `profile-diff.tsx` | wizard Profile step, profile editor |
| `StrategyForm` | `components/brand/strategy-form.tsx` | wizard Strategy step, strategy screen |
| `PhotoRequestForm` | `components/brand/photo-request-form.tsx` | wizard Photos step, Assets "Request photos" dialog |
| `CalendarPreview` | `components/brand/calendar-preview.tsx` | wizard First calendar step |
| `UploadQueue`, `AssetTile`, `AssetSheet` | `components/assets/*.tsx` | asset library, photo request page (queue) |

Brand screen header (profile, strategy, assets): `h1 text-display`, a caption "{Brand} · {website
or "No website"}", actions right on desktop and below the caption on a phone, then `BrandNav`
(`nav "Brand"`, links styled like the Tabs track: Profile, Strategy, Assets, Calendar), then 32 px.
A brand route whose id is not a fixture brand shows not designed yet. Platform icons are neutral
lucide stand-ins (Camera, ThumbsUp, MapPin, Briefcase): lucide ships no brand logos.

### Auth (`/prototype/auth`)

Public, no shell. Header wordmark and ThemeMenu; value proposition `h1` "Your website, turned into
a month of posts" with three lines (phone: the first only); a Card with Tabs Sign in | Sign up
(Email, Password with a show/hide icon button, primary lg submit); the Prototype strip with the hint
"Any password signs in. Use "wrong" to see the error; five in a row show the limit." and "Open
sample invite".

- Field errors on submit, focus on the first invalid field: "Enter an email like
  name@example.com.", "Enter your password.", sign up under 10 characters "Use at least 10
  characters." (helper "At least 10 characters."), sign up as `maya@example.com` "There's already
  an account with this email." with "Sign in instead" (switches tab, keeps the email).
- Wrong password (`wrong`): Banner danger "That email and password don't match" / "Check them and
  try again."; password cleared and focused.
- Rate-limited (fifth wrong in a row, FR-A2): Banner "Too many attempts" / "For your security,
  sign-in is paused. Try again in 15:00." counting down; Sign in disabled; the strip shows "Reset
  attempts".
- Invite (strip "Open sample invite", FR-A5): "Join Night Owl Group", "Ken Ito invited you as an
  editor. The invite works until 29 Oct 2026.", read-only email, Password, "Accept and join" →
  `/prototype/brands`; "Decline" → toast "Invite declined", back to Sign in.
- Success after 600 ms loading: sign in → `/prototype/brands`, sign up → `/prototype/onboarding`.

### Onboarding wizard (`/prototype/onboarding`)

Public, focused frame (no shell): header with wordmark, "Step n of 6 · {step}" (phone: "Step n of
6"), ThemeMenu and ghost "Exit" (AlertDialog "Leave setup?" / "What you entered here won't be
kept." → "Leave setup" to `/prototype/brands`); a full-width Progress; `main` (`max-w-3xl`) with
the step `h1` (focused on every step change) and lead; a sticky footer with Back, "Skip for now"
where allowed (above the footer row on a phone) and the primary. Enter in a single-line field
submits the step; Back keeps every value.

- Website (step 1 of 6): "What's your website?", Input "Website", link "I don't have a website",
  strip chips "Works", "Typo in address", "Site blocks us", "Site too slow" (fill the address).
  Errors "Enter your website address." and "That doesn't look like a web address. Try something
  like yourbusiness.com." Primary "Read my website", or "Continue" when that address was already
  read (no re-crawl, profile edits kept).
- Reading: "Reading norikitchen.example", Card "Pages read" with "7 of 15" and the newest pages,
  Card "Your profile so far" ticking off eight field groups (about 6 s), a polite live region;
  "Cancel" returns with the address kept; "Review profile" enables when done ("We've read …").
- Crawl failed (FR-B1): bad URL "We couldn't find norikitchen.exmaple" → "Edit address"; blocked
  "members-only.example doesn't let us read it" → "Try another address"; timeout
  "slow-site.example took too long to answer" ("We read 3 pages before it stopped answering…") →
  "Try again" (succeeds the second time). Each also offers "Continue without a website". Edit and
  try another return to the Website step with the address selected.
- Profile (2 of 6): "Check your brand profile", Banner warning "3 fields need a look" with "Show
  me", then `ProfileForm` (as in the profile editor).
- Your business (no-website path, 1 of 5, FR-B7): Business name, What you do, Industry, optional
  logo or photos with thumbnails; errors "Enter your business name.", "Describe what you do in a
  sentence or two.", "Choose an industry."
- Strategy: "Choose how you'll post" with Badge "Proposed", then `StrategyForm`; Continue
  validates like the strategy screen.
- Accounts (FR-H8): "Connect your accounts", one row per platform chosen in Strategy with
  "Connect" → simulated partner Dialog "Connect Instagram" (Cancel toasts "Instagram isn't
  connected. Try again, or skip for now."; "Allow" → Badge "Connected" + handle, toast "Instagram
  connected"); "Disconnect"; Continue needs one connection; "Skip for now".
- Photos (FR-N1): "Ask for real photos", `PhotoRequestForm`; Continue after "Send link"; "Skip for
  now".
- First calendar: "Your first 4 weeks", "16 posts planned. Nothing is posted until you approve it."
  (12 for Fresh Start), "Times in London time.", `CalendarPreview` (four week cards: date and time,
  platform, pillar Badge, format, idea, "Why now: …"); "Go to calendar" →
  `/prototype/brands/nori-kitchen/calendar` (website path) or `/prototype/brands/fresh-start/calendar`.

### Brand list (`/prototype/brands`)

In the shell. Strip "Show": 3 brands | No brands | 40 brands | Loading | Load error. `h1` "Brands"
with primary "Add brand" (→ onboarding), Search Input "Search brands" ("/" focuses it) and "{n}
brands", a grid of `BrandCard`s (3 / 2 / 1 columns): avatar, name link (→ profile), "{workspace} ·
{industry}", "Next post Sat 24 Oct, 18:30 · Instagram" (→ calendar) or "Nothing planned yet" +
"Plan posts" (→ strategy), "2 to review" (→ `/prototype/review`) or "Nothing to review", and health:
Badge "Connected" + platforms, Badge warning "Token expiring" + "Reconnect LinkedIn", or "No
accounts" + "Connect accounts" (both → `/prototype/settings/social-accounts`).

- 40 brands: the agency fixture, 24 per page with "Previous" / "1–24 of 40" / "Next" (moving focuses
  the first card); search runs across all 40; no match "No brands match "{query}"." + "Clear search".
- Empty (No brands): one line "Add a brand to start planning posts." and "Add your first brand".
- Loading: six card Skeletons, `aria-busy`. Load error: Banner "Couldn't load your brands" /
  "Check your connection and try again." + "Try again".

### Brand profile editor (`/prototype/brands/[id]/profile`)

In the shell. Strip "Show": Ready | Loading | Load error, and on Nori Kitchen the Switch "Someone
else saves first". Header "Brand profile", caption "Nori Kitchen · norikitchen.example · Version 3,
saved 14 Oct by Ken Ito", actions outline "Re-crawl website" (brands with a website) and secondary
"Versions". Desktop: a sticky section index; `ProfileForm` in eight sections (Basics, Products and
services, Audiences, Tone of voice, Look and feel, Places and languages, Offers and events,
Social), one block per FR-B4 field: label, then "High confidence" / "Medium confidence" / Badge
warning "Low confidence" (with "We weren't sure about this. Check it before you rely on it."),
"Edited by you" or "Added by you", and the `EvidencePopover` "Evidence" (page URL, snippet,
"{level} confidence (0.92)").

- Dirty: sticky save bar "Unsaved changes", "Discard" (AlertDialog "Discard your changes?" / "Keep
  editing", "Discard changes") and "Save changes" → toast "Saved as version 4". Empty name "Enter
  the brand name."; bad hex "Use a hex colour like #1F3A2E."
- Versions Sheet: newest first, "Current" badge, "Compare with current" → compare view
  (`ProfileDiff`): From / To Selects, "3 fields changed", per field the removed lines (Minus,
  `bg-destructive-subtle`) and added lines (Plus, `bg-success-subtle`); "Back to profile".
- Draft pending (Pulse Club, FR-B5): Banner "A re-crawl found changes" + "Review draft" → compare
  Version 2 ↔ Draft with "Discard draft" (AlertDialog "Discard this draft?") and "Accept draft"
  (toast "Draft accepted. It's now version 3.").
- Conflicting edit (switch on, then save): Dialog "Ken Ito saved a newer version" / "Version 4 was
  saved at 10:42 while you were editing. Compare first so you don't undo their changes." with
  "Compare versions" and "Save my changes as version 5".
- Re-crawling (Nori): Banner with Progress, then toast "No changes found. Your profile is up to
  date."; with a draft waiting, toast "A draft is already waiting. Accept or discard it first."
- Fresh Start (no website): "Added by you" on every field, no Evidence, no Re-crawl.
- Loading: Skeletons, `aria-busy`. Load error: Banner "Couldn't load the profile" + "Try again".

### Asset library (`/prototype/brands/[id]/assets`)

In the shell (the "Assets" destination). Strip "Show": Ready | Loading | Load error, Switch "Fail
the next file". Header "Assets" with secondary "Request photos". A dashed drop-zone ("Drop files
here, or" + primary "Choose files", phone: the button only) with "Images up to 25 MB, videos up to
500 MB. Logos and fonts too." (FR-C1); "Uploads" (`UploadQueue`: thumbnail, name, size, Progress,
"Uploaded" or the error with "Retry", Remove; "Clear finished"); "Photo requests" rows (email,
"Sent 20 Oct · Expires 27 Oct", Badge "Sent" / "12 files received" / "Expired", "PIN 4821", "Open
link", and "Send again" on expired rows); "Library" with Selects Source, Type and Tag (combined),
"{n} assets", "Clear filters", and a grid of `AssetTile`s (badges "AI image", "Rights
unconfirmed", "0:15").

- `AssetSheet` (tile click): preview, source and rights badges; Rights (crawled and unconfirmed:
  Banner "Confirm your rights to use this" + Checkbox "I have the rights to use this image" → toast
  "Rights confirmed"); Alt text with "Save alt text" (empty: "Describe the image in a few words.");
  Crops 1:1, 4:5, 9:16, 16:9; Details; Versions with "Restore" (toast "Version 2 restored");
  "Delete asset" (AlertDialog, then toast "Asset deleted" with "Undo").
- Upload errors: "Too large. Images can be up to 25 MB.", "Too large. Videos can be up to 500
  MB.", "We can't use this file type. Upload images, videos, logos or fonts.", and with the switch
  on "Couldn't upload. Check your connection and try again." + "Retry".
- Request photos: Dialog "Request photos" with `PhotoRequestForm` ("Send to", "Protect with a PIN"
  → "PIN 4821. Share it with them separately.", "What we'll ask for", Cancel / "Send link"), then
  "Link sent to …", "Open link" (new tab), "Copy link" and "Done"; a "Sent" row is added, toast
  "Link sent".
- Empty (Fresh Start): "No photos yet. Ask the owner to send some from their phone." with the only
  primary "Request photos"; no filters or requests. No filter match: "No assets match these
  filters." + "Clear filters". Loading: eight square Skeletons. Load error: Banner "Couldn't load
  your assets" + "Try again".

### Strategy (`/prototype/brands/[id]/strategy`)

In the shell. Strip "Show": Ready | Loading | Load error. Header "Strategy" with Badge "Proposed"
while proposed and primary "Save strategy" (phone: a bar above the tab bar), caption adds "Saved 14
Oct" once saved. `StrategyForm` (FR-D1, FR-D2): Goal (Select "Main goal" with a caption per goal),
Platforms (Checkbox rows; per platform "Posts per week" 1–7 and "Let AutoMarketer pick days and
times", off: Mon–Sun and "Time"), Content pillars (4 to 6 Cards with "Pillar name", "Example angle"
rows, "Add angle", Remove disabled at 4, "Add pillar" disabled at 6), Language, Content mix
(Images, Carousels, Videos, "Total 100 %"), Autopilot Switch (off; toggling toasts "Autopilot on" /
"Autopilot off").

- Proposed (Fresh Start, and every brand in the wizard): Banner "We proposed this from your brand
  profile" / "Change anything, then save. Nothing is planned until you do." Save → toast "Strategy
  saved", badge and Banner removed. Nori Kitchen and Pulse Club are saved.
- Validation: "Pick at least one platform.", "Pick at least one day.", "Name this pillar.", "Pick
  at least one language.", "Make the mix add up to 100 %. It's 110 % now."
- Loading: Skeletons, `aria-busy`. Load error: Banner "Couldn't load the strategy" + "Try again".

### Photo request page (`/prototype/p/[token]`)

Public, phone first (one `max-w-md` column). Brand avatar, "Send photos to Nori Kitchen", "Maya
Sato is setting up Nori Kitchen's posts and would love a few real photos.", Card "What to send" with
the vertical's shot list (restaurant, nightlife, salon) and "Phone photos are fine. Daylight works
best."; primary lg "Choose photos" (a multiple image file input; "Add more photos" once files
exist), `UploadQueue` rows ending "Sent", "{n} of 30 photos", "Done" once a file is sent; "This
link works until 27 Oct."; strip Switch "Fail the next file" and "Add 29 sample photos".

- Done: "Thanks, Nori Kitchen has your photos", "2 photos sent. You can close this page.", "Send
  more photos".
- Upload error: "Couldn't send this photo." + "Retry" for that file.
- 30-file cap: Banner "You can send up to 30 photos" / "We added the first 1 you picked."; picker
  disabled at "30 of 30 photos".
- PIN (`nori-kitchen-pin`; PIN 4821, shown in the asset library row): "Enter your PIN", wrong "That
  PIN isn't right. Check the message from Nori Kitchen and try again."
- Expired (`nori-kitchen-sept`, the 410 page): "This link has expired", "Links work for 7 days. Ask
  Maya Sato for a new one.", "Email Maya Sato" (mailto). Unknown token: "This link doesn't work".

### Journeys (D2)

Every hop is a link or button; nothing calls the network.

- **J1 sign up:** Auth "Sign up" → "Create account" → onboarding → "Works" → "Read my website" →
  "Review profile" → Profile "Continue" → Strategy "Continue" → Accounts "Connect" / "Allow" →
  "Continue" (or "Skip for now") → Photos "Send link" → "Continue" (or "Skip for now") → "Go to
  calendar" → `/prototype/brands/nori-kitchen/calendar` (not designed yet until D3).
- **J2 no website:** "I don't have a website" → Your business → Strategy → Accounts → Photos →
  First calendar → `/prototype/brands/fresh-start/calendar`.
- **J3 failed crawl:** a failure chip → "Read my website" → failure → retry, or "Continue without a
  website" (J2).
- **J4 returning user:** Auth "Sign in" → brand list → card name → profile; BrandNav between
  Profile, Strategy and Assets; shell "Brands" and "Assets" land on these screens; the brand
  switcher keeps the section.
- **J5 add a brand:** brand list "Add brand", or the empty state's "Add your first brand" →
  onboarding.
- **J6 photo request:** wizard Photos "Send link", or Assets "Request photos" → "Send link", or a
  request row → "Open link" → `/prototype/p/{token}` → "Choose photos" → "Done".
- **J7 invite:** Auth "Open sample invite" → "Accept and join" → brand list.
- **Exits to later jobs:** next post and BrandNav "Calendar" → `/prototype/brands/{id}/calendar`;
  "2 to review" → `/prototype/review`; "Reconnect LinkedIn" / "Connect accounts" →
  `/prototype/settings/social-accounts`. All show not designed yet.

## Acceptance checklist

From PRODUCT.md §12.5; walk it before `/factory approve` on every design job.

1. Every route in §12.3 renders at phone (375 px) and desktop (1280 px) with no horizontal scroll.
2. Each listed state is reachable from the UI and reads clearly.
3. Light and dark both look designed; contrast passes AA (reviewer-ui records the check).
4. Keyboard only: you can complete onboarding and approve a post without a mouse.
5. The review queue approval takes ≤ 3 interactions per post on a phone.
6. Copy is sentence case, plain, consistent; no lorem ipsum.
7. `docs/DESIGN.md` describes what you see (tokens, components, screens).
