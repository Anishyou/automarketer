import type { Platform, SocialAccount } from "./types";

export const socialAccounts: SocialAccount[] = [
  {
    brandId: "nori-kitchen",
    platform: "instagram",
    handle: "@norikitchen",
    status: "connected",
    expiresAt: null,
  },
  {
    brandId: "nori-kitchen",
    platform: "facebook",
    handle: "Nori Kitchen",
    status: "connected",
    expiresAt: null,
  },
  {
    brandId: "pulse-club",
    platform: "linkedin",
    handle: "Pulse Club",
    status: "expiring",
    expiresAt: "2026-10-29T12:00:00Z",
  },
];

// The account the simulated partner window offers when the wizard connects a platform.
export const connectHandles: Record<string, Record<Platform, string>> = {
  "nori-kitchen": {
    instagram: "@norikitchen",
    facebook: "Nori Kitchen",
    google_business: "Nori Kitchen, Redchurch Street",
    linkedin: "Nori Kitchen",
  },
  "fresh-start": {
    instagram: "@freshstartsalon",
    facebook: "Fresh Start Salon",
    google_business: "Fresh Start, Ancoats",
    linkedin: "Fresh Start Salon",
  },
};
