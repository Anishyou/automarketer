"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { Check, Copy, Trash2 } from "lucide-react";
import { Rows } from "@/components/settings/section";
import { webhookEvents, type Webhook, type WebhookEvent } from "@/components/settings/types";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Field, FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useToast } from "@/components/ui/toast";

const eventLabel = (e: WebhookEvent) => webhookEvents.find((x) => x.value === e)!.label;
const isHttps = (s: string) => {
  try {
    const url = new URL(s);
    return url.protocol === "https:" && url.username === "" && url.password === "";
  } catch {
    return false;
  }
};
const failed = (d: NonNullable<Webhook["lastDelivery"]>) =>
  d.status === null || d.status < 200 || d.status >= 300;
const answer = (d: NonNullable<Webhook["lastDelivery"]>) =>
  d.status === null ? "no answer" : failed(d) ? `error ${d.status}` : `${d.status} OK`;

// What Send test says about the address's answer (null: none).
export const testToast = (url: string, status: number | null) =>
  status !== null && status >= 200 && status < 300
    ? {
        title: "Test delivered",
        description: `${url} answered ${status} OK.`,
        variant: "success" as const,
      }
    : {
        title: "Test failed",
        description: `${url} ${status === null ? "didn't answer" : `answered with error ${status}`}. Check the address and that your server is up.`,
        variant: "error" as const,
      };

