"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { Eye, EyeOff, Globe } from "lucide-react";
import { BrandMark } from "@/components/brand/brand-mark";
import { isEmail } from "@/components/brand/photo-request-form";
import { PrototypeAction, PrototypeStates } from "@/components/prototype/prototype-states";
import { ThemeMenu } from "@/components/shell/theme-menu";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FieldDescription, FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useToast } from "@/components/ui/toast";

type Mode = "signin" | "signup" | "invite";
type Errors = { email?: string; password?: string; exists?: boolean };

const LIMIT = 5; // wrong attempts in a row (FR-A2: 5 per 15 min)
const PAUSE = 15 * 60 * 1000;

export type AuthDemo = {
  website: string;
  name: string;
  logo: string | null;
  colours: string[];
  posts: { src: string; day: string }[];
};

// What the product does, shown on a real brand: its site, its mark and colours, and a week of
// posts made from its photos. One labelled image; static, no motion.
function DemoPanel({ demo }: { demo: AuthDemo }) {
  return (
    <Card
      role="img"
      aria-label={`Example: ${demo.name}'s website turned into a week of posts`}
      className="hidden gap-6 lg:flex lg:p-6"
    >
      <div aria-hidden="true" className="flex flex-col gap-6">
        <p className="flex items-center gap-2 text-caption text-muted-foreground">
          <Globe className="size-4" />
          {demo.website}
        </p>
        <div className="flex items-center gap-4">
          <BrandMark name={demo.name} logo={demo.logo} colour={demo.colours[0]} size={64} />
          <div className="flex flex-col gap-2">
            <p className="text-headline">{demo.name}</p>
            <div className="flex gap-2">
              {demo.colours.map((c) => (
                <span
                  key={c}
                  className="size-5 rounded-full ring-1 ring-border ring-inset"
                  style={{ backgroundColor: c }}
                />
              ))}
            </div>
          </div>
        </div>
        <div className="grid grid-cols-3 gap-3">
          {demo.posts.map((p) => (
            <figure key={p.day} className="flex flex-col gap-2">
              {/* eslint-disable-next-line @next/next/no-img-element -- a local fixture image */}
              <img src={p.src} alt="" className="aspect-square w-full rounded-lg object-cover" />
              <figcaption className="text-caption text-muted-foreground">{p.day}</figcaption>
            </figure>
          ))}
        </div>
      </div>
    </Card>
  );
}

