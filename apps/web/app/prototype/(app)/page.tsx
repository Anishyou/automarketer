import type { Metadata } from "next";
import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export const metadata: Metadata = { title: "Prototype · AutoMarketer" };

// Design jobs append their screens here.
const screens: { title: string; description: string; href: string }[] = [
  {
    title: "Styleguide",
    description: "Tokens and components every screen is built from.",
    href: "/prototype/styleguide",
  },
  {
    title: "Not designed yet",
    description: "What any screen shows before its design job lands.",
    href: "/prototype/review",
  },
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

export default function PrototypeIndex() {
  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-col gap-2">
        <h1 className="text-display">Prototype</h1>
        <p className="text-body text-muted-foreground">
          Clickable screens on sample data. Pick one to review.
        </p>
      </div>
      <section className="flex flex-col gap-4">
        <h2 className="text-title">Screens</h2>
        <div className="grid gap-4 lg:grid-cols-2">
          {screens.map((s) => (
            <Link key={s.href} href={s.href} className="group rounded-lg">
              <Card className="h-full flex-row items-center">
                <CardHeader className="flex-1">
                  <CardTitle className="group-hover:text-link">{s.title}</CardTitle>
                  <CardDescription>{s.description}</CardDescription>
                </CardHeader>
                <ChevronRight className="size-5 shrink-0 text-muted-foreground" aria-hidden />
              </Card>
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}
