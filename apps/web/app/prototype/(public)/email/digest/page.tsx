import type { Metadata } from "next";
import Link from "next/link";
import { addDays } from "date-fns";
import { formatInTimeZone } from "date-fns-tz";
import { PostPreview } from "@/components/approval/post-preview";
import { Button } from "@/components/ui/button";
import { digest, digestLinks } from "@/mocks/approvals";
import { brands } from "@/mocks/brands";
import { reviewPosts } from "@/mocks/review";
import { user } from "@/mocks/users";

export const metadata: Metadata = { title: "Approval email · AutoMarketer" };

const TZ = "Europe/London";

// The weekly approval email (FR-G6, FR-G7) as an email client would preview it: a header strip,
// then the email in a 600 px column. Approve and Skip are one-tap links to /prototype/a/[token].
export default function DigestPage() {
  const posts = digest.postIds.map((id) => {
    const p = reviewPosts.find((x) => x.id === id)!;
    const b = brands.find((x) => x.id === p.brandId)!;
    return {
      id: p.id,
      links: digestLinks[p.id],
      post: {
        brand: { name: b.name, logo: b.logo, colour: b.colour },
        photo: p.photo,
        morePhotos: p.slides?.map((src, i) => ({ src, alt: `Photo ${i + 2}` })),
        caption: p.caption,
        hashtags: p.hashtags,
        goesOut: formatInTimeZone(p.at, b.timezone, "EEE d MMM, HH:mm"),
        platforms: p.platforms,
      },
    };
  });
  const brandNames = [...new Set(posts.map((p) => p.post.brand.name))].join(" and ");
  const first = user.name.split(" ")[0];
  const sent = formatInTimeZone(digest.sentAt, TZ, "EEE d MMM, HH:mm");
  const until = formatInTimeZone(addDays(new Date(digest.sentAt), 7), TZ, "EEE d MMM");
  const subject = `${posts.length} posts are ready for your OK`;
  const firstAt = digest.postIds.map((id) => reviewPosts.find((x) => x.id === id)!.at).sort()[0];

  return (
    <div className="min-h-dvh bg-card px-4 py-6 sm:py-10">
      <div className="mx-auto flex w-full max-w-[600px] flex-col gap-4">
        <header aria-label="Email details" className="rounded-2xl border bg-background p-4">
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-caption">
            <dt className="text-muted-foreground">From</dt>
            <dd className="break-words">{digest.from}</dd>
            <dt className="text-muted-foreground">To</dt>
            <dd className="break-words">{`${user.name} <${user.email}>`}</dd>
            <dt className="text-muted-foreground">Date</dt>
            <dd>{sent}</dd>
            <dt className="text-muted-foreground">Subject</dt>
            <dd className="font-semibold">{subject}</dd>
          </dl>
          <p className="mt-2 text-caption text-muted-foreground">
            {`${brandNames} have posts going out from ${formatInTimeZone(firstAt, TZ, "EEE d MMM")}. One tap approves each one.`}
          </p>
        </header>

        <main className="flex flex-col gap-8 rounded-2xl border bg-background p-4 sm:p-8">
          <p className="font-display text-body font-semibold">AutoMarketer</p>
          <div className="flex flex-col gap-3">
            <p className="text-body">{`Hi ${first},`}</p>
            <h1 className="text-display">{subject}</h1>
            <p className="text-body text-muted-foreground">
              Approve and a post goes out exactly as you see it here. Skip and it won&apos;t go out.
            </p>
          </div>

          <ul className="flex flex-col gap-6">
            {posts.map(({ id, links, post }) => {
              const label = `${post.brand.name}, ${post.goesOut}`;
              return (
                <li key={id}>
                  <PostPreview post={post}>
                    <div className="grid grid-cols-2 gap-2">
                      <Button asChild size="lg">
                        <Link
                          href={`/prototype/a/${links.approve}`}
                          aria-label={`Approve ${label}`}
                        >
                          Approve
                        </Link>
                      </Button>
                      <Button asChild size="lg" variant="secondary">
                        <Link href={`/prototype/a/${links.skip}`} aria-label={`Skip ${label}`}>
                          Skip
                        </Link>
                      </Button>
                    </div>
                  </PostPreview>
                </li>
              );
            })}
          </ul>

          <Button asChild size="lg" variant="secondary" className="w-full">
            <Link href="/prototype/review">Review them all in AutoMarketer</Link>
          </Button>

          <footer className="flex flex-col gap-2 border-t pt-6 text-caption text-muted-foreground">
            <p>
              {`You get this email because you approve posts for ${brandNames}. It comes every Monday at 08:00.`}
            </p>
            <p>{`Each Approve and Skip link works once, until ${until}.`}</p>
            <p className="flex flex-wrap gap-x-4">
              <Link
                href="/prototype/settings/notifications"
                className="inline-flex min-h-11 items-center text-link underline underline-offset-2"
              >
                Manage notifications
              </Link>
              <Link
                href="/prototype/settings/notifications"
                className="inline-flex min-h-11 items-center text-link underline underline-offset-2"
              >
                Unsubscribe
              </Link>
            </p>
            <p>{`Sent by AutoMarketer to ${user.email}`}</p>
          </footer>
        </main>
      </div>
    </div>
  );
}
