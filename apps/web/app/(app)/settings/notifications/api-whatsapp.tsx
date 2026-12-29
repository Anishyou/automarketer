"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { WhatsAppSettings, whatsappToast } from "@/components/settings/whatsapp-settings";
import { useToast } from "@/components/ui/toast";
import { api, ApiError } from "@/lib/api/client";
import { whatsappQuery } from "@/lib/api/whatsapp";
import { PHONE_HINT } from "@/lib/phone";

const RETRY = "Check your connection and try again.";
const messages: Record<string, string> = {
  validation_error: PHONE_HINT,
  rate_limited: "Too many WhatsApp messages today. Try tomorrow.",
  message_failed: "We couldn't send the WhatsApp message. Try again.",
  whatsapp_unavailable: "WhatsApp isn't set up here.",
  wrong_code: "That code isn't right.",
  code_expired: "This code no longer works. Ask for a new one.",
};

// The WhatsApp section on the API; left out where WhatsApp isn't set up.
export function ApiWhatsApp({ workspaceId }: { workspaceId: string }) {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const query = whatsappQuery(workspaceId);
  const { data } = useQuery(query);
  if (!data?.available) return null;
  const params = { path: { workspace_id: workspaceId } };

  type Got = { data?: typeof data; error?: unknown; response: Response };
  const change = async (send: () => Promise<Got>, done?: string): Promise<string | void> => {
    try {
      const got = await send();
      if (!got.data) {
        const { code } = new ApiError(got.response.status, got.error);
        return messages[code ?? ""] ?? `Something went wrong. ${RETRY}`;
      }
      queryClient.setQueryData(query.queryKey, got.data);
      if (done) toast({ title: done });
    } catch {
      return RETRY;
    }
  };
  return (
    <WhatsAppSettings
      phone={data.phone}
      waitingFor={data.waiting_for}
      onSend={(phone) =>
        change(() => api.PUT("/v1/workspaces/{workspace_id}/whatsapp", { params, body: { phone } }))
      }
      onConfirm={(code) =>
        change(
          () =>
            api.POST("/v1/workspaces/{workspace_id}/whatsapp/confirm", { params, body: { code } }),
          whatsappToast.connected,
        )
      }
      onRemove={async () => {
        const ok = await api
          .DELETE("/v1/workspaces/{workspace_id}/whatsapp", { params })
          .then((r) => r.response.ok)
          .catch(() => false);
        if (ok)
          queryClient.setQueryData(query.queryKey, { ...data, phone: null, waiting_for: null });
        toast(
          ok
            ? { title: whatsappToast.removed }
            : { variant: "error", title: "Couldn't disconnect WhatsApp", description: RETRY },
        );
      }}
    />
  );
}
