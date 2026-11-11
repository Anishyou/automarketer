"use client";

import * as React from "react";
import { format } from "date-fns";
import type { UploadItem } from "@/components/assets/types";
import {
  PhotoRequestScreen,
  type PhotoRequestView,
  type PhotoUploads,
  type PinCheck,
} from "@/components/brand/photo-request-screen";
import type { Shot } from "@/components/brand/types";
import { api } from "@/lib/api/client";
import { upload } from "@/lib/api/upload";

type Loaded = {
  request: PhotoRequestView | null;
  sender: { name: string; email: string };
  received: number;
  gone: boolean;
};
type GoneDetails = { brand_name: string; sender_name: string; sender_email: string };

const FAILED = "Couldn't send this photo.";
let nextId = 0;

// Uploads one file at a time, in the order picked, each with its own progress.
function useApiUploads(
  path: string,
  pin: React.RefObject<string | null>,
  onGone: () => void,
  onClear: (sent: number) => void,
): PhotoUploads {
  const [items, setItems] = React.useState<UploadItem[]>([]);
  const files = React.useRef(new Map<string, File>());
  const waiting = React.useRef<string[]>([]);
  const running = React.useRef(false);
  const patch = (id: string, change: Partial<UploadItem>) =>
    setItems((current) => current.map((i) => (i.id === id ? { ...i, ...change } : i)));

  const pump = async () => {
    if (running.current) return;
    running.current = true;
    while (waiting.current.length) {
      const id = waiting.current.shift()!;
      const form = new FormData();
      form.append("file", files.current.get(id)!);
      if (pin.current) form.append("pin", pin.current);
      let status = 0;
      try {
        ({ status } = await upload(path, form, (progress) => patch(id, { progress })));
      } catch {}
      if (status === 410) {
        waiting.current = [];
        onGone();
      } else if (status === 201) patch(id, { status: "done", progress: 100 });
      else patch(id, { status: "error", error: FAILED, retryable: true });
    }
    running.current = false;
  };

  const add = (picked: File[]) => {
    const added = picked.map((f): UploadItem => {
      const id = `upload-${++nextId}`;
      files.current.set(id, f);
      waiting.current.push(id);
      return {
        id,
        name: f.name,
        size: f.size,
        thumb: URL.createObjectURL(f),
        progress: 0,
        status: "uploading",
        error: null,
        retryable: false,
      };
    });
    setItems((current) => [...current, ...added]);
    void pump();
  };

  const retry = (id: string) => {
    patch(id, { status: "uploading", progress: 0, error: null, retryable: false });
    waiting.current.push(id);
    void pump();
  };

  const clear = () => {
    onClear(items.filter((i) => i.status === "done").length);
    files.current.clear();
    setItems([]);
  };

  return { items, add, retry, clear };
}

// The photo request screen on GET /v1/photo-requests/{token}, its PIN route and uploads. Brands
// have no logo or colour yet, so the band is bg-card with the monogram.
export function ApiPhotoPage({ token }: { token: string }) {
  const [loaded, setLoaded] = React.useState<Loaded | null>(null);
  const pin = React.useRef<string | null>(null);
  const goneNow = () => setLoaded((l) => l && { ...l, gone: true });
  const uploads = useApiUploads(
    `/v1/photo-requests/${encodeURIComponent(token)}/files`,
    pin,
    goneNow,
    (sent) => setLoaded((l) => l && { ...l, received: l.received + sent }),
  );

  React.useEffect(() => {
    let live = true;
    (async () => {
      let next: Loaded = {
        request: null,
        sender: { name: "", email: "" },
        received: 0,
        gone: false,
      };
      try {
        const { data, error, response } = await api.GET("/v1/photo-requests/{token}", {
          params: { path: { token } },
        });
        const details = (error as { error?: { details?: GoneDetails } } | undefined)?.error
          ?.details;
        if (data)
          next = {
            request: {
              brandName: data.brand_name,
              logo: null,
              colour: null,
              shots: data.shots as Shot[], // the API's icons are keys of shotIcons
              pinRequired: data.pin_required,
              until: format(new Date(data.expires_at), "d MMM"),
            },
            sender: { name: data.sender_name, email: data.sender_email },
            received: data.files_received,
            gone: false,
          };
        else if (response.status === 410 && details)
          next = {
            request: {
              brandName: details.brand_name,
              logo: null,
              colour: null,
              shots: [],
              pinRequired: false,
              until: "",
            },
            sender: { name: details.sender_name, email: details.sender_email },
            received: 0,
            gone: true,
          };
      } catch {}
      if (live) setLoaded(next);
    })();
    return () => {
      live = false;
    };
  }, [token]);

  const checkPin: PinCheck = async (value) => {
    let status = 0;
    try {
      ({
        response: { status },
      } = await api.POST("/v1/photo-requests/{token}/pin", {
        params: { path: { token } },
        body: { pin: value },
      }));
    } catch {}
    if (status === 204) {
      pin.current = value;
      return "ok";
    }
    if (status === 410) {
      goneNow();
      return "gone";
    }
    // shortcut: a network or server error reads as a wrong PIN; give it its own copy once
    // DESIGN.md has one.
    return "wrong";
  };

  if (!loaded) return <main aria-busy="true" className="min-h-dvh" />;
  return (
    <PhotoRequestScreen
      request={loaded.request}
      gone={loaded.gone}
      sender={loaded.sender}
      received={loaded.received}
      uploads={uploads}
      checkPin={checkPin}
    />
  );
}
