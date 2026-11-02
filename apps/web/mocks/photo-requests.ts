import type { PhotoRequest, ShotList } from "./types";

export const shotLists: ShotList = {
  restaurant: [
    { text: "3 dishes you're proud of", icon: "dish" },
    { text: "The room, with the lights on", icon: "room" },
    { text: "Your team at work", icon: "team" },
    { text: "The entrance from the street", icon: "door" },
  ],
  nightlife: [
    { text: "The room when it's full", icon: "room" },
    { text: "The bar", icon: "bar" },
    { text: "The DJ or stage", icon: "camera" },
    { text: "Your door team", icon: "team" },
  ],
  salon: [
    { text: "A finished look or two", icon: "camera" },
    { text: "Your chairs and mirrors", icon: "chair" },
    { text: "The team", icon: "team" },
    { text: "The shop front", icon: "door" },
  ],
};

// Every new request in the prototype gets this PIN, so the PIN page has one known answer.
export const requestPin = "4821";

// Requests already sent, as the asset library lists them.
export const photoRequests: PhotoRequest[] = [
  {
    id: "pr-1",
    token: "nori-kitchen-photos",
    brandId: "nori-kitchen",
    sentBy: "Maya Sato",
    sentTo: "owner@norikitchen.example",
    sentAt: "2026-10-20T10:00:00Z",
    expiresAt: "2026-10-27T10:00:00Z",
    pin: null,
    status: "sent",
    filesReceived: 0,
  },
  {
    id: "pr-2",
    token: "nori-kitchen-pin",
    brandId: "nori-kitchen",
    sentBy: "Maya Sato",
    sentTo: "chef@norikitchen.example",
    sentAt: "2026-10-16T10:00:00Z",
    expiresAt: "2026-10-23T10:00:00Z",
    pin: requestPin,
    status: "received",
    filesReceived: 12,
  },
  {
    id: "pr-3",
    token: "nori-kitchen-sept",
    brandId: "nori-kitchen",
    sentBy: "Maya Sato",
    sentTo: "owner@norikitchen.example",
    sentAt: "2026-09-01T10:00:00Z",
    expiresAt: "2026-09-08T10:00:00Z",
    pin: null,
    status: "expired",
    filesReceived: 8,
  },
  {
    id: "pr-4",
    token: "pulse-club-photos",
    brandId: "pulse-club",
    sentBy: "Maya Sato",
    sentTo: "owner@pulseclub.example",
    sentAt: "2026-10-21T10:00:00Z",
    expiresAt: "2026-10-28T10:00:00Z",
    pin: null,
    status: "sent",
    filesReceived: 0,
  },
];

// Links a newly sent request opens (`{brandId}-photos`, or `{brandId}-pin` with the PIN on) that
// are not in the list above. They work on the photo page; the library lists them once sent.
export const newRequestLinks: PhotoRequest[] = [
  "fresh-start-photos",
  "fresh-start-pin",
  "pulse-club-pin",
].map((token): PhotoRequest => ({
  id: `new-${token}`,
  token,
  brandId: token.replace(/-(photos|pin)$/, ""),
  sentBy: "Maya Sato",
  sentTo: "",
  sentAt: "2026-10-22T09:00:00Z",
  expiresAt: "2026-10-29T09:00:00Z",
  pin: token.endsWith("-pin") ? requestPin : null,
  status: "sent",
  filesReceived: 0,
}));
