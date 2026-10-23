import { assets } from "./assets";
import { profileVersions } from "./profiles";
import type { CrawlFailure, CrawlStep } from "./types";

export const CRAWL_STEP_MS = 700;

// The field groups the crawl view ticks off as the profile forms.
export const crawlFieldGroups = [
  "Name and tagline",
  "Description",
  "Products and services",
  "Audiences",
  "Tone of voice",
  "Colours and logo",
  "Locations and opening hours",
  "Offers and events",
];

// The website photos the brand sheet shows as the crawl finds them, in order.
export const crawlPhotos = ["nk-window-seats", "nk-sake-shelf", "nk-gyoza"]
  .map((id) => assets.find((a) => a.id === id)!)
  .map((a) => ({ src: a.src!, alt: a.alt }));

// One successful crawl of norikitchen.example, a step every CRAWL_STEP_MS.
export const crawlSteps: CrawlStep[] = [
  { pagesRead: 1, pagesFound: 6, paths: ["/"], groupsReady: 0, photosFound: 0 },
  { pagesRead: 3, pagesFound: 9, paths: ["/menu", "/about"], groupsReady: 1, photosFound: 0 },
  { pagesRead: 5, pagesFound: 12, paths: ["/drinks", "/visit"], groupsReady: 2, photosFound: 1 },
  { pagesRead: 6, pagesFound: 14, paths: ["/lunch"], groupsReady: 3, photosFound: 1 },
  { pagesRead: 7, pagesFound: 15, paths: ["/events"], groupsReady: 4, photosFound: 2 },
  { pagesRead: 9, pagesFound: 15, paths: ["/press", "/team"], groupsReady: 5, photosFound: 2 },
  { pagesRead: 10, pagesFound: 15, paths: ["/gift-cards"], groupsReady: 6, photosFound: 3 },
  { pagesRead: 11, pagesFound: 13, paths: ["/private-dining"], groupsReady: 7, photosFound: 3 },
  // The last step carries what the crawl produced: the Nori Kitchen profile as first read.
  {
    pagesRead: 12,
    pagesFound: 12,
    paths: ["/contact"],
    groupsReady: 8,
    photosFound: 3,
    result: profileVersions["nori-kitchen"][0],
  },
];

export const crawlFailures: Record<string, CrawlFailure> = {
  "norikitchen.exmaple": {
    url: "norikitchen.exmaple",
    kind: "bad_url",
    afterSteps: 1,
    succeedsOnRetry: false,
  },
  "members-only.example": {
    url: "members-only.example",
    kind: "blocked",
    afterSteps: 1,
    succeedsOnRetry: false,
  },
  "slow-site.example": {
    url: "slow-site.example",
    kind: "timeout",
    afterSteps: 2,
    succeedsOnRetry: true,
  },
};

// The URL step's prototype chips.
export const crawlScenarios = [
  { label: "Works", url: "norikitchen.example" },
  { label: "Typo in address", url: "norikitchen.exmaple" },
  { label: "Site blocks us", url: "members-only.example" },
  { label: "Site too slow", url: "slow-site.example" },
];
