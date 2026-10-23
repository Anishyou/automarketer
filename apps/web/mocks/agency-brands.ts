import { brands } from "./brands";
import { socialAccounts } from "./social-accounts";
import type { Brand, Platform, SocialAccount } from "./types";

export type ListedBrand = Brand & { accounts: SocialAccount[] };

// The agency case for the brand list's "40 brands" state. Not passed to the shell.
const names: [string, "ws-sato" | "ws-night-owl", string][] = [
  ["Harbour Coffee", "ws-sato", "restaurant"],
  ["Kiln Bakery", "ws-sato", "shop"],
  ["Copper Pot", "ws-sato", "restaurant"],
  ["Lantern Bar", "ws-night-owl", "nightlife"],
  ["Little Fig", "ws-sato", "restaurant"],
  ["Saltwater Fish Bar", "ws-sato", "restaurant"],
  ["The Green Room", "ws-night-owl", "venue"],
  ["Bramble Deli", "ws-sato", "shop"],
  ["Northside Barbers", "ws-sato", "salon"],
  ["Velvet Lounge", "ws-night-owl", "nightlife"],
  ["Basement 45", "ws-night-owl", "nightlife"],
  ["Ember Grill", "ws-sato", "restaurant"],
  ["Neon Garden", "ws-night-owl", "nightlife"],
  ["Willow Florist", "ws-sato", "shop"],
  ["Tide Swim School", "ws-sato", "service"],
  ["Paper Lane Books", "ws-sato", "shop"],
  ["The Old Mill", "ws-night-owl", "venue"],
  ["Ruby Nails", "ws-sato", "salon"],
  ["Hop and Barley", "ws-night-owl", "nightlife"],
  ["Market Street Pizza", "ws-sato", "restaurant"],
  ["Studio Nine Yoga", "ws-sato", "service"],
  ["Blue Door Bistro", "ws-sato", "restaurant"],
  ["Echo Hall", "ws-night-owl", "venue"],
  ["Sunday Brunch Club", "ws-sato", "restaurant"],
  ["Gold Leaf Tattoo", "ws-sato", "service"],
  ["Night Shift Records", "ws-night-owl", "shop"],
  ["Pinewood Spa", "ws-sato", "salon"],
  ["Oak and Ash Bar", "ws-night-owl", "nightlife"],
  ["Riverside Cafe", "ws-sato", "restaurant"],
  ["Fern Plant Shop", "ws-sato", "shop"],
  ["Warehouse 12", "ws-night-owl", "venue"],
  ["Coastline Dental", "ws-sato", "service"],
  ["Mango Tree Thai", "ws-sato", "restaurant"],
  ["Club Meridian", "ws-night-owl", "nightlife"],
  ["Thread Tailors", "ws-sato", "service"],
  ["Granite Climbing", "ws-sato", "service"],
  ["Silver Spoon Dessert", "ws-sato", "restaurant"],
];

// Monogram fills, cycled so neighbours differ. #B8862B takes dark ink, the rest light.
const COLOURS = [
  "#8A3B12",
  "#1E4D6B",
  "#5B3A8C",
  "#2E6B3A",
  "#B8862B",
  "#9C2E4B",
  "#2F5D50",
  "#4A4A6A",
];

const NO_ACCOUNTS = [11, 23, 35];
const EXPIRING = [7, 14, 20, 28, 33];

function accountsFor(brandId: string, i: number): SocialAccount[] {
  if (NO_ACCOUNTS.includes(i)) return [];
  const second: Platform = i % 2 ? "facebook" : "google_business";
  return [
    { brandId, platform: "instagram", handle: `@${brandId}`, status: "connected", expiresAt: null },
    {
      brandId,
      platform: second,
      handle: brandId,
      status: EXPIRING.includes(i) ? "expiring" : "connected",
      expiresAt: EXPIRING.includes(i) ? "2026-10-30T12:00:00Z" : null,
    },
  ];
}

export const agencyBrands: ListedBrand[] = [
  ...brands.map((b) => ({ ...b, accounts: socialAccounts.filter((a) => a.brandId === b.id) })),
  ...names.map(([name, workspaceId, vertical], n): ListedBrand => {
    const i = n + 3;
    const id = name.toLowerCase().replace(/[^a-z0-9]+/g, "-");
    return {
      id,
      workspaceId,
      name,
      vertical,
      website: `${id.replaceAll("-", "")}.example`,
      timezone: workspaceId === "ws-sato" ? "Europe/London" : "Europe/Berlin",
      ownerEmail: `owner@${id.replaceAll("-", "")}.example`,
      postCount: (i * 13) % 60,
      nextPost:
        i % 6 === 5
          ? null
          : {
              at: `2026-10-${String(23 + (i % 7)).padStart(2, "0")}T${String(8 + (i % 11)).padStart(2, "0")}:00:00Z`,
              platform: "instagram",
            },
      needsReview: (i * 7) % 10,
      logo: null,
      colour: COLOURS[n % COLOURS.length],
      accounts: accountsFor(id, i),
    };
  }),
];
