import type { Metadata } from "next";
import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

type Screen = { title: string; description: string; href: string };

export const metadata: Metadata = { title: "Prototype · AutoMarketer" };

// Design jobs append their screens here, in a group.
const system: Screen[] = [
  {
    title: "Styleguide",
    description: "Tokens and components every screen is built from.",
    href: "/prototype/styleguide",
  },
  {
    title: "Not designed yet",
    description: "What any screen shows before its design job lands.",
    href: "/prototype/help",
  },
];
const screens: Screen[] = [
  { title: "Auth", description: "Sign in, sign up and invite accept.", href: "/prototype/auth" },
  {
    title: "Onboarding",
    description: "From a website to a first 4-week plan.",
    href: "/prototype/onboarding",
  },
  {
    title: "Brands",
    description: "Every brand with its next post and account health.",
    href: "/prototype/brands",
  },
  {
    title: "Brand profile",
    description: "Nori Kitchen's profile, evidence and versions.",
    href: "/prototype/brands/nori-kitchen/profile",
  },
  {
    title: "Assets",
    description: "Nori Kitchen's photos, uploads and photo requests.",
    href: "/prototype/brands/nori-kitchen/assets",
  },
  {
    title: "Strategy",
    description: "Goal, platforms, cadence and pillars.",
    href: "/prototype/brands/nori-kitchen/strategy",
  },
  {
    title: "Photo request page",
    description: "What the owner sees on their phone.",
    href: "/prototype/p/nori-kitchen-photos",
  },
];
const plan: Screen[] = [
  {
    title: "Review",
    description: "Posts waiting for approval: Approve, Edit or Reject each one.",
    href: "/prototype/review",
  },
  {
    title: "Calendar",
    description: "Nori Kitchen's month and week of posts; drag to move.",
    href: "/prototype/brands/nori-kitchen/calendar",
  },
  {
    title: "Post detail",
    description: "One post per platform, its history, publish attempts and results.",
    href: "/prototype/posts/post-nori-lunch",
  },
  {
    title: "Failed post",
    description: "A post that couldn't publish, with the reason and Retry.",
    href: "/prototype/posts/post-nori-gyoza",
  },
  {
    title: "Video preview",
    description: "Scenes, templates and rendering for a short video.",
    href: "/prototype/posts/post-nori-lanterns/video",
  },
  {
    title: "Approval email",
    description: "The weekly email with Approve and Skip on each post.",
    href: "/prototype/email/digest",
  },
  {
    title: "Approval landing",
    description: "What opens after tapping Approve in the email.",
    href: "/prototype/a/nori-fri-approve",
  },
  {
    title: "Client review link",
    description: "What a client sees: approve or comment, without an account.",
    href: "/prototype/c/nori-client",
  },
];
const results: Screen[] = [
  {
    title: "Analytics",
    description: "Reach, engagement and what works best.",
    href: "/prototype/brands/nori-kitchen/analytics",
  },
  {
    title: "Learnings",
    description: "What the writer has learned about this brand.",
    href: "/prototype/brands/nori-kitchen/learnings",
  },
  {
    title: "Campaign plan",
    description: "A paid campaign built from the brand's numbers.",
    href: "/prototype/brands/nori-kitchen/campaigns",
  },
];
const settings: Screen[] = [
  {
    title: "Settings",
    description: "Workspace, members, API keys, accounts, usage and alerts.",
    href: "/prototype/settings",
  },
];

// Each journey from its first screen; the hops are in docs/DESIGN.md "Journeys (D2)".
const journeys: Screen[] = [
  {
    title: "J1 Sign up",
    description: "create an account, read a website and go through setup to the first calendar.",
    href: "/prototype/auth",
  },
  {
    title: "J2 No website",
    description: "tell us about the business instead, then the same later steps.",
    href: "/prototype/onboarding",
  },
  {
    title: "J3 Failed read",
    description: "a typo, a site that blocks us and a slow site, each with a way forward.",
    href: "/prototype/onboarding",
  },
  {
    title: "J4 Returning user",
    description: "sign in, pick a brand, move between its profile, strategy and assets.",
    href: "/prototype/auth",
  },
  {
    title: "J5 Add a brand",
    description: "from the brand list, or its empty state, into setup.",
    href: "/prototype/brands",
  },
  {
    title: "J6 Photo request",
    description: "ask the owner for photos, then pick and send them on the phone.",
    href: "/prototype/brands/nori-kitchen/assets",
  },
  {
    title: "J7 Invite",
    description: "accept an invitation to a workspace and land on its brands.",
    href: "/prototype/auth",
  },
];

function ScreenCard({ s }: { s: Screen }) {
  return (
    <Link href={s.href} className="group rounded-xl">
      <Card className="relative h-full p-6 lg:p-6">
        <CardHeader className="pr-8">
          <CardTitle className="group-hover:text-link">{s.title}</CardTitle>
          <CardDescription className="text-caption">{s.description}</CardDescription>
        </CardHeader>
        <ChevronRight className="absolute top-6 right-6 size-5 text-muted-foreground" aria-hidden />
      </Card>
    </Link>
  );
}

export default function PrototypeIndex() {
  return (
    <div className="flex flex-col gap-12">
      <div className="flex flex-col gap-2">
        <h1 className="text-display">Prototype</h1>
        <p className="text-body text-muted-foreground">
          Clickable screens on sample data. Pick one to review.
        </p>
      </div>
      {(
        [
          ["System", system],
          ["Onboarding and brands", screens],
          ["Plan and approve", plan],
          ["Results", results],
          ["Settings", settings],
        ] as const
      ).map(([title, list]) => (
        <section key={title} className="flex flex-col gap-4">
          <h2 className="text-title">{title}</h2>
          <div className="grid gap-4 lg:grid-cols-2">
            {list.map((s) => (
              <ScreenCard key={s.href} s={s} />
            ))}
          </div>
        </section>
      ))}
      <section className="flex flex-col gap-4">
        <h2 className="text-title">Journeys</h2>
        <ol className="flex max-w-3xl flex-col gap-3">
          {journeys.map((j) => (
            <li key={j.title} className="text-body">
              <Link
                href={j.href}
                className="rounded-sm font-medium text-link underline-offset-4 hover:underline"
              >
                {j.title}
              </Link>
              <span className="text-muted-foreground">{`: ${j.description}`}</span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
