import type { BrandProfile, ProfileField, ProfileFields } from "./types";

const crawled = <T>(
  value: T,
  confidence: number,
  url: string,
  snippet: string,
): ProfileField<T> => ({
  value,
  confidence,
  evidence: { url, snippet },
  source: "crawl",
});
const manual = <T>(value: T): ProfileField<T> => ({
  value,
  confidence: 1,
  evidence: null,
  source: "manual",
});

const nori = "https://norikitchen.example";
const noriV1: ProfileFields = {
  name: crawled(
    "Nori Kitchen",
    0.98,
    `${nori}/`,
    "Nori Kitchen. Ramen, small plates and sake in Shoreditch.",
  ),
  tagline: crawled(
    "Ramen, small plates and sake",
    0.82,
    `${nori}/`,
    "Nori Kitchen. Ramen, small plates and sake in Shoreditch.",
  ),
  description: crawled(
    "A neighbourhood ramen bar two streets from Shoreditch High Street. Broth simmers for 18 hours; the menu changes with the season.",
    0.86,
    `${nori}/about`,
    "Small plates and slow broth, two streets from Shoreditch High Street.",
  ),
  industry: crawled(
    { vertical: "restaurant", speciality: "Ramen bar" },
    0.92,
    `${nori}/about`,
    "We're a ramen bar first, with a short list of small plates.",
  ),
  products: crawled(
    [
      { name: "Tonkotsu ramen", description: "Pork broth simmered for 18 hours" },
      { name: "Gyoza", description: "Pan-fried, five to a plate" },
      { name: "Lunch set", description: "Ramen, a small plate and tea, weekdays" },
    ],
    0.84,
    `${nori}/menu`,
    "Tonkotsu ramen, our 18-hour broth. Gyoza, five to a plate. Weekday lunch set.",
  ),
  usps: crawled(
    ["18-hour broth", "Seasonal menu", "Sake list of 40 bottles"],
    0.71,
    `${nori}/drinks`,
    "Forty sakes by the glass or bottle, chosen each season.",
  ),
  audiences: crawled(
    [
      { who: "Office workers nearby", wants: "A quick, warm lunch under 45 minutes" },
      { who: "Friends out for dinner", wants: "Small plates to share and a good sake" },
    ],
    0.45,
    `${nori}/about`,
    "Busy at lunch with the offices around us, and on weekends with groups of friends.",
  ),
  tone: crawled(
    {
      words: "Warm, plain, a little playful",
      dos: ["Talk about the broth and the people who make it", "Keep it short"],
      donts: ["Use slang", "Promise discounts we don't run"],
    },
    0.66,
    `${nori}/about`,
    "Come in, sit at the counter, and we'll look after you.",
  ),
  colours: crawled(
    ["#1F3A2E", "#E9E2D0", "#C8553D"],
    0.9,
    `${nori}/`,
    "Site theme colours, header and buttons.",
  ),
  logo: crawled<string | null>(
    "/mock/nori-kitchen-logo.svg",
    0.95,
    `${nori}/`,
    "The logo in the site header, as an SVG file.",
  ),
  fonts: crawled(
    ["Fraunces"],
    0.35,
    `${nori}/`,
    "Headings look like Fraunces; the site loads it from its own server.",
  ),
  locations: crawled(
    ["14 Redchurch Street, London E2"],
    0.93,
    `${nori}/visit`,
    "Find us at 14 Redchurch Street, open Tuesday to Sunday.",
  ),
  languages: crawled(
    ["English", "Japanese"],
    0.8,
    `${nori}/menu`,
    "The menu lists each dish in English and Japanese.",
  ),
  offers: crawled(
    [{ what: "Weekday lunch set", when: "Tue to Fri, 12:00 to 15:00" }],
    0.74,
    `${nori}/menu`,
    "Lunch set, Tuesday to Friday from noon until three.",
  ),
  hashtags: crawled(
    "#norikitchen #shoreditch #ramen",
    0.62,
    `${nori}/`,
    "Footer links to Instagram with #norikitchen.",
  ),
  competitors: crawled<string[]>(
    [],
    0.3,
    `${nori}/about`,
    "No other restaurants are mentioned on the site.",
  ),
};

