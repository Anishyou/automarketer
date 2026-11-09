import { inkOn } from "@/lib/brand-ink";
import { cn, initials } from "@/lib/utils";

type Size = 24 | 32 | 40 | 64 | 96;

const box: Record<Size, string> = {
  24: "size-6 rounded-sm text-caption",
  32: "size-8 rounded-sm text-caption",
  40: "size-10 rounded-md text-body",
  64: "size-16 rounded-lg text-title",
  96: "size-24 rounded-lg text-display",
};
const ink = { "on-brand-light": "text-on-brand-light", "on-brand-dark": "text-on-brand-dark" };

// The brand's logo, or two initials on its colour (inked by the ink rule), or on secondary when it
// has neither. Pass `alt` only when the name is not printed next to the mark.
export function BrandMark({
  name,
  logo,
  colour,
  size,
  alt,
  className,
}: {
  name: string;
  logo?: string | null;
  colour?: string | null;
  size: Size;
  alt?: string;
  className?: string;
}) {
  const shape = cn("inline-flex shrink-0 items-center justify-center overflow-hidden", box[size]);
  if (logo)
    return (
      // eslint-disable-next-line @next/next/no-img-element -- a local or just-picked file
      <img
        src={logo}
        alt={alt ?? ""}
        className={cn(shape, "border bg-background object-contain", className)}
      />
    );
  return (
    <span
      role={alt ? "img" : undefined}
      aria-label={alt}
      aria-hidden={alt ? undefined : true}
      className={cn(
        shape,
        "font-display font-semibold tracking-normal",
        colour ? cn("ring-1 ring-border ring-inset", ink[inkOn(colour)]) : "bg-secondary",
        className,
      )}
      style={colour ? { backgroundColor: colour } : undefined}
    >
      {initials(name)}
    </span>
  );
}

// The small brand context above brand screens: mark, name, and the website as plain text
// ("No website" when it has none; no line when it is not known).
export function BrandMasthead({
  name,
  logo,
  colour,
  website,
}: {
  name: string;
  logo?: string | null;
  colour?: string | null;
  website?: string | null;
}) {
  return (
    <div className="flex items-center gap-3">
      <BrandMark
        name={name}
        logo={logo}
        colour={colour}
        size={40}
        className="size-8 rounded-sm lg:size-10 lg:rounded-md"
      />
      <div className="flex min-w-0 flex-col">
        <p className="truncate text-headline">{name}</p>
        {website !== undefined && (
          <p className="truncate text-caption text-muted-foreground">{website ?? "No website"}</p>
        )}
      </div>
    </div>
  );
}
