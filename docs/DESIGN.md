# AutoMarketer design system

> Direction: **Feed wall** (chosen 23 Oct 2026). Photo-first: brands show as rows of their upcoming posts; quiet white chrome with an 88 px icon rail; one cobalt action colour (`--primary`); type is Schibsted Grotesk (self-hosted, `public/fonts/`). Mock photos are real (`public/mock/assets/CREDITS.md`).

Binding for every web change (see `CLAUDE.md` and `docs/PRODUCT.md` §12). The living version is
the styleguide at `/prototype/styleguide`; this file and `apps/web/app/globals.css` must agree.
Design jobs (D2–D4) append their screens under [Screens](#screens).

## Principles

From PRODUCT.md §12.2: modern, calm, clear. The product turns a business's own material (its
photos, colours, logo and words) into posts, so that material is what the screens show.

1. **The brand is the colour.** The chrome is neutral grey and one blue (`--primary`). The only
   other colour on screen is the customer's own content, shown large: photos, palette, logo. We
   never use brand colours for our own UI; text never sits on them except the BrandMark's
   initials, which follow the [ink rule](#on-brand-colour-and-the-ink-rule).
2. **Show, then edit.** Profiles, strategies and calendars read as content first. Editing happens
   in place, one section at a time. Forms are a mode, not the page.
3. **Quiet unless it needs you.** High confidence, connected accounts and saved states are plain
   text. Low confidence, expiring tokens, unconfirmed rights and errors are the only things in
   colour, and each one says what to do.
4. **Hierarchy by type, space and radius role.** One `h1` per page in the display size. Group with
   spacing and the `card` surface. Capsules mean "press me", 10 px corners mean "type here", 20 px
   panels mean "this is a thing". No rules or boxes for decoration.
5. **One moment of motion.** The brand sheet forming during the crawl is the only motion the user
   does not trigger. Everything else answers a click within 150–250 ms. Reduced motion turns all
   of it off.
6. **AA by construction.** Every foreground/background pair the components use is listed under
   [Contrast](#contrast) and asserted by a test, in both themes. 44 px touch targets at phone width
   and a visible 2 px focus ring everywhere. Dark mode is designed, not inverted: a black page,
   `#1C1C1E` cards and lighter popovers.

## Tokens

All tokens live in `apps/web/app/globals.css`. Raw values go in `:root` (light) and `.dark`;
`@theme` / `@theme inline` map them to Tailwind utilities (`bg-card`, `text-link`,
`shadow-popover`, `text-title`, `ease-standard`, …). Dark mode is the `dark` class on `<html>`.
`:root` sets `color-scheme: light` and `.dark` sets `color-scheme: dark`, so scrollbars and native
controls match. Use tokens only: no one-off colours, sizes or shadows.

Naming trap: shadcn's `--accent` is the neutral hover/selected surface. The brand accent colour is
`--primary` (fill) with `--link` (accent text) and `--ring` (focus).

### Colour

| Token                          | Light       | Dark        | Used for                                                                                                                    |
| ------------------------------ | ----------- | ----------- | --------------------------------------------------------------------------------------------------------------------------- |
| `--background`                 | `#FFFFFF`   | `#0F1115`   | page, top bar, tab bar, input fill                                                                                          |
| `--foreground`                 | `#14161A`   | `#ECEEF2`   | body text, headings, icons; selected chip fill                                                                              |
| `--card`                       | `#F6F7F9`   | `#171A20`   | content panels (Card, brand sheet, tiles), sidebar                                                                          |
| `--card-foreground`            | `#14161A`   | `#ECEEF2`   | text on card                                                                                                                |
| `--popover`                    | `#FFFFFF`   | `#1D2027`   | Popover, DropdownMenu, Select, Dialog, Sheet, Toast, badges on photos                                                       |
| `--popover-foreground`         | `#14161A`   | `#ECEEF2`   | text on popover                                                                                                             |
| `--primary`                    | `#2448FF`   | `#3D5CFF`   | accent fill: primary Button, Progress, Switch on, Checkbox on, selected choice card border, current step disc, BrandNav bar |
| `--primary-foreground`         | `#FFFFFF`   | `#FFFFFF`   | text and icons on `--primary`                                                                                               |
| `--primary-subtle`             | `#EEF1FF`   | `#1A2350`   | accent Badge, info Banner, current sidebar item                                                                             |
| `--link`                       | `#2448FF`   | `#8EA2FF`   | accent text: links, problem links on brand cards, current sidebar and tab-bar item                                          |
| `--secondary`                  | `#F2F3F5`   | `#232730`   | secondary Button, Tabs track, chips off, Skeleton, Progress track, neutral Badge, monogram without a colour                 |
| `--secondary-foreground`       | `#14161A`   | `#ECEEF2`   | text on secondary                                                                                                           |
| `--muted`                      | `#F6F7F9`   | `#171A20`   | quiet fills (same as card)                                                                                                  |
| `--muted-foreground`           | `#5F6571`   | `#9AA0AB`   | secondary text, helper text, placeholders, inactive tab-bar items                                                           |
| `--accent`                     | `#F2F3F5`   | `#232730`   | hover/selected surface: menu item highlight, ghost hover, row hover                                                         |
| `--accent-foreground`          | `#14161A`   | `#ECEEF2`   | text on accent                                                                                                              |
| `--destructive`                | `#D70015`   | `#FF6961`   | danger text and icons, invalid borders, error text                                                                          |
| `--destructive-subtle`         | `#FCE8EA`   | `#3A1214`   | destructive Button fill, danger Badge and Banner, removed diff lines                                                        |
| `--success`                    | `#0E7A57`   | `#30D158`   | success text and icons                                                                                                      |
| `--success-subtle`             | `#E7F6EF`   | `#0F2E19`   | success Badge, added diff lines                                                                                             |
| `--warning`                    | `#B4400F`   | `#FF9F0A`   | warning text and icons, the "needs a look" dot                                                                              |
| `--warning-subtle`             | `#FFF1EA`   | `#33240A`   | warning Badge, warning Banner                                                                                               |
| `--border`                     | `#ECEEF1`   | `#262A33`   | separators, bar hairlines, popover edges, the inset ring on brand colours                                                   |
| `--input`                      | `#858B96`   | `#6B717D`   | control borders: Input, Textarea, Select, Checkbox off, Switch off, choice card off, upcoming step disc                     |
| `--ring`                       | `#2448FF`   | `#6D86FF`   | focus ring                                                                                                                  |
| `--scrim`                      | `#0000004D` | `#00000099` | backdrop behind Dialog, AlertDialog, Sheet                                                                                  |
| `--chart-1`                    | `#2448FF`   | `#6D86FF`   | content mix bar: images (first use; D4 owns data-viz)                                                                       |
| `--chart-2`                    | `#5F6571`   | `#9AA0AB`   | content mix bar: carousels                                                                                                  |
| `--chart-3`                    | `#86868B`   | `#7C7C80`   | reserved for D4                                                                                                             |
| `--chart-4`                    | `#AEAEB2`   | `#636366`   | content mix bar: videos                                                                                                     |
| `--chart-5`                    | `#D2D2D7`   | `#48484A`   | reserved for D4                                                                                                             |
| `--sidebar`                    | `#FFFFFF`   | `#0F1115`   | sidebar surface (= card)                                                                                                    |
| `--sidebar-foreground`         | `#14161A`   | `#ECEEF2`   | sidebar text                                                                                                                |
| `--sidebar-primary`            | `#2448FF`   | `#3D5CFF`   | (= primary)                                                                                                                 |
| `--sidebar-primary-foreground` | `#FFFFFF`   | `#FFFFFF`   | (= primary-foreground)                                                                                                      |
| `--sidebar-accent`             | `#EEF1FF`   | `#1A2350`   | (= accent)                                                                                                                  |
| `--sidebar-accent-foreground`  | `#2448FF`   | `#8EA2FF`   | (= accent-foreground)                                                                                                       |
| `--sidebar-border`             | `#ECEEF1`   | `#262A33`   | (= border)                                                                                                                  |
| `--sidebar-ring`               | `#2448FF`   | `#6D86FF`   | (= ring)                                                                                                                    |
| `--on-brand-light`             | `#FFFFFF`   | `#FFFFFF`   | initials on a dark brand colour (BrandMark monogram)                                                                        |
| `--on-brand-dark`              | `#000000`   | `#000000`   | initials on a light brand colour                                                                                            |

The accent family: `#0A84FF` itself fails AA with white text (3.65:1) and as text on the dark
popover, so light mode uses `#0066CC` for fill, link and ring; dark mode uses `#0071E3` for fill
(white on it 4.70:1), keeps `#0A84FF` for the focus ring (5.76:1 on black) and `#409CFF` for accent
text. All are the same blue family. Light `--muted-foreground` is `#636366` because `#6E6E73` fails
on `#E8E8ED`. In dark, `--accent` and `--secondary` (`#3A3A3C`) are one step lighter than
`--popover` (`#2C2C2E`), so menu highlights, the current More-sheet row and secondary buttons
stay visible on floating layers; dark `--muted-foreground` is `#AEAEB2` so it still passes on that
highlight. Never give a fill the same value as the surface it sits on. Destructive buttons are
tinted (`--destructive-subtle` fill, red text), never solid red: white on dark red fails AA.

The production CSS minifier may shorten hex values (`#000000` → `#000`); the styleguide shows the
full form used here.

#### On brand colour and the ink rule

Brand colours are **fixture data, not tokens** (`Brand.colour`, the profile's colours). They appear
only as swatches, the BrandMark monogram fill, the brand card photo-strip fallback and the photo
request page band. Every brand-colour surface gets an inset 1 px `--border` ring
(`ring-1 ring-inset ring-border`), so `#111111` on a black page or `#F2F2F2` on white keeps its
edge.

**Ink rule:** `inkOn(hex)` in `apps/web/lib/brand-ink.ts` returns `on-brand-light` or
`on-brand-dark`, whichever has the higher contrast with the brand colour. The worst case is
4.58:1, so the initials always pass AA. `lib/brand-ink.test.ts` sweeps a grey ramp and the fixture
colours. `#B8862B` (gold) takes dark ink; the other agency colours take light ink.

### Contrast

Text pairs need 4.5:1; the focus ring and control borders (`--input`) need 3:1.
`apps/web/app/globals.test.ts` asserts every pair below in both themes.

| Pair                                                     | Light                     | Dark                      |
| -------------------------------------------------------- | ------------------------- | ------------------------- |
| foreground on background / card / popover                | 16.83 / 15.46 / 16.83     | 19.29 / 15.63 / 12.80     |
| muted-foreground on background / card / popover / accent | 5.99 / 5.50 / 5.99 / 4.90 | 9.50 / 7.69 / 6.30 / 5.13 |
| primary-foreground on primary                            | 5.57                      | 4.70                      |
| secondary-foreground on secondary                        | 13.78                     | 10.42                     |
| link on background / card / popover / primary-subtle     | 5.57 / 5.11 / 5.57 / 4.88 | 7.42 / 6.01 / 4.92 / 5.49 |
| destructive on background / card / destructive-subtle    | 5.38 / 4.94 / 4.58        | 7.45 / 6.03 / 5.83        |
| success on background / card / success-subtle            | 5.33 / 4.90 / 4.75        | 10.39 / 8.42 / 7.29       |
| warning on background / card / warning-subtle            | 5.20 / 4.77 / 4.64        | 10.22 / 8.28 / 7.31       |
| background on foreground (Tooltip, selected chip)        | 16.83                     | 19.29                     |
| ring on background / card / popover (≥ 3)                | 5.57 / 5.11 / 5.57        | 5.76 / 4.66 / 3.82        |
| input on background / card / popover (≥ 3)               | 3.62 / 3.33 / 3.62        | 5.05 / 4.09 / 3.35        |
| on-brand ink on a brand colour (`inkOn`)                 | ≥ 4.58                    | ≥ 4.58                    |

Rules that keep it true:

- Status colours (`success`, `warning`, `destructive`) appear as text only on background, card,
  popover or their own `-subtle` fill, never on `accent` or `secondary`.
- Accent text is always `--link`, never `--primary` (in dark, `#0071E3` text fails).
- Banner text is `foreground`; only the icon is coloured.
- Badges on photos sit on `--popover` with the 1 px border, so they read on any image.
- Disabled controls (50 % opacity) are exempt per WCAG.

### Type

Two system stacks, so no font file or package is needed:

- `--font-sans`: `-apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI Variable Text",
"Segoe UI", Roboto, Inter, "Helvetica Neue", Arial, sans-serif`. Body, controls, captions.
- `--font-display` (in `@theme`, so `font-display` is a utility): `-apple-system,
BlinkMacSystemFont, "SF Pro Display", "Segoe UI Variable Display", "Segoe UI", Roboto, Inter,
"Helvetica Neue", Arial, sans-serif`. A base rule sets it on `h1, h2, h3` and on
  `.text-display`, `.text-title` and `.text-headline` wherever they are used. Segoe UI Variable is
  Windows 11's optical-size system font; its Display cut is drawn for large sizes.
- Mono (`--font-mono`, token names on the styleguide only): `ui-monospace, "SF Mono", "Cascadia
Mono", Menlo, monospace`.

Each size is defined in `@theme` with its line height, tracking and weight, so one class sets all
four.

| Utility         | Size / line height | Tracking | Weight                                 | Used for                                                                                       |
| --------------- | ------------------ | -------- | -------------------------------------- | ---------------------------------------------------------------------------------------------- |
| `text-display`  | 34 / 40 px         | -0.022em | 700                                    | page title (one `h1` per page), brand name on the brand sheet                                  |
| `text-title`    | 24 / 30 px         | -0.016em | 600                                    | section heading (`h2`), not-designed-yet heading                                               |
| `text-headline` | 20 / 26 px         | -0.01em  | 600                                    | card, dialog, sheet and sub-section titles (`h3`), masthead brand name, summary lines (at 400) |
| `text-body`     | 16 / 24 px (1.5)   | 0        | 400 (500 for buttons, nav, menu items) | everything else, inputs (16 px stops iOS zoom)                                                 |
| `text-caption`  | 13 / 18 px         | 0        | 400 (500 for labels, badges)           | labels, helper and error text, badges, tab-bar labels, metadata                                |

Same sizes at phone and desktop. Every count, time, date, percentage, hex value and file size uses
Tailwind's `tabular-nums`. New code uses only these five `text-*` sizes; Tailwind's defaults
(`text-sm`, `text-xs`, …) remain only for the root `/` page, and `components/` and
`app/prototype/` must not use them. `lib/utils.ts` teaches `cn` these sizes so `text-body` is not
merged away as a colour.

### Spacing

Tailwind's default 4 px `--spacing`. Allowed steps: `2` 8 px, `4` 16, `6` 24, `8` 32, `10` 40,
`12` 48, `16` 64, plus `1` 4 px and `3` 12 px inside components only. Page gutter 16 px on a phone,
32 px on desktop; 48 px between sections; 16 px between a heading and its content.

### Radii

`--radius-sm: 6px`, `--radius-md: 10px`, `--radius-lg: 14px`, `--radius-xl: 20px`;
`--radius-2xl/3xl/4xl` are capped at 20px; `--radius: 10px`. Radius is used by role:

| Radius          | Used for                                                                                                                                                                          |
| --------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `rounded-full`  | Button (every variant and size), ToggleGroup chip, Tabs track and trigger (segmented), Badge, Switch, Progress, user Avatar, colour swatch, step-rail disc, Prototype states pill |
| `rounded-sm` 6  | Checkbox, Tooltip, BrandMark at 24–32 px                                                                                                                                          |
| `rounded-md` 10 | Input, Textarea, Select trigger, menu items, sidebar nav items, BrandMark at 40 px, upload thumbnails, diff lines                                                                 |
| `rounded-lg` 14 | Asset tile, photo mosaic (outer corners), Popover, DropdownMenu, Select content, Toast, Banner, choice card (RadioGroup), BrandMark at 64–96 px, drop overlay                     |
| `rounded-xl` 20 | Card (content panels: brand card, brand sheet, section in edit mode, pillar card, auth demo), Dialog, AlertDialog, bottom Sheet top corners                                       |

### Elevation

Only floating layers get a shadow. Values are `--elevation-popover` and `--elevation-overlay` in
`:root`/`.dark`, mapped to `shadow-popover` and `shadow-overlay`.

| Utility          | Light                                                      | Dark                                                    | Used for                                                                 |
| ---------------- | ---------------------------------------------------------- | ------------------------------------------------------- | ------------------------------------------------------------------------ |
| `shadow-popover` | `0 1px 3px rgb(0 0 0 / .06), 0 8px 24px rgb(0 0 0 / .10)`  | `0 1px 3px rgb(0 0 0 / .5), 0 8px 24px rgb(0 0 0 / .5)` | Popover, DropdownMenu, Select, Tooltip, Toast, the Prototype states pill |
| `shadow-overlay` | `0 2px 8px rgb(0 0 0 / .08), 0 24px 64px rgb(0 0 0 / .18)` | `0 24px 64px rgb(0 0 0 / .7)`                           | Dialog, AlertDialog, Sheet                                               |

Floating layers also get a 1 px `--border` edge. Brand cards and tiles stay flat on `card`. Bars
(top bar, tab bar, wizard footer, save bars, the photo page action bar) are translucent instead of
shadowed: `bg-background/80 backdrop-blur-xl` where `backdrop-filter` is supported, solid
`bg-background` otherwise, plus a 1 px `--border` hairline.

### Motion

- Durations: `--duration-fast: 150ms` (hover, press, toggles, the drop overlay),
  `--duration-base: 200ms` (Popover, DropdownMenu, Select, Tooltip, Toast), `--duration-slow:
250ms` (Dialog, AlertDialog, Sheet, Progress fill, brand sheet reveal). Easing:
  `--ease-standard: cubic-bezier(0.32, 0.72, 0, 1)` for enter and exit.
- Popover, menus, tooltip: fade + scale from 95 %. Dialog: fade + scale from 98 %. Side sheet:
  slide from the right. Bottom sheet: slide up. Toast: slide up + fade. Scrim: fade.
- The brand sheet reveal (the one orchestrated moment): each newly found part fades from 0 to 1
  over `--duration-slow`, with no movement; colour swatches stagger by 60 ms. Section Edit/Done
  swaps instantly.
- No colour transition when the theme changes; the switch applies at once.
- The only looping motion is the Button loading spinner and the Skeleton pulse.
- Reduced motion: `@media (prefers-reduced-motion: reduce)` sets `animation: none`,
  `transition: none` and `scroll-behavior: auto` on everything, so the sheet appears at once.
  `animation: none` (not a tiny duration) makes Radix mount and unmount overlays at once.

### Focus

One global rule: `:focus-visible { outline: 2px solid var(--ring); outline-offset: 2px; }`. It
follows each element's radius, so capsules and chips get a capsule ring. Components do not add
their own rings. Exceptions: menu and select items inside a floating layer show focus as the
`bg-accent` highlight; `main`, page `h1`s and the review card's `h2` receiving programmatic
focus show no outline.

### Breakpoint

One shell breakpoint: `lg` (1024 px). Below it, the phone layout (top bar + tab bar); at and above
it, the desktop layout (top bar + sidebar). Base controls are 44 px tall below `lg` and 36 px at
`lg+`.

## Components

All in `apps/web/components/ui/`, following the shadcn `radix-nova` pattern (`cva`, `cn` from
`@/lib/utils`, `radix-ui` primitives, `data-slot`), tokens only, no extra packages. Every
interactive component shows the focus ring, has a disabled state (50 % opacity, no pointer
events) and, where it takes input, an invalid state through `aria-invalid` (`border-destructive`).

| Component                           | Use it for                                                                                                                                                                                                                                                                                        | Variants                                                                                                                                                               | States                                                                                                                                                                |
| ----------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Button                              | actions; one primary per view; always a capsule (`rounded-full`)                                                                                                                                                                                                                                  | default (primary), secondary, outline, ghost, destructive (tinted), link; sizes sm (padding 12), default (16), lg (24), icon (a circle; 44 px phone, 32/36/44 desktop) | default, hover, focus, disabled, loading (`loading` prop: disabled, `aria-busy`, spinner)                                                                             |
| Input                               | single-line text                                                                                                                                                                                                                                                                                  | —                                                                                                                                                                      | default, invalid, disabled                                                                                                                                            |
| Textarea                            | multi-line text (`min-h-24`)                                                                                                                                                                                                                                                                      | —                                                                                                                                                                      | default, invalid, disabled                                                                                                                                            |
| Label                               | names every control, 8 px above it (`text-caption font-medium`)                                                                                                                                                                                                                                   | —                                                                                                                                                                      | dims with a disabled field                                                                                                                                            |
| Field, FieldDescription, FieldError | a label, its control and helper or error text, linked by `aria-describedby`; errors show `CircleAlert` in `text-destructive`                                                                                                                                                                      | —                                                                                                                                                                      | —                                                                                                                                                                     |
| Select                              | choose one of a short list (Radix Select)                                                                                                                                                                                                                                                         | —                                                                                                                                                                      | default, invalid, disabled                                                                                                                                            |
| Checkbox                            | on/off choice in a list or form; always in a 44 px row with its Label                                                                                                                                                                                                                             | —                                                                                                                                                                      | off, on, invalid, disabled                                                                                                                                            |
| Switch                              | settings that apply at once; always in a 44 px row with its Label                                                                                                                                                                                                                                 | —                                                                                                                                                                      | off, on, disabled                                                                                                                                                     |
| Tabs                                | a segmented control that switches views (Grid / List, Sign in / Sign up): capsule track, active segment `bg-background` with a 1 px `--border` ring and no shadow                                                                                                                                 | —                                                                                                                                                                      | default, active, disabled tab                                                                                                                                         |
| ToggleGroup, ToggleGroupItem        | filter chips (asset source) and day pickers (strategy)                                                                                                                                                                                                                                            | `type="single"` (items are radios) or `"multiple"` (pressed buttons with a `Check`); 32 px desktop, 44 px phone                                                        | off (`bg-secondary`), on (`bg-foreground text-background`), focus, disabled. Arrows move, Space/Enter toggles. A row scrolls inside itself on a phone, never the page |
| RadioGroup, RadioGroupItem          | choosing one of a few options that each need a sentence (strategy goal)                                                                                                                                                                                                                           | card layout: a `rounded-lg` tile at least 64 px tall with a title (body 500) and caption                                                                               | unselected (1 px `border-input`), selected (2 px `border-primary` and a `CircleCheck` in `text-link`), focus, disabled. Arrows move and select                        |
| Badge                               | status labels, not interactive; optional 14 px icon (`aria-hidden`)                                                                                                                                                                                                                               | neutral (`bg-secondary`), accent, success, warning, danger                                                                                                             | —                                                                                                                                                                     |
| Card                                | content panels on `bg-card`, `rounded-xl`, padding 16 phone / 24 desktop, no border or shadow; CardHeader, CardTitle, CardDescription, CardContent, CardFooter                                                                                                                                    | —                                                                                                                                                                      | default, loading (Skeletons)                                                                                                                                          |
| Avatar                              | people (round), initials fallback                                                                                                                                                                                                                                                                 | sizes sm 24, md 32, lg 40; shape round, square                                                                                                                         | image, fallback                                                                                                                                                       |
| Separator                           | divide groups (1 px `bg-border`)                                                                                                                                                                                                                                                                  | horizontal, vertical                                                                                                                                                   | —                                                                                                                                                                     |
| Skeleton                            | loading placeholders in the final shape; put them in a container with `aria-busy="true"` and a visually hidden "Loading"                                                                                                                                                                          | line, block                                                                                                                                                            | —                                                                                                                                                                     |
| Progress                            | known progress (crawl pages, uploads), with a label row above and a tabular value                                                                                                                                                                                                                 | —                                                                                                                                                                      | 0–100 %                                                                                                                                                               |
| Tooltip                             | short name for an icon button; 500 ms delay, opens on hover and focus; never the only label. `DisabledReason` wraps a disabled control in a focusable span so its tooltip says why ("Keep at least 4 pillars")                                                                                    | —                                                                                                                                                                      | open, closed                                                                                                                                                          |
| Popover                             | a short explanation or small form next to its trigger                                                                                                                                                                                                                                             | —                                                                                                                                                                      | open, closed                                                                                                                                                          |
| DropdownMenu                        | actions on an item, choosers (brand, theme, account); items, labels, separators, radio items with a check                                                                                                                                                                                         | default item, destructive item                                                                                                                                         | open, closed, highlighted item                                                                                                                                        |
| Dialog                              | a short focused task (rename); Close button top right; footer secondary then primary, stacked with the primary on top on a phone                                                                                                                                                                  | —                                                                                                                                                                      | open, closed                                                                                                                                                          |
| AlertDialog                         | confirm a destructive or irreversible action; Cancel focused first; no Close button                                                                                                                                                                                                               | default, destructive action                                                                                                                                            | open, closed                                                                                                                                                          |
| Sheet                               | details next to the page (side) or short lists and actions on a phone (bottom, with a grabber); built on the Radix dialog                                                                                                                                                                         | side right, bottom, auto (bottom below `lg`, right at `lg+`)                                                                                                           | open, closed                                                                                                                                                          |
| Toast                               | confirm an outcome after the fact (Radix Toast); `useToast().show({ title, description?, variant?, action? })`; 5 s, pauses on hover or focus, swipe right, F8 to jump. Bottom-right on desktop; a screen whose actions sit bottom-right marks itself `data-toasts="top"` to move them top-centre | default, success, error                                                                                                                                                | open, closed                                                                                                                                                          |
| Banner                              | inline alert the user must act on: offline, timeout, load errors, notices; `role="alert"` for danger, `role="status"` otherwise; optional action and dismiss                                                                                                                                      | info, warning, danger                                                                                                                                                  | —                                                                                                                                                                     |

Toasts confirm outcomes; anything the user must act on is a Banner.

### Brand components

In `apps/web/components/brand/`, `components/assets/`, `components/post/` (post types, status
labels, the platform-accurate `PlatformPreview`), `components/insights/` (view types and the SVG
`TrendChart`, which always comes with a text summary and a table), `components/settings/` and
`components/approval/` (`PostPreview`, shared by the email and its landing pages); data in as
props, never from `mocks/`. `PlatformPreview` crops the photo as the API posts it (4:5 on
Instagram, square on Facebook, LinkedIn and Google Business), takes `photo: null` (the "No photo"
block at that crop), `ai` (the "AI image" Badge) and `video` (`{src, poster}`: plays a video post at its
rendered aspect, see [Video posts](#video-posts-job-053)); `PostPreview` takes `morePhotos` (a row of thumbnails under the photo with "Carousel of {n} photos") and `videoNote` (the note in a
video's place); `components/post/review-queue.tsx` is the
shared `ReviewQueue`,
`components/post/post-detail.tsx` the shared `PostDetail` (with `BackLink` and `TryAgainBanner`, the danger
(or warning) Banner whose Try again stays mounted with `loading`), `components/insights/analytics-screen.tsx` the shared
`AnalyticsScreen`, and `components/settings/social-accounts-settings.tsx` the shared `SocialAccountsSettings`
over `SettingsHeader` and `Rows` in `components/settings/section.tsx`.

| Component                           | File                                       | What it is                                                                                                                                                                                                                                                                                               |
| ----------------------------------- | ------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `BrandMark`                         | `brand/brand-mark.tsx`                     | The brand's logo (`object-contain` on `bg-background` with a border) or a monogram: two initials (`font-display` 600) on the brand colour, inked by `inkOn`, with the inset ring; with neither, initials on `bg-secondary`. Sizes 24, 32, 40, 64, 96. `alt` only when the name is not printed next to it |
| `BrandMasthead`                     | `brand/brand-mark.tsx`                     | The brand context above brand screens: BrandMark 40 (32 on a phone), the name (`text-headline`), the website or "No website" as plain caption text, not a link                                                                                                                                           |
| `BrandSheet`                        | `brand/brand-sheet.tsx`                    | The identity sheet (see [Shared layouts](#shared-layouts)): mark, name, tagline, colours, fonts and up to three photos. `forming` says which parts are found yet; the rest are Skeletons in their final shape and the Card has `aria-busy="true"`                                                        |
| `BrandNav`                          | `brand/brand-nav.tsx`                      | Navigation, not a view switch: text links (body 500, 44 px, 24 px apart) on a 1 px `--border` baseline; the current one is `text-foreground` with a 2 px `bg-primary` bar under it, the others muted. Scrolls inside itself on a phone                                                                   |
| `BrandCard`, `BrandRow`             | `brand/brand-card.tsx`                     | The brand list's Grid card and List row (see Brand list)                                                                                                                                                                                                                                                 |
| `ProfileForm`                       | `brand/profile-form.tsx`                   | One section per field group, each read as content with Edit/Done (see Brand profile editor)                                                                                                                                                                                                              |
| `EvidencePopover`, `ConfidenceNote` | `brand/evidence-popover.tsx`               | The confidence text (plain when high or medium, Badge warning when low, "Edited by you" / "Added by you") and the Evidence trigger, in one right-aligned cluster                                                                                                                                         |
| `ProfileDiff`                       | `brand/profile-diff.tsx`                   | Compare two versions: From / To Selects, removed and added lines                                                                                                                                                                                                                                         |
| `StrategyForm`                      | `brand/strategy-form.tsx`                  | Live summary line, RadioGroup goal, platforms with ToggleGroup days, pillars, language, mix bar, autopilot                                                                                                                                                                                               |
| `PhotoRequestForm`                  | `brand/photo-request-form.tsx`             | Who to send the photo link to, optional PIN, the shot list                                                                                                                                                                                                                                               |
| `PhotoRequestScreen`                | `brand/photo-request-screen.tsx`           | The public photo request page (see Photo request page): request, gone flag, sender, already-received count, an uploads controller and an async PIN check in as props; used by `/prototype/p/[token]` and `/p/[token]`                                                                                    |
| `CalendarPreview`                   | `brand/calendar-preview.tsx`               | The first weeks as an agenda with a date block                                                                                                                                                                                                                                                           |
| `AddPostSheet`                      | `brand/add-post-sheet.tsx`                 | The calendar's "Add a post" form, with the `SlotEditing` callbacks and `refusalCopy` (see [Calendar](#calendar-prototypebrandsidcalendar))                                                                                                                                                               |
| `UploadQueue`                       | `assets/upload-queue.tsx`                  | Per-file progress; `layout="list"` (asset library) or `"grid"` (photo request page)                                                                                                                                                                                                                      |
| `AssetTile`, `AssetSheet`           | `assets/asset-tile.tsx`, `asset-sheet.tsx` | The library tile and the detail sheet                                                                                                                                                                                                                                                                    |

Platform icons are neutral lucide stand-ins (Camera, ThumbsUp, MapPin, Briefcase): lucide ships no
brand logos. Shot icons come from an `icon` key on each shot (`Utensils`, `Armchair`, `Users`,
`DoorOpen`, `Wine`, `Scissors`, `Camera`).

### Prototype states

`components/prototype/prototype-states.tsx`. One floating pill per screen, "Prototype states"
(`FlaskConical`, secondary sm capsule, `shadow-popover`), rendered last in `main` (or last on a
public page) so it is the last Tab stop. It opens a Popover on desktop (aligned end, 320 px) or a
bottom Sheet below `lg`, titled "Prototype states", whose first line is the screen's hint, then
the controls: `PrototypeShow` (Select "Show", or its own `label`), `PrototypeSwitch` rows and `PrototypeAction`
buttons.

- Choosing a Show option or pressing an action closes the layer and focuses the page `h1` (or the
  field the action filled). Switches leave it open. Escape returns focus to the pill.
- Position: 24 px from the bottom-right corner on desktop, 16 px on a phone, always 16 px (24 on
  desktop) above whatever bar the page root declares in `--bottom-bar` (the shell's `main`
  declares the tab bar; save bars, the wizard footer and the photo page action bar add theirs).
- It never holds the screen's primary action and never covers it.

## App shell

`apps/web/components/shell/AppShell` is the frame every signed-in screen sits in. It takes its
data as props (`user`, `workspaces`, `brands`, `basePath`, optional `onSignOut`, `children`) and
never imports from `mocks/`; the prototype passes fixtures, the real app (`app/(app)/`) passes API
data and `basePath=""`. `user.name` is optional: without it the account menu shows only the email
and the avatar uses the email's initial. The real app gets its brands from
`GET /v1/workspaces/{id}/brands` (brands still setting up are left out). With no brands, or on a
brand route whose brand is not listed (just created, or still setting up), the brand switcher is not
rendered and Calendar, Assets and Analytics link to `{basePath}/brands`. Each brand may carry `logo`
and `colour` (optional, additive) for its BrandMark. It mounts the Tooltip provider and the Toast
provider and viewport once.

#### Real app

- `/auth`: the Auth screen below on the API, without "Reset attempts" or the Prototype states pill;
  an invite has its own page, `/invite/[token]`. Server answers: wrong password (login 401, or 422 for a too-short
  password) shows the mismatch banner; 429 shows "Too many attempts" counting down from
  `Retry-After`; signup 409 shows the existing-account field error; a network failure or 5xx shows
  Banner danger "Something went wrong" / "Check your connection and try again." with the fields
  kept. Sign in goes to `/brands`, sign up to `/onboarding`.
- `/invite/[token]` (title "Join a workspace · AutoMarketer", FR-A5): the Auth screen's invite view on
  the API, with the inviter's email ("A teammate" once their account is gone). Someone without an
  account reads "Choose a password" (at least 10 characters); someone with one gives its password,
  with the mismatch and "Too many attempts" banners of `/auth`. "Accept and join" signs in and goes to
  `/brands`. "Decline" and links that can't be used replace the page with an h1, a line and "Go to
  sign in": "Invite declined" / "You won't join, and the link no longer works."; "This invite has
  expired" / "Ask for a new one: invites work 7 days."; "This link doesn't work" / "It may have been
  used, cancelled or replaced by a newer invite. Check you opened the whole link from the latest
  email.". "Couldn't reach AutoMarketer" has Try again.
- Session gate (`app/(app)/layout.tsx`, `GET /v1/me`): while loading, an empty page container with
  `aria-busy="true"` and a visually hidden "Loading"; a 401 goes to `/auth`; any other failure
  shows Banner danger "Couldn't load your account" / "Check your connection and try again." with
  "Try again".
- Not built yet (any app route a later job has not built): the Not designed yet layout with the h1
  "This screen isn't built yet" and no button; the shell nav is the way on. Title "Not built yet ·
  AutoMarketer".
- Error boundary (`app/error.tsx`, and `app/(app)/error.tsx` inside the shell): Banner danger "This
  page didn't load" / "Something went wrong on our side. Try again, or come back later." with "Try
  again". It never shows the error's text.
- `/onboarding` (`app/(public)/onboarding/`, the public frame, no shell, no Prototype states pill;
  title "Set up your brand · AutoMarketer"): the Onboarding wizard below on the API. The session
  check is the gate's (aria-busy while loading, 401 to `/auth`, Banner "Couldn't load your
  account"). "Read my website" sends `POST /v1/workspaces/{id}/brands` with `https://{address}`; a
  422 shows "That doesn't look like a web address…", a network failure or 5xx Banner danger
  "Something went wrong" / "Check your connection and try again." with the address kept. Reading
  polls the crawl job every second (`useJob`) and shows one "Pages read" Progress with "{n} %"; no
  "Found so far", no last-five paths, and the BrandSheet stays forming until the job succeeds and
  the profile loads (no photos). Read failed maps the job's error code: bad address codes "We
  couldn't find …" / "Edit address"; `robots_disallowed` "… doesn't let us read it"; `timeout` "…
  took too long to answer" / "It stopped answering while we read it. Sites are sometimes slow, so
  try again." / "Try again" (re-crawls the same brand); anything else "We couldn't read …" /
  "Something went wrong on our side. Try again, or tell us about your business instead." / "Try
  again". Profile has no Logo field; "Continue" PATCHes only changed fields (nothing when
  unchanged; a failure toasts "Couldn't save changes"). Your business creates the brand once per
  visit and uploads each picked file ("Couldn't upload {name}" / "Add it later in Assets." on a
  failure). Right after a brand is created (either path) the wizard sends `PATCH /v1/brands/{id}`
  with the browser's timezone once; the answer's zone is the brand zone, and a failure leaves
  `UTC` and shows nothing. Strategy loads the brand's strategy when the step is first reached (the
  no-website path also waits for the `manual_profile` job), so pillars are suggested from the
  profile as saved on the Profile step: Skeletons while it loads, the "Couldn't load
  the strategy" Banner with "Try again" when it fails, then `StrategyForm` with Badge "Proposed",
  the pillar suggestion Banners of the strategy screen below and no save action; the three pillar
  errors and limits of the strategy screen apply, and "Continue" with an error focuses the first
  invalid field (or scrolls to the section's error). The form is locked while it saves. Until the
  strategy has loaded the primary is "Skip for now". A brand without a country starts with the one of
  the browser's language ("de-AT" is Austria), shown in the Country Select to keep, change or clear;
  a language without one leaves "Choose a country", which stops nothing, and a saved country is
  never replaced by the guess. "Continue" sends the country when it changed (`PATCH
/v1/brands/{id}`), then `PUT …/strategy` (a failure of either
  toasts the strategy screen's save failure and stays), then `POST …/calendar/generate` `{}`, and goes on
  even when that POST fails. Voice (FR-N4) has its three captions written once per visit (`POST
…/voice/samples`, then the job's result); "Continue" saves the version (`PATCH /v1/brands/{id}`
  `voice_example`) and a failure toasts "Couldn't save changes" and stays. Accounts (FR-H8) has the designed h1, lead and rows on the brand's
  social accounts: each arrival lists them again (`GET …/social-accounts`, Skeleton rows in an
  `aria-busy` block only while there are none) and then checks with the partner once (`POST
…/sync`). The rows are the platforms the saved strategy posts to, in the API's order, or all of
  them when it names none the partner supports: "Not connected" with secondary "Connect", the
  handle with Badge "Connected" and no action, or the handle with Badge danger "Disconnected" and
  primary "Reconnect" ("Connect {Platform}" / "Reconnect {Platform}", the short name); there is no
  Disconnect (unlinking happens on the partner's page). Connect opens our partner's page in a new
  window at once (a blocked pop-up toasts "Couldn't open our partner's window" / "Allow pop-ups for
  this site, then try again."), so the wizard keeps everything typed; a failed connect closes the
  window and toasts the settings page's messages. Coming back to the wizard's tab checks again:
  "{Platform} connected" (focus on the h1) or "{Platform} isn't connected. Try again, or skip for
  now." (focus on its button, and the next return checks again). A list that fails shows Banner
  danger "Couldn't load social accounts" / "Check your connection and try again." with "Try
  again"; a failed check shows the settings page's partner warning above the rows. Leaving the step
  drops every late answer. "Continue" needs one listed account Connected; "Skip for now" always
  goes on. First calendar ("Your first weeks", because a held brand's plan covers 5 and others 4): while the
  job runs, "Planning posts" with "{n} %" and a Progress
  "Planning posts"; when it is done, the designed lead, "Times in {zone}." ("UTC" for UTC, else
  the zone's last part, `_` as spaces, and "time") and `CalendarPreview` from tomorrow in the
  brand zone (`GET …/calendar` for the `weeks` the generate answered); a failed job or POST shows
  Banner danger "Couldn't plan your first weeks" / "Try again, or plan it later from the calendar." with "Try again" (plans
  again). A plan that ends skipped (the strategy was saved again while it ran, for example after
  Back and Continue) is planned again at once and shows "Planning posts" meanwhile; an earlier
  plan never shows while a new one runs. A skipped Strategy shows Banner "Nothing planned yet" / "Save your strategy, then plan
  your calendar." The primary is the link "Go to calendar" to `/brands/{id}/calendar`. Photos has no shot list before sending (no API gives one) and the PIN
  line reads "We'll show the PIN once the link is sent. Share it with them separately."; the sent
  view shows the server's PIN and date. Errors on the email field: "Enter an email like
  name@example.com." (422), "We couldn't send the email. Try again." (502), else "Couldn't send the
  link. Check your connection and try again." On Photos, "Skip for now" tells the API and moves on
  when it answers; while it runs, it, "Back", "Exit" and "Send link" are disabled, and it is disabled
  while "Send link" runs. A failed skip toasts "Something went wrong" / "Check your connection and
  try again." and stays, with focus back on "Skip for now". While the server holds the brand's
  drafts for its photos and automatic writing is on, the First calendar lead adds "We'll write the
  drafts once the photos arrive, or when the link expires."; so not after a skip, even when a link is
  sent afterwards. Exit goes to `/brands`.
- `/brands/[id]/profile` (in the shell, title "Brand profile · AutoMarketer", no pill): the Brand
  profile editor on the API. Masthead: the profile's name and first colour, no logo and no website
  line (no API gives a brand's website). Caption "Version {n}, saved {d MMM}" plus " by you" for
  your own save; Versions rows show the date and the note. No Logo field. Save PATCHes the changed
  fields; a 409 opens "Someone saved a newer version" / "Version {n} was saved while you were
  editing. Compare first so you don't undo their changes." Compare loads the older version on
  demand. The draft Banner and Re-crawling Banner say "the website" for the address.
  "Re-crawl website" is always shown (no API says whether a brand has a website): it polls the job
  with a Progress, then toasts "No changes found. Your profile is up to date." when no draft came,
  "A draft is already waiting. Accept or discard it first." (409), "This brand has no website to
  re-crawl." (422) or "Couldn't re-crawl the website" / "Try again, or come back later.".
  Below the sections, "Voice on Instagram" (FR-N3, `VoicePanel`): not connected, one line and
  "Connect Instagram" (Settings, Social accounts); never read, one line and "Read my posts";
  reading, a Banner with Progress; then "Read from 47 posts on 12 Oct 2026. New posts follow it.",
  the facts (Sounds, Usual length, Emoji, Hashtags, What does best) and "Read again". "Posts we
  learn from" lists 5, then "Show all {n} posts": the caption on two lines, the date linking to the
  post, likes, comments, Badge "Example" and a Switch "Learn from this post", saved at once. A
  draft the reading left has the Banner "Your Instagram suggests changes" / "We read your latest
  posts on {d MMM}. Review the draft before it replaces your profile." Toasts: "We read your posts.
  Review the draft for your profile.", "We read your posts. There's nothing to change in your profile.", "We
  need at least 3 posts with text to learn how you write.", "Your profile is being updated. Try
  again in a minute." (409, here and on "Re-crawl website"), "Instagram is disconnected" or
  "Couldn't read your Instagram posts". Last, "A caption that sounds like you" (FR-N4): the caption
  picked during setup, or "None yet. Write one, and new posts take their tone from it.", with "Edit
  caption" / "Write a caption", which opens a Textarea ("New posts take their tone from it. Leave it
  empty for none.") with "Save caption" and "Cancel". Closing it returns focus to the
  button. A viewer sees no buttons or switches, and this
  part only when there is a caption.
- `/brands/[id]/assets` (in the shell, title "Assets · AutoMarketer", no pill): the Asset library
  on the API, the brand name from its profile and no website line. Pages of 100 with a secondary
  "Show more assets" under the grid; thumbnails through signed URLs. Every asset reads rights
  confirmed and has one version ("Original"); uploaded by "you" or "a teammate". Uploads check
  size and type first, then show the API's message for 413/415/422, else "Couldn't upload. Check
  your connection and try again." with "Retry". Request photos has no shot list and gives the PIN
  after sending. The Photo requests card lists only the requests sent during this visit (no API
  lists them), each with its Badge from the public request status ("Sent", "{n} files received",
  "Expired") and "PIN {pin}".
- `/brands/[id]/strategy` (in the shell, title "Strategy · AutoMarketer", no pill): the Strategy
  screen on the API, the masthead from the profile (name and first colour, no website line).
  Skeletons with `aria-busy` while loading; any failure shows "Couldn't load the strategy" / "Check
  your connection and try again." with "Try again". "Save strategy" shows once loaded. "Saved {d
  MMM}" is in the browser's zone. A proposed strategy with no pillars asks for them once per visit:
  Banner "Suggesting content pillars" / "We're writing them from your brand profile." with a
  Progress "Suggesting pillars"; when they arrive they fill the form only if it still has no
  pillars; a failure shows Banner warning "Couldn't suggest pillars" / "Add at least 4 yourself,
  or try again." with "Try again". Three more pillar errors than the prototype: "Add at least 4
  pillars." under the Content pillars heading, "Each pillar needs its own name." on a pillar whose
  name repeats an earlier one (ignoring case and spaces), "Add an example angle." on a named pillar
  with no angle. The form keeps to the API's limits: pillar names stop at 40 characters and angles
  at 120, "Add angle" is disabled at 5 (Tooltip "Up to 5 angles"), and a mix value that isn't a
  whole number from 0 to 100 shows "Use whole numbers from 0 to 100." The form is locked while it
  saves. A failed save toasts "Couldn't save the strategy" with "Some of it is outside what we can
  plan. Check each section and try again." for a 422, else "Check your connection and try
  again.", and keeps the form. Saving sends a changed country first (`PATCH /v1/brands/{id}`), then
  the strategy; a country that saved stays saved when the strategy then fails. For a viewer the whole
  form is disabled, there is no "Save strategy" and a Banner says "You can't change this strategy" /
  "Ask someone who can edit it."
- `/brands/[id]/calendar` (in the shell, title "Calendar · AutoMarketer", no pill): the Calendar
  screen on the API, showing the planned slots (a written post shows as its slot, locked), every date
  and time in the brand zone from `GET …/calendar`. It opens on the Month
  view on a desktop and on the Week view below `lg` (month cells are too small for text cards); the Week view starts on today's week in
  the brand zone. The caption counts everything planned from today through the next 92 days,
  the longest range the API lists; each grid loads its
  own days, a Skeleton card per day with `aria-busy` while it loads; a failure (including a range
  too far ahead) shows Banner danger "Couldn't load the calendar" / "Check your connection and try
  again." with "Try again". Cards are text cards: the time and platform icon over the idea as
  plain text in place of the photo, the pillar, no status Badge; named "{EEE d MMM, HH:mm},
  {platform}, {pillar}". The Sheet shows the idea, "{pillar}, {format}", "Why now: …" (hidden when
  the slot's why now is empty, as for a slot the user added), When (with the zone, "Mon 26 Oct,
  18:00 London time") and Where. Add post, New idea and Remove post work as in "Add, remove, new idea"
  of the Calendar screen, on the saved strategy (without one there is no Add post); a viewer sees
  none of the three.
  A new idea is followed through its job; a slot moved meanwhile keeps its new day and gets the idea
  its move asked for. Moving works as in the prototype: the hint reads "Drag a post to another day to
  move it, or open
  it to see more." ("Open a post to see it or move it." below `lg`), and a future slot without a
  post drags to another day or moves with the Sheet's "Move to another day" and "Move post"
  (`PATCH /v1/calendar-slots/{id}`), keeping its brand-zone time. A viewer's cards don't drag and
  the date field and "Move post" are disabled with the Tooltip "Ask someone who can edit it.";
  while a calendar generation runs slots are blocked the same way with "Wait until the calendar is
  planned". A day is a target only when the slot's time on it is after now and at most 366 days
  ahead: other days don't highlight, a drop there does nothing, "Move post" stays disabled, and the
  date field's `max` is that last day. A slot that is locked shows, where the move form would be,
  "This time has passed." for a past one, or for a slot with a post one line on its status
  and a secondary Button link: for `needs_review`
  "This post is written." and "Change its time in Review" (`/review`), for every other status "Open
  post" (`/posts/{id}`) under "This post is being written." (`draft`, `generating`), "This post is
  approved.", "This post was rejected.", "This post was skipped, so it won't go out.", "This post is
  scheduled.", "This post is going out now." (`publishing`), "This post is published.", "This post is
  exported for you to post by hand." or "This post couldn't be published." (`failed`); their cards
  don't drag and their
  names end with ", post written" or ", time passed". The card moves at once and the toast shows
  only after the API answers: "Post moved" / "It's now planned for {EEE d MMM, HH:mm}." with Undo
  (a prototype post keeps "Post moved" / "It now goes out {EEE d MMM, HH:mm}."); Undo sends the old
  time and shows no toast unless it is refused. A refused move puts the card back (a 404 removes it) and shows
  one error toast: 409 `slot_has_post` "This post is written or being written" / "Change its time
  in Review."; 409 `slot_too_close` "Too close to another post" / "Posts on one platform need at
  least 2 hours between them."; 409 `slot_started` "This post's time has passed" / "Only upcoming
  posts can move."; 422 "Pick a later day" / "Posts can move to a day from now to a year ahead.";
  404 "This post isn't on the calendar any more" / "We loaded the calendar again."; 403 "You can't
  move posts for this brand" / "Ask someone who can edit it."; anything else "Couldn't move the
  post" / "Check your connection and try again.". When two moves of one slot overlap, only the
  latest one's answer shows a toast, and the calendar is read again once none is in flight. After a
  move, an Undo or a refusal, focus goes to the slot's card on its day, or to the period heading
  when the card is gone. "Generate the next 4 weeks" says 5 while the brand's drafts wait for its
  photos (the API's `default_weeks`; the progress and the toast name the weeks its job plans), as does
  the empty state's "We write 4 weeks of posts from your strategy. Nothing goes out until you approve
  it." It follows its job:
  "Planning the next 4 weeks" with "{n} %" (a status region) and a Progress "Planning posts"
  (cards from tomorrow on are Skeletons; when the button that started it is gone, focus moves to
  the progress), then toasts "Next 4 weeks planned" / "{n} posts planned. Nothing is posted until
  you approve it.", "Your strategy changed while we planned" / "Generate again to plan with the
  new one." (a skipped plan), "Save your strategy first" / "We plan the calendar from your saved
  strategy." with "Go to strategy" (409), or "Couldn't plan the calendar" / "Try again, or come
  back later.".
  Real-app differences from the prototype, neither shown in the empty state or while the calendar
  loads. A secondary Button "Write posts" sits before "Generate the next 4 weeks" in the title row
  (`POST …/posts/generate`, `loading` while it runs); while a calendar generation runs it is
  disabled with the Tooltip "Wait until the calendar is planned", and "Generate the next 4 weeks"
  stays enabled while writing. When the request ends, focus goes back to "Write posts" if it was
  there or fell to the body. It shows exactly one toast: "Writing {n} posts" ("Writing 1 post") /
  "They appear in Review when they're ready. Nothing is posted until you approve it." (success);
  with posts over the limit, "Writing {n} posts" / "{m} more posts wait for the next daily limit.
  Use Write posts again after it resets." ("1 more post waits …", success); none queued over the
  limit, "Today's limit for new posts is reached" / "Use Write posts again after the daily limit
  resets." (error); nothing to queue, "All planned posts are written or being written" / "They
  appear in Review when they're ready." (default); 409, "Save your strategy first" / "We write
  posts from your saved strategy." with "Go to strategy" (error); 403, "You can't write posts for
  this brand" / "Ask someone who can edit it." (error); anything else, "Couldn't write posts" /
  "Check your connection and try again." (error). Between the title row and the generation
  progress, a 44 px Switch row: Switch `auto-write` with the Label "Write posts automatically" and
  the caption "We write each post 8 days before it goes out, for every brand in this workspace.
  Nothing is posted until you approve it." While it is on and the brand's drafts wait for its photos,
  a second caption line says "We're waiting for photos before we write this brand's posts, until {EEE
  d MMM, HH:mm} at the latest. Use Write posts to write them now." It shows the brand's workspace's
  `auto_write`, only once `GET /v1/me` and `GET /v1/workspaces/{id}` have answered (left out when
  either fails); editors and viewers see it disabled with the Tooltip "Ask an owner or admin to
  change this". A change shows at once and PATCHes `{"auto_write": on}`; changes while it saves are
  ignored, and the Switch stays enabled so focus stays on it. Toasts: "Automatic writing is off" /
  "We won't write posts until you use Write posts or turn this on again." (default), "Automatic
  writing is on" / "We write each post 8 days before it goes out." (success), 403 "You can't change
  this setting" / "Ask an owner or admin to change this." (error), else "Couldn't change automatic
  writing" / "Check your connection and try again." (error); on an error the Switch returns to its
  saved value.
- `/review` (in the shell, title "Review · AutoMarketer", no pill): the Review queue on the API for
  the workspace of the brand the switcher shows (else the first) (`GET …/review-queue`, 50 a page), brand names and colours from
  each brand's profile (a Skeleton while it loads, "Brand" on the monogram's `bg-secondary` when it
  fails) and every time in the brand zone from `waiting[].timezone`. Decisions change the loaded
  posts in place, so decided posts stay listed, dimmed, this visit; the count is the latest
  response's waiting count net of decisions since. The current post's pending check (and any check
  an edit, retry or undo started) is polled with `useJob`, then the post is loaded again; a rejected
  post's rewrite is not followed; when that post fails to load, it is tried again (1, 2 and 4 s
  later) before the check reads as failed. Brand zones come from every loaded page's `waiting` (a
  brand leaves it once nothing of it waits), an undone post comes back into the list on screen (also
  after the filter changed) with its brand's count, answers that land while "Show more posts" loads
  are kept, and editing the time of a page's last post keeps the next page from skipping the posts
  between. A failed profile reads "Brand" at once (no retries). Signed in without a workspace:
  Banner info "You're not in a workspace yet" / "Ask a workspace owner to invite you, then posts to
  review show up here." All caught up shows the same empty-state copy and has no "Back to brands".
  Server answers: 409 "This post changed" / "We loaded the latest
  version." (the post is loaded again), 404 "This post was deleted" (it leaves the list), 403 "You
  can't change posts in this workspace", else "Couldn't approve the post" (or undo, reject, save) /
  "Check your connection and try again."; Undo after the window toasts "This can no longer be
  undone.". A post whose slot has an empty why now (a slot the user added) has no "Why this slot"
  row: it is hidden.

### Regions

- Skip link "Skip to content": the first Tab stop, visible when focused, moves focus to `main`.
- `header` (sticky, 56 px, translucent): wordmark "AutoMarketer" (`font-display`, body 600,
  desktop only), brand switcher, theme menu, account menu. One instance at every width.
- Sidebar `nav "Main"` (`data-slot="sidebar-nav"`, 240 px, `bg-sidebar`, `lg` and up). Items are
  40 px, `rounded-md`, icon 20 and label body 500; hover `bg-accent`.
- `main#main` (`tabIndex=-1`): gutter 16 px phone / 32 px desktop, content `max-w-6xl`. It sets
  `--bottom-bar` to the tab bar's height below `lg`.
- Tab bar `nav "Main"` (`data-slot="tab-bar"`, fixed bottom, 56 px + safe area, below `lg`).

### Destinations

Same order everywhere; `{id}` is the current brand.

| Label     | Icon           | href                               | Current when the path starts with  |
| --------- | -------------- | ---------------------------------- | ---------------------------------- |
| Review    | `Inbox`        | `{basePath}/review`                | `{basePath}/review`                |
| Calendar  | `CalendarDays` | `{basePath}/brands/{id}/calendar`  | `{basePath}/brands/*/calendar`     |
| Assets    | `Images`       | `{basePath}/brands/{id}/assets`    | `{basePath}/brands/*/assets`       |
| Analytics | `ChartColumn`  | `{basePath}/brands/{id}/analytics` | `{basePath}/brands/*/analytics`    |
| Brands    | `Store`        | `{basePath}/brands`                | any other `{basePath}/brands` path |
| Settings  | `Settings`     | `{basePath}/settings`              | `{basePath}/settings`              |

The current item has `aria-current="page"`. In the sidebar it is tinted: `bg-primary-subtle
text-link`, label 600. In the tab bar it is `text-link`, label 600. Settings sits at the bottom of
the sidebar.

### Phone navigation

Tab bar: Review, Calendar, Assets, Analytics, More. More opens a bottom Sheet "More" with Brands
and Settings (48 px rows); choosing one closes it; Close, Escape or the scrim close it too. More is
shown in `text-link` when Brands or Settings is current.

### Brand switcher

A DropdownMenu. The trigger is a ghost capsule with the brand's BrandMark 24, its name (body 500)
and `ChevronsUpDown`; accessible name "Switch brand, current: {brand}". The menu lists brands
grouped under their workspace names (workspaces without brands are left out), each with its
BrandMark 24 (logo, or a monogram on its colour) before the name and a check on the current one.
The mark sits beside the menu item, so an item's text is exactly the brand name. Keyboard: Enter,
Space or ArrowDown opens, arrows move, typing jumps, Enter chooses, Escape closes and returns focus
to the trigger. On `{basePath}/brands/{id}/…` the brand in the URL is current (the first brand if
the id is unknown), and choosing another brand goes to the same section for it. Elsewhere the
current brand is the last one picked in this session, initially the first brand; picking only
changes the brand-scoped links. Not persisted across reloads until V0-10.

### Theme

Light, Dark or System; System (follows `prefers-color-scheme`) is the default. The theme menu
(icon button "Theme", Sun / Moon / Monitor) stores the choice in `localStorage["theme"]` and sets
the `dark` class on `<html>`; on System it follows OS changes live. An inline script in the root
layout `<head>` applies the stored choice before first paint, so a reload never flashes the wrong
theme. Blocked storage (private mode) still applies the choice until reload, with no error.

### Account menu

Icon button "Account" (user avatar). The menu shows the user name and email, then Settings
(`{basePath}/settings`) and Sign out. In the prototype Sign out is a link to `{basePath}/auth`. In
the real app it calls `onSignOut`: `POST /v1/auth/logout`, then (on 204 or 401) the query cache
is cleared and the user goes to `/auth`; on a network failure or 5xx a Toast error "Couldn't sign
you out" / "Check your connection and try again." shows and the user stays in the shell.

## Accessibility

- Contrast: every token pair in [Contrast](#contrast) meets WCAG 2.1 AA in both themes (4.5:1 text,
  3:1 focus ring and control borders), asserted by `apps/web/app/globals.test.ts`; monogram ink by
  `lib/brand-ink.test.ts`.
- Focus: a visible 2 px `--ring` outline on every focusable element via `:focus-visible`.
- Targets: at least 44×44 px below `lg` (tab-bar items, header buttons, controls, checkbox and
  switch rows, chips).
- Landmarks: `header`, `nav` (labelled "Main"), `main`; skip link first; `aria-current="page"` on the
  current destination, `aria-current="step"` on the current wizard step.
- Keyboard: everything works without a mouse; menus and overlays open from their trigger, move
  with arrows, close with Escape and return focus to the trigger. Overlays opened from state
  (dialogs opened by a list row, the conflict dialog) return focus to what had it
  (`app/prototype/return-focus.ts`).
- Icon-only buttons have an accessible name; decorative icons are `aria-hidden`. Colour is never
  the only cue: the mix bar has a text legend, the "needs a look" dot has hidden text.
- Reduced motion: transitions and animations are off.

## Copy rules

- Sentence case everywhere, plain and short. No jargon, no exclamation marks, no lorem ipsum.
- No middle dots joining meta strings in visible copy (document titles only). Use separate lines,
  positions or commas: "Version 3, saved 14 Oct by Ken Ito", "Restaurant, Sato Hospitality".
- Empty states are one line and one button.
- Errors say what happened and what to do ("Couldn't save changes. Check your connection and try
  again.").
- British spelling in copy ("colour").
- Name buttons after the action ("Delete draft", not "OK"); an action keeps its name through the
  flow ("Upload files" → "Uploaded").

## Prototype conventions

- Screens live under `apps/web/app/prototype/`. Screens inside the app shell go in the
  `app/prototype/(app)/` route group, whose `layout.tsx` passes the fixtures to the shell. Public
  pages (auth, onboarding, the photo request page, approval landing pages) go in the
  `app/prototype/(public)/` group, whose `layout.tsx` mounts only the Tooltip and Toast providers.
- Fixtures live in `apps/web/mocks/`, typed, no network, with fixed dates ("today" is `NOW` in
  `now.ts`, Thu 22 Oct 2026): `types.ts`, `now.ts`, `users.ts`, `workspaces.ts`, `brands.ts`
  (with `logo` and `colour`), `agency-brands.ts` (the 40-brand list, eight monogram colours, not
  passed to the shell), `social-accounts.ts`, `profiles.ts`, `crawl.ts` (steps with
  `photosFound`, `crawlPhotos`), `strategies.ts`, `calendar.ts`, `assets.ts` (with
  `brandCovers(brandId)`), `photo-requests.ts` (shots with an `icon` key), `invites.ts`,
  `review.ts` (the posts waiting for approval, one per `needsReview`), `posts.ts` (15 posts across
  four weeks in every status; it imports the review posts), `insights.ts` (analytics, learnings,
  campaign plans), `settings.ts` (members, API keys, usage, notification preferences, webhooks),
  `approvals.ts` (approval-link tokens and their states), `client-links.ts` (client review links and a comment), `voices.ts` (each brand's Instagram
   voice). Mock photos are real JPEGs
  and logos local SVGs under `apps/web/public/mock/` (credits in `assets/CREDITS.md`). Extend these files rather than adding data
  inside pages.
- Screen-level view types live with the components that render them
  (`components/brand/types.ts`, `components/assets/types.ts`); `mocks/types.ts` re-exports them.
  Components under `components/` take data as props and never import the fixtures.
- A state normal clicks can't reach (loading, load error, a conflict, a failed upload, a crawl
  scenario, the sample invite) is reached from the floating [Prototype states](#prototype-states)
  pill, never from chrome on the page. Pages look like the product.
- Uploads are simulated in local state (`app/prototype/simulated-uploads.ts`): about 2 s per file,
  staggered; nothing leaves the browser.
- Add your screen to the list on `/prototype` (`app/prototype/(app)/page.tsx`), in its group.
- Any `/prototype/...` route not built yet shows the not designed yet state through the catch-all
  `app/prototype/(app)/[...slug]/page.tsx`; a specific route takes precedence.
- How a human runs it: `docker compose up web` → http://localhost:5111/prototype.

## Screens

D2–D4 append their screens here.

### Prototype index (`/prototype`)

Title "Prototype", lead "Clickable screens on sample data. Pick one to review.", then three groups,
each an `h2`:

- **System:** Styleguide, Not designed yet (`/prototype/review`).
- **Onboarding and brands:** Auth, Onboarding, Brands, Brand profile (Nori Kitchen), Assets (Nori
  Kitchen), Strategy (Nori Kitchen) and Photo request page (`/prototype/p/nori-kitchen-photos`).
- **Journeys:** an ordered list J1 to J7, each "{name}: {one line}" with a link to its start route.

Cards are Card `rounded-xl` p-6, one link each, title (headline), description (caption, muted) and
a `ChevronRight` top right; two columns on desktop, one on a phone; hovering turns the title
`text-link`.

### Styleguide (`/prototype/styleguide`)

The living reference every later web job is checked against. Title, intro, a row of section links,
then sections Colours, Type, Spacing, Radii, Shadows, Motion and Components, each with an `h2`.

- Colours: "Showing the light theme. Change it from the theme menu." (or the dark one); 41 swatches
  grouped Surfaces, Text, Accent, Status, Lines, Overlay, Charts, Sidebar and On brand colour. Each
  swatch shows a chip, the token name and its hex value read live from the page, so it always
  matches `globals.css`. On brand colour adds the ink rule sentence and three sample monograms
  (`#1F3A2E`, `#E9E2D0`, `#7B61FF`) with the ink each takes.
- Type: one row per size with a sample and its spec, the two families (`--font-display` and
  `--font-sans`), and a proportional versus tabular numerals demo.
- Spacing: one bar per allowed step. Radii: one tile per radius with its role. Shadows: popover and
  overlay tiles.
- Motion: Fast, Base and Slow rows with a dot each, the easing, and a "Play" button that moves the
  dots (they jump under reduced motion).
- Components: one `h3` per component with each state labelled; every overlay (Tooltip, Popover,
  Dropdown menu, Dialog, Alert dialog, both Sheets, three Toasts) opens from a trigger. Toggle
  group (single and multiple), Radio group (choice cards), Brand mark (every size, logo and
  monogram), Brand sheet (Nori Kitchen complete, and forming with every part a Skeleton) and
  Prototype states (the page's own pill, with a sample switch and action).

### Not designed yet (any other `/prototype/...` route)

Inside the shell, centred: a `PencilRuler` icon, "This screen isn't designed yet" (`text-title`)
and a primary capsule "Back to prototype" to `/prototype`. Document title "Not designed yet ·
AutoMarketer".

### Shared layouts

**Brand screen header** (profile, strategy, assets): `BrandMasthead`, 24 px, `BrandNav` (`nav
"Brand"`: Profile, Strategy, Assets, Calendar), 32 px, then the title row: `h1` "Brand profile" /
"Strategy" / "Assets" (`text-display`) with any badge, its caption (muted), and actions to the
right on desktop or in a wrapping row below on a phone. On profile and strategy the title row and
everything below sit in a `max-w-3xl` column, so the actions line up with the form's right edge;
on assets the column is the full `max-w-6xl`. A brand route whose id is not a fixture brand shows
not designed yet.

**Brand sheet:** a Card (`rounded-xl`, 16 px phone, 32 px desktop). Desktop: BrandMark 96, the
name (`text-display`), the tagline (`text-headline` 400, muted), 24 px, the swatches (32 px
circles with tabular hex captions; a `ul` "Brand colours" whose items read "Colour #1F3A2E") and
"Headings in Fraunces" (caption, muted) on the left; a photo mosaic on the right (up to 320 px:
3 photos as 2fr/1fr with the first spanning two rows, 4 px gaps, aspect 4:3, outer corners
`rounded-lg`). Phone: mosaic on top, then BrandMark 64 and the rest. No photos: no mosaic. No
fonts: no fonts line. No logo: a monogram. While forming, each part not found yet is a Skeleton in
its final shape and fades in when its crawl group lands; the Card is `aria-busy` until done.

### Auth (`/prototype/auth`)

Public, no shell. Purpose: say what the product does, then let people in. Header: wordmark and
ThemeMenu.

- Desktop: left 7/12, `h1` "Your website, turned into a month of posts", one lead line "Paste your
  address. We learn your brand, plan four weeks of posts and wait for your OK.", and the demo
  panel: a Card that is one image (`role="img"`, "Example: Nori Kitchen's website turned into a week
  of posts", children hidden) with the site address, Nori Kitchen's BrandMark 64, name and
  colours, and three of its photos as post tiles dated "Tue 27 Oct", "Thu 29 Oct", "Sat 31 Oct".
  Static. Right 5/12: the form column (400 px, no card) with capsule Tabs Sign in | Sign up,
  Email, Password with a show/hide icon button and a primary lg submit. Phone: header, `h1`, lead,
  form; no demo panel.
- Field errors on submit, focus on the first invalid field: "Enter an email like
  name@example.com.", "Enter your password.", sign up under 10 characters "Use at least 10
  characters." (helper "At least 10 characters."), sign up as `maya@example.com` "There's already
  an account with this email." with "Sign in instead" (switches tab, keeps the email).
- Wrong password (`wrong`): Banner danger "That email and password don't match" / "Check them and
  try again."; password cleared and focused.
- Rate-limited (fifth wrong in a row, FR-A2): Banner "Too many attempts" / "For your security,
  sign-in is paused. Try again in 15:00." counting down, with the prototype's ghost "Reset
  attempts"; Sign in disabled.
- Invite (Prototype states "Open sample invite", FR-A5): the tabs give way to the workspace
  BrandMark 64, `h2` "Join Night Owl Group", "Ken Ito invited you as an editor. The invite works
  until 29 Oct 2026.", read-only email, Password, "Accept and join" → `/prototype/brands`;
  "Decline" → toast "Invite declined", back to Sign in.
- Success after 600 ms loading: sign in → `/prototype/brands`, sign up → `/prototype/onboarding`.
- Prototype states hint: "Any password signs in. Use "wrong" to see the error; five in a row show
  the limit."

### Onboarding wizard (`/prototype/onboarding`)

Public focused frame (no shell). Purpose: from an address (or no website) to a believable first
month, without losing anything on the way back.

- Header (56 px, translucent): desktop the wordmark; phone "Step 2 of 7" (caption 500) with a 4 px
  Progress under the header. ThemeMenu and ghost "Exit" (AlertDialog "Leave setup?" / "What you
  entered here won't be kept." → "Leave setup" to `/prototype/brands`).
- **Step rail** (desktop, 240 px, `nav "Setup steps"`, an `ol`): 44 px rows of a 24 px disc and
  the step name. Done: `bg-secondary` disc with a `Check`, and a button named "Website, done, go
  back" that jumps back with every value kept. Current: `bg-primary` disc, name 600,
  `aria-current="step"`. Upcoming: `border-input` disc, muted, not focusable. Website path:
  Website, Profile, Strategy, Voice, Accounts, Photos, First calendar; no-website path: Your business,
  Strategy, Voice, Accounts, Photos, First calendar.
- Content column: 64 px from the rail, `max-w-2xl` (Reading and First calendar `max-w-4xl`); the
  step `h1` (focused on every step change) and lead, 32 px, the step.
- Footer (sticky, translucent, aligned to the column): Back (secondary) left; "Skip for now"
  (ghost) where allowed and the primary right. On desktop the right group stops 280 px short of
  the window's edge, so the Prototype states pill never covers it. Phone: "Skip for now" on its own
  full-width row, then Back and the primary (which grows). Enter in a single-line field submits
  the step; Back keeps every value.
- Prototype states, on every step: hint "Pick a scenario. It fills in the address." with "Works",
  "Typo in address", "Site blocks us" and "Site too slow"; each fills the address on the Website
  step (going back to it if needed) and focuses the field, so "Read my website" is the next press.
  Typing another address afterwards reads that address instead.

Steps:

- **Website (1 of 7):** "What's your website?", "We'll read it to learn your brand. It takes about a
  minute.", Input "Website" (`max-w-md`, placeholder "yourbusiness.com"), link-button "I don't have
  a website". Errors "Enter your website address." and "That doesn't look like a web address. Try
  something like yourbusiness.com." Primary "Read my website", or "Continue" when that address
  was already read (no re-crawl, profile edits kept).
- **Reading (the signature moment):** "Reading norikitchen.example" (→ "We've read
  norikitchen.example"), "This takes about a minute. Watch your profile take shape." (→ "Check the
  brand sheet, then review your profile."), the forming
  BrandSheet: name and tagline land first, then colours, logo and fonts, while the crawled photos
  fill the mosaic (about 6 s). Below, two columns: "Pages read" ("7 of 15", Progress, the last five
  paths, newest in foreground) and "Found so far" (eight groups ticked off, two columns of four).
  A polite live region announces each group ("Found your name and tagline", …) and "Profile
  ready. 12 pages read." Focus waits on "Cancel" while it reads; nothing moves it when it
  finishes. "Cancel" returns with the address kept; "Review profile" enables when done.
- **Read failed (FR-B1):** the sheet gives way to a left-aligned block with a 48 px icon
  (`Link2Off` destructive for a bad address, `CircleAlert` warning otherwise), the `h1`, the
  explanation and two buttons: the retry (primary), then "Continue without a website"
  (secondary). Bad URL "We couldn't find norikitchen.exmaple" / "Check the address for typos and
  try again." → "Edit address"; blocked "members-only.example doesn't let us read it" → "Try
  another address"; timeout "slow-site.example took too long to answer" ("We read 3 pages before
  it stopped answering…") → "Try again" (succeeds the second time). Edit and try another return
  to the Website step with the address selected. No footer.
- **Profile (2 of 7):** "Check your brand profile", "This is what we learned. Fix anything that's
  off; you can change it later too.", the formed BrandSheet (live with edits), Banner warning "3
  fields need a look" / "We weren't sure about these. Check them before you continue." with "Show
  me" (opens the first section holding a low-confidence field, Audiences, and focuses that field),
  then `ProfileForm` without the section index. "Continue" closes open sections and keeps their
  values; an invalid field opens its section instead.
- **Your business (no-website path, 1 of 6, FR-B7):** "Tell us about your business", in one
  `max-w-md` column: Business name, What you do, Industry, and "Logo or photos" (Optional): a
  dashed 88 px `rounded-lg` target with "Choose files"; picked files are 64 px `rounded-md`
  thumbnails with a Remove icon button each. Errors "Enter your business name.", "Describe what
  you do in a sentence or two.", "Choose an industry."
- **Strategy:** "Choose how you'll post" with Badge "Proposed", then `StrategyForm` without a save
  action; Continue validates like the strategy screen.
- **Voice (FR-N4):** "Which sounds most like you?", "The same idea in three tones. Pick one and
  change any words; new posts follow it." "The idea: {idea}" (caption, muted), a RadioGroup "Captions"
  of three choice cards (the tone as title, the caption below) and, once one is picked, Textarea
  "Your version" holding it to edit; link-button "Show three others" replaces the three and clears
  the pick. While they are written: three Skeleton cards ("Writing three captions"). Failed: Banner
  danger "Couldn't write the captions" / "Try again, or skip this for now." with "Try again".
  "Continue" needs a caption; while it saves, Back and "Skip for now" wait. "Skip for now" saves
  nothing.
- **Accounts (FR-H8):** "Connect your accounts", "We post through our publishing partner. You can
  do this later in settings." A list (no card, 64 px rows, 16 px apart) of the platforms chosen
  in Strategy: icon in a 40 px `rounded-md` `bg-secondary` tile, the name, "Not connected" and a
  secondary "Connect"; connected rows show the handle, Badge success "Connected" (`Check`) and a
  ghost "Disconnect" (closing the partner window leaves focus on that row's button). "Connect" opens the simulated partner Dialog "Connect Instagram" (Cancel
  toasts "Instagram isn't connected. Try again, or skip for now."; "Allow" toasts "Instagram
  connected"). Continue needs one connection; "Skip for now". Toasts sit top-centre on desktop
  here, clear of the footer.
- **Photos (FR-N1):** "Ask for real photos", "Real photos beat AI images. We'll text or email the
  owner a link; they pick photos from their phone.", `PhotoRequestForm`. After "Send link", "Skip
  for now" is gone and Continue is the only way forward.
- **First calendar:** "Your first 4 weeks", "16 posts planned. Nothing is posted until you approve
  it." (12 for Fresh Start), "Times in London time.", `CalendarPreview`: per week an `h2` "Week of
  26 Oct" and "4 posts", then rows with a 56 px date block (48 on a phone: "Tue", "27"), the idea
  (body 500), the time (right on desktop, under the idea on a phone), platform, format, a pillar
  Badge and "Why now: …" (hidden when a slot's why now is empty); a hairline between weeks. "Go to calendar" →
  `/prototype/brands/nori-kitchen/calendar` (website path) or `/prototype/brands/fresh-start/calendar`.

### Brand list (`/prototype/brands`)

In the shell. Purpose: see every brand's state at a glance and get into one. `h1` "Brands" with
primary "Add brand" (→ onboarding); a row with Search "Search brands" ("/" focuses it), "{n}
brands" and the Grid | List Tabs (arrow keys move).

- **Grid** (default up to 12 brands; 3 / 2 / 1 columns): `BrandCard`, a Card `rounded-xl` with no
  padding that leads with a photo strip (`aspect-video`, the brand's `brandCovers`: 3 photos as
  2fr/1fr, 2 side by side, none: the brand colour, or `bg-secondary`, with "No photos yet" on a
  `bg-secondary` capsule, never text on the colour). Photos are `alt=""`. Then BrandMark 40, the
  name (headline; the card's main link → profile) and "Restaurant, Sato Hospitality", and three
  plain 44 px rows (icon 20 muted, text `text-foreground`, `ChevronRight` on links, `bg-accent` on
  hover): "Next post Sat 24 Oct, 18:30" with a platform icon read as "on Instagram" (→ calendar)
  or "Nothing planned yet" + "Plan posts" (→ strategy); "2 to review" (→ `/prototype/review`) or
  "Nothing to review"; "Connected Instagram, Facebook", or Badge warning "Token expiring" +
  "Reconnect LinkedIn", or Badge "No accounts" + "Connect accounts" (both →
  `/prototype/settings/social-accounts`). Problem links are the only `text-link` on a card.
- **List** (default above 12 brands; either view at any count): grouped by workspace, each an `h2`
  with "{n} brands" and a Card of 64 px `BrandRow`s with hairlines: BrandMark 32, name link and
  industry, next post, review count and health. Agency brands have no logo files, so they show
  monograms in eight colours with ink by the ink rule. No pagination: search narrows across all
  brands, and groups with no match are hidden. No match: 'No brands match "{query}".' + "Clear
  search".
- Prototype states Show: 3 brands | No brands | 40 brands | Loading | Load error.
- Empty: the search row and tabs and the header's "Add brand" are hidden; a centred Card with a
  dashed 64 px square, "Add a brand to start planning posts." and primary "Add your first brand"
  (→ onboarding).
- Loading: three card Skeletons in the card shape, `aria-busy`. Load error: Banner "Couldn't load
  your brands" / "Check your connection and try again." + "Try again" (focus moves to the h1 while
  it reloads); "Clear search" puts focus back in Search.

Real app (`/brands`): title "Brands · AutoMarketer", no Prototype states pill, on `GET
/v1/workspaces/{id}/brands` for every workspace, every page loaded, again each time the page opens.
The default view is the Wall of `FeedRow`s with Wall | List tabs (List above 12 brands); this
supersedes the section's Grid and `BrandCard` text. Per row: the name → profile, the next post →
calendar, "Plan posts" → strategy, "{n} to review" → `/review`, "Connect accounts" →
`/settings/social-accounts?brand={id}`, "Add photos" → assets. The Wall's tiles are up to 5 of the
brand's own photos (uploaded or crawled, never AI images), shown plain: no Review ring, no Review
chip, no time chip. Brands show monograms, because no API gives logos, and never "Token expiring",
because accounts carry no expiry. A brand without a saved profile is a "Setting up" row: BrandMark
monogram, the brand name, else its website's host, else "New brand", as plain text, the workspace
name (Wall), a neutral Badge "Setting up", and no links, planning, review or health rows or tiles;
it counts in "{n} brands" and search finds it. Limits: "{n} to review" opens the first workspace's
queue, and "Add brand" creates in the first workspace.

### Brand profile editor (`/prototype/brands/[id]/profile`)

In the shell. Purpose: keep the brand's facts right, and see where each one came from. Brand
screen header with `h1` "Brand profile", caption "Version 3, saved 14 Oct by Ken Ito", actions
secondary "Re-crawl website" (brands with a website) and secondary "Versions". Then any Banner
(draft pending, re-crawling), the BrandSheet at full width (live with edits, before they are
saved), 48 px, and on `xl` a sticky 200 px index `nav "Profile sections"` ("On this page"; the
section in view in foreground 500, others muted; an 8 px `bg-warning` dot with hidden "needs a
look" on Audiences, Look and feel and Social) beside the sections column (`max-w-3xl`).

- **Sections** (Basics, Products and services, Audiences, Tone of voice, Look and feel, Places and
  languages, Offers and events, Social), each an `h2` (`text-title`) with a secondary sm "Edit"
  ("Edit Basics"). In read mode each FR-B4 field shows its label (caption 500, muted) left and
  `ConfidenceNote` right: "High confidence" / "Medium confidence" as plain caption, or Badge
  warning "Low confidence" with "We weren't sure about this. Check it before you rely on it."
  under the value; then the Evidence trigger (ghost icon button, `Quote`, named "Evidence for
  {field}", Tooltip "Evidence") opening `EvidencePopover`: the page URL, the snippet as a quote
  (2 px `--border` bar), "{level} confidence (0.92)". Values read as content: text; neutral
  Badges for selling points, languages and hashtags; one line each for locations, fonts and
  competitors; two-line items (name 500, detail muted) for products, audiences and offers; tone
  words then "Do" (`Check`, success) and "Don't" (`X`, destructive) columns; 40 px swatches with
  hex; the logo as BrandMark 64. Manual fields say "Added by you" (Fresh Start: every field, no
  Evidence), edited ones "Edited by you".
- **Edit mode:** "Edit" turns that section into a Card with the inputs for its fields (same
  controls, errors and helper text), focuses the first, and the button becomes primary "Done".
  Several sections can be open. "Done" validates that section first: an invalid field keeps it
  open with its error and focus; otherwise it closes and focus returns to "Edit". A list at its
  minimum explains its disabled Remove ("Keep at least 2 audiences").
- **Dirty:** sticky save bar (above the tab bar on a phone, at the foot of the column on desktop)
  "Unsaved changes", "Discard" (AlertDialog "Discard your changes?" / "Keep editing", "Discard
  changes") and "Save changes" → toast "Saved as version 4". Empty name "Enter the brand name."
  (opens Basics); bad hex "Use a hex colour like #1F3A2E."
- **Versions** Sheet: 64 px rows, newest first: "Version 3" (body 500), "14 Oct, Ken Ito" and the
  note (caption), Badge "Current"; "Compare with current" → the compare view, which replaces the
  sections (not the sheet): "Back to profile", "Compare versions", From and To Selects in one row,
  "3 fields changed", and per field the removed lines (`Minus`, `bg-destructive-subtle`) and added
  lines (`Plus`, `bg-success-subtle`). Opening it scrolls "Compare versions" into view and
  focuses it; "Back to profile" returns focus to the button that opened it.
- **Draft pending** (Pulse Club, FR-B5): Banner "A re-crawl found changes" + "Review draft" →
  compare Version 2 with the Draft, "Discard draft" (AlertDialog "Discard this draft?") and
  "Accept draft" (toast "Draft accepted. It's now version 3.").
- **Conflicting edit** (Prototype states switch "Someone else saves first", then save): Dialog
  "Ken Ito saved a newer version" / "Version 4 was saved at 10:42 while you were editing. Compare
  first so you don't undo their changes." with "Compare versions" and "Save my changes as
  version 5".
- **Re-crawling** (Nori): Banner with Progress, then toast "No changes found. Your profile is up to
  date."; with a draft waiting, toast "A draft is already waiting. Accept or discard it first."
- Prototype states Show: Ready | Loading | Load error. Loading: Skeletons, `aria-busy`. Load
  error: Banner "Couldn't load the profile" + "Try again".

### Asset library (`/prototype/brands/[id]/assets`)

In the shell (the "Assets" destination). Purpose: the brand's pictures, front and centre, with
where they came from and whether we may use them. Brand screen header with `h1` "Assets" and
actions secondary "Request photos" and primary "Upload files" (a hidden multiple file input), and
directly under it "Drop files anywhere on this page, or use Upload files. Images up to 25 MB,
videos up to 500 MB. Logos and fonts too." (phone: "Images up to 25 MB, videos up to 500 MB.").

- **Drop:** dragging files over the page shows an overlay inside it (`rounded-lg`, 2 px dashed
  `border-primary`, `bg-background/90`, `Upload`, "Drop to upload"); dropping starts the same
  simulated upload.
- **Uploads** (while any exist): `UploadQueue` list (thumbnail, name, size, Progress, "Uploaded"
  or the error with "Retry", Remove) and "Clear finished".
- **Photo requests** (when any exist): a Card of 64 px rows: the email or WhatsApp number (body 500) with Badge
  "Sent" / success "12 files received" / "Expired", "Sent 20 Oct, expires 27 Oct" (or "Sent 1 Sep,
  expired 8 Sep"), "PIN 4821", "Open link" (new tab) and "Send again" on expired rows.
- **Library:** `h2` and "{n} assets"; source chips (ToggleGroup single: All sources, From the
  website, Uploaded, From the owner, AI generated); Type and Tag Selects; ghost "Clear filters"
  while filtered. Grid of square `AssetTile`s (4 columns `xl`, 3 `lg`, 2 on a phone; gaps 16 / 8):
  a button named "{alt}, {source}" plus its badges ("AI image" `Sparkles`, "Rights unconfirmed"
  `TriangleAlert` in warning, "0:15" `Play`) on `bg-popover` with a border, then the name
  ("Tonkotsu ramen", caption 500) and the source (muted). Fonts show "Aa" on `bg-card`; logos are
  contained on `bg-background` with a border.
- **AssetSheet** (right at 480 px on desktop, bottom on a phone): the preview (contained, up to
  320 px), the name (`text-headline`), source and rights Badges, then Rights (crawled and
  unconfirmed: Banner "Confirm your rights to use this" + Checkbox "I have the rights to use this
  image" → toast "Rights confirmed"), Alt text with "Save alt text" (empty: "Describe the image in
  a few words."; a photo without one yet: "AI writes one soon after the upload. You can also write
  your own."), Improve, Crops (1:1, 4:5, 9:16, 16:9, `rounded-md`), Details (a definition list),
  Versions and "Delete asset" (AlertDialog, then toast "Asset deleted" with "Undo").
- **Improve this photo** (FR-C4, photos with confirmed rights): "What should change?" (Textarea; too
  short: "Say in a few words what should change."), "Where?" (Select: the whole photo, a half, or
  the middle) and "Make a new version" (loading, "Making it takes about a minute. You can close this
  meanwhile."). The new version is an asset of its own with the "AI image" badge: the open sheet
  moves on to it, focus on its name, toast "New version ready" (with "Show" when the sheet was
  closed). **Versions** lists the photo and all AI versions of it, newest first: "Current" on the
  open one, "Open" on the others. Nothing is replaced, so nothing needs restoring.
- Upload errors: "Too large. Images can be up to 25 MB.", "Too large. Videos can be up to 500
  MB.", "We can't use this file type. Upload images, videos, logos or fonts.", and with the
  Prototype states switch "Fail the next file" on, "Couldn't upload. Check your connection and try
  again." + "Retry".
- Request photos: Dialog "Request photos" with `PhotoRequestForm` ("Send to", "Protect with a PIN"
  → "PIN 4821. Share it with them separately.", "What we'll ask for" with the shot icons, Cancel /
  "Send link"), then "Link sent to …", "Open link" (new tab), "Copy link" and "Done"; a "Sent" row
  is added, toast "Link sent".
- Empty (Fresh Start): a centred Card "No photos yet. Ask the owner to send some from their phone."
  with primary "Request photos"; "Upload files" turns secondary; no filters or library heading,
  and no Photo requests card until a request is sent from here (then its row shows above the
  Card). No filter match: "No assets match these filters." + "Clear filters".

- Prototype states Show: Ready | Loading | Load error. Loading: eight square Skeletons. Load error:
  Banner "Couldn't load your assets" + "Try again".

### Strategy (`/prototype/brands/[id]/strategy`)

In the shell. Purpose: decide what to post, where and how often, in one screen. Brand screen
header with `h1` "Strategy", Badge "Proposed" while proposed, caption "Saved 14 Oct" once saved,
primary "Save strategy" beside the title (phone: a bar above the tab bar). Then `StrategyForm`
(FR-D1, FR-D2), sections 48 px apart:

- The live summary line (`text-headline` 400, `aria-live="polite"`): "16 posts every 4 weeks on
  Instagram, Facebook and Google Business." (posts per week × 4, summed over checked platforms);
  with none checked "Pick a platform to see your plan."
- Goal: RadioGroup "Main goal" of six choice cards (3 / 2 / 1 columns), each with its caption
  ("Get bookings or orders.").
- Platforms: unchecked platforms are a plain row; checked ones a Card: Checkbox, a 40 px icon
  tile, the name, "Posts per week" Select; Switch "Let AutoMarketer pick days and times"; when
  off, "Days" chips (ToggleGroup multiple, "Thu" named "Thursday") and "Time".
- Content pillars, "4 to 6", "Add pillar" (disabled at 6, Tooltip "Up to 6 pillars"); two columns
  of pillar Cards: "Pillar name", "Example angle" rows, "Add angle", Remove (disabled at 4, Tooltip
  "Keep at least 4 pillars").
- Language: Checkbox rows.
- Country: a Select under its `h2` of every country with a public holiday calendar, by English name
  ("Choose a country" while there is none, "No country" first to clear it; typing jumps to a name).
  Under it "We plan around its public holidays and seasons." or, without one, "Without a country, we
  plan no public holidays and use the northern hemisphere's seasons.", then "Posts already planned
  stay as they are until you generate the calendar again."
- Content mix: a 24 px capsule bar of segments `--chart-1` / `--chart-2` / `--chart-4` that follows
  the numbers, a text legend ("Images 60 %"), then the Images, Carousels and Videos inputs and
  "Total 100 %".
- Autopilot: Switch "Post without asking me" (off) with "When this is on, we approve a post
  without warnings 24 hours after we email you about it, unless you change or reject it first. It
  stays off until you turn it on."; toggling toasts
  "Autopilot on" / "Autopilot off". An autopilot brand's calendar is also planned further ahead by
  itself, so at least two weeks are always planned; a week whose posts were all removed is planned again.

- Proposed (Fresh Start, and every brand in the wizard): Banner "We proposed this from your brand
  profile" / "Change anything, then save. Nothing is planned until you do." Save → toast "Strategy
  saved", badge and Banner removed. Nori Kitchen and Pulse Club are saved.
- Validation: "Pick at least one platform.", "Pick at least one day.", "Name this pillar.", "Pick
  at least one language.", "Make the mix add up to 100 %. It's 110 % now."
- Prototype states Show: Ready | Loading | Load error. Loading: Skeletons, `aria-busy`. Load error:
  Banner "Couldn't load the strategy" + "Try again".

### Photo request page (`/prototype/p/[token]`)

Public, phone first (one `max-w-md` column, centred on desktop). Purpose: the owner sends real
photos in under a minute and knows it worked.

- A 96 px band in the brand colour (`bg-card` without one) with the inset ring, full width, and the
  BrandMark 64 with a 4 px `bg-background` ring overlapping it by 32 px, so the owner recognises
  their own business on a link from a stranger.
- "Send photos to Nori Kitchen", "Maya Sato is setting up Nori Kitchen's posts and would love a few
  real photos.", `h2` "What to send" with the vertical's shots as 44 px rows with icons
  (restaurant, nightlife, salon) and "Phone photos are fine. Daylight works best."
- Picked photos: `UploadQueue` grid (2 columns at 375, 3 from 480, gap 8): square thumbnail, file
  name, Progress then "Sent" (`Check`, success); an error dims the thumbnail with "Couldn't send
  this photo." and "Retry" (named "Retry {file}"). "{n} of 30 photos", "This link works until 27
  Oct.", "Sent with AutoMarketer".
- Action bar (fixed bottom, translucent, safe area): "Choose photos" (primary lg, full width; a
  multiple image file input) before any file; then secondary "Add more photos" and primary "Done"
  (grows) once a file is sent.
- Picking photos scrolls the grid into view. Done and "Send more photos" swap the page, so it
  starts at the top with focus on the new `h1`.
- Done: band and mark, a 48 px `CircleCheck` in success, "Thanks, Nori Kitchen has your photos",
  "2 photos sent. You can close this page.", the sent thumbnails without progress, and the bar
  with secondary "Send more photos" only.
- 30-file cap: Banner "You can send up to 30 photos" / "We added the first 1 you picked." above
  the grid; the picker is disabled at "30 of 30 photos".
- PIN (`nori-kitchen-pin`; PIN 4821, shown in the asset library row): band and mark, "Enter your
  PIN", "Nori Kitchen gave you a 4-digit PIN with this link.", one Input (numeric, one-time-code,
  `text-title`, wide tracking), primary "Continue" in the bar; wrong "That PIN isn't right. Check
  the message from Nori Kitchen and try again."
- Expired (`nori-kitchen-sept`, the 410 page): band and mark, a 48 px `Clock`, "This link has
  expired", "Links work for 7 days. Ask Maya Sato for a new one.", primary "Email Maya Sato"
  (mailto). Unknown token: no band, a dashed placeholder square, "This link doesn't work".
- Prototype states (above the bar): "Fail the next file", "Add 29 sample photos".

### Review queue (`/prototype/review`)

Purpose: approve, edit or reject each post waiting for you, fastest path first.

- Desktop: a 16 rem queue column (56 px photo thumbnail, brand, "Fri 18:00, Instagram"; the current
  one tinted `--primary-subtle`; decided ones dimmed with an Approved or Rejected badge) beside one
  post card: the photo (at the platform's crop) on the left, then brand mark, name and content
  pillar, the caption as it will read, hashtags, a "Goes out" and a "Where" box, and a "Why this
  slot" box in `--primary-subtle`; a post autopilot announced also has an "Autopilot approves it"
  box: "Thu 22 Oct, 09:12, unless you change, reject or approve it first.". Actions at the bottom: Approve (primary), Edit (secondary),
  Reject (destructive), each with its shortcut shown.
- Phone: the queue scrolls sideways above the card; the three actions sit in a fixed bar above the
  tab bar, and the page declares it in `--bottom-bar` so the Prototype states pill clears it.
- Filter: All brands, then one segment per brand with posts waiting (a selected brand stays
  listed). `aria-pressed` buttons, 44 px tall below `lg` and 36 px at `lg+`, long names truncated,
  in a `max-w-full overflow-x-auto` row that scrolls inside itself.
- Keyboard: A approves, E edits, R rejects, J and K move (J and K also focus the queue item and
  scroll it into view). The keys count when typed inside the screen or with focus on the page itself
  (never in the top bar, the nav or a dialog), and the h1 has focus on load; a focused control that
  goes away (a Banner's "Check again", or Approve when it is wrapped in its reason) puts
  focus on the card's heading. Keys are ignored with Ctrl, Meta or Alt, on repeat or while
  composing, inside inputs, textareas, selects, editable text, dialogs, menus, listboxes and the
  toast viewport, and while the edit form is open. While a post's approve is on the way, R and E do
  nothing for it; the Reject dialog always rejects the post it was opened for. The `kbd` hints are
  `aria-hidden`; the buttons carry `aria-keyshortcuts`, so they are named exactly "Approve", "Edit"
  and "Reject". At `lg+` a caption reads "J and K move between posts".
- Approve and Reject show a toast at the top (below `lg` under the top bar, clear of the action bar;
  also when the answer comes after the filter changed) ("Approved. Goes out Fri 23 Oct, 18:00 on
  Instagram, Facebook." / "Rejected. We'll write a new version for this slot.") with Undo, then move
  to the next post still waiting (only if it is still on screen when the answer comes); the new
  card's top is scrolled into view (so a phone shows its photo) and focus goes to its heading (`h2`,
  `tabIndex={-1}`, without scrolling again) or to "You're all caught up". A slot already due reads
  "Goes out soon on {platforms}." (the publishing rate limit can hold it for over an hour).
- Preview: the card's photo and caption are `PlatformPreview` in a `rounded-2xl border` box, with
  Tabs "Platform" only when a post has more than one platform; the caption is cut at that app's
  length in characters (code points) with "more", which then reads "less" (`aria-expanded`), and cut
  again on the next post. A carousel shows one photo at a time with round "Previous photo" and "Next
  photo" buttons on it and the Badge "{n} of {total}" top right. The photo is cropped as it posts: 4:5 on Instagram, square on Facebook,
  LinkedIn and Google Business; a post without a photo shows the "No photo" block at that crop. An
  AI image carries the Badge "AI image" (`Sparkles`) on the preview photo and in its queue item, and
  while editing on the draft's photo when that one is AI generated. Under the preview, one caption
  line: the photo's source ("From the website", "Uploaded", "From the owner", "AI generated" or "No
  photo") and why it was picked.
- Flags: one Banner per distinct brand-safety flag across the post's platforms, above the
  actions, its message as the title and the matched text in quotes as the description (a flag only
  some platforms carry starts it with "On Instagram." or "On Instagram and Facebook."); block flags
  are danger, warnings warning. Banners already there when the post is shown have `role="none"`;
  later changes (after a check, an edit or a retry) are announced through a polite live region
  ("Flags changed." and the titles, or "No flags left." when a check clears them). "Checking your
  changes" / "Approve it when the check is done." (info) while an edit is checked; "We couldn't
  check your changes" with "Check again" (danger) when the check ended without clearing; a failed
  safety check has "Check again"; a missing photo has "Change photo"; a deleted photo reads "This
  photo was deleted" / "Choose another photo before approving." (for a carousel's other photo "A
  photo in this carousel was deleted" / "Remove it before approving." with "Edit photos", which
  opens the form, where that photo reads "Deleted") with "Change photo", which opens
  the edit form with the photo picker (with the form already open, it opens the picker and keeps
  the draft). Any block disables Approve inside `DisabledReason` "Fix the blocking flags before
  approving.".
- Decided posts: the actions give way to the status Badge ("Needs review", "Draft", "Writing",
  "Approved", "Rejected", "Skipped", "Scheduled", "Publishing", "Published", "Exported", "Failed") and, for 10
  minutes after a decision made in this visit, a secondary "Undo".
- Reject: R or Reject opens Dialog "Reject this post": the label "What's wrong?" names a multiple
  ToggleGroup of chips "Off brand", "Wrong facts", "Bad image", "Wrong tone", "Other" (the first
  has focus), Textarea "What should change?" (1000 characters), Cancel and destructive "Reject
  post". "Pick at least one reason." and, with Other, "Tell us what to change." are FieldErrors. A
  failure shows a danger Banner in the dialog with the choices kept.
- Edit: E or Edit opens a form in the card for the selected platform, and the action bar goes away:
  Caption ("{n} of {limit} characters"), Hashtags (`#a #b`; not for Google Business), First comment
  (Instagram only, 500 characters), the photo with "Change photo" and, on every platform but Google
  Business, a carousel's other photos (thumbnails with a ghost "Remove", `aria-label` "Remove photo
  {n}") and a secondary "Add a photo" up to five, with "A carousel of {n} photos. It can have up to
  5." or "Add up to 4 more to make it a carousel." and the error "Each photo can be in the post
  once."; Photo description (250
  characters, when there is a photo), and a "Goes out" fieldset with Date and Time in the brand zone
  ("London time"). The preview shows the draft. Save changes sends only what changed and toasts
  "Changes saved" (with "We're checking them. Approve it when the check is done." when a check
  runs); Cancel and an unchanged Escape close it, and an Escape with changes asks "Discard your
  changes?" (Cancel focused, destructive "Discard changes"); focus returns to Edit. Moving to
  another post or brand with changes asks the same, then goes on (focus back on what was pressed);
  an Undo from a toast meanwhile does not take the screen away from the form. Field errors mirror
  the API's limits ("Write a caption.", "Keep it under {limit} characters. It's {n} now.", "Use up
  to 5 hashtags." on Instagram and "Use up to 15 hashtags." elsewhere, "Each hashtag can be up to
  30 characters.", "Hashtags can't contain # or spaces.", "Use each hashtag once.",
  compared after NFKC and case folding as the API does, "Describe the photo in a few words.", "Keep it under 250 characters. It's {n} now." for the photo
  description, "Pick a time in the future, at most 366 days ahead."); other failures are a danger
  Banner in the form ("Couldn't save changes" / "Check the values and try again." or "Check your
  connection and try again."; "Someone changed this post" / "Cancel to load their version, then edit
  again.").
- Others (FR-E6): in the form a secondary sm "Write 3 other captions" under Caption and "Show 3 other
  photos" under Photo (loading while the job runs; afterwards "Write 3 more" / "Show more"). The status
  line reads "{n} others are ready.", "There are no other photos to show. Add some in Assets." or
  "Couldn't write others. Try again." ("find" for photos). The list "Other captions" stacks the texts and
  "Other photos" is a row of three squares (Badge "AI image" on AI ones), each in a bordered box with a
  secondary "Use this" (`aria-label` "Use caption {n}" / "Use photo {n}"; "In use" with `aria-pressed` once it
  is in the form). Using one only fills the form; Save changes saves it.
- Ask for changes (FR-E8): above the actions "Not quite right?" (caption, muted) and a secondary sm "Ask for
  changes", which opens Dialog "Ask for changes" / "We'll write the post again with your notes and keep its
  photos." with the Textarea "What should change?" (1000 characters; "Tell us what to change." when empty),
  Cancel and "Write it again". It then goes on as Reject does, with the toast "Writing it again" / "The new
  version comes back here for you to check." and Undo, and the post's Badge reads "Rewriting". "Couldn't send
  your notes" is a danger Banner in the dialog with the notes kept.
- Photo picker: "Change photo" opens Sheet `side="auto"` "Choose a photo" (a bottom sheet below
  `lg`) with the brand's images as `AssetTile`s (crawled ones whose rights are unconfirmed are left
  out, as generation leaves them out), the current one with `aria-current` and the Badge "Current",
  which describes its tile (`aria-describedby`), and a secondary "Show more photos" while there are
  more (focus moves to the first new tile). Skeleton tiles with `aria-busy` while loading;
  "Couldn't load your photos" with "Try again"; with none and nothing more to load, "No photos yet.
  Add some in Assets." and "Go to assets". Choosing one closes
  the Sheet (focus on "Change photo") and fills Photo description with its alt text. "Add a photo"
  opens the same Sheet, adds the photo at the end and leaves the description as it is.
- Loading: Skeletons in an `aria-busy` container with a hidden "Loading". Load error: Banner danger
  "Couldn't load the review queue" / "Check your connection and try again." with "Try again".
  Paging: a secondary "Show more posts" under the queue.
- All caught up (no post waiting in any brand and nothing more to load; the h1 line reads "Nothing
  waiting"): "You're all caught up", "New posts show up here as soon as they're written.", Back to
  brands and Open the calendar (the last decided post's brand). With a brand filter on and nothing
  of that brand left while other brands still wait: "Nothing waiting for {brand}." (the heading that
  gets focus) and "Show all brands". Reachable by deciding every post or from the Prototype states
  pill, which also shows Loading, Load error and A blocked post.

### Calendar (`/prototype/brands/[id]/calendar`)

Month and Week views (Tabs) with previous, next and Today. Each post is a photo card with its time,
platform icons and a status Badge (Needs review in cobalt with a cobalt ring, Approved, Scheduled,
Published, Failed with a red ring). Drag a post to another day (today or later; published posts
stay put) with an Undo toast; on a phone or by keyboard the slot Sheet's date field and Move post
do the same. The Sheet shows photo, caption, When and Where, Open post and, when it needs review,
Review. "Generate the next 4 weeks" shows progress and skeleton cards. States: posts planned,
nothing planned (one call to action), generating, a post that couldn't be written (Try again,
Choose a photo). On a phone the month shows thumbnails only; Week is the full-size view.

**Add, remove, new idea** (FR-D4, job 056; through the optional `slotEditing` prop: without it, as for
a viewer, none of this renders). To people a slot is a "post". New idea and Remove post show only on
a slot that can still change; a written or past one keeps its line ("This post is written.").

- **Add post:** a secondary Button with `Plus` at the end of the Month / Week row (its own row below
  `sm`), not in the empty state. It opens a Sheet "Add a post" / "We write it from your idea. Until
  it's written, generating the calendar again replaces it.": Idea (Textarea, 120 characters, line
  breaks become spaces), Platform and Pillar (Selects of the saved strategy's), Format (ToggleGroup;
  for Google Business only Image, with "Google Business Profile posts are images."), Date and Time
  with the zone under them. Focus starts in Idea. The date is the first empty day shown from tomorrow
  on, the time the platform's in the strategy. Closing keeps the idea until it is added.
  "Add post" shows `loading`, then the Sheet closes, the calendar goes to that day, focus goes to
  the new card, and a success toast says "Post added" / "It's planned for {EEE d MMM, HH:mm}." with
  Undo (removes it; focus to the period heading).
- **New idea:** a secondary Button under the idea with a status line: "Replaces the idea above with a
  new one."; while it runs (`loading`) "Writing a new idea. You can close this while we do."; then
  "New idea ready." with the idea swapped and focus back on the button. Meanwhile the card reads
  "Writing a new idea" and its name ends ", writing a new idea". With the Sheet closed a toast tells
  it: "New idea ready" / "For {EEE d MMM, HH:mm}.". There is no Undo: the old idea is gone.
- **Remove post:** a destructive Button last in the Sheet, then an AlertDialog "Remove this post?" /
  "Its idea leaves the calendar. You can't undo this." (Cancel, Remove post). The Sheet's button shows
  `loading`, then the Sheet closes: toast "Post removed" / "Nothing goes out on {platform} {EEE d
  MMM, HH:mm}.", focus to the period heading.
- **Refusals.** Adding: under the fields, focus on the field: "Write an idea in a few words.",
  "Pick a time in the future, at most 366 days ahead." (also 422 `invalid_slot_time`), "Another
  {platform} post is less than 2 hours away. Pick another time." (409 `slot_too_close`); others in a
  Banner danger above the button, values kept, focus on the button. New idea: a Banner danger under
  the button (a toast when the Sheet is closed). Removing: the Sheet closes and an error toast says
  it, as for a move, with focus on the card.

  | Answer                                   | Says                                                                                                                                      |
  | ---------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
  | 409 `slot_has_post`                      | "This post is written or being written" / "Change it in Review."                                                                          |
  | 409 `slot_started`                       | "This post's time has passed" / "Only upcoming posts can change."                                                                         |
  | 404 `calendar_slot_not_found`            | "This post isn't on the calendar any more" / "We loaded the calendar again." (always a toast; the card goes, focus to the period heading) |
  | 409 `strategy_not_saved`                 | "Save your strategy first" / "We plan the calendar from your saved strategy." with "Go to strategy" in a Banner                           |
  | 422 `unknown_platform`, `unknown_pillar` | "Your strategy changed" / "Choose the platform and pillar again."                                                                         |
  | 403                                      | "You can't add posts for this brand" ("change" for the others) / "Ask someone who can edit it."                                           |
  | other 422                                | "Couldn't add the post" / "Check what you entered and try again."                                                                         |
  | idea job skipped                         | "Couldn't write a new idea" / "The post or your strategy changed while we wrote it. Try again."                                           |
  | idea job failed                          | "Couldn't write a new idea" / "This idea stays as it is. Try again, or come back later."                                                  |
  | anything else                            | "Couldn't add the post" ("remove the post", "write a new idea") / "Check your connection and try again."                                  |

- **View only:** none of the three. While the calendar is planned they are disabled with the move
  form's Tooltip.
- **Prototype states:** Show "Ideas, not written yet" (Nori Kitchen) has slots to open; "Changes"
  picks how the three end (work, take 10 seconds, or a refusal); "View only" is the viewer's
  calendar. The 2-hour rule is real there. Reference screenshots:
  `docs/design-screens/calendar-*-{desktop,phone}.png`.

### Post detail (`/prototype/posts/[id]`)

Back link, brand header, "Post for Fri 23 Oct" with a status Badge. One Tab per platform with a
platform-accurate preview (that app's cut-off and "more") and how much of the caption shows. Goes
out / Went out / Was due, Where, the live link and Results (reach, likes, clicks) once published, a
review history timeline and the publish attempts with reasons. A failed publish shows a danger
Banner with the reason and Retry.

Real app (`/posts/[id]`): the same layout on the API with captions as the API composed them and no
review history. "Nothing is written for this post yet." replaces the Tabs and the Where row when a
post has no variants. Live and export links are keyed on the publish attempts, not on the status:
one "View on {platform}" link (new tab, `ExternalLink` icon, hidden "(opens in a new tab)") per live
attempt with an http(s) URL, "Live on {platform}. We don't have a link for it. Find it in the
{platform} app." when there is none, and "Download the {platform} export" per export. Remove (FR-H6;
the human accepted this flow and copy instead of a design job, built from existing components): a
live post the partner can remove (all but Instagram) gets a "Remove from {platform}" Button
(secondary sm, `loading` while its request runs, the other Remove buttons disabled meanwhile; inside
`DisabledReason` "Ask an owner, admin or editor to remove posts." for a viewer) in a
`flex flex-wrap items-center gap-x-3 gap-y-1` row with its link or no-link sentence. It opens an
AlertDialog "Remove this post from {platform}?" / "We delete it on {platform}. You can't undo this."
(Cancel first, then the destructive "Remove from {platform}"; closing it returns focus to Remove). A
removal toasts "Removed from {platform}", focuses the h1 and leaves a caption line "Removed from
{platform} on {EEE d MMM, HH:mm}." in the brand zone; the block's label reads "Removed" once nothing
is live. Failures toast "You can't remove posts" (403), "This post is being published" / "Try again
in a minute." (busy), or "Couldn't remove it" with the API's message (or "Check your connection and
try again."), with a "Reconnect" action to `/settings/social-accounts?brand={id}` for a disconnected
account, and return focus to the button. Every other live platform gets a caption line "To take it
down, delete it in the {platform} app.", followed by " {platform} doesn't let us remove posts." for
Instagram. A skipped post reads "Was due" and its attempts "None yet.". Publish attempts show the time in the brand zone, the platform, "Round n" once there is more
than one round, and a Badge: Published (success), Exported (neutral), Failed (danger), Sending
(neutral), Not confirmed (warning), Removed (neutral). A failed post's danger Banner names the last failed or
unconfirmed attempt's platform, shows the failure reason, and offers Retry (secondary sm,
`loading`; inside `DisabledReason` "Ask an owner, admin or editor to publish." for a viewer) and,
for a disconnected account, Reconnect to `/settings/social-accounts?brand={id}`. Retry toasts
"Publishing again" / "It goes out soon. The time on this page is the latest." and focuses the h1 once the Banner goes; an
unknown outcome opens an AlertDialog "Check {platform} first" (Cancel first, then "Publish again";
closing it returns focus to Retry);
"This post changed", "You can't publish posts" and "Couldn't retry" are the other toasts. Results
(Reach, Likes, Clicks tiles, "—" with hidden "No data" for a missing number) shows once a variant is
live on its platform: Reach and Likes once a measured variant has numbers, Clicks once a link is
tracked, a caption "Numbers so far for {platforms}." when only some have numbers and "Clicks:
{Platform} n, {Platform} n" when more than one platform has links; Skeleton tiles while loading,
"No numbers yet. They arrive within a day of posting." when there is neither ("No numbers were
collected before it was removed." once every live variant was removed). A rejected or generating post
follows its job under the title: while it waits, an info Banner "A new version is being written" (a
video: "The video is being made") / "This page updates when it's ready."; once the job ended and the
post is still waiting for it, a `TryAgainBanner` "Couldn't write a new version" (a video: "Couldn't
make the video") / "It stopped before it was ready. Try again.", which shows the waiting Banner and
focuses the h1 once it works. A viewer gets the danger Banner without a button, ending "Ask an owner,
admin or editor to try again.". Failures toast "This post changed" (409) or "Couldn't retry". A read that fails
shows a `TryAgainBanner` in its own section; the whole page's failure is "Couldn't load this post",
and a missing post reads "We can't find this post." with "Go to review".

### Video preview (`/prototype/posts/[id]/video`)

The script as scenes (photo, Change photo, an Input for the words), a frame with the current scene,
the template choice cards Clean, Bold and Story, Render video with progress and Cancel render. More
than 12 words in a scene shows "Use at most 12 words." and Render video focuses it. While a render
runs, everything is disabled. "Rendered" shows next to the title until the next change. A render that
didn't work shows an info Banner "The video wasn't changed" with the reason and Render again; the
changes stay on the screen. States: ready, rendering, render failed, render cancelled. The Voice-over
and Music Switches are in the prototype only (FR-F4 and FR-F6 aren't built).

Real app (`/posts/[id]/video`, "Change the video" in the review queue and on a post that needs
review): the frame is drawn by the API half a second after the typing stops, in the post's aspect
("5 scenes, 9:16"). A viewer, or a post that is past review, sees it all disabled, with the reason on
Render video. A post whose first video is still being made shows the Banner "The video is being
made"; a post without a video reads "This post has no video to change." with "Go to the post".

### Analytics (`/prototype/brands/[id]/analytics`)

Four KPI tiles (reach, engagement rate, link clicks, followers gained) with the change against the
previous period, a trend chart (this period in `--chart-1`, the previous one grey and dashed) with a
text summary and "Show as a table", best pillar, format and time, top posts as a photo grid with
their numbers, period chips (7, 28, 90 days), a platform Select and Export CSV. States: with
numbers, no data yet (says when numbers arrive), a platform not connected (warning Banner with
Reconnect).

Real app (`/brands/[id]/analytics`): the period chips (28 days by default), the platform Select (the
platforms that were ever connected, shown from two up) and Export CSV (the shown window and platform,
Toast "CSV exported"). The caption reads "Last n days", with "on {platform}" when one is chosen. Six
tiles: Posts published, Reach, Engagement rate, Link clicks, Cost per post and Cost per click (US
dollars; "under $0.01" for less than a cent), each against the n days before. A number the API doesn't
have reads "—" (hidden "No data"); "No earlier numbers" when there is nothing to compare with. The
trend is "Reach by publish day", because reach is known per post and not per calendar day. What works
best always looks at 90 days on all platforms and reads "Not clear yet" until two values have 3
measured posts each. Top posts link to the post and open "What it was made from" (idea, AI image
prompt); a post without a picture keeps an empty tile. No followers tile: the partner sends no number.
Tiles are Skeletons until everything arrives; on a change of period or platform the old numbers stay
dimmed under `aria-busy`. The empty state shows when the brand has no published and no exported post
and the 28-day overview counts none (a failed post can be live on one platform); the warning
Banner lists the disconnected accounts with Reconnect to `/settings/social-accounts?brand={id}`; a
failed read shows "Couldn't load the numbers" with Try again, which focuses the h1 once it works.

### Learnings (`/prototype/brands/[id]/learnings`)

What the writer uses for this brand as cards, each with its evidence (summary and photo thumbnails
with their numbers), Pin or Unpin, inline Edit and Remove (asks first); a count against the 1,500-character limit and
"Earlier learnings" with dates and why each was replaced. Empty: says what creates learnings.

Real app (`/brands/[id]/learnings`): the same screen (`LearningsScreen`). A viewer sees no buttons. A
refused change is a Toast that says why, and an edit keeps what was typed. A failed read shows
"Couldn't load the learnings" with Try again.

### Campaign plan (`/prototype/brands/[id]/campaigns`)

Goal (with "From your numbers"), audience, budget split bar with a text legend, schedule with
expected reach, and ad creatives as photo cards. "Regenerate with a tweak" (Textarea, three-step
progress, then the new version is selected) and a versions list. Provider error: danger Banner, the
current version stays, Try again.

### Settings (`/prototype/settings/...`)

A section list (left column on desktop, a list page on a phone with "‹ Settings" back links):
Workspace (name, logo, time zone), Members (roles Owner, Admin, Editor, Viewer; invite, change role
with Undo, remove), API keys (the secret is shown once with Copy and a warning, then masked;
revoke), Social accounts (per brand: Connected, Token expiring, Disconnected, Not connected;
Connect and Reconnect through the partner's sign-in stand-in), Usage (meters against the plan,
warning at 80%, danger at 100%), Notifications (review digest, approval emails per member,
webhooks with Send test) and Export and delete (delete needs the workspace name typed; 7-day
grace with Cancel deletion).

Real app (`/settings`): title "Settings · AutoMarketer", the h1 "Settings" and the phone's section
list at every width (bordered, descriptions and chevrons shown) with eight sections: Workspace / "Name, time
zone and banned words", Social accounts /
"The accounts we post to", linked for the shell's current brand (the switcher's, which keeps the
brand last opened) or without `?brand=` when there is none, Members / "Who can see this
workspace, and what they can do", Client links / "Let a client approve and comment without an account", API keys /
"Keys for your own tools", Usage / "What you've used,
and the monthly budget", Notifications / "The review digest and who gets it", and Export and
delete / "Take your data, or delete the workspace"; while the brands load, one Skeleton row in an `aria-busy` block. The other sections come with V1-23.

Real app (`/settings/social-accounts?brand={id}`): one brand from `?brand=` with its name and mark,
reached from the `/settings` index (the phone's "‹ Settings" back link comes with V1-23) and no
workspace name; without a valid brand it says "Open a brand to see its
social accounts." with "Go to brands". Rows come from the API in its order (Connected, Disconnected
with Reconnect and the problem Banner, Not connected with Connect); Token expiring never shows. The
page checks with the publishing partner once it loads; when that fails a warning Banner "Couldn't
check with our publishing partner" says why (a warning `TryAgainBanner` when it may pass later: it
focuses the h1 once the sync works and mounts again on a repeat failure). While a connect
runs, the pressed button loads and the others are disabled; a viewer sees them disabled inside
`DisabledReason` "Ask an owner, admin or editor to connect accounts".

Real app (`/settings/usage`): the prototype's meters in two lists, "Usage this month" (Spend against the
monthly budget) and "Usage today" (Posts written, Videos made, AI requests), each with its own Banner near
or at a limit saying when it starts again; no plan and no "Ask for a higher limit". Owners and admins get a
bordered form, "Monthly budget in US dollars" with Save budget, checked from $1 to the instance's cap.
The post page's facts end with "Cost to make".

Real app (`/settings/workspace`): the prototype's form for the workspace of the shell's current brand, without a
logo: name, Default time zone ("The time zone of whoever adds the brand" until one is chosen), AI images and
Banned words (one per line). When there is more than one AI model to choose from, AI for writing and AI for
images come before Banned words: "Standard: {model} ({provider})" first, then each model; a chosen one that is gone
reads "{model} ({provider}), not available: Standard is used". An editor or viewer sees it disabled with "Only an owner or admin can change
these." Failures: "Couldn't load the workspace" with Try again, and the toast "Couldn't save the changes",
which keeps what was typed.

Real app (`/settings/notifications`): the prototype's Email section, saved at once: "Review digest for
`{brand}`" for the shell's current brand (a viewer sees it disabled) and a switch for everyone who can approve,
by email (only an owner or admin can use them; others read "Only an owner or admin can change this."). A refused
change goes back with the toast "Couldn't save the change". Where WhatsApp is set up, everyone who can approve then gets a
WhatsApp section (`WhatsAppSettings`): "Your WhatsApp number" with Send code; then "6-digit code" ("We sent it to
`{number}` on WhatsApp. It works for 10 minutes.") with Confirm, Send a new code and Use another number; then "Your
approvals go to `{number}`" with Disconnect. Errors sit under the field. An owner or admin also gets the prototype's Webhooks
section: adding one ends on "Copy your signing secret", shown this once; Send test says what the address answered;
Remove asks "Remove this webhook?" and can't be undone; "Failing" marks an address whose last answer was an error or
none, "Switched off" one that failed 50 times in a row, with how to switch it on again.

Real app (`/settings/data`): the prototype's Export and delete screen (`DataSettings`) for the workspace of the
shell's current brand. Under "Export your data" one line follows the latest export: "We're preparing your file. You
can leave this page; we'll email you when it's ready.", "Download your data" with "Ready until `{time}`", or "We
couldn't prepare your file. Try again." Anyone but the owner reads "Only the owner of `{workspace}` can export or
delete it." The `DeletionBanner` "`{workspace}` will be deleted on `{day}`" with Cancel deletion is the shell's, on every
page. Failures are toasts: "Couldn't start the export", "Couldn't delete the workspace" (the dialog stays open) and
"Couldn't cancel the deletion".

Real app (`/settings/api-keys`): the prototype's screen for the workspace of the shell's current brand
(else the first), times in the browser's zone and the creator's email instead of a name. Someone in
several workspaces also reads "These are `{workspace}`'s keys." An editor or viewer reads "Only an owner
or admin can see and manage API keys." instead of the list. Failures: "Couldn't load the API keys"
with Try again; toasts "Couldn't create the key" (the dialog keeps what was typed), "Couldn't revoke
the key" / "`{name}` still works. …" and "Couldn't copy the key" / "Select it and copy it yourself."

Real app (`/settings/members`): the prototype's screen for the same workspace, with emails instead of
names. Owners and admins invite, change roles and remove; an editor or viewer sees the list with each
role as text and no buttons. An invite past its 7 days reads "The invite expired. Invite them again to
send a new link." and may be sent again. Your own row's button is "Leave `{workspace}`": "Leave
`{workspace}`?" / "You lose access straight away. Posts you made stay.", "Leave", toast "You left
`{workspace}`". What stops an invite shows at the Email field and keeps the form. Failures: "Couldn't
load the members" with Try again; toasts "Couldn't change the role of `{email}`", "Couldn't remove
`{email}`" and "Couldn't cancel the invite". In no workspace: "You're not in a workspace. Ask a
workspace owner to invite you."; `/onboarding` then, and for someone who is a viewer everywhere, shows
Banner info "You can't add a brand yet" / "Ask a workspace owner to make you an editor, then come
back."

### Approval email (`/prototype/email/digest`) and landing pages (`/prototype/a/[token]`)

The weekly email shown as an email: client header strip (From, To, Date, Subject, preheader), then
a 600 px column with each post (photo, caption, when and where) and big Approve and Skip buttons,
"Review them all in AutoMarketer" and a footer with Manage notifications. The landing pages are
public and phone-first like the photo request page: Post approved (with Undo for 10 minutes),
Post skipped, This post changed after we sent it to you (what changed, Approve this version), You
already approved this post, This link has expired, This link has already been used, and This link
doesn't work.

The real landing page is `/a/[token]` (`ApprovalScreen` in `components/approval/approval-screen.tsx`,
shared with the prototype; the masthead is the `bg-card` band with the brand monogram until brands
have a logo and colour). It POSTs the tap once the page is visible. States and lines added in job 031
(same layout and components; reached from the prototype pill's second select, "More"):

- **This post needs a look in AutoMarketer** (`Info`, muted), bar "Review in AutoMarketer", one line
  by reason: being rewritten "`{by}` asked for a new version on `{at}`, so there's nothing to approve
  yet." (without a name: "A new version is being written, so there's nothing to approve yet."); needs
  a fix "Something in it has to be fixed before it can go out, so it can't be approved from
  here."; time passed "Its time (`{at}`) has passed, so it can't be approved from here.";
  couldn't publish "It couldn't be published. Open it in AutoMarketer to see why."
- **This link has already been used:** after an approve "Each link works once. This post was
  approved on `{at}`." + "To change that, open it in AutoMarketer.", bar "Open in AutoMarketer";
  after a skip "Each link works once. This post was skipped on `{at}`, so it won't go out." with no
  second line, bar "Open the calendar".
- **This post changed after we sent it to you:** "In your message" / "Now" per caption or goes-out change;
  "The photo changed."; "Other parts of this post changed. Check them in AutoMarketer." The line is
  "`{by}` edited the caption on `{at}`. Check the new version before it goes out." for a caption,
  "`{by}` changed this post on `{at}`. Check the new version before it goes out." otherwise, and "We
  wrote a new version on `{at}`. Check it before it goes out." for a regeneration.
- **You already approved this post** whose time has passed: "You approved it on `{at}`." only.
- **This link has expired:** the "still waiting for you" line only while the post waits for review.
- **Loading:** skeletons in the shape of the heading and preview, `aria-busy`.
- **Load error:** "Couldn't reach AutoMarketer" / "Check your connection and try again.", primary
  "Try again". Undo that is too late toasts "This can no longer be undone."

The real email (`app/services/approval/templates/`) departs from the prototype: "Hi," (users have no
name), no Unsubscribe link (no opt-out exists yet; "Manage notifications" stays), "`{m}` more need a
fix before they can go out." ("1 more needs a fix before it can go out.") linking to the review queue for blocked posts, which get no buttons,
"Showing the first 10. The rest are waiting in AutoMarketer." past 10 posts, and the footer says
"every day" or "every `{weekday}`" at the brand-local send time (quiet hours can move it past
midnight to Tuesday). An email with only blocked posts has the subject "`{m}` posts need a fix before
they can go out" ("1 post needs a fix before it can go out"), the preheader ending "They need a fix
first.", and no intro line or link-expiry line. Email cards show the brand name only, with no monogram
or platform icons (no images beyond the post photo); the Goes out and Where tiles stack below 600 px.

Publish notices (job 042, FR-H4; same templates folder, header, h1, preheader, primary button and footer
as the digest, no photo or cards): one email per owner, admin and editor when a publish round ends
`failed` or `exported`. Failed: subject "A post couldn't be published", line "`{brand}`'s post for
`{when}` hit a problem.", then "Why: `{reason}`" (left out without a reason; whitespace collapsed, cut
to 500 characters with "…"), then "Open the post to see what happened." with the button "Open the
post" (text part: "Open the post to see what happened: `{url}`").
Export ready: subject "A post is ready to post by hand", line "`{brand}`'s post for `{when}` has an
export ready: its media and caption, to post by hand.", then "Download it from the post." with the button "Open the post" (text
part: "Download it from the post: `{url}`"). The footer is "You get this email because you approve
posts for `{brand}`." and "Sent by AutoMarketer to `{to}`"; the preheader is the first line. No "try
again": a failed post can be partly live or in doubt.

Autopilot notice (FR-G4; the publish notice's layout and footer): subject "`{n}` posts will be approved tomorrow" ("1
post will be approved tomorrow"), line "Autopilot is on for `{brand}`. We'll approve these posts on `{when}`, unless
you change or reject a post first." ("it" for one), then each post's time and, per different text, its platforms and that
text, between rules, and the button "See them in Review" ("See it in Review"). The footer adds "Turn autopilot off on its strategy page." and "Manage notifications".

### Client review link (`/prototype/c/[token]`, `/prototype/settings/client-links`)

The page a client opens without an account (FR-G5; real app `/c/[token]`, `ClientReviewScreen` in
`components/approval/client-review-screen.tsx`): the approval landing page's masthead and column, h1 "Review `{brand}`'s
posts", "Hi `{name}`. Approve what looks right, or leave a comment and the team will take care of it.", then each waiting
post in `PostPreview`, soonest first, with Comment (secondary) and Approve. Comment opens "What should change?" with
Cancel and Send comment; what was sent shows above as "You, `{time}`". A post with a blocking flag has no Approve and reads "The
team is still working on this post. Open this link again later to approve it." Approved posts move under an h2 "Approved". Then
"This link works until `{time}`. Anyone who has it can approve these posts, so keep it to yourself." Nothing waiting:
"Nothing is waiting for you right now. New posts will show here." Other states: "This link doesn't work" / "Check you
opened the whole link, or ask whoever sent it for a new one.", "This link has expired" / "Ask whoever sent it for a new
one.", "Couldn't load the posts" with Try again, and the approval page's skeleton. Toasts: "Post approved", "Comment
sent", "Couldn't approve the post" and "Couldn't send the comment" with why (a changed or decided post is loaded again).

Settings, Client links (`ClientLinksSettings`): one brand's links as rows (name, until when, last opened, "Expired"
badge) with Copy link and Remove; Create link asks "Who is it for?" and "Works for" 7, 30 or 90 days. Remove asks
"Remove the link for `{name}`?" / "It stops working straight away. Their comments stay." The real page
(`/settings/client-links`) is for the shell's brand; a viewer reads "Only people who can approve posts can see client
links." In Review, a post's comments sit under its facts on `bg-warning-subtle`, with the client's name and the time.

### Video posts (job 053)

A post whose visual is a rendered slideshow video (FR-F1) plays it on the review queue and the post page, and
the approval landing page marks it. Composed from `PlatformPreview`'s media slot, its "No photo" block and
lucide `Film`; tokens only, no new colours or components.

- Player: `PlatformPreview` with `video` shows a `<video>` in the photo's place: `muted`, `controls`,
  `playsInline`, `preload="metadata"`, named by the post's alt text (`aria-label`, or "Video" when the alt
  text is empty), with the poster, the video's first scene photo. The `<video>`'s box is 9:16 on Instagram,
  square on Facebook and LinkedIn, 16:9 on Google Business: the rendered `VIDEO_ASPECT`, not the photo crop of
  `PLATFORM_RULES`, because the file already has that shape. It is `w-full max-h-[60svh] object-contain
bg-muted`: at most 60svh tall with the whole frame shown, so at 375 px the video and its controls sit above
  the fixed action bar and the caption is reached by scrolling.
- States: loading (the URL not signed yet) is an empty `bg-muted` box at the video's aspect; error (an
  expired or failed URL, a codec the browser can't play) is the block at that aspect with `Film` `size-8`
  and "Couldn't load the video" in `text-caption`, and a new URL tries again; deleted is the "No photo"
  block, with the "This photo was deleted" Banner and "Change photo" kept as the way out (Approve stays
  disabled); no poster (none recorded, or the poster photo was deleted) means no poster attribute: the
  browser decides what to show, and a missing poster never blocks Approve.
- Review queue: the queue item's thumbnail and the edit form's photo show the poster (the `ImageOff`
  fallback without one), never the MP4. While the draft still holds the video, the edit form says under
  "Photo" "This post is a video. Choosing a photo replaces the video." (the Change photo button's
  description), and the alt field reads "Video description" with the help "Read out to people who can't see
  the video."; once Change photo picks a photo the preview, the form and its copy are the photo's again.
- Approval landing page (`/a/[token]`): `PostPreview` with `videoNote` and no photo shows, in the photo's
  place, an `aspect-video bg-muted` block with `Film` `size-8` and the note in `text-caption`: "Slideshow
  video of {n} photos" (or "Video" for any other video), the same note as the digest card. It does not play
  the video. A photo wins when both are set.
- Prototype: `/prototype/review` Show "A video post" (the first post as a rendered video on Instagram only,
  so no Platform tabs); `/prototype/posts/post-nori-lanterns` plays the clip only in its Instagram tab and
  its Facebook tab keeps the photo, because a real video post has one variant (the fixture's second platform
  predates video posts); `/prototype/a/[token]` has the "Video post" switch, which marks the post in every
  state that shows it. The clip is `public/mock/assets/ramen-slideshow.mp4`, `slideshowClip` in
  `mocks/posts.ts`.

### Journeys (D2)

Every hop is a link or button; nothing calls the network.

- **J1 sign up:** Auth "Sign up" → "Create account" → onboarding → Prototype states "Works" →
  "Read my website" → the brand sheet forms → "Review profile" → Profile "Continue" → Strategy
  "Continue" → Voice, a caption and "Continue" (or "Skip for now") → Accounts "Connect" / "Allow" → "Continue" (or "Skip for now") → Photos "Send link"
  → "Continue" (or "Skip for now") → "Go to calendar" → `/prototype/brands/nori-kitchen/calendar`
  (not designed yet until D3). The step rail jumps back to any done step with values kept.
- **J2 no website:** "I don't have a website" → Your business → Strategy → Voice → Accounts → Photos →
  First calendar → `/prototype/brands/fresh-start/calendar`.
- **J3 failed crawl:** Prototype states "Typo in address" / "Site blocks us" / "Site too slow" →
  "Read my website" → failure → "Edit address" / "Try another address" / "Try again", or
  "Continue without a website" (J2).
- **J4 returning user:** Auth "Sign in" → brand list → card name → profile; BrandNav between
  Profile, Strategy and Assets; shell "Brands" and "Assets" land on these screens; the brand
  switcher keeps the section.
- **J5 add a brand:** brand list "Add brand", or the empty state's "Add your first brand" →
  onboarding.
- **J6 photo request:** wizard Photos "Send link" → "Open link", or Assets "Request photos" → "Send
  link" → "Open link", or a request row's "Open link" → `/prototype/p/{token}` → "Choose photos" →
  "Done" → thanks.
- **J7 invite:** Auth Prototype states "Open sample invite" → "Accept and join" → brand list.
- **Exits to later jobs:** next post and BrandNav "Calendar" → `/prototype/brands/{id}/calendar`;
  "2 to review" → `/prototype/review`; "Reconnect LinkedIn" / "Connect accounts" →
  `/prototype/settings/social-accounts`. All show not designed yet. Account menu "Sign out" →
  `/prototype/auth`.

## Acceptance checklist

From PRODUCT.md §12.5; walk it before `/factory approve` on every design job.

1. Every route in §12.3 renders at phone (375 px) and desktop (1280 px) with no horizontal scroll.
2. Each listed state is reachable from the UI and reads clearly.
3. Light and dark both look designed; contrast passes AA (reviewer-ui records the check).
4. Keyboard only: you can complete onboarding and approve a post without a mouse.
5. The review queue approval takes ≤ 3 interactions per post on a phone.
6. Copy is sentence case, plain, consistent; no lorem ipsum.
7. `docs/DESIGN.md` describes what you see (tokens, components, screens).
