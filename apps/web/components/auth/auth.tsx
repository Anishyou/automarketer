"use client";

import * as React from "react";
import { Eye, EyeOff, Globe } from "lucide-react";
import { BrandMark } from "@/components/brand/brand-mark";
import { isEmail } from "@/components/brand/photo-request-form";
import { ThemeMenu } from "@/components/shell/theme-menu";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FieldDescription, FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useToast } from "@/components/ui/toast";

export type AuthMode = "signin" | "signup" | "invite";
// What a submit came to: "ok" (the caller has navigated), a wrong password, sign-in paused for
// `locked` seconds, an email that already has an account, or anything else ("error").
export type AuthOutcome = "ok" | "wrong" | { locked: number } | "exists" | "error";
export type AuthSubmit = (mode: AuthMode, email: string, password: string) => Promise<AuthOutcome>;
export type AuthInvite = {
  workspace: string;
  inviter: string;
  role: string;
  email: string;
  until: string;
  newAccount?: boolean; // they choose a password instead of giving theirs
};
type Errors = { email?: string; password?: string; exists?: boolean };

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

// The sign in / sign up screen. `submit` talks to the API (or the prototype's simulation);
// `invite` with `onDecline` is the page of an invite link (FR-A5), which shows only that invite;
// `invite` alone, `lockAction` and `children` are how the prototype adds its sample invite, its way
// out of the pause and its Prototype states pill.
export function AuthScreen({
  demo,
  submit: send,
  invite,
  onDecline,
  lockAction,
  children,
}: {
  demo: AuthDemo;
  submit: AuthSubmit;
  invite?: AuthInvite;
  onDecline?: () => Promise<void>;
  lockAction?: (unlock: () => void) => React.ReactNode;
  children?: (openInvite: () => void) => React.ReactNode;
}) {
  const { show } = useToast();
  const [view, setView] = React.useState<"tabs" | "invite">(onDecline ? "invite" : "tabs");
  const [tab, setTab] = React.useState<"signin" | "signup">("signin");
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [showPassword, setShowPassword] = React.useState(false);
  const [errors, setErrors] = React.useState<Errors>({});
  const [failure, setFailure] = React.useState<"wrong" | "error" | null>(null);
  const [lockedUntil, setLockedUntil] = React.useState<number | null>(null);
  const [now, setNow] = React.useState(0);
  const [loading, setLoading] = React.useState(false);
  const [declining, setDeclining] = React.useState(false);
  const emailRef = React.useRef<HTMLInputElement>(null);
  const passwordRef = React.useRef<HTMLInputElement>(null);

  const unlock = () => {
    setLockedUntil(null);
    setFailure(null);
  };

  React.useEffect(() => {
    if (lockedUntil === null) return;
    const tick = () => {
      setNow(Date.now());
      if (Date.now() >= lockedUntil) unlock();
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
    setFailure(null);
  };

  // They choose the password of a new account here.
  const choosing = (mode: AuthMode) =>
    mode === "signup" || (mode === "invite" && Boolean(invite?.newAccount));

  const submit = (mode: AuthMode) => async (e: React.FormEvent) => {
    e.preventDefault();
    const next: Errors = {};
    if (mode !== "invite" && !isEmail(email)) next.email = "Enter an email like name@example.com.";
    if (!password) next.password = "Enter your password.";
    else if (choosing(mode) && password.length < 10) next.password = "Use at least 10 characters.";
    setErrors(next);
    if (next.email || next.password) {
      (next.email ? emailRef : passwordRef).current?.focus();
      return;
    }
    setFailure(null);
    setLoading(true);
    const outcome = await send(mode, mode === "invite" ? invite!.email : email.trim(), password);
    setLoading(false);
    if (outcome === "ok") return;
    if (outcome === "exists") {
      setErrors({ email: "There's already an account with this email.", exists: true });
      emailRef.current?.focus();
    } else if (outcome === "error") setFailure("error");
    else {
      setPassword("");
      if (outcome === "wrong") setFailure("wrong");
      else {
        setNow(Date.now());
        setLockedUntil(Date.now() + outcome.locked * 1000);
      }
      passwordRef.current?.focus();
    }
  };

  const banner = locked ? (
    <Banner
      variant="danger"
      title="Too many attempts"
      description={`For your security, sign-in is paused. Try again in ${countdown}.`}
      className="tabular-nums"
      action={lockAction?.(unlock)}
    />
  ) : failure === "wrong" ? (
    <Banner
      variant="danger"
      title="That email and password don't match"
      description="Check them and try again."
    />
  ) : failure === "error" ? (
    <Banner
      variant="danger"
      title="Something went wrong"
      description="Check your connection and try again."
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
        value={readOnly ? invite!.email : email}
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

  const passwordField = (mode: AuthMode) => (
    <div className="flex flex-col gap-2">
      <Label htmlFor="auth-password">
        {mode === "invite" && invite?.newAccount ? "Choose a password" : "Password"}
      </Label>
      <div className="relative">
        <Input
          ref={passwordRef}
          id="auth-password"
          type={showPassword ? "text" : "password"}
          autoComplete={choosing(mode) ? "new-password" : "current-password"}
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
        choosing(mode) && (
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
            {view === "tabs" || !invite ? (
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
                  loading={declining}
                  onClick={async () => {
                    if (onDecline) {
                      setDeclining(true);
                      await onDecline();
                      return setDeclining(false);
                    }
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
      {children?.(() => {
        setView("invite");
        setPassword("");
        clear();
      })}
    </div>
  );
}
