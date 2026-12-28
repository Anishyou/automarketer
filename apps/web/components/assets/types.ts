// View types for the asset library. Data comes in as props, like the app shell.

export type AssetSource = "crawled" | "uploaded" | "owner" | "generated";
export type AssetType = "image" | "video" | "logo" | "font";

export const sourceLabels: Record<AssetSource, string> = {
  crawled: "From the website",
  uploaded: "Uploaded",
  owner: "From the owner",
  generated: "AI generated",
};

export const typeLabels: Record<AssetType, string> = {
  image: "Image",
  video: "Video",
  logo: "Logo",
  font: "Font",
};

export const CROPS = ["1:1", "4:5", "9:16", "16:9"];

// Where an "improve" may change a photo, as fractions of its sides; no box is the whole photo.
export type AssetArea = { x: number; y: number; width: number; height: number };
export const areas: { value: string; label: string; box?: AssetArea }[] = [
  { value: "whole", label: "The whole photo" },
  { value: "top", label: "Only the top half", box: { x: 0, y: 0, width: 1, height: 0.5 } },
  { value: "bottom", label: "Only the bottom half", box: { x: 0, y: 0.5, width: 1, height: 0.5 } },
  { value: "left", label: "Only the left half", box: { x: 0, y: 0, width: 0.5, height: 1 } },
  { value: "right", label: "Only the right half", box: { x: 0.5, y: 0, width: 0.5, height: 1 } },
  { value: "middle", label: "Only the middle", box: { x: 0.25, y: 0.25, width: 0.5, height: 0.5 } },
];
export type ImproveAsk = { instruction: string; area: AssetArea | null };

export type Asset = {
  id: string;
  brandId: string;
  name: string;
  type: AssetType;
  source: AssetSource;
  src: string | null; // image, logo or video poster; fonts have none
  alt: string;
  tags: string[];
  width: number | null;
  height: number | null;
  size: number; // bytes
  colours: string[];
  focal: { x: number; y: number }; // percent, where crops centre
  crops: string[];
  versionOf: string | null; // the photo an AI version was made from
  rights: "confirmed" | "unconfirmed";
  origin: string | null; // the page a crawled asset came from
  confirmedBy: string | null;
  addedBy: string;
  addedAt: string;
  duration: string | null; // videos, "0:15"
};

export type UploadItem = {
  id: string;
  name: string;
  size: number;
  thumb: string | null;
  progress: number;
  status: "uploading" | "done" | "error";
  error: string | null;
  retryable: boolean;
};

export const formatSize = (bytes: number) =>
  bytes >= 1024 * 1024
    ? `${(bytes / (1024 * 1024)).toFixed(1)} MB`
    : `${Math.max(1, Math.round(bytes / 1024))} KB`;
