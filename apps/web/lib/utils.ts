import { createCn } from "cn/config";

// Teach the merger the design-system type scale, or text-body would be taken for a colour.
export const cn = createCn({
  extend: {
    classGroups: { "font-size": [{ text: ["display", "title", "headline", "body", "caption"] }] },
  },
});

// "Maya Sato" -> "MS", for avatar fallbacks.
export const initials = (name: string) =>
  name
    .split(/\s+/)
    .map((word) => word[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
