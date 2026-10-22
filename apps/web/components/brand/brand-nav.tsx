import Link from "next/link";

const sections = [
  { key: "profile", label: "Profile" },
  { key: "strategy", label: "Strategy" },
  { key: "assets", label: "Assets" },
  { key: "calendar", label: "Calendar" },
] as const;

// Links styled like the Tabs track; scrolls inside itself on a narrow phone, never the page.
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
    <nav aria-label="Brand" className="max-w-full overflow-x-auto">
      <div className="inline-flex h-11 w-fit items-center rounded-md bg-secondary p-1 lg:h-9">
        {sections.map((s) => (
          <Link
            key={s.key}
            href={`${basePath}/brands/${brandId}/${s.key}`}
            aria-current={s.key === current ? "page" : undefined}
            className="inline-flex h-9 items-center justify-center rounded-sm px-3 text-body whitespace-nowrap text-foreground transition-colors duration-(--duration-fast) ease-standard aria-[current=page]:bg-background aria-[current=page]:font-medium lg:h-7"
          >
            {s.label}
          </Link>
        ))}
      </div>
    </nav>
  );
}
