"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import { Trash2 } from "lucide-react";
import {
  roleLabel,
  webhookEvents,
  type Digest,
  type Member,
  type NotificationPrefs,
  type Webhook,
  type WebhookEvent,
} from "@/components/settings/types";
import { Badge } from "@/components/ui/badge";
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
import { Field, FieldDescription, FieldError } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { useToast } from "@/components/ui/toast";
import { Rows, SettingsHeader } from "../settings-frame";

const digests: { value: Digest; label: string; toast: string }[] = [
  { value: "daily", label: "Every morning", toast: "We'll send the digest every morning" },
  { value: "weekly", label: "Monday mornings", toast: "We'll send the digest on Monday mornings" },
  { value: "off", label: "Off", toast: "Digest turned off" },
];
const eventLabel = (e: WebhookEvent) => webhookEvents.find((x) => x.value === e)!.label;
const isHttps = (s: string) => {
  try {
    return new URL(s).protocol === "https:";
  } catch {
    return false;
  }
};

export function NotificationsSettings({
  prefs,
  members,
  webhooks: initial,
  now,
  timezone,
}: {
  prefs: NotificationPrefs;
  members: Member[];
  webhooks: Webhook[];
  now: string;
  timezone: string;
}) {
  const { show: toast } = useToast();
  const [digest, setDigest] = React.useState(prefs.digest);
  const [approvers, setApprovers] = React.useState(prefs.approvalEmails);
  const [hooks, setHooks] = React.useState(initial);
  const [adding, setAdding] = React.useState(false);
  const [url, setUrl] = React.useState("");
  const [events, setEvents] = React.useState<WebhookEvent[]>([]);
  const [tried, setTried] = React.useState(false);
  const addButton = React.useRef<HTMLButtonElement>(null);

  const when = (at: string) => formatInTimeZone(at, timezone, "d MMM, HH:mm");
  const urlError = !isHttps(url.trim())
    ? "Enter a full https address, like https://example.com/hooks."
    : null;
  const eventsError = events.length === 0 ? "Choose at least one event." : null;

  const openAdd = () => {
    setUrl("");
    setEvents(["post.needs_review"]);
    setTried(false);
    setAdding(true);
  };
  const test = (h: Webhook) => {
    // Prototype: an endpoint that failed last time fails again.
    const status = h.lastDelivery?.status === 500 ? 500 : 200;
    setHooks((list) =>
      list.map((x) => (x.id === h.id ? { ...x, lastDelivery: { at: now, status } } : x)),
    );
    toast(
      status === 200
        ? { title: "Test delivered", description: `${h.url} answered 200 OK.`, variant: "success" }
        : {
            title: "Test failed",
            description: `${h.url} answered with error 500. Check the address and that your server is up.`,
            variant: "error",
          },
    );
  };
  const remove = (h: Webhook) => {
    const i = hooks.findIndex((x) => x.id === h.id);
    setHooks((list) => list.filter((x) => x.id !== h.id));
    addButton.current?.focus();
    toast({
      title: "Webhook removed",
      action: {
        label: "Undo",
        altText: "Undo",
        onClick: () => setHooks((list) => [...list.slice(0, i), h, ...list.slice(i)]),
      },
    });
  };

  return (
    <>
      <SettingsHeader
        title="Notifications"
        lead="How we tell you and your tools that posts need you."
      />

      <section aria-labelledby="email-title" className="flex flex-col gap-3">
        <h2 id="email-title" className="text-headline">
          Email
        </h2>
        <div className="flex flex-col gap-6 rounded-2xl border p-5 lg:p-7">
          <Field>
            <Label htmlFor="digest">Review digest</Label>
            <Select
              value={digest}
              onValueChange={(v) => {
                setDigest(v as Digest);
                toast({ title: digests.find((d) => d.value === v)!.toast });
              }}
            >
              <SelectTrigger id="digest" aria-describedby="digest-help">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {digests.map((d) => (
                  <SelectItem key={d.value} value={d.value}>
                    {d.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <FieldDescription id="digest-help">
              One email listing every post waiting for review, with Approve and Skip buttons.
            </FieldDescription>
          </Field>

          <fieldset className="flex flex-col gap-1">
            <legend className="text-caption font-medium">Approval emails</legend>
            <p className="mb-2 text-caption text-muted-foreground">
              Who gets an email as soon as a post needs approval.
            </p>
            {members.map((m) => (
              <div key={m.id} className="flex min-h-11 items-center justify-between gap-3">
                <Label htmlFor={`approver-${m.id}`} className="flex flex-col items-start gap-0">
                  <span className="text-body font-medium">{m.name}</span>
                  <span className="text-caption font-normal text-muted-foreground">
                    {`${roleLabel(m.role)}, ${m.email}`}
                  </span>
                </Label>
                <Switch
                  id={`approver-${m.id}`}
                  checked={approvers.includes(m.id)}
                  onCheckedChange={(on) =>
                    setApprovers((ids) => (on ? [...ids, m.id] : ids.filter((x) => x !== m.id)))
                  }
                />
              </div>
            ))}
          </fieldset>
        </div>
      </section>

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
          {hooks.length > 0 && (
            <Button ref={addButton} variant="secondary" className="w-max" onClick={openAdd}>
              Add webhook
            </Button>
          )}
        </div>
        {hooks.length === 0 ? (
          <div className="flex flex-col items-start gap-4 rounded-2xl border p-8">
            <p className="text-body">No webhooks yet.</p>
            <Button ref={addButton} variant="secondary" onClick={openAdd}>
              Add webhook
            </Button>
          </div>
        ) : (
          <Rows label="Webhooks">
            {hooks.map((h) => {
              const failed = h.lastDelivery !== null && h.lastDelivery.status >= 400;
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
                      {failed && <Badge variant="danger">Failing</Badge>}
                      {h.lastDelivery
                        ? `Last delivery ${when(h.lastDelivery.at)}, ${failed ? `error ${h.lastDelivery.status}` : `${h.lastDelivery.status} OK`}`
                        : "No deliveries yet"}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button
                      variant="secondary"
                      size="sm"
                      aria-label={`Send test to ${h.url}`}
                      onClick={() => test(h)}
                    >
                      Send test
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Remove webhook ${h.url}`}
                      onClick={() => remove(h)}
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

      <Dialog open={adding} onOpenChange={setAdding}>
        <DialogContent
          onCloseAutoFocus={(e) => {
            e.preventDefault();
            addButton.current?.focus();
          }}
        >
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
              setTried(true);
              if (urlError || eventsError) return;
              setHooks((list) => [
                ...list,
                { id: `wh-${list.length + 1}`, url: url.trim(), events, lastDelivery: null },
              ]);
              setAdding(false);
              toast({
                title: "Webhook added",
                description: "Send a test to check it works.",
                variant: "success",
              });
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
                <Button type="button" variant="secondary">
                  Cancel
                </Button>
              </DialogClose>
              <Button type="submit">Add webhook</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
