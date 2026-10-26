import Link from "next/link";

const sections = [
  { key: "profile", label: "Profile" },
  { key: "strategy", label: "Strategy" },
  { key: "assets", label: "Assets" },
  { key: "calendar", label: "Calendar" },
  { key: "analytics", label: "Analytics" },
  { key: "learnings", label: "Learnings" },
  { key: "campaigns", label: "Campaigns" },
] as const;

// Navigation, not a view switch: text links on a hairline, the current one underlined in blue.
// Scrolls inside itself on a narrow phone, never the page.
export function BrandNav({
  basePath,
  brandId,
  current,
}: {
  basePath: string;
  brandId: string;
  current: (typeof sections)[number]["key"];
}) {
  return (
    <nav aria-label="Brand" className="max-w-full overflow-x-auto border-b">
      <div className="flex w-fit gap-6">
        {sections.map((s) => (
          <Link
            key={s.key}
            href={`${basePath}/brands/${brandId}/${s.key}`}
            aria-current={s.key === current ? "page" : undefined}
            className="-mb-px inline-flex h-11 items-center border-b-2 border-transparent text-body font-medium whitespace-nowrap text-muted-foreground transition-colors duration-(--duration-fast) ease-standard hover:text-foreground aria-[current=page]:border-primary aria-[current=page]:text-foreground"
          >
            {s.label}
          </Link>
        ))}
      </div>
    </nav>
  );
}