// Webhooks (FR-G6): the list, Add webhook (its signing secret shown this once), Send test and
// Remove. `onAdd` answers the secret, or null when it failed; `onTest` settles once the address
// answered; `onRemove` answers whether it worked. The caller shows why a call failed and gives the
// changed list.
export function WebhooksSettings({
  webhooks,
  timezone,
  onAdd,
  onTest,
  onRemove,
}: {
  webhooks: Webhook[];
  timezone: string;
  onAdd: (url: string, events: WebhookEvent[]) => Promise<string | null>;
  onTest: (webhook: Webhook) => Promise<void>;
  onRemove: (webhook: Webhook) => Promise<boolean>;
}) {
  const { show: toast } = useToast();
  const [step, setStep] = React.useState<"form" | "secret" | null>(null);
  const [url, setUrl] = React.useState("");
  const [events, setEvents] = React.useState<WebhookEvent[]>([]);
  const [tried, setTried] = React.useState(false);
  const [adding, setAdding] = React.useState(false);
  const [secret, setSecret] = React.useState("");
  const [copied, setCopied] = React.useState(false);
  const [testing, setTesting] = React.useState<string | null>(null);
  const [removing, setRemoving] = React.useState<Webhook | null>(null);
  const addButton = React.useRef<HTMLButtonElement>(null);

  const urlError = !isHttps(url.trim())
    ? "Enter a full https address, like https://example.com/hooks."
    : null;
  const eventsError = events.length === 0 ? "Choose at least one event." : null;

  const openAdd = () => {
    setUrl("");
    setEvents(["post.needs_review"]);
    setTried(false);
    setStep("form");
  };
  const add = async () => {
    setTried(true);
    if (urlError || eventsError) return;
    setAdding(true);
    const made = await onAdd(url.trim(), events);
    setAdding(false);
    if (made === null) return; // the dialog keeps what was typed
    setSecret(made);
    setCopied(false);
    setStep("secret");
  };
  // The secret leaves the page with the dialog. While a webhook is being added the dialog stays:
  // its secret would be lost.
  const close = () => {
    if (adding) return;
    setStep(null);
    setSecret("");
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(secret);
    } catch {
      toast({
        variant: "error",
        title: "Couldn't copy the secret",
        description: "Select it and copy it yourself.",
      });
      return;
    }
    setCopied(true);
    toast({ title: "Secret copied" });
  };
  const test = async (h: Webhook) => {
    setTesting(h.id);
    await onTest(h);
    setTesting(null);
  };
  const remove = async (h: Webhook) => {
    if (await onRemove(h)) toast({ title: "Webhook removed" });
  };

  return (
    <>
      <section aria-labelledby="webhooks-title" className="flex flex-col gap-3">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h2 id="webhooks-title" className="text-headline">
              Webhooks
            </h2>
            <p className="text-caption text-muted-foreground">
              We send a signed request to your address when something happens to a post.
            </p>
          </div>
          {webhooks.length > 0 && (
            <Button ref={addButton} variant="secondary" className="w-max" onClick={openAdd}>
              Add webhook
            </Button>
          )}
        </div>
        {webhooks.length === 0 ? (
          <div className="flex flex-col items-start gap-4 rounded-2xl border p-8">
            <p className="text-body">No webhooks yet.</p>
            <Button ref={addButton} variant="secondary" onClick={openAdd}>
              Add webhook
            </Button>
          </div>
        ) : (
          <Rows label="Webhooks">
            {webhooks.map((h) => {
              return (
                <li key={h.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
                  <div className="flex min-w-0 flex-1 flex-col gap-2">
                    <span className="text-body font-medium break-all">{h.url}</span>
                    <ul aria-label="Events" className="flex flex-wrap gap-1">
                      {h.events.map((e) => (
                        <li key={e}>
                          <Badge>{eventLabel(e)}</Badge>
                        </li>
                      ))}
                    </ul>
                    <span className="flex flex-wrap items-center gap-2 text-caption text-muted-foreground">
                      {h.off ? (
                        <Badge variant="danger">Switched off</Badge>
                      ) : (
                        h.lastDelivery &&
                        failed(h.lastDelivery) && <Badge variant="danger">Failing</Badge>
                      )}
                      {h.lastDelivery
                        ? `Last delivery ${formatInTimeZone(h.lastDelivery.at, timezone, "d MMM, HH:mm")}, ${answer(h.lastDelivery)}`
                        : "No deliveries yet"}
                      {h.off &&
                        ". It failed too often, so we stopped sending to it. A test that gets through switches it on again."}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button
                      variant="secondary"
                      size="sm"
                      aria-label={`Send test to ${h.url}`}
                      loading={testing === h.id}
                      disabled={testing !== null}
                      onClick={() => void test(h)}
                    >
                      Send test
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Remove webhook ${h.url}`}
                      onClick={() => setRemoving(h)}
                    >
                      <Trash2 aria-hidden />
                    </Button>
                  </div>
                </li>
              );
            })}
          </Rows>
        )}
      </section>

      <Dialog open={step !== null} onOpenChange={(o) => !o && close()}>
        <DialogContent
          onCloseAutoFocus={(e) => {
            e.preventDefault();
            addButton.current?.focus();
          }}
          // The secret must not vanish on a stray click outside or Escape.
          onInteractOutside={(e) => step === "secret" && e.preventDefault()}
          onEscapeKeyDown={(e) => step === "secret" && e.preventDefault()}
        >
          {step === "form" && (
            <>
              <DialogHeader>
                <DialogTitle>Add a webhook</DialogTitle>
                <DialogDescription>
                  Every request is signed, so your server can check it came from us.
                </DialogDescription>
              </DialogHeader>
              <form
                noValidate
                className="flex flex-col gap-4"
                onSubmit={(e) => {
                  e.preventDefault();
                  void add();
                }}
              >
                <Field className="max-w-none">
                  <Label htmlFor="hook-url">Address</Label>
                  <Input
                    id="hook-url"
                    type="url"
                    inputMode="url"
                    autoComplete="off"
                    placeholder="https://example.com/hooks"
                    value={url}
                    aria-invalid={tried && urlError !== null}
                    aria-describedby={tried && urlError ? "hook-url-error" : undefined}
                    onChange={(e) => setUrl(e.target.value)}
                  />
                  {tried && urlError && <FieldError id="hook-url-error">{urlError}</FieldError>}
                </Field>
                <fieldset
                  className="flex flex-col"
                  aria-describedby={tried && eventsError ? "hook-events-error" : undefined}
                >
                  <legend className="mb-1 text-caption font-medium">Send when</legend>
                  {webhookEvents.map((ev) => (
                    <div key={ev.value} className="flex min-h-11 items-center gap-3">
                      <Checkbox
                        id={`hook-${ev.value}`}
                        checked={events.includes(ev.value)}
                        onCheckedChange={(on) =>
                          setEvents((list) =>
                            on ? [...list, ev.value] : list.filter((x) => x !== ev.value),
                          )
                        }
                      />
                      <Label htmlFor={`hook-${ev.value}`} className="text-body font-normal">
                        {ev.label}
                      </Label>
                    </div>
                  ))}
                  {tried && eventsError && (
                    <FieldError id="hook-events-error">{eventsError}</FieldError>
                  )}
                </fieldset>
                <DialogFooter>
                  <DialogClose asChild>
                    <Button type="button" variant="secondary" disabled={adding}>
                      Cancel
                    </Button>
                  </DialogClose>
                  <Button type="submit" loading={adding}>
                    Add webhook
                  </Button>
                </DialogFooter>
              </form>
            </>
          )}
          {step === "secret" && (
            <>
              <DialogHeader>
                <DialogTitle>Copy your signing secret</DialogTitle>
                <DialogDescription>
                  Your server uses it to check the signature on each request.
                </DialogDescription>
              </DialogHeader>
              <Banner
                variant="warning"
                title="You won't see this secret again"
                description="Store it somewhere safe. If you lose it, remove the webhook and add it again."
              />
              <Field className="max-w-none">
                <Label htmlFor="hook-secret">Signing secret</Label>
                <div className="flex gap-2">
                  <Input
                    id="hook-secret"
                    readOnly
                    value={secret}
                    className="font-mono"
                    onFocus={(e) => e.currentTarget.select()}
                  />
                  <Button type="button" variant="secondary" onClick={() => void copy()}>
                    {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
                    {copied ? "Copied" : "Copy"}
                  </Button>
                </div>
              </Field>
              <DialogFooter>
                <Button onClick={close}>Done</Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      <AlertDialog open={removing !== null} onOpenChange={(o) => !o && setRemoving(null)}>
        {removing && (
          <AlertDialogContent
            onCloseAutoFocus={(e) => {
              e.preventDefault();
              addButton.current?.focus();
            }}
          >
            <AlertDialogHeader>
              <AlertDialogTitle>Remove this webhook?</AlertDialogTitle>
              <AlertDialogDescription className="break-words">
                {`We stop sending to ${removing.url}. Adding it again gives it a new secret.`}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Keep webhook</AlertDialogCancel>
              <AlertDialogAction variant="destructive" onClick={() => void remove(removing)}>
                Remove webhook
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        )}
      </AlertDialog>
    </>
  );
}