const noriV2: ProfileFields = {
  ...noriV1,
  tagline: { ...noriV1.tagline, value: "Slow broth, small plates, good sake" },
  tone: {
    ...noriV1.tone,
    value: { ...noriV1.tone.value, words: "Warm, plain, proud of the craft" },
  },
};

const noriV3: ProfileFields = {
  ...noriV2,
  offers: {
    ...noriV2.offers,
    value: [...noriV2.offers.value, { what: "Halloween ramen night", when: "31 Oct" }],
  },
};

const pulse = "https://pulseclub.example";
const pulseV1: ProfileFields = {
  name: crawled(
    "Pulse Club",
    0.97,
    `${pulse}/`,
    "Pulse Club, Friedrichshain. Open Thursday to Saturday.",
  ),
  tagline: crawled(
    "Techno in an old print hall",
    0.8,
    `${pulse}/`,
    "Techno in an old print hall since 2019.",
  ),
  description: crawled(
    "A 600-capacity club in a former print hall in Friedrichshain, with resident nights on Thursdays and guest DJs at weekends.",
    0.84,
    `${pulse}/about`,
    "600 people, one room, a sound system we built ourselves.",
  ),
  industry: crawled(
    { vertical: "nightlife", speciality: "Techno club" },
    0.9,
    `${pulse}/about`,
    "A techno club in a former print hall.",
  ),
  products: crawled(
    [
      { name: "Club nights", description: "Thursday residents, weekend guests" },
      { name: "Private hire", description: "The hall for up to 600 guests" },
    ],
    0.78,
    `${pulse}/events`,
    "Club nights every weekend. The hall is available for private hire.",
  ),
  usps: crawled(
    ["Built-in sound system", "Late licence until 06:00"],
    0.7,
    `${pulse}/about`,
    "Open until six, on a sound system we built ourselves.",
  ),
  audiences: crawled(
    [
      { who: "Techno regulars", wants: "Line-ups announced early" },
      { who: "Visitors to Berlin", wants: "A night they can get into" },
    ],
    0.42,
    `${pulse}/faq`,
    "Door policy: come as you are, be kind, no photos on the floor.",
  ),
  tone: crawled(
    {
      words: "Direct, dry, inclusive",
      dos: ["Name the DJs", "Say when doors open"],
      donts: ["Show faces on the dance floor"],
    },
    0.72,
    `${pulse}/faq`,
    "No photos on the floor. Be kind to each other.",
  ),
  colours: crawled(
    ["#111111", "#F2F2F2", "#7B61FF"],
    0.88,
    `${pulse}/`,
    "Site theme colours, background and links.",
  ),
  logo: crawled<string | null>(
    "/mock/pulse-club-logo.svg",
    0.94,
    `${pulse}/`,
    "The logo in the site header, as an SVG file.",
  ),
  fonts: crawled(["Space Grotesk"], 0.6, `${pulse}/`, "Headings look like Space Grotesk."),
  locations: crawled(
    ["Revaler Strasse 99, Berlin"],
    0.92,
    `${pulse}/visit`,
    "Revaler Strasse 99, entrance through the courtyard.",
  ),
  languages: crawled(
    ["English", "German"],
    0.85,
    `${pulse}/`,
    "The site is in English and German.",
  ),
  offers: crawled(
    [{ what: "Residents night", when: "Every Thursday" }],
    0.76,
    `${pulse}/events`,
    "Residents night, every Thursday from 23:00.",
  ),
  hashtags: crawled(
    "#pulseclub #berlintechno",
    0.64,
    `${pulse}/`,
    "Footer links to Instagram with #pulseclub.",
  ),
  competitors: crawled<string[]>(
    [],
    0.5,
    `${pulse}/about`,
    "No other clubs are mentioned on the site.",
  ),
};

const pulseV2: ProfileFields = {
  ...pulseV1,
  tone: {
    ...pulseV1.tone,
    value: { ...pulseV1.tone.value, dos: [...pulseV1.tone.value.dos, "Thank the crew"] },
  },
};

