"use client";

import * as React from "react";
import Link from "next/link";
import { CircleCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { FieldDescription, FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useToast } from "@/components/ui/toast";
import { isPhone, PHONE_HINT } from "@/lib/phone";
import { shotIcons, type Shot } from "./types";

// `expires` is a display date, "29 Oct 2026".
// `to` is an email or a WhatsApp number.
export type SentRequest = { to: string; pin: string | null; token: string; expires: string };
export type PhotoRequestAsk = { to: string; pin: boolean };

export const isEmail = (s: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(s.trim());

const EMAIL_HINT = "Enter an email like name@example.com.";

// Where the API sends the link: a number gets it on WhatsApp.
export const recipient = (to: string) => (to.includes("@") ? { email: to } : { phone: to });

// The field's error for a failed POST /v1/brands/{brand_id}/photo-requests.
export const photoRequestError = (status: number, code: string | undefined, to: string) =>
  status === 422
    ? to.includes("@")
      ? EMAIL_HINT
      : PHONE_HINT
    : code === "email_failed"
      ? "We couldn't send the email. Try again."
      : code === "message_failed"
        ? "We couldn't send the WhatsApp message. Try again."
        : code === "rate_limited" && !to.includes("@")
          ? "Too many WhatsApp messages today. Send it by email, or try tomorrow."
          : code === "whatsapp_unavailable"
            ? "WhatsApp isn't set up here. Send it by email."
            : "Couldn't send the link. Check your connection and try again.";

// Ask the owner for real photos (FR-N1): who to send the link to, an optional PIN and the
// vertical's shot list. Once sent it shows the link. `footer` lets a dialog place the send button.
// `pin` is the PIN to preview before sending; without it the PIN comes with the sent link.
// With `whatsapp` the link can go to a phone number too.
// `onSend` may answer an error message, shown on the field. `disabled` disables "Send link".
export function PhotoRequestForm({
  defaultEmail,
  whatsapp = false,
  shots,
  pin,
  basePath,
  sent,
  onSend,
  disabled,
  footer = (send) => send,
}: {
  defaultEmail: string;
  whatsapp?: boolean;
  shots: Shot[];
  pin?: string;
  basePath: string;
  sent: SentRequest | null;
  onSend: (request: PhotoRequestAsk) => void | Promise<string | void>;
  disabled?: boolean;
  footer?: (send: React.ReactNode) => React.ReactNode;
}) {
  const id = React.useId();
  const { show } = useToast();
  const [to, setTo] = React.useState(defaultEmail);
  const [withPin, setWithPin] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [sending, setSending] = React.useState(false);
  const toRef = React.useRef<HTMLInputElement>(null);

  if (sent) {
    const href = `${basePath}/p/${sent.token}`;
    return (
      <div className="flex flex-col items-start gap-3">
        <CircleCheck className="size-8 text-success" aria-hidden />
        <h3 className="text-headline">{`Link sent to ${sent.to}`}</h3>
        <p className="text-caption text-muted-foreground">
          {`Works until ${sent.expires}.${sent.pin ? ` PIN ${sent.pin}` : ""}`}
        </p>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="secondary">
            <Link href={href} target="_blank">
              Open link
            </Link>
          </Button>
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              navigator.clipboard?.writeText(new URL(href, window.location.origin).href);
              show({ title: "Link copied" });
            }}
          >
            Copy link
          </Button>
        </div>
      </div>
    );
  }

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    let failed: string | void =
      isEmail(to) || (whatsapp && isPhone(to))
        ? undefined
        : whatsapp && !to.includes("@") && /\d/.test(to)
          ? PHONE_HINT
          : EMAIL_HINT;
    if (!failed) {
      setSending(true);
      failed = await onSend({ to: to.trim(), pin: withPin });
      setSending(false);
    }
    if (failed) {
      setError(failed);
      toRef.current?.focus();
    }
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-6">
      <div className="flex max-w-sm flex-col gap-2">
        <Label htmlFor={`${id}-email`}>Send to</Label>
        <Input
          ref={toRef}
          id={`${id}-email`}
          type={whatsapp ? "text" : "email"}
          autoComplete="email"
          value={to}
          aria-invalid={Boolean(error) || undefined}
          aria-describedby={`${id}-email-help`}
          onChange={(e) => setTo(e.target.value)}
        />
        {error ? (
          <FieldError id={`${id}-email-help`}>{error}</FieldError>
        ) : (
          <FieldDescription id={`${id}-email-help`}>
            {whatsapp
              ? "An email, or a WhatsApp number with its country code whose owner agreed to hear from you. The link works for 7 days."
              : "We'll email them a link that works for 7 days."}
          </FieldDescription>
        )}
      </div>
      <div className="flex flex-col gap-1">
        <div className="flex min-h-11 items-center gap-3">
          <Checkbox
            id={`${id}-pin`}
            checked={withPin}
            onCheckedChange={(c) => setWithPin(c === true)}
          />
          <Label htmlFor={`${id}-pin`} className="text-body font-normal">
            Protect with a PIN
          </Label>
        </div>
        {withPin && (
          <p className="text-caption text-muted-foreground">
            {pin
              ? `PIN ${pin}. Share it with them separately.`
              : "We'll show the PIN once the link is sent. Share it with them separately."}
          </p>
        )}
      </div>
      {shots.length > 0 && (
        <Card className="lg:p-4">
          <h3 className="text-headline">What we&apos;ll ask for</h3>
          <ul className="flex flex-col gap-2">
            {shots.map((s) => {
              const Icon = shotIcons[s.icon];
              return (
                <li key={s.text} className="flex items-center gap-2 text-body">
                  <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                  {s.text}
                </li>
              );
            })}
          </ul>
        </Card>
      )}
      {footer(
        <Button type="submit" className="w-fit" disabled={disabled} loading={sending}>
          Send link
        </Button>,
      )}
    </form>
  );
}
