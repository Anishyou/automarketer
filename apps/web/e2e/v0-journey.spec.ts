import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

import { expect, test, type Page } from "./fixtures";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:5110";
const port = Number(process.env.PORT ?? 5111);
const password = "correct-horse-battery";
const photos = [
  "front-door.jpg",
  "gyoza-close-up.jpg",
  "lunch-set.jpg",
  "omakase-counter.jpg",
  "room-at-night.jpg",
];
const MOBILE_UA =
  "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1";

type Json = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
type Mail = { to: string; subject: string; text: string; html: string };

// Test-side controls (tests/e2e/ctl.py): the only way the journey moves time.
function ctl(...args: string[]): string {
  return execFileSync("uv", ["run", "python", "-m", "tests.e2e.ctl", ...args], {
    cwd: path.resolve(__dirname, "../../api"),
    env: { ...process.env, PROVIDERS: "fake" },
    encoding: "utf8",
  }).trim();
}

// The worker's OutboxEmail appends one JSON line per digest; a half-written last line is skipped.
function outbox(): Mail[] {
  const file = process.env.E2E_OUTBOX;
  if (!file || !fs.existsSync(file)) return [];
  const mails: Mail[] = [];
  for (const line of fs.readFileSync(file, "utf8").split("\n")) {
    if (!line.trim()) continue;
    try {
      mails.push(JSON.parse(line) as Mail);
    } catch {
      // partly written
    }
  }
  return mails;
}

const enc = encodeURIComponent;

async function getJson(page: Page, url: string): Promise<Json> {
  const res = await page.request.get(`${API}${url}`);
  expect(res.ok(), `GET ${url} -> ${res.status()}`).toBeTruthy();
  return (await res.json()) as Json;
}

