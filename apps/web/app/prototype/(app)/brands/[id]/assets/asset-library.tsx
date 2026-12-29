"use client";

import * as React from "react";
import { formatInTimeZone } from "date-fns-tz";
import {
  AssetLibrary as Library,
  FONT,
  type LibraryLoad,
  type LibraryUploads,
} from "@/components/assets/asset-library";
import { CROPS, type Asset, type AssetType, type UploadItem } from "@/components/assets/types";
import type { Shot } from "@/components/brand/types";
import {
  PrototypeShow,
  PrototypeStates,
  PrototypeSwitch,
} from "@/components/prototype/prototype-states";
import { useSimulatedUploads } from "@/app/prototype/simulated-uploads";
import type { PhotoRequest } from "@/mocks/types";
import { type HeaderBrand } from "../brand-header";

const shows: { value: LibraryLoad; label: string }[] = [
  { value: "ready", label: "Ready" },
  { value: "loading", label: "Loading" },
  { value: "error", label: "Load error" },
];
const EDIT_MS = 1500;
const WEEK = 7 * 24 * 60 * 60 * 1000;

// The asset library on simulated answers: uploads fill over a moment (the Prototype states switch
// fails the next one), and every change stays in local state.
export function AssetLibrary({
  brand,
  assets: initialAssets,
  requests: initialRequests,
  shots,
  pin,
  userName,
  now,
}: {
  brand: HeaderBrand & { ownerEmail: string; timezone: string };
  assets: Asset[];
  requests: PhotoRequest[];
  shots: Shot[];
  pin: string;
  userName: string;
  now: string;
}) {
  const [show, setShow] = React.useState<LibraryLoad>("ready");
  const [assets, setAssets] = React.useState(initialAssets);
  const [requests, setRequests] = React.useState(initialRequests);
  const [failNext, setFailNext] = React.useState(false);
  const expires = new Date(Date.parse(now) + WEEK).toISOString();

  const simulated = useSimulatedUploads(
    "Couldn't upload. Check your connection and try again.",
    (item: UploadItem) => {
      const kind: AssetType = /\.(mp4|mov|webm|m4v)$/i.test(item.name)
        ? "video"
        : FONT.test(item.name)
          ? "font"
          : /\.svg$/i.test(item.name)
            ? "logo"
            : "image";
      const added: Asset = {
        id: item.id,
        brandId: brand.id,
        name: item.name,
        type: kind,
        source: "uploaded",
        src: kind === "image" || kind === "logo" ? item.thumb : null,
        alt: "",
        tags: [],
        width: null,
        height: null,
        size: item.size,
        colours: [],
        focal: { x: 50, y: 50 },
        crops: kind === "image" ? CROPS : [],
        versionOf: null,
        rights: "confirmed",
        origin: null,
        confirmedBy: null,
        addedBy: userName,
        addedAt: now,
        duration: null,
      };
      setAssets((list) => [added, ...list]);
    },
  );
  const uploads: LibraryUploads = {
    items: simulated.items,
    add: (files) => {
      simulated.add(
        files.map(({ file, error }) => ({
          name: file.name,
          size: file.size,
          thumb: !error && file.type.startsWith("image/") ? URL.createObjectURL(file) : null,
          error,
        })),
        failNext,
      );
      setFailNext(false);
    },
    retry: simulated.retry,
    remove: simulated.remove,
    clearFinished: () => simulated.clear((r) => r.status === "done"),
  };

  const update = (id: string, patch: Partial<Asset>) =>
    setAssets((list) => list.map((a) => (a.id === id ? { ...a, ...patch } : a)));

  return (
    <Library
      brand={brand}
      basePath="/prototype"
      timezone={brand.timezone}
      load={show}
      onRetry={() => setShow("ready")}
      assets={assets}
      uploads={uploads}
      requests={requests}
      photos={{ email: brand.ownerEmail, whatsapp: true, shots, pin }}
      sendPhotos={async ({ to, pin: withPin }) => {
        const token = `${brand.id}-${withPin ? "pin" : "photos"}`;
        setRequests((list) => [
          {
            id: `pr-new-${list.length + 1}`,
            token,
            brandId: brand.id,
            sentBy: userName,
            sentTo: to,
            sentAt: now,
            expiresAt: expires,
            pin: withPin ? pin : null,
            status: "sent",
            filesReceived: 0,
          },
          ...list,
        ]);
        return {
          to,
          pin: withPin ? pin : null,
          token,
          expires: formatInTimeZone(expires, brand.timezone, "d MMM yyyy"),
        };
      }}
      saveAlt={async (id, alt) => {
        update(id, { alt });
        return true;
      }}
      confirmRights={(id) => update(id, { rights: "confirmed", confirmedBy: userName })}
      improve={async (asset) => {
        await new Promise((r) => setTimeout(r, EDIT_MS));
        const id = `${asset.id}-v${assets.length}`;
        const made: Asset = {
          ...asset,
          id,
          source: "generated",
          versionOf: asset.versionOf ?? asset.id,
          addedBy: userName,
          addedAt: now,
        };
        setAssets((list) => [made, ...list]);
        return { id };
      }}
      remove={async (asset) => {
        setAssets((list) => list.filter((a) => a.id !== asset.id));
        return true;
      }}
      restore={async (asset, index) => {
        setAssets((list) => [...list.slice(0, index), asset, ...list.slice(index)]);
        return true;
      }}
    >
      <PrototypeStates hint="Pick a state, or make the next file you upload fail.">
        <PrototypeShow value={show} options={shows} onChange={setShow} />
        <PrototypeSwitch label="Fail the next file" checked={failNext} onChange={setFailNext} />
      </PrototypeStates>
    </Library>
  );
}