export function Auth({
  invite,
  existingEmail,
  demo,
}: {
  invite: { workspace: string; inviter: string; role: string; email: string; until: string };
  existingEmail: string;
  demo: AuthDemo;
}) {
  const router = useRouter();
  const { show } = useToast();
  const [view, setView] = React.useState<"tabs" | "invite">("tabs");
  const [tab, setTab] = React.useState<"signin" | "signup">("signin");
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [showPassword, setShowPassword] = React.useState(false);
  const [errors, setErrors] = React.useState<Errors>({});
  const [wrongBanner, setWrongBanner] = React.useState(false);
  const [wrong, setWrong] = React.useState(0);
  const [lockedUntil, setLockedUntil] = React.useState<number | null>(null);
  const [now, setNow] = React.useState(0);
  const [loading, setLoading] = React.useState(false);
  const emailRef = React.useRef<HTMLInputElement>(null);
  const passwordRef = React.useRef<HTMLInputElement>(null);

  const reset = () => {
    setLockedUntil(null);
    setWrong(0);
    setWrongBanner(false);
  };

  React.useEffect(() => {
    if (lockedUntil === null) return;
    const tick = () => {
      setNow(Date.now());
      if (Date.now() >= lockedUntil) reset();
    };
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [lockedUntil]);

  const locked = lockedUntil !== null;
  const left = locked ? Math.max(0, Math.ceil((lockedUntil - now) / 1000)) : 0;
  const countdown = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;

  const clear = () => {
    setErrors({});
    setWrongBanner(false);
  };

  const submit = (mode: Mode) => (e: React.FormEvent) => {
    e.preventDefault();
    const next: Errors = {};
    if (mode !== "invite" && !isEmail(email)) next.email = "Enter an email like name@example.com.";
    else if (mode === "signup" && email.trim().toLowerCase() === existingEmail) {
      next.email = "There's already an account with this email.";
      next.exists = true;
    }
    if (!password) next.password = "Enter your password.";
    else if (mode === "signup" && password.length < 10)
      next.password = "Use at least 10 characters.";
    setErrors(next);
    if (next.email || next.password) {
      (next.email ? emailRef : passwordRef).current?.focus();
      return;
    }
    setLoading(true);
    window.setTimeout(() => {
      setLoading(false);
      if (mode !== "signup" && password === "wrong") {
        setPassword("");
        if (wrong + 1 >= LIMIT) {
          setNow(Date.now());
          setLockedUntil(Date.now() + PAUSE);
          setWrongBanner(false);
        } else setWrongBanner(true);
        setWrong(wrong + 1);
        passwordRef.current?.focus();
        return;
      }
      router.push(mode === "signup" ? "/prototype/onboarding" : "/prototype/brands");
    }, 600);
  };

  const banner = locked ? (
    <Banner
      variant="danger"
      title="Too many attempts"
      description={`For your security, sign-in is paused. Try again in ${countdown}.`}
      className="tabular-nums"
      // The prototype's way out of the 15-minute pause.
      action={
        <Button type="button" variant="ghost" size="sm" onClick={reset}>
          Reset attempts
        </Button>
      }
    />
  ) : wrongBanner ? (
    <Banner
      variant="danger"
      title="That email and password don't match"
      description="Check them and try again."
    />
  ) : null;

  const emailField = (readOnly: boolean) => (
    <div className="flex flex-col gap-2">
      <Label htmlFor="auth-email">Email</Label>
      <Input
        ref={emailRef}
        id="auth-email"
        type="email"
        autoComplete="email"
        readOnly={readOnly}
        value={readOnly ? invite.email : email}
        aria-invalid={Boolean(errors.email) || undefined}
        aria-describedby={errors.email ? "auth-email-error" : undefined}
        onChange={(e) => setEmail(e.target.value)}
      />
      {errors.email && <FieldError id="auth-email-error">{errors.email}</FieldError>}
      {errors.exists && (
        <Button
          type="button"
          variant="link"
          className="h-auto w-fit p-0"
          onClick={() => {
            setTab("signin");
            clear();
          }}
        >
          Sign in instead
        </Button>
      )}
    </div>
  );

  const passwordField = (mode: Mode) => (
    <div className="flex flex-col gap-2">
      <Label htmlFor="auth-password">Password</Label>
      <div className="relative">
        <Input
          ref={passwordRef}
          id="auth-password"
          type={showPassword ? "text" : "password"}
          autoComplete={mode === "signup" ? "new-password" : "current-password"}
          className="pr-12"
          value={password}
          aria-invalid={Boolean(errors.password) || undefined}
          aria-describedby="auth-password-help"
          onChange={(e) => setPassword(e.target.value)}
        />
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="absolute top-0 right-0"
          aria-label={showPassword ? "Hide password" : "Show password"}
          onClick={() => setShowPassword(!showPassword)}
        >
          {showPassword ? <EyeOff aria-hidden /> : <Eye aria-hidden />}
        </Button>
      </div>
      {errors.password ? (
        <FieldError id="auth-password-help">{errors.password}</FieldError>
      ) : (
        mode === "signup" && (
          <FieldDescription id="auth-password-help">At least 10 characters.</FieldDescription>
        )
      )}
    </div>
  );

  const form = (mode: "signin" | "signup") => (
    <form onSubmit={submit(mode)} noValidate className="flex flex-col gap-4">
      {banner}
      {emailField(false)}
      {passwordField(mode)}
      <Button type="submit" size="lg" className="w-full" loading={loading} disabled={locked}>
        {mode === "signin" ? "Sign in" : "Create account"}
      </Button>
    </form>
  );

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex h-14 items-center justify-between px-4 lg:px-8">
        <span className="font-display text-body font-semibold">AutoMarketer</span>
        <ThemeMenu />
      </header>
      <main className="flex flex-1 items-center px-4 pt-6 pb-24 lg:px-8 lg:py-12">
        <div className="mx-auto grid w-full max-w-6xl gap-8 lg:grid-cols-12 lg:items-center lg:gap-16">
          <div className="flex flex-col gap-4 lg:col-span-7 lg:gap-8">
            <div className="flex flex-col gap-3">
              <h1 className="text-display text-balance">
                Your website, turned into a month of posts
              </h1>
              <p className="max-w-lg text-body text-muted-foreground">
                Paste your address. We learn your brand, plan four weeks of posts and wait for your
                OK.
              </p>
            </div>
            <DemoPanel demo={demo} />
          </div>
          <div className="w-full max-w-[400px] lg:col-span-5">
            {view === "tabs" ? (
              <Tabs
                value={tab}
                onValueChange={(v) => {
                  setTab(v as "signin" | "signup");
                  clear();
                }}
              >
                <TabsList className="w-full">
                  <TabsTrigger value="signin">Sign in</TabsTrigger>
                  <TabsTrigger value="signup">Sign up</TabsTrigger>
                </TabsList>
                <TabsContent value="signin">{form("signin")}</TabsContent>
                <TabsContent value="signup">{form("signup")}</TabsContent>
              </Tabs>
            ) : (
              <form onSubmit={submit("invite")} noValidate className="flex flex-col gap-4">
                <div className="flex flex-col gap-4">
                  <BrandMark name={invite.workspace} size={64} />
                  <h2 className="text-title">{`Join ${invite.workspace}`}</h2>
                </div>
                <p className="text-body">
                  {`${invite.inviter} invited you as ${/^[aeiou]/.test(invite.role) ? "an" : "a"} ${invite.role}. The invite works until ${invite.until}.`}
                </p>
                {banner}
                {emailField(true)}
                {passwordField("invite")}
                <Button
                  type="submit"
                  size="lg"
                  className="w-full"
                  loading={loading}
                  disabled={locked}
                >
                  Accept and join
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  className="w-full"
                  onClick={() => {
                    show({ title: "Invite declined" });
                    setView("tabs");
                    setTab("signin");
                    setPassword("");
                    clear();
                  }}
                >
                  Decline
                </Button>
              </form>
            )}
          </div>
        </div>
      </main>
      <PrototypeStates hint='Any password signs in. Use "wrong" to see the error; five in a row show the limit.'>
        <PrototypeAction
          onClick={() => {
            setView("invite");
            setPassword("");
            clear();
          }}
        >
          Open sample invite
        </PrototypeAction>
      </PrototypeStates>
    </div>
  );
}
