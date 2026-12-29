"use client";

import * as React from "react";
import { digestToast, EmailSettings } from "@/components/settings/email-settings";
import type { Member, NotificationPrefs, Webhook } from "@/components/settings/types";
import { WhatsAppSettings, whatsappToast } from "@/components/settings/whatsapp-settings";
import { testToast, WebhooksSettings } from "@/components/settings/webhooks-settings";
import { useToast } from "@/components/ui/toast";
import { SettingsHeader } from "../settings-frame";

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
  const [whatsapp, setWhatsapp] = React.useState<{ phone: string | null; waiting: string | null }>({
    phone: null,
    waiting: null,
  });
  const [hooks, setHooks] = React.useState(initial);

  const test = async (h: Webhook) => {
    // Prototype: an endpoint that failed last time fails again.
    const status = h.lastDelivery?.status === 500 ? 500 : 200;
    setHooks((list) =>
      list.map((x) => (x.id === h.id ? { ...x, lastDelivery: { at: now, status } } : x)),
    );
    toast(testToast(h.url, status));
  };

  return (
    <>
      <SettingsHeader
        title="Notifications"
        lead="How we tell you and your tools that posts need you."
      />

      <EmailSettings
        digest={digest}
        onDigest={(d) => {
          setDigest(d);
          toast({ title: digestToast[d] });
        }}
        members={members}
        approvers={approvers}
        onApprover={(m, on) =>
          setApprovers((ids) => (on ? [...ids, m.id] : ids.filter((x) => x !== m.id)))
        }
      />

      {/* Prototype: any 6 digits connect the number. */}
      <WhatsAppSettings
        phone={whatsapp.phone}
        waitingFor={whatsapp.waiting}
        onSend={async (waiting) => setWhatsapp((w) => ({ ...w, waiting }))}
        onConfirm={async () => {
          setWhatsapp((w) => ({ phone: w.waiting, waiting: null }));
          toast({ title: whatsappToast.connected });
        }}
        onRemove={async () => {
          setWhatsapp({ phone: null, waiting: null });
          toast({ title: whatsappToast.removed });
        }}
      />

      <WebhooksSettings
        webhooks={hooks}
        timezone={timezone}
        onAdd={async (url, events) => {
          setHooks((list) => [
            ...list,
            { id: `wh-${list.length + 1}`, url, events, lastDelivery: null, off: false },
          ]);
          return "whsec_4be1f07c93a2d85e61b0";
        }}
        onTest={test}
        onRemove={async (h) => {
          setHooks((list) => list.filter((x) => x.id !== h.id));
          return true;
        }}
      />
    </>
  );
}