test.describe("NFR-T3 V0 journey on the real API and worker", () => {
  test.use({ viewport: { width: 1280, height: 800 } });

  test("nfr_t3_signup_url_photos_calendar_email_approve_publish_click_post_page", async ({
    page,
  }) => {
    test.setTimeout(240_000);
    const email = `e2e-${Date.now()}-${randomBytes(4).toString("hex")}@example.com`;
    let brandId = "";
    let postId = "";
    let attemptUrl = "";

    await test.step("AC2 sign up reaches the onboarding wizard", async () => {
      await page.goto("/auth");
      await page.getByRole("tab", { name: "Sign up" }).click();
      await page.getByLabel("Email").fill(email);
      await page.getByLabel("Password", { exact: true }).fill(password);
      await page.getByRole("button", { name: "Create account" }).click();
      await expect(page).toHaveURL(/\/onboarding$/);
      await expect(
        page.getByRole("heading", { level: 1, name: "What's your website?" }),
      ).toBeVisible();
      // The 1 s tick would write the first week before the owner photos arrive (AC4), so this
      // journey switches automatic writing off and writes every post with Write posts (AC5).
      const me = await getJson(page, "/v1/me");
      const off = await page.request.patch(
        `${API}/v1/workspaces/${enc(me.memberships[0].workspace_id)}`,
        { data: { auto_write: false } },
      );
      expect(off.status()).toBe(200);
      expect(((await off.json()) as Json).auto_write).toBe(false);
    });

    await test.step("AC3 the fixture site becomes a profile and a strategy", async () => {
      await page.getByLabel("Website").fill("example.com");
      await page.getByRole("button", { name: "Read my website" }).click();
      await expect(
        page.getByRole("heading", { level: 1, name: "We've read example.com" }),
      ).toBeVisible({ timeout: 60_000 });
      await page.getByRole("button", { name: "Review profile" }).click();
      await expect(
        page.getByRole("heading", { level: 1, name: "Check your brand profile" }),
      ).toBeVisible();
      await page.getByRole("button", { name: "Continue" }).click();
      await expect(
        page.getByRole("heading", { level: 1, name: "Choose how you'll post" }),
      ).toBeVisible();

      // Fail at once when the suggestion job fails; otherwise wait for at least 4 pillars.
      const failed = page
        .getByText("Couldn't suggest pillars")
        .waitFor({ state: "visible", timeout: 60_000 })
        .then(
          () => {
            throw new Error("the strategy_pillars job failed");
          },
          () => new Promise<never>(() => undefined),
        );
      const pillars = page.getByLabel("Pillar name");
      const ready = (async () => {
        await expect(page.getByText("Suggesting content pillars")).toBeHidden({ timeout: 60_000 });
        await expect.poll(() => pillars.count(), { timeout: 60_000 }).toBeGreaterThanOrEqual(4);
        await expect(pillars.first()).toHaveValue("Menu hero", { timeout: 60_000 });
      })();
      await Promise.race([ready, failed]);
      await page.getByRole("button", { name: "Continue" }).click();

      await test.step("FR-N4 one of three captions is picked, changed and kept", async () => {
        await expect(
          page.getByRole("heading", { level: 1, name: "Which sounds most like you?" }),
        ).toBeVisible();
        await page.getByRole("radio", { name: /^Playful/ }).click({ timeout: 60_000 });
        await page.getByLabel("Your version").fill("Our broth got up at 5am. Show up hungry.");
        await page.getByRole("button", { name: "Continue" }).click();
      });
      await expect(
        page.getByRole("heading", { level: 1, name: "Connect your accounts" }),
      ).toBeVisible();
      await test.step("FR-H8 the Accounts step lists Facebook to connect", async () => {
        const rows = page.locator('[data-toasts="top"]');
        await expect(rows.getByRole("button", { name: "Connect Facebook" })).toBeVisible();
        await expect(page.getByText("Not available yet")).toHaveCount(0);
      });
      await page.getByRole("button", { name: "Skip for now" }).click();
    });

    await test.step("AC4 the owner sends five photos through the link", async () => {
      await expect(
        page.getByRole("heading", { level: 1, name: "Ask for real photos" }),
      ).toBeVisible();
      await page.getByLabel("Send to").fill("owner@example.com");
      await page.getByRole("button", { name: "Send link" }).click();
      const popupPromise = page.waitForEvent("popup");
      await page.getByRole("link", { name: "Open link" }).click();
      const popup = await popupPromise;
      await expect(popup.getByRole("heading", { level: 1 })).toHaveText(
        "Send photos to Nori Kitchen",
      );
      await popup
        .locator('input[type="file"]')
        .setInputFiles(photos.map((f) => `public/mock/assets/${f}`));
      await expect(popup.getByText("Sent", { exact: true })).toHaveCount(5, { timeout: 30_000 });
      await popup.getByRole("button", { name: "Done" }).click();
      await expect(popup.getByRole("heading", { name: /has your photos/ })).toBeVisible();
      await popup.close();
      await page.getByRole("button", { name: "Continue" }).click();
    });

    await test.step("AC5 the first calendar is planned and opens", async () => {
      await expect(page.getByRole("heading", { level: 1, name: "Your first weeks" })).toBeVisible();
      await expect(page.getByText(/^\d+ posts planned\./)).toBeVisible({ timeout: 60_000 });
      await page.getByRole("link", { name: "Go to calendar" }).click();
      await expect(page).toHaveURL(/\/brands\/[^/]+\/calendar$/);
      await expect(page.getByRole("heading", { level: 1, name: "Calendar" })).toBeVisible();
      brandId = /\/brands\/([^/]+)\/calendar$/.exec(page.url())![1];
    });

    await test.step("AC4 owner photos are in the library", async () => {
      const assets = await getJson(page, `/v1/brands/${enc(brandId)}/assets`);
      const list = assets.items as { source: string }[];
      expect(list.filter((a) => a.source === "owner")).toHaveLength(5);
    });

    await test.step("AC5 Write posts writes every planned slot for review", async () => {
      const day = (n: number) => new Date(Date.now() + n * 86_400_000).toISOString().slice(0, 10);
      const calendar = await getJson(
        page,
        `/v1/brands/${enc(brandId)}/calendar?from=${day(-1)}&to=${day(40)}`,
      );
      const planned = (calendar.slots as unknown[]).length;
      expect(planned).toBeGreaterThan(1);
      // Automatic writing is off (AC2), so Write posts queues every planned slot.
      await page.getByRole("button", { name: "Write posts" }).click();
      await expect(page.getByText(`Writing ${planned} posts`, { exact: true })).toBeVisible({
        timeout: 30_000,
      });
      type Item = { id: string; starts_at: string; variants: Json[] };
      let items: Item[] = [];
      await expect
        .poll(
          async () => {
            const queue = await getJson(
              page,
              `/v1/brands/${enc(brandId)}/posts?status=needs_review&limit=100`,
            );
            items = queue.items as Item[];
            return items.length;
          },
          { timeout: 120_000, intervals: [1000] },
        )
        .toBe(planned);

      // The digest's order: the slot time, then the post id.
      const order = (a: Item, b: Item) =>
        a.starts_at.localeCompare(b.starts_at) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
      items.sort(order);
      const post = items.find((i) => i.variants[0]?.platform === "facebook");
      expect(post, "a facebook post in review").toBeDefined();
      expect(post!.variants).toHaveLength(1);
      expect(post!.variants[0].visual_source).toBe("owner");
      expect(
        (post!.variants[0].review_flags as { level: string }[]).filter((f) => f.level === "block"),
      ).toEqual([]);
      expect(
        items.slice(0, 10).some((i) => i.id === post!.id),
        "the facebook post is not among the digest's 10 cards",
      ).toBe(true);
    });

    await test.step("AC7 the facebook account is connected", async () => {
      const connect = await page.request.post(
        `${API}/v1/brands/${enc(brandId)}/social-accounts/connect`,
      );
      expect(connect.status()).toBe(200);
      const sync = await page.request.post(`${API}/v1/brands/${enc(brandId)}/social-accounts/sync`);
      expect(sync.status()).toBe(200);
      const body = (await sync.json()) as { items: { platform: string; status: string }[] };
      expect(body.items.find((i) => i.platform === "facebook")?.status).toBe("connected");
    });

    await test.step("AC6 approving by the emailed link", async () => {
      expect(ctl("digest-due", brandId)).toBe("1");
      let mail: Mail | undefined;
      await expect
        .poll(
          () => {
            const found = outbox().filter(
              (m) =>
                m.to.toLowerCase() === email.toLowerCase() &&
                /^\d+ posts? (is|are) ready for your OK$/.test(m.subject),
            );
            mail = found[0];
            return found.length;
          },
          { timeout: 60_000 },
        )
        .toBe(1);
      // Each card ends with its Where, Approve and Skip lines.
      const cards = mail!.text.split(/^Skip: \S+$/m);
      const card = cards.find((c) => /^Where: .*Facebook/m.test(c));
      expect(card, "no Facebook card in the digest").toBeDefined();
      const match = /^Approve: (\S*)\/a\/([0-9a-f]{32}\.a\.[A-Za-z0-9_-]+)$/m.exec(card!);
      expect(match, "an Approve link in the digest").not.toBeNull();
      expect(match![1]).toBe(`http://localhost:${port}`);
      await page.goto(`/a/${match![2]}`);
      await expect(page.getByRole("heading", { level: 1, name: "Post approved" })).toBeVisible();
      await expect(page.getByText(/You can undo this until/)).toBeVisible();

      // The 1 s tick moves an approved post to scheduled, where it stays until its slot.
      let items: { id: string; variants: { platform: string }[] }[] = [];
      await expect
        .poll(
          async () => {
            const url = `/v1/brands/${enc(brandId)}/posts?status=scheduled&limit=100`;
            items = (await getJson(page, url)).items;
            return items.length;
          },
          { timeout: 30_000 },
        )
        .toBe(1);
      expect(items[0].variants[0].platform).toBe("facebook");
      postId = items[0].id;
    });

    await test.step("AC7 published through the FakeAggregator", async () => {
      await expect
        .poll(() => ctl("publish-due", postId), { timeout: 30_000, intervals: [1000] })
        .toBe("1");
      await expect
        .poll(
          async () => {
            const post = await getJson(page, `/v1/posts/${enc(postId)}`);
            if (post.status === "failed" || post.status === "exported") {
              const why = await getJson(page, `/v1/posts/${enc(postId)}/attempts`);
              throw new Error(`post ${post.status}: ${why.failure_reason}`);
            }
            return post.status;
          },
          { timeout: 60_000 },
        )
        .toBe("published");
      const attempts = await getJson(page, `/v1/posts/${enc(postId)}/attempts`);
      const list = attempts.items as { status: string; platform: string; url: string }[];
      const done = list.filter((a) => a.status === "succeeded" && a.platform === "facebook");
      expect(done).toHaveLength(1);
      expect(done[0].url.startsWith("https://social.fake.invalid/facebook/")).toBe(true);
      attemptUrl = done[0].url;
    });

    await test.step("AC8 a person's click is logged and a bot's is not", async () => {
      const short = ctl("short-link", postId, "facebook");
      expect(short).toMatch(/\/l\/[A-Za-z0-9_-]{11}$/);
      const human = await page.request.get(short, {
        maxRedirects: 0,
        headers: { "User-Agent": MOBILE_UA, Referer: "https://l.instagram.com/" },
      });
      expect(human.status()).toBe(302);
      const target = new URL(human.headers()["location"]);
      expect(target.hostname).toBe("example.com");
      expect(target.searchParams.get("utm_source")).toBe("facebook");
      expect(target.searchParams.get("utm_medium")).toBe("social");
      expect(target.searchParams.get("utm_content")).toBe(postId);
      const bot = await page.request.get(short, {
        maxRedirects: 0,
        headers: { "User-Agent": "curl/8.4.0" },
      });
      expect(bot.status()).toBe(302);

      const clicks = await getJson(page, `/v1/posts/${enc(postId)}/clicks`);
      expect(clicks.total).toBe(1);
      const fb = (clicks.platforms as { platform: string; links: number; clicks: number }[]).find(
        (p) => p.platform === "facebook",
      );
      expect(fb).toMatchObject({ clicks: 1, links: 1 });
    });

    await test.step("AC9 the post page shows it all", async () => {
      await page.goto(`/posts/${postId}`);
      const title = page.getByRole("heading", { level: 1, name: /^Post for / });
      await expect(title).toBeVisible({ timeout: 30_000 });
      // The title-row Badge (036 req 7) sits next to the h1 in BrandTitle's row; scoped to that
      // row so the attempt row's "Published" Badge can't stand in for it.
      await expect(title.locator("xpath=..").getByText("Published", { exact: true })).toBeVisible();
      const live = page.locator(`a[href="${attemptUrl}"]`);
      await expect(live).toHaveCount(1);
      await expect(live).toHaveAccessibleName(/View on Facebook/);
      const results = page.getByRole("region", { name: "Results" });
      const label = results.getByText("Clicks", { exact: true });
      // Results waits on the attempts, then the metrics and clicks queries.
      await expect(label).toBeVisible({ timeout: 30_000 });
      await expect(label.locator("xpath=following-sibling::*[1]")).toHaveText("1");
    });
  });
});
