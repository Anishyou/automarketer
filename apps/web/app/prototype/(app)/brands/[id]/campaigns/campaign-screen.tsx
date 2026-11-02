"use client";

import * as React from "react";
import Link from "next/link";
import { format, parseISO } from "date-fns";
import { formatInTimeZone } from "date-fns-tz";
import type { CampaignPlan, CampaignVersion } from "@/components/insights/types";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/utils";
import { BrandHeader, BrandTitle, type HeaderBrand } from "../brand-header";

type Show = "plan" | "error";
const shows: { value: Show; label: string }[] = [
  { value: "plan", label: "Plan" },
  { value: "error", label: "Provider error" },
];
const steps = ["Reading your numbers", "Planning the budget", "Writing the ads"];
const STEP_MS = 800;
const SAMPLE_TWEAK = "Add a Thursday evening push for the sake tasting.";
const splitColours = ["bg-chart-1", "bg-chart-2", "bg-chart-4", "bg-chart-5"];

const gbp = new Intl.NumberFormat("en-GB", {
  style: "currency",
  currency: "GBP",
  maximumFractionDigits: 0,
});
const num = new Intl.NumberFormat("en-GB");
const day = (d: string) => format(parseISO(d), "EEE d MMM");

export function CampaignScreen({
  brand,
  timezone,
  plan,
  regenerated,
  now,
}: {
  brand: HeaderBrand;
  timezone: string;
  plan: CampaignPlan | null;
  regenerated: Omit<CampaignVersion, "version" | "createdAt" | "tweak">;
  now: string;
}) {
  const { show: toast } = useToast();
  const [versions, setVersions] = React.useState(plan?.versions ?? []);
  const [selected, setSelected] = React.useState(versions.at(-1)?.version ?? 0);
  const [tweak, setTweak] = React.useState("");
  const [failed, setFailed] = React.useState(false);
  const [gen, setGen] = React.useState<{ step: number; tweak: string } | null>(null);
  const tweakId = React.useId();

  const latest = versions.at(-1);
  const v = versions.find((x) => x.version === selected) ?? latest;

  // Simulated generation: one step every STEP_MS, then a new version.
  React.useEffect(() => {
    if (!gen) return;
    const t = setTimeout(() => {
      if (gen.step < steps.length - 1) return setGen({ ...gen, step: gen.step + 1 });
      const next = {
        ...regenerated,
        version: versions.length + 1,
        createdAt: now,
        tweak: gen.tweak,
      };
      setVersions((cur) => [...cur, next]);
      setSelected(next.version);
      setTweak("");
      setGen(null);
      setTimeout(() => document.getElementById("plan-name")?.focus());
      toast({
        title: `Version ${next.version} ready`,
        description: `Your tweak is in. Version ${next.version - 1} is still in the list.`,
        variant: "success",
      });
    }, STEP_MS);
    return () => clearTimeout(t);
  }, [gen, regenerated, versions.length, now, toast]);

  const regenerate = () => {
    setFailed(false);
    setGen({ step: 0, tweak: tweak.trim() });
  };

  return (
    <div className="flex flex-col gap-8">
      <BrandHeader brand={brand} current="campaigns" />
      <div className="flex flex-col gap-6">
        <BrandTitle
          title="Campaigns"
          caption="Paid ad plans built from your own numbers. Nothing is spent until you set one up in Meta Ads."
        />
        {!plan || !v || !latest ? (
          <div className="flex max-w-3xl flex-col items-start gap-4 rounded-2xl border p-8 lg:p-12">
            <h2 className="text-title">No campaign plan yet</h2>
            <p className="max-w-prose text-body text-muted-foreground">
              Plans are built from your real numbers, so the planner opens after 4 weeks of posts.
            </p>
            <Button asChild>
              <Link href={`/prototype/brands/${brand.id}/analytics`}>See analytics</Link>
            </Button>
          </div>
        ) : (
          <>
            {failed && (
              <Banner
                variant="danger"
                title="Couldn't write a new version"
                description={`The AI service didn't respond, so version ${latest.version} is unchanged. Try again in a minute.`}
                action={
                  <Button variant="secondary" size="sm" onClick={regenerate}>
                    Try again
                  </Button>
                }
              />
            )}
            <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
              <article
                aria-labelledby="plan-name"
                className="flex min-w-0 flex-col gap-8 rounded-2xl border p-5 lg:p-7"
              >
                <header className="flex flex-col gap-2">
                  <div className="flex flex-wrap items-center gap-3">
                    <h2 id="plan-name" tabIndex={-1} className="text-title focus:outline-none">
                      {plan.name}
                    </h2>
                    <Badge variant={v === latest ? "accent" : "neutral"}>
                      {`Version ${v.version}`}
                    </Badge>
                  </div>
                  <p className="text-caption text-muted-foreground">
                    {`Written ${formatInTimeZone(v.createdAt, timezone, "d MMM, HH:mm")}`}
                    {v.tweak ? `, with the tweak “${v.tweak}”` : ", first draft"}
                  </p>
                  {v !== latest && (
                    <Banner
                      className="mt-2"
                      title={`You're looking at version ${v.version}`}
                      description={`Version ${latest.version} is the latest.`}
                      action={
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => setSelected(latest.version)}
                        >
                          Show the latest
                        </Button>
                      }
                    />
                  )}
                </header>

                <Section title="Goal">
                  <p className="text-body font-semibold">{v.goal.objective}</p>
                  <p className="text-body">{v.goal.summary}</p>
                  <div className="rounded-xl bg-primary-subtle p-3">
                    <p className="text-caption font-semibold text-link">From your numbers</p>
                    <ul className="mt-1 flex list-disc flex-col gap-1 pl-5 text-body">
                      {v.groundedIn.map((g) => (
                        <li key={g}>{g}</li>
                      ))}
                    </ul>
                  </div>
                </Section>

                <Section title="Audience">
                  <p className="text-body">{v.audience.summary}</p>
                  <dl className="grid gap-2 sm:grid-cols-2">
                    {v.audience.details.map((d) => (
                      <div key={d.label} className="rounded-xl bg-card p-3">
                        <dt className="text-caption text-muted-foreground">{d.label}</dt>
                        <dd className="font-semibold">{d.value}</dd>
                      </div>
                    ))}
                  </dl>
                </Section>

                <Section title="Budget">
                  <p className="text-body">
                    <span className="font-semibold tabular-nums">{gbp.format(v.budget.total)}</span>
                    {` over ${v.budget.days} days, about ${gbp.format(v.budget.total / v.budget.days)} a day`}
                  </p>
                  <div className="flex h-3 overflow-hidden rounded-full" aria-hidden>
                    {v.budget.split.map((s, i) => (
                      <span
                        key={s.label}
                        className={cn(
                          splitColours[i],
                          "h-full not-last:border-r-2 border-background",
                        )}
                        style={{ width: `${s.share}%` }}
                      />
                    ))}
                  </div>
                  <ul aria-label="Budget split" className="flex flex-col">
                    {v.budget.split.map((s, i) => (
                      <li
                        key={s.label}
                        className="flex min-h-11 items-center gap-3 border-t text-body first:border-t-0"
                      >
                        <span
                          className={cn("size-3 shrink-0 rounded-full", splitColours[i])}
                          aria-hidden
                        />
                        <span className="flex-1">{s.label}</span>
                        <span className="text-muted-foreground tabular-nums">{`${s.share}%`}</span>
                        <span className="w-16 text-right font-semibold tabular-nums">
                          {gbp.format((v.budget.total * s.share) / 100)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </Section>

                <Section title="Schedule">
                  <dl className="grid gap-2 sm:grid-cols-2">
                    <div className="rounded-xl bg-card p-3">
                      <dt className="text-caption text-muted-foreground">Runs</dt>
                      <dd className="font-semibold">{`${day(v.schedule.start)} to ${day(v.schedule.end)}`}</dd>
                    </div>
                    <div className="rounded-xl bg-card p-3">
                      <dt className="text-caption text-muted-foreground">Expected reach</dt>
                      <dd className="font-semibold tabular-nums">
                        {v.reach
                          ? `${num.format(v.reach.low)} to ${num.format(v.reach.high)} people`
                          : "No estimate for this version"}
                      </dd>
                    </div>
                  </dl>
                  <ul className="flex list-disc flex-col gap-1 pl-5 text-body">
                    {v.schedule.notes.map((n) => (
                      <li key={n}>{n}</li>
                    ))}
                  </ul>
                </Section>

                <Section title="Ads">
                  <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                    {v.creatives.map((c) => (
                      <li
                        key={c.id}
                        className="flex min-w-0 flex-col overflow-hidden rounded-2xl border"
                      >
                        <div className="aspect-[4/5] bg-muted">
                          {/* eslint-disable-next-line @next/next/no-img-element -- a local fixture image */}
                          <img
                            src={c.photo.src}
                            alt={c.photo.alt}
                            className="size-full object-cover"
                          />
                        </div>
                        <div className="flex flex-1 flex-col gap-1 p-4">
                          <p className="text-caption text-muted-foreground">{c.placement}</p>
                          <h4 className="text-body font-semibold">{c.headline}</h4>
                          <p className="text-body">{c.copy}</p>
                          <p className="mt-auto pt-2 text-caption text-muted-foreground">
                            {`Button: ${c.cta}`}
                          </p>
                        </div>
                      </li>
                    ))}
                  </ul>
                </Section>
              </article>

              <aside className="flex flex-col gap-4 lg:sticky lg:top-20">
                <form
                  className="flex flex-col gap-3 rounded-2xl border p-5"
                  onSubmit={(e) => {
                    e.preventDefault();
                    regenerate();
                  }}
                >
                  <h2 className="text-headline">Regenerate with a tweak</h2>
                  <Label htmlFor={tweakId}>What should change</Label>
                  <Textarea
                    id={tweakId}
                    rows={3}
                    value={tweak}
                    disabled={!!gen}
                    placeholder="Spend less on stories, push the lunch set harder"
                    onChange={(e) => setTweak(e.target.value)}
                  />
                  {gen ? (
                    <div className="flex flex-col gap-2" aria-live="polite">
                      <div className="flex justify-between text-caption">
                        <span className="font-medium">{`Writing version ${versions.length + 1}`}</span>
                        <span className="text-muted-foreground">{steps[gen.step]}</span>
                      </div>
                      <Progress
                        aria-label={`Writing version ${versions.length + 1}`}
                        value={((gen.step + 1) / steps.length) * 100}
                      />
                    </div>
                  ) : (
                    <Button type="submit" className="w-full" disabled={tweak.trim() === ""}>
                      Regenerate
                    </Button>
                  )}
                </form>

                <section
                  aria-labelledby="versions"
                  className="flex flex-col gap-2 rounded-2xl border p-5"
                >
                  <h2 id="versions" className="text-headline">
                    Versions
                  </h2>
                  <ol className="-mx-2 flex flex-col">
                    {[...versions].reverse().map((x) => (
                      <li key={x.version}>
                        <button
                          type="button"
                          aria-current={x.version === v.version ? "true" : undefined}
                          onClick={() => setSelected(x.version)}
                          className="flex min-h-11 w-full flex-col items-start gap-0.5 rounded-xl px-2 py-2 text-left transition-colors hover:bg-accent aria-[current=true]:bg-primary-subtle"
                        >
                          <span className="flex w-full items-center justify-between gap-2 text-body font-semibold">
                            {`Version ${x.version}`}
                            <span className="text-caption font-normal text-muted-foreground">
                              {formatInTimeZone(x.createdAt, timezone, "d MMM")}
                            </span>
                          </span>
                          <span className="line-clamp-2 text-caption text-muted-foreground">
                            {x.tweak ?? "First draft"}
                          </span>
                        </button>
                      </li>
                    ))}
                  </ol>
                </section>
              </aside>
            </div>
          </>
        )}
      </div>
      <PrototypeStates hint="See the plan, or what happens when the AI service fails to write a new version.">
        <PrototypeShow
          value={failed ? "error" : "plan"}
          options={shows}
          onChange={(s) => {
            setGen(null);
            setFailed(s === "error");
            setTweak(s === "error" ? SAMPLE_TWEAK : "");
          }}
        />
      </PrototypeStates>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  const id = React.useId();
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3 border-t pt-6">
      <h3 id={id} className="text-headline">
        {title}
      </h3>
      {children}
    </section>
  );
}
