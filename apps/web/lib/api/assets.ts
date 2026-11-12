import { CROPS, type Asset, type AssetSource, type AssetType } from "@/components/assets/types";
import { api } from "./client";
import type { components } from "./schema";

type AssetOut = components["schemas"]["AssetOut"];

// An API asset as the library's view. Images and logos show their thumbnail through a signed URL.
// shortcut: signed URLs are fetched once per visit and can expire on a long visit; refresh them
// when a tile's image fails to load once that matters.
export async function toAsset(a: AssetOut, me: string | undefined): Promise<Asset> {
  let src: string | null = null;
  if (a.type === "image" || a.type === "logo") {
    const id = a.derived.find((d) => d.variant === "thumbnail")?.id ?? a.id;
    try {
      const { data } = await api.GET("/v1/assets/{asset_id}/url", {
        params: { path: { asset_id: id } },
      });
      src = data?.url ?? null;
    } catch {}
  }
  const who = (user: string | null) => (user === me ? "you" : "a teammate");
  return {
    id: a.id,
    brandId: a.brand_id,
    name: a.name,
    type: a.type as AssetType,
    source: a.source as AssetSource,
    src,
    alt: a.alt_text,
    tags: a.tags,
    width: a.width,
    height: a.height,
    size: a.size_bytes,
    colours: a.colours,
    focal: { x: (a.focal?.x ?? 0.5) * 100, y: (a.focal?.y ?? 0.5) * 100 },
    crops: CROPS.filter((c) => a.derived.some((d) => d.variant === c)),
    versions: [{ label: "Original", at: a.created_at }],
    rights: "confirmed", // the API refuses crawled imports without confirmed rights
    origin: a.origin_url,
    confirmedBy: who(a.rights_confirmed_by),
    addedBy: who(a.created_by),
    addedAt: a.created_at,
    duration: null,
  };
}
