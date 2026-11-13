import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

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

async function waitForJob(page: Page, jobId: string, timeout: number): Promise<Json> {
  let job: Json = {};
  await expect
    .poll(
      async () => {
        job = await getJson(page, `/v1/jobs/${enc(jobId)}`);
        if (job.status === "dead" || job.status === "cancelled") {
          throw new Error(`job ${jobId} ${job.status}: ${JSON.stringify(job.error)}`);
        }
        return job.status;
      },
      { timeout, intervals: [500] },
    )
    .toBe("succeeded");
  // lesson 023: a succeeded job can still have skipped its work
  if (job.result?.outcome === "skipped") {
    throw new Error(`job ${jobId} skipped: ${JSON.stringify(job.result)}`);
  }
  return job;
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

      await expect(
        page.getByRole("heading", { level: 1, name: "Connect your accounts" }),
      ).toBeVisible();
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
      await expect(
        page.getByRole("heading", { level: 1, name: "Your first 4 weeks" }),
      ).toBeVisible();
      await expect(page.getByText(/^\d+ posts planned\./)).toBeVisible({ timeout: 60_000 });
      await page.getByRole("link", { name: "Go to calendar" }).click();
      await expect(page).toHaveURL(/\/brands\/[^/]+\/calendar$/);
      await expect(page.getByRole("heading", { level: 1, name: "Calendar" })).toBeVisible();
      brandId = /\/brands\/([^/]+)\/calendar$/.exec(page.url())![1];
    });

    await test.step("AC4 owner photos are in the library", async () => {
      const assets = await getJson(page, `/v1/brands/${enc(brandId)}/assets`);
      const list: { source: string }[] = Array.isArray(assets) ? assets : (assets.items as []);
      expect(list.filter((a) => a.source === "owner")).toHaveLength(5);
    });

    await test.step("AC5 a facebook slot becomes a post in review", async () => {
      const calendar = await getJson(page, `/v1/brands/${enc(brandId)}/calendar`);
      const slots: { id: string; platform: string; starts_at: string }[] = (
        Array.isArray(calendar) ? calendar : calendar.items
      )
        .filter((s: { platform: string }) => s.platform === "facebook")
        .sort((a: { starts_at: string }, b: { starts_at: string }) =>
          a.starts_at.localeCompare(b.starts_at),
        );
      expect(slots.length).toBeGreaterThan(0);
      const gen = await page.request.post(`${API}/v1/calendar-slots/${enc(slots[0].id)}/generate`);
      expect(gen.status()).toBe(202);
      const { job_id: jobId } = (await gen.json()) as { job_id: string };
      await waitForJob(page, jobId, 60_000);

      const queue = await getJson(page, `/v1/brands/${enc(brandId)}/posts?status=needs_review`);
      const items: { id: string }[] = Array.isArray(queue) ? queue : queue.items;
      expect(items).toHaveLength(1);
      postId = items[0].id;
      const post = await getJson(page, `/v1/posts/${enc(postId)}`);
      expect(post.variants).toHaveLength(1);
      expect(post.variants[0].platform).toBe("facebook");
      expect(post.variants[0].visual_source).toBe("owner");
      expect(
        (post.variants[0].review_flags as { level: string }[]).filter((f) => f.level === "block"),
      ).toEqual([]);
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
                m.subject === "1 post is ready for your OK",
            );
            mail = found[0];
            return found.length;
          },
          { timeout: 60_000 },
        )
        .toBe(1);
      const match = /(\S*)\/a\/([0-9a-f]{32}\.a\.[A-Za-z0-9_-]+)/.exec(mail!.text);
      expect(match, "an Approve link in the digest").not.toBeNull();
      expect(match![1]).toBe(`http://localhost:${port}`);
      await page.goto(`/a/${match![2]}`);
      await expect(page.getByRole("heading", { level: 1, name: "Post approved" })).toBeVisible();
      await expect(page.getByText(/You can undo this until/)).toBeVisible();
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
              throw new Error(`post ${post.status}: ${post.failure_reason}`);
            }
            return post.status;
          },
          { timeout: 60_000 },
        )
        .toBe("published");
      const attempts = await getJson(page, `/v1/posts/${enc(postId)}/attempts`);
      const list: { status: string; platform: string; url: string }[] = Array.isArray(attempts)
        ? attempts
        : attempts.items;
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
      await expect(page.getByRole("heading", { level: 1, name: /^Post for / })).toBeVisible({
        timeout: 30_000,
      });
      // The first "Published" is the title-row Badge (036 req 7); the attempt row's comes later.
      await expect(page.getByText("Published", { exact: true }).first()).toBeVisible();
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