const pulseDraft: ProfileFields = {
  ...pulseV2,
  tagline: crawled(
    "Techno in an old print hall, Thursday to Saturday",
    0.81,
    `${pulse}/`,
    "Techno in an old print hall, Thursday to Saturday.",
  ),
  offers: {
    ...pulseV2.offers,
    value: [...pulseV2.offers.value, { what: "Halloween warehouse night", when: "31 Oct" }],
  },
  hashtags: { ...pulseV2.hashtags, value: "#pulseclub #berlintechno #halloweenberlin #printhall" },
};

const freshV1: ProfileFields = {
  name: manual("Fresh Start"),
  tagline: manual("Good hair, close to home"),
  description: manual("A neighbourhood salon in Ancoats for cuts, colour and blow-dries."),
  industry: manual({ vertical: "salon", speciality: "Hair salon" }),
  products: manual([
    { name: "Cut and finish", description: "Wash, cut and blow-dry" },
    { name: "Colour", description: "Full colour, balayage and toning" },
  ]),
  usps: manual(["Late opening on Thursdays"]),
  audiences: manual([
    { who: "People living in Ancoats", wants: "A salon they can walk to" },
    { who: "Office workers in town", wants: "An appointment after work" },
  ]),
  tone: manual({
    words: "Friendly, calm, honest",
    dos: ["Show real results"],
    donts: ["Use heavy filters"],
  }),
  colours: manual(["#2F5D50", "#F4EFE6"]),
  logo: manual<string | null>(null),
  fonts: manual<string[]>([]),
  locations: manual(["Ancoats, Manchester"]),
  languages: manual(["English"]),
  offers: manual<{ what: string; when: string }[]>([]),
  hashtags: manual("#freshstartsalon #ancoats"),
  competitors: manual<string[]>([]),
};

// Every saved version per brand, oldest first. The last one is current.
export const profileVersions: Record<string, BrandProfile[]> = {
  "nori-kitchen": [
    {
      brandId: "nori-kitchen",
      version: 1,
      savedAt: "2026-10-01T10:00:00Z",
      savedBy: "From the website",
      note: "From the website",
      fields: noriV1,
    },
    {
      brandId: "nori-kitchen",
      version: 2,
      savedAt: "2026-10-02T15:20:00Z",
      savedBy: "Maya Sato",
      note: "Edited tagline and tone",
      fields: noriV2,
    },
    {
      brandId: "nori-kitchen",
      version: 3,
      savedAt: "2026-10-14T11:05:00Z",
      savedBy: "Ken Ito",
      note: "Added an offer",
      fields: noriV3,
    },
  ],
  "pulse-club": [
    {
      brandId: "pulse-club",
      version: 1,
      savedAt: "2026-09-28T10:00:00Z",
      savedBy: "From the website",
      note: "From the website",
      fields: pulseV1,
    },
    {
      brandId: "pulse-club",
      version: 2,
      savedAt: "2026-10-05T18:40:00Z",
      savedBy: "Maya Sato",
      note: "Edited tone",
      fields: pulseV2,
    },
  ],
  "fresh-start": [
    {
      brandId: "fresh-start",
      version: 1,
      savedAt: "2026-10-20T12:00:00Z",
      savedBy: "Maya Sato",
      note: "Added by you",
      fields: freshV1,
    },
  ],
};

// A re-crawl waiting for review (Pulse Club only).
export const profileDrafts: Record<string, BrandProfile> = {
  "pulse-club": {
    brandId: "pulse-club",
    version: 3,
    savedAt: "2026-10-21T07:30:00Z",
    savedBy: "From a re-crawl",
    note: "From a re-crawl",
    draft: true,
    fields: pulseDraft,
  },
};

// What Ken Ito saved while the user was editing: the conflicting-edit state on Nori Kitchen.
export const conflictVersion: BrandProfile = {
  brandId: "nori-kitchen",
  version: 4,
  savedAt: "2026-10-22T09:42:00Z",
  savedBy: "Ken Ito",
  note: "Edited the description",
  fields: {
    ...noriV3,
    description: {
      ...noriV3.description,
      value:
        "A neighbourhood ramen bar on Redchurch Street. Broth simmers for 18 hours, the menu changes with the season, and the sake list runs to 40 bottles.",
    },
  },
};
