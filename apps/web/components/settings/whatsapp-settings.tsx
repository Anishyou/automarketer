"use client";

import * as React from "react";
import { Button } from "@/components/ui/button";
import { FieldDescription, FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { isPhone, PHONE_HINT } from "@/lib/phone";

export const whatsappToast = {
  connected: "Your approvals now come on WhatsApp too",
  removed: "WhatsApp disconnected",
};

type Answer = Promise<string | void>; // an error message for the field

// The signed-in person's own WhatsApp number for approvals (FR-G7): it counts once they typed the
// code that was sent to it.
export function WhatsAppSettings({
  phone,
  waitingFor,
  onSend,
  onConfirm,
  onRemove,
}: {
  phone: string | null;
  waitingFor: string | null; // was sent a code, not confirmed yet
  onSend: (phone: string) => Answer;
  onConfirm: (code: string) => Answer;
  onRemove: () => Promise<void>;
}) {
  const [another, setAnother] = React.useState(false); // back from the code to the number
  const [removing, setRemoving] = React.useState(false);
  return (
    <section aria-labelledby="whatsapp-title" className="flex flex-col gap-3">
      <h2 id="whatsapp-title" className="text-headline">
        WhatsApp
      </h2>
      <div className="flex flex-col gap-6 rounded-2xl border p-5 lg:p-7">
        <p className="max-w-prose text-body text-muted-foreground">
          Get each post of the review digest as a message too, with buttons to approve or skip it.
        </p>
        {phone && (
          <div className="flex min-h-11 flex-wrap items-center justify-between gap-3">
            <p className="text-body">
              Your approvals go to <span className="font-medium">{phone}</span>
            </p>
            <Button
              variant="secondary"
              loading={removing}
              onClick={async () => {
                setRemoving(true);
                await onRemove();
                setRemoving(false);
              }}
            >
              Disconnect
            </Button>
          </div>
        )}
        {waitingFor && !another ? (
          <OneField
            key="code"
            label="6-digit code"
            help={`We sent it to ${waitingFor} on WhatsApp. It works for 10 minutes.`}
            check={(v) => (/^\d{6}$/.test(v) ? undefined : "Enter the 6 digits of the code.")}
            inputMode="numeric"
            autoComplete="one-time-code"
            autoFocus
            submit="Confirm"
            onSubmit={onConfirm}
          >
            {(fail) => (
              <>
                <Button
                  type="button"
                  variant="ghost"
                  onClick={async () => fail((await onSend(waitingFor)) ?? null)}
                >
                  Send a new code
                </Button>
                <Button type="button" variant="ghost" onClick={() => setAnother(true)}>
                  Use another number
                </Button>
              </>
            )}
          </OneField>
        ) : (
          !phone && (
            <OneField
              key="number"
              label="Your WhatsApp number"
              help="With its country code, like +33 6 12 34 56 78. We'll send a code to check it's yours."
              check={(v) => (isPhone(v) ? undefined : PHONE_HINT)}
              inputMode="tel"
              autoComplete="tel"
              autoFocus={another}
              submit="Send code"
              onSubmit={async (v) => {
                const failed = await onSend(v);
                if (!failed) setAnother(false);
                return failed;
              }}
            />
          )
        )}
      </div>
    </section>
  );
}

function OneField({
  label,
  help,
  check,
  submit,
  onSubmit,
  children,
  ...input
}: {
  label: string;
  help: string;
  check: (value: string) => string | undefined;
  submit: string;
  onSubmit: (value: string) => Answer;
  children?: (fail: (error: string | null) => void) => React.ReactNode;
} & Pick<React.ComponentProps<"input">, "inputMode" | "autoComplete" | "autoFocus">) {
  const id = React.useId();
  const [value, setValue] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const ref = React.useRef<HTMLInputElement>(null);
  return (
    <form
      noValidate
      className="flex flex-col gap-4"
      onSubmit={async (e) => {
        e.preventDefault();
        let failed: string | void = check(value.trim());
        if (!failed) {
          setBusy(true);
          failed = await onSubmit(value.trim());
          setBusy(false);
        }
        setError(failed ?? null);
        if (failed) ref.current?.focus();
      }}
    >
      <div className="flex max-w-sm flex-col gap-2">
        <Label htmlFor={id}>{label}</Label>
        <Input
          {...input}
          ref={ref}
          id={id}
          value={value}
          aria-invalid={Boolean(error) || undefined}
          aria-describedby={`${id}-help`}
          onChange={(e) => setValue(e.target.value)}
        />
        {error ? (
          <FieldError id={`${id}-help`}>{error}</FieldError>
        ) : (
          <FieldDescription id={`${id}-help`}>{help}</FieldDescription>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" loading={busy}>
          {submit}
        </Button>
        {children?.(setError)}
      </div>
    </form>
  );
}
