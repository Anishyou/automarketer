# AutoMarketer — Factory Prompt Document

> Build an **automatic marketing tool**: give it a website URL, it learns the brand, generates
> social posts and short videos, lets a human approve them, publishes them on a schedule,
> measures results and improves. This document is the single source of truth the
> `/factory` agents (spec-writer → test-writer → builder → reviewers → approver) read when
> they build it, job by job.

| | |
|---|---|
| Status | v2.0 — 2026-10-18 (release plan V0/V1/V2, photo-first, inbox approval, aggregator publishing) |
| Source analysed | `Anishyou/digital-marketing` @ `9105169` (FastAPI media backend) |
| Factory analysed | `C:\Users\goyal\Downloads\software-factory\software-factory` (skill + 8 agents + 3 hooks) |
| Target | New repo `automarketer` (monorepo), seeded by hand, then built by `/factory next` |

---

## 0. How to use this document with the software factory

1. **Seed the repo (Phase 0, §8.0).** The factory cannot touch CI, Dockerfiles, lockfiles or
   `.claude/` (they are `protectedPaths`), so the skeleton is committed before the first job. In
   an empty repo with this file at `docs/PRODUCT.md`, run the user-level skill **`/factory-seed`**:
   it builds §8.0 from §3/§9.1/§9.4, verifies `make lint typecheck test build` is green, commits,
   and then runs **`/factory-install`** to add the factory itself.
2. Copy this file to `docs/PRODUCT.md` in the new repo first. `CLAUDE.md` (§9.1) points agents at
   it; every backlog line cites the FR/NFR ids it implements so the spec-writer has the full context.
3. Paste §9.3 into `factory/backlog.md` **in that order**. Items are dependency-ordered; each is
   one job: small enough for one builder, large enough to be a shippable PR.
4. **Design comes first.** The first three backlog items are `[design]` jobs (§12). The factory's
   `designer` agent writes the UI/UX spec, the builder ships a clickable prototype on mock data,
   and the job stops in `needs-human`: you run `docker compose up web`, walk the design's
   acceptance list in the browser, then `/factory approve` or `/factory rework`. No other web job
   starts until the design PRs are merged and `docs/DESIGN.md` exists on `main`.
5. Run `/factory next` repeatedly (several sessions in parallel are fine for items in the same
   phase that don't share files). Merge PRs on GitHub, `/factory close <id>`.
6. When a job needs a migration or a dependency, the builder will write `STATUS: BLOCKED`; answer
   with `/factory allow <id> <path>`. §9.2 already unlocks `alembic/versions/` so migrations don't
   block; lockfiles stay protected on purpose (you add dependencies, see §9.4).

**What "much better" means here, in one paragraph:** the current repo is a single synchronous
FastAPI service that crawls a homepage, asks OpenAI for 1–3 restaurant images and captions,
stitches a silent slideshow, and writes JSON manifests to disk. AutoMarketer keeps that core idea
(website → brief → creatives) and turns it into a product: multi-tenant, persistent, asynchronous,
provider-agnostic, with a brand model, a content calendar, a human approval loop, real publishing
to social platforms, analytics that feed back into generation, and production-grade security,
observability and tests.

---

## 1. What exists today (analysis of `digital-marketing`)

### 1.1 What it does

| Endpoint | Behaviour |
|---|---|
| `POST /generate` | Optionally crawls `website_url` → builds a text brief (`services/brief.py`) → 1–3 fixed "angle" prompts → OpenAI `gpt-image-1` → captions via chat JSON mode → optional slideshow `reel.mp4` (moviepy) → `manifest.json` + `latest.json` under `MEDIA_DIR/<project>/<timestamp>/` |
| `POST /generate/ad` | Reads `latest.json`, asks the LLM for a Meta paid-campaign plan (audience, placements, budget, reach), rewrites the manifest |
| `POST /ad/regen` | Same as above, returns the full `CampaignPlan` |
| `POST /image/improve` | OpenAI image edit of an existing asset with optional mask, `_v<N>` versioning |
| `GET /assets/**`, `GET /health` | Static media, liveness |

Good ideas worth keeping: pluggable `ImageProvider` ABC, vertical detection with must/avoid/angle
guides (`brief.py`), request-id middleware with KV logs, versioned manifests, `_resolve_under_media`
path check, fallbacks that keep the API answering when the LLM fails, a test suite that mocks
OpenAI and asserts on files on disk.

### 1.2 Defects and gaps found (each becomes a requirement below)

| # | Where | Problem | Fixed by |
|---|---|---|---|
| D1 | `app/router.py:524` | `_require_token` is defined but never used → every endpoint is public even when `API_TOKEN` is set | FR-A1..A5, NFR-S1 |
| D2 | `app/main.py:334` | `allow_origins=["*"]` together with `allow_credentials=True` | NFR-S4 |
| D3 | `app/utils/io.py:529` | `_slugify` keeps `.`; `project_name=".."` resolves to the parent of `MEDIA_DIR` → writes outside the media root (path traversal). Folders are also created before input validation | NFR-S2, FR-C1 |
| D4 | `app/router.py:575` | Prompt hard-codes "Make food look irresistible" + food angles; `prepare_prompt_spec()` is never called; captions system prompt says "restaurant visuals" → vertical detection is dead code | FR-B6, FR-E1 |
| D5 | `app/services/campaign.py:1076` | On any LLM error the **example schema** (interests "Career development") is returned as a real plan with no error flag | FR-J1, NFR-R5 |
| D6 | `app/router.py:692` | `f"{None:,}"` raises `TypeError` → 500 when reach is `None` | FR-J1 |
| D7 | `app/router.py:659` | Missing manifest raises `FileNotFoundError` → 500 instead of 404 | NFR-R6 |
| D8 | `app/router.py:726` | `/ad/regen` writes to the un-slugified project name; `AdRegenRequest.prompt` is accepted and ignored | FR-J2 |
| D9 | `app/router.py:550` | Image + video generation runs inside the HTTP request (minutes), images sequential, no progress, no retry, no cancellation | FR-K1..K4, NFR-P2 |
| D10 | `app/services/video.py` | moviepy `TextClip` needs ImageMagick, which the Dockerfile doesn't install → captioned video fails in the container; fixed 2.5 s/frame, no audio, no subtitles, 9:16 only | FR-F1..F8 |
| D11 | `app/services/crawler.py` | No SSRF guard (fetches `localhost`, link-local, private ranges), no size/content-type limits, homepage only, ignores `og:*`, JSON-LD, logo, colours, social links | FR-B1..B5, NFR-S3 |
| D12 | `app/config.py:252` | Settings load at import and crash without the YAML; `.env example` keys are never read; `LOG_LEVEL` is read via `getattr` but not defined | NFR-O4, FR-L1 |
| D13 | `app/providers/*` | Only OpenAI is real; Stability/Gemini/Midjourney raise `NotImplementedError` → 500 | FR-E7, NFR-R7 |
| D14 | whole repo | No database, users, tenants, scheduling, publishing or analytics. "Automatic marketing" is one shot, not a loop | §2, §5 |
| D15 | `app/models.py:374` | `num_images` unbounded/negative; `improve_image` stem split on `_v` is fragile; only `*.png` siblings counted | FR-E3, FR-C4 |
| D16 | `tests/` | 11 tests; `conftest` reloads `app.main`; no crawler, campaign or manifest tests; nothing covers auth | NFR-T1..T4 |
| D17 | `Dockerfile` | Copies the whole repo (incl. `data/`, config) into the image, runs as root, no healthcheck | NFR-D1..D3 |
| D18 | `config.py` | `KEEP_TMP` unused; example `api_token: "token here"` invites a weak default | NFR-S1 |

---

## 2. Product vision and scope

### 2.1 One-liner
**AutoMarketer turns a website into a running social-media presence.** Paste a URL, approve what
it proposes, and it keeps posting on-brand images and short videos on a calendar, learning from
what performs.

### 2.2 Personas
- **Owner (SMB)** — restaurant, club, event venue, salon, e-commerce shop, local service. Wants
  posts to "just happen". Approves on their phone in 30 seconds.
- **Marketer / agency operator** — runs 5–50 brands in one account. Wants bulk generation,
  brand-level guardrails, review queues, exports and reporting.
- **Developer / integrator** — uses the API with an API key to plug AutoMarketer into another
  product (the current repo's audience).

### 2.3 The core loop (what v1 must do end to end)

```
URL ─► Crawl & understand ─► Brand Profile (editable) ─► Strategy & calendar
                                                           │
   Analytics ◄── Publish (scheduled) ◄── Approve/edit ◄── Generate posts + videos
       └──────────────── learnings feed the next calendar ──────────────┘
```

### 2.4 Product principles that decide scope
1. **Real photos beat AI images.** For venues, food and people, audiences spot AI. The product
   makes it trivial for the owner to send real photos from their phone; AI generation is the
   fallback, and it is labelled.
2. **Approve where the owner already is.** The weekly email (later WhatsApp) with one-tap
   approve *is* the product for an SMB owner. The web app is for setup and operators.
3. **Don't build what's commoditised.** Publishing plumbing and platform app reviews are bought
   from an aggregator API in V0/V1; native integrations come when volume pays for them.
4. **Measure outcomes, not likes.** Every link is tracked; the dashboard leads with clicks and
   actions, not impressions.
5. **Ship a vertical slice first.** V0 is one real brand posting weekly, end to end, before any
   agency or scale feature.

### 2.5 Release plan

| Release | Theme | Exit criterion |
|---|---|---|
| **V0** | *One real brand posting weekly.* URL → profile → owner photos by phone → 4-week calendar → image posts + simple slideshow → approve in web or by email one-tap → publish via aggregator to Instagram, Facebook Page and Google Business Profile (or export ZIP) → clicks and basic metrics visible. One text provider, one image provider, owner + editor roles. | A real brand (yours or a friend's) runs 4 consecutive weeks with no manual intervention beyond approvals; E2E test green; no P1 bugs for 2 weeks. |
| **V1** | *Agencies, quality, insight.* Multi-brand workspaces with roles, API keys, audit; Instagram voice import and voice calibration; carousels, variants, regenerate-with-feedback; video templates and preview; LinkedIn via aggregator; WhatsApp approval; holiday/weather-aware calendar; autopilot; analytics dashboard, learnings; quotas and budgets; webhooks; client review links; second providers; hardening sweeps. | An agency runs ≥ 5 brands; cost per published post known; security and tenant-isolation sweeps green; p95 targets met. |
| **V2** | *Scale and depth.* Native Meta/LinkedIn/TikTok/X publishers; voice-over, music, subtitles; AI video providers; A/B; conversion tracking; paid planner grounded in real data + Meta Ads push; billing; white-label; multi-language; comment-reply suggestions. | Decided per feature from V1 usage data. |

Out of scope everywhere for now: mobile native apps, influencer tools, full community inbox.

---

## 3. Architecture and stack (binding for all agents)

The spec-writer must not re-open these decisions; the approver escalates a PR that changes them.

| Concern | Decision | Why |
|---|---|---|
| Repo | Monorepo: `apps/api` (Python), `apps/web` (TypeScript), `infra/`, `docs/`, `factory/` | One PR can ship an API + UI slice; one validation command set |
| API | **Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0 (async, asyncpg), Alembic, pydantic-settings** | Continuity with the existing code and tests; agents already know it |
| Database | **PostgreSQL 16** | Relational domain, JSONB for provider payloads, `SKIP LOCKED` queue |
| Background jobs | **Postgres-backed queue** (`jobs` table, `FOR UPDATE SKIP LOCKED`), worker = `python -m app.worker` from the same package | One fewer service; enqueue is transactional with domain writes. Upgrade path to Redis/arq is isolated behind `JobQueue` |
| Scheduling | Worker tick every 30 s picks posts with status `scheduled` and `publish_at <= now()`; cron-like jobs (metrics pull, cleanup) live in a `schedules` table | No external scheduler |
| Object storage | `Storage` interface: `LocalDiskStorage` (dev/tests) and `S3Storage` (prod, any S3-compatible) | Current code hard-codes local paths and serves them with `StaticFiles` |
| LLM / media providers | Interfaces `TextProvider`, `ImageProvider`, `VideoProvider`, `TTSProvider`, `Publisher`, each with a `Fake*` used by tests. First implementations: OpenAI (text, image, TTS), Anthropic (text), Stability (image), ffmpeg (video). Selection per workspace with global defaults | D13; no network in tests (NFR-T2) |
| Video rendering | **ffmpeg** via subprocess (`imageio-ffmpeg` binary) + Pillow for text/overlays. No moviepy, no ImageMagick | D10 |
| Web app | **Next.js 15 (App Router), TypeScript strict, Tailwind, shadcn/ui, TanStack Query**; talks to the API with an httpOnly session cookie | Standard; the factory's UX/UI reviewers can drive it with `agent-browser` |
| Auth | Email + password (argon2) with server-side sessions in Postgres for the web app; API keys (`am_live_…`, hashed) for integrators; aggregator profile keys and (V2) native OAuth tokens encrypted at rest (AES-GCM, key from env) | D1 |
| Publishing | **V0/V1: an aggregator API** (Ayrshare-compatible; alternatives: Late, self-hosted Postiz) behind the `Publisher` interface — one integration, IG/FB/GBP/LinkedIn, no platform app review. **V2: native** Meta Graph / LinkedIn / TikTok / X publishers behind the same interface | Platform app reviews are the #1 schedule risk; the interface keeps the swap cheap |
| Approval channel | Email first (signed one-tap links), WhatsApp in V1 behind a `Messenger` interface | Owners approve from the inbox, not a dashboard |
| Link tracking | Short links on `APP_LINK_DOMAIN` with UTM params, click log with bot filtering | Outcomes, not vanity metrics |
| Tooling | Python: **uv** (`uv.lock`), **ruff** (lint+format), **mypy --strict**, **pytest** (+asyncio, +cov). Web: **pnpm**, **eslint**, **tsc**, **vitest**, **playwright**. Root `Makefile` targets `lint`, `typecheck`, `test`, `build`, `dev` | Exactly the four factory validation commands |
| Observability | JSON logs (request_id, job_id, workspace_id), OpenTelemetry traces, Prometheus `/metrics`, Sentry hook | NFR-O* |
| Deploy | One Docker image per app, `docker compose` for dev (api, worker, web, postgres, minio), GitHub Actions CI = the same `make` targets | NFR-D* |

### 3.1 API package layout (`apps/api/app/`)

```
api/            routers only: parse → call service → shape response (v1 prefix)
core/           settings, security (sessions, api keys, crypto), errors, logging, otel
db/             engine, session, base models, alembic env
domain/         SQLAlchemy models + Pydantic schemas per aggregate
services/       use-cases: brand_intake, strategy, post_generation, video, approval, publishing, analytics, campaign
providers/      text/, image/, video/, tts/, publishers/, storage/  (interface + impls + fakes)
workers/        queue, job handlers, scheduler tick
tests/          unit/, integration/ (Postgres via testcontainers or compose), e2e via httpx
```

Rules: routers never import providers; services never import FastAPI; every provider call goes
through a `ProviderRegistry` that records cost and latency (FR-L2); every long operation is a
job (FR-K1).

---

## 4. Domain model

```
Workspace 1─* Membership *─1 User
Workspace 1─* ApiKey
Workspace 1─* Brand ──1 BrandProfile (versioned)
Brand 1─* Asset (image/video/logo/font; source: crawled|uploaded|generated; versions)
Brand 1─* SocialAccount (platform, external id, encrypted tokens, scopes, expiry, status)
Brand 1─* Strategy (pillars, cadence, platforms, objective, tone, language) 1─* CalendarSlot
CalendarSlot 1─1 Post (status: draft|generating|needs_review|approved|rejected|scheduled|publishing|published|exported|failed|skipped)
  publishing: approved→scheduled (tick; a LinkedIn post of a brand that has not connected LinkedIn is
  exported, and becomes due 10 min after that, or at its slot if sooner, so the approval can still be undone); scheduled→publishing (claim);
  publishing→scheduled (retry or recovery) only when nothing can be live (no attempt succeeded or in
  doubt), else it stays publishing under a new publish job; publishing→published|exported|failed.
  Publish-now (`POST /v1/posts/{post_id}/publish-now`) starts a new round for a failed or scheduled
  post: scheduled and due now, or publishing under a new job when it is or may be live; an unknown
  outcome needs `confirm_unknown`. Published and exported stay final. Metrics are pulled
  for every variant that went live on a platform (a succeeded attempt with a remote id and no
  export), whatever the post's final status.
Post 1─* PostVariant (platform-specific copy + media + hashtags)  1─* Asset
Post 1─* ReviewEvent (approve/reject/edit/undo/regenerated/skip, actor, feedback, channel app|email)
Post 1─* ApprovalLink (one per post per recipient per approval email; signed Approve/Skip tokens, single use)
Post 1─* PublishAttempt (platform, idempotency key, remote post id, error)
Post 1─* MetricSnapshot (impressions, reach, likes, comments, shares, saves, clicks, fetched_at)
Brand 1─* CampaignPlan (paid; objective, audience, budget, placements, reach)
Workspace 1─* Job (type, payload, status, attempts, run_after, locked_by, result, error)
Workspace 1─* UsageRecord (provider, model, units, cost_usd, job_id)
Workspace 1─* AuditLog
```

All ids are UUIDv7. All tables carry `workspace_id`; every query goes through a repository that
filters by the caller's workspace (NFR-S5).

---

## 5. Functional requirements

Format: **FR-<Epic><n>** — requirement. *Acceptance:* how an agent proves it.

### Epic A — Accounts, workspaces, access
- **FR-A1** A visitor can sign up with email + password; passwords are hashed with argon2id; a
  workspace is created and the user becomes its `owner`. *Acceptance:* `POST /v1/auth/signup`
  returns 201 and sets an httpOnly, `SameSite=Lax`, `Secure` session cookie; the password hash
  starts with `$argon2id$`.
- **FR-A2** Login / logout / current-user endpoints; sessions are rows with expiry and can be
  revoked; 5 failed logins per email per 15 min → 429. *Acceptance:* integration tests for each.
- **FR-A3** Roles `owner`, `admin`, `editor`, `viewer` per workspace; a permission matrix in
  `core/permissions.py` is the single source of truth and is enforced by a dependency on every
  router. *Acceptance:* a `viewer` gets 403 on every mutating route (parametrised test).
- **FR-A4** API keys: create (shown once), list (prefix + last-used), revoke. Keys authenticate
  via `Authorization: Bearer am_live_…` and carry a role. *Acceptance:* key is stored hashed
  (SHA-256) and never logged.
- **FR-A5** Invite members by email with a signed, expiring link; accept creates/links the user.
- **FR-A6** Audit log for security-relevant actions (login, key create/revoke, role change,
  social account connect/disconnect, publish). *Acceptance:* `GET /v1/audit` paginated,
  `viewer` cannot read it.

### Epic B — Brand intake (website → Brand Profile)
- **FR-B1** `POST /v1/brands` with a URL starts a **crawl job** and returns 202 + job id. The
  crawler fetches up to `N` pages (default 15) of the same registrable domain, breadth-first from
  the homepage, following sitemap.xml when present, respecting `robots.txt`, ≤ 2 MB per page,
  HTML only, 10 s timeout, custom UA `AutoMarketerBot/1.0 (+url)`. *Acceptance:* fixture site in
  tests; page count, robots and size limits each have a test.
- **FR-B2** **SSRF guard:** before every fetch (and after every redirect) the resolved IP must be
  public (reject loopback, private, link-local, multicast, cloud metadata `169.254.169.254`, IPv6
  equivalents) and the scheme must be http(s). *Acceptance:* table-driven tests for each range.
- **FR-B3** Extraction per page: title, meta description, `og:*`, `twitter:*`, JSON-LD
  (`Organization`, `LocalBusiness`, `Product`, `Event`, `Restaurant`…), headings, main text
  (readability), images with alt and size, logo candidates (`<link rel=icon>`, `og:image`,
  `img[alt*=logo]`), dominant colours (from logo + hero image), social profile links, phone,
  address, opening hours, languages (`<html lang>`), menus/products/prices when present.
- **FR-B4** An LLM step turns the extraction into a **BrandProfile** (structured JSON, schema in
  `domain/brand.py`): name, tagline, one-paragraph description, industry + sub-vertical (open
  taxonomy, with the four current verticals as seeds), products/services with short blurbs, USPs,
  target audiences (2–4 personas), tone of voice (adjectives + do/don't), brand colours (hex),
  fonts if detectable, locations, languages, current offers/events, hashtags already in use,
  competitors mentioned. Every field carries a `confidence` and `evidence` (page URL + snippet).
  *Acceptance:* the LLM is called through `TextProvider.structured()` with the JSON schema;
  `FakeTextProvider` returns a canned profile; invalid LLM output is retried once then fails the
  job with a readable error (no silent fallback — D5).
- **FR-B5** The profile is **versioned** and **editable** in the UI and API (`PATCH` creates a new
  version; the previous one stays). Re-crawl creates a draft version the user can diff and accept.
- **FR-B6** Downstream generation reads **only** the BrandProfile (never raw crawl text), so the
  user's edits always win. Vertical guides (must/avoid/angles, from today's `brief.py`) live in a
  data file `services/strategy/verticals.yaml` and are selected by the profile's vertical. (D4)
- **FR-B7** A brand can also be created **without a website** from a form (name, description,
  industry, uploads); intake then skips the crawl.
- **FR-B8** Crawl results (pages, extraction) are kept 30 days for debugging, then purged (NFR-S8).

### Epic C — Asset library
- **FR-C1** Upload images/videos/logos/fonts (multipart, ≤ 25 MB image, ≤ 500 MB video); MIME is
  sniffed from bytes, not the extension; images are re-encoded through Pillow (strips EXIF and
  malicious payloads); file names are never used for storage paths — storage keys are
  `ws/<workspace_id>/brand/<brand_id>/asset/<asset_id>.<ext>`. (D3)
- **FR-C2** Crawled images the user keeps become assets (source `crawled`, with origin URL and a
  "rights confirmed" checkbox the UI requires before use in a post).
- **FR-C3** Assets have tags, alt text (auto-generated via vision LLM, editable), dimensions,
  dominant colours, and a derived set (thumbnail, 1:1, 4:5, 9:16, 16:9 crops with smart focal
  point).
- **FR-C4** Asset **versions**: "improve with instruction" (today's `/image/improve`) and crops
  create a new version linked to the parent; deletion is soft with 30-day restore. (D15)
- **FR-C5** Signed, expiring download URLs (`GET /v1/assets/{id}/url`); no public static mount of
  the storage root. Thumbnails may be served through a CDN-cacheable route with a per-asset token.

### Epic D — Strategy and calendar
- **FR-D1** For a brand the user picks: objective (awareness/traffic/engagement/conversions/
  leads/sales — today's enum), platforms (IG, FB, LinkedIn; later TikTok/X), cadence per platform
  (posts/week, preferred days/times or "let AutoMarketer decide"), language(s), content mix
  (image/carousel/video %), and campaign dates. Defaults are proposed from the BrandProfile.
- **FR-D2** The strategy service produces **content pillars** (4–6, e.g. "Behind the scenes",
  "Menu hero", "Offers", "Events", "Social proof") with example angles, from the profile +
  vertical guide, via `TextProvider.structured()`. Editable.
- **FR-D3** **Calendar generation:** given strategy + horizon (default 4 weeks) create
  `CalendarSlot`s, each with platform, datetime (timezone of the brand), pillar, format, a one-line
  idea and a "why now" (season, event, offer from profile). Slots avoid duplicate pillars on
  consecutive days and respect platform best-practice windows. *Acceptance:* deterministic with
  `FakeTextProvider`; no two slots within 2 h on the same platform.
- **FR-D4** Calendar UI: month/week view, drag to move, add/remove slot, regenerate a slot's idea,
  "generate all" button (enqueues one generation job per slot, FR-E).
- **FR-D5** Rolling horizon: a weekly job tops the calendar up so there are always ≥ 2 weeks of
  slots ahead for brands with `autopilot=true`.

- **FR-D6** **Local awareness.** Calendar generation receives a `context` block: public holidays
  for the brand's country/region (`holidays` library), seasons, the profile's events and offers,
  and (V1) a weather outlook; each slot's "why now" cites the item it used. *Acceptance:* a slot
  lands on a national holiday in the fixture brand's country with a matching idea.

### Epic N — Real photos and the brand's own voice
- **FR-N1** **Photo request link (V0).** An operator or the owner creates a request (signed token,
  7-day expiry, optional 4-digit PIN) delivered by email (V1: WhatsApp). It opens a public,
  phone-first page: a shot list derived from the vertical ("3 dishes, the room, your team, the
  entrance"), multi-select from the camera roll, ≤ 30 files per request, progress per file,
  auto-orient, EXIF stripped, each file becomes an `Asset` with `source=owner` and rights
  implied. Expired or used-up links return 410 with a friendly page. *Acceptance:* Playwright at
  375 px uploads 5 fixtures; assets appear in the library; expired token → 410.
- **FR-N2** **Real photos first (V0).** The visual plan (FR-E2) chooses owner photos first, then
  crawled photos with rights confirmed, then AI generation. Workspace setting
  `ai_images: allowed | fallback_only | never` (default `fallback_only`). AI-generated media
  carries an "AI image" badge in the review UI and an `ai_generated` flag that publishers use
  for platform labels (FR-E9).
- **FR-N3** **Instagram voice import (V1).** After connecting an account, import the last 50 posts
  (caption, media, date, metrics when available) into a `VoiceProfile`: tone adjectives, emoji
  habits, hashtag sets, typical length, best-performing pillars, examples. Merged into the
  BrandProfile with evidence; re-runnable; the user can exclude posts.
- **FR-N4** **Voice calibration (V1).** During onboarding show three captions for the same idea in
  different tones; the user picks and optionally edits one; the result is stored as few-shot
  examples used by FR-E1.

### Epic E — Post generation
- **FR-E1** `generate_post(slot)` job produces a `Post` with one `PostVariant` per platform:
  primary text (platform length limits enforced: IG 2 200, FB 63 206, LinkedIn 3 000, X 280),
  hook first line, CTA aligned with objective, hashtags (3–5 on Instagram, 5–15 on Facebook and
  LinkedIn, none on Google Business Profile; mixes brand/niche/broad), alt text,
  first-comment text (IG), link (where the platform supports it), and language per strategy. Prompting uses BrandProfile + pillar + idea + vertical guide + recent
  learnings (FR-I5). (D4)
- **FR-E2** Visual plan per variant: choose between (a) an existing brand asset (preferred when the
  pillar is "real product/venue"), (b) a generated image, (c) a carousel of 3–5, (d) a video
  (FR-F). The plan is explicit in the post (`visual_source`) so reviewers see why.
- **FR-E3** Image generation: prompt built from a `PromptSpec` (subject, style from brand tone,
  colours, must/avoid list, negative prompt, aspect ratio, text-free unless overlay requested),
  `n` ≤ 4 per call, calls run **concurrently** with a per-workspace concurrency limit; results are
  stored as assets with `prompt_used`, provider, model, seed. (D9, D15)
- **FR-E4** Overlay/branding step (Pillow): optional headline + logo + brand colour bar per a
  small set of templates; safe zones per platform (IG story/reel UI margins).
- **FR-E5** **Brand-safety & quality gate** before `needs_review`: text checked for banned words
  (workspace list), competitor names, unsupported claims flagged by the LLM ("best in town"
  without evidence → warning), hashtag count/limits, link validity (HEAD 200), image checked with
  the provider's moderation and for text artefacts; failures set `review_flags` instead of
  blocking.
- **FR-E6** Variants: "make 3 alternatives" for caption or image; reviewer picks one; the losing
  ones are kept for A/B (FR-I4).
- **FR-E7** Provider routing: per workspace `text_provider`, `image_provider` with model names;
  unknown/unsupported provider → 422 with the list of supported ones (never 500). (D13)
- **FR-E8** Regenerate with feedback: `POST /v1/posts/{id}/regenerate` with free-text feedback;
  the feedback is appended to the prompt and recorded as a `ReviewEvent`.
- **FR-E9** **Vertical and platform compliance rules (V0).** `services/compliance/rules.yaml`:
  per vertical × platform, forbidden claims, required wording (alcohol/nightlife age wording,
  health and financial disclaimers), banned content for the platform, and whether AI-generated
  media must be labelled. Each rule is `block` or `warn`; the safety gate (FR-E5) applies them
  and the flags name the rule. *Acceptance:* a nightlife fixture post without the age wording is
  flagged `block:alcohol_age_wording`.

### Epic F — Video generation
- **FR-F1** `VideoProvider` interface: `render(spec) -> Asset`. First implementation
  `FfmpegSlideshowProvider` (no moviepy/ImageMagick — D10): N images → 9:16, 1:1 or 16:9, per-
  image duration 1.5–4 s, Ken Burns (zoompan), crossfade, H.264 + AAC, ≤ 60 s, 30 fps,
  `-movflags +faststart`. *Acceptance:* ffprobe on the output asserts codec, size, duration.
- **FR-F2** Text layers: title card, per-scene captions, end card with CTA/logo/handle; rendered
  with Pillow to PNG overlays (brand fonts if uploaded, else bundled open font), burned in.
- **FR-F3** Script generation: the LLM writes a 5–8 scene script (scene text ≤ 12 words, on-screen
  caption, voice-over line, suggested asset/prompt) from the post idea and BrandProfile.
- **FR-F4** Voice-over via `TTSProvider` (OpenAI TTS first; `FakeTTS` emits silence of the right
  length); timing of scenes follows the audio; a `voice` is chosen per brand.
- **FR-F5** Subtitles: SRT generated from the script timings, burned in (toggle) and attached as
  a file for platforms that accept it.
- **FR-F6** Music: bundled royalty-free tracks (with licence files in repo) + user upload; ducking
  under voice-over (`sidechaincompress`), loudness normalised to −14 LUFS.
- **FR-F7** Templates: `templates/*.yaml` describing layout, fonts, animation; v1 ships 3
  (Clean, Bold, Story). A preview frame (PNG) is generated for the review UI before the full render.
- **FR-F8** Render jobs are cancellable, report progress (`0–100`) from ffmpeg `-progress`, time
  out at 10 min and clean up temp dirs even on failure.
- **FR-F9** (later) `AiVideoProvider` for text/image-to-video APIs behind the same interface,
  gated by a feature flag and a per-workspace cost cap.

### Epic G — Review and approval
- **FR-G1** Review queue per workspace/brand: list of `needs_review` posts with platform previews
  (pixel-accurate mock of the IG/FB/LinkedIn post), flags from FR-E5, and keyboard shortcuts
  (A approve, R reject, E edit).
- **FR-G2** Inline edit of text, hashtags, first comment, schedule time, asset swap (from library
  or regenerate); every edit is a `ReviewEvent` with a diff.
- **FR-G3** Reject with reason (chips + free text). Reasons are structured (`off_brand`,
  `wrong_facts`, `bad_image`, `tone`, `other`) and feed learnings (FR-I5).
- **FR-G4** Bulk approve for operators; `autopilot` setting that auto-approves posts with no
  flags after a 24 h "silent approval" window, with email notice (off by default; turning it on
  is audited).
- **FR-G5** Shareable **client review link** (signed, expiring, comment + approve only) for
  agencies.
- **FR-G6** Notifications: email digest ("8 posts need review"), and (V1) an optional webhook
  (`post.needs_review`, `post.published`, `post.failed`) signed with HMAC.
- **FR-G7** **Inbox approval (V0 email, V1 WhatsApp).** The digest shows each post as it will
  appear (image, caption, platform, date) with **Approve** and **Skip** one-tap links: HMAC-signed,
  single-use, 7-day expiry, bound to the post's version — if the post changed after sending, the
  link shows the new version and asks again. "Approve all" lands on a confirmation page. Taps are
  `ReviewEvent`s with `channel=email`. Cadence per brand: daily or weekly, with a quiet-hours
  window. WhatsApp uses the same tokens behind a `Messenger` interface (Fake + one provider).
  *Acceptance:* a used link returns "already approved"; a stale link shows the diff.

### Epic H — Scheduling and publishing
- **FR-H8** **Aggregator publishing (V0).** `AggregatorPublisher` implements `Publisher` against an
  Ayrshare-compatible API: one aggregator profile per brand (key stored encrypted), the
  aggregator's hosted "connect accounts" flow embedded in settings, post with media URLs and
  schedule time, delete, fetch analytics. Platforms in V0: Instagram, Facebook Page, Google
  Business Profile; V1 adds LinkedIn. Contract tests run against recorded fixtures; a
  `FakeAggregator` HTTP server is used in tests. The aggregator's per-platform validation errors
  are mapped to `Publisher.validate` results so the review UI shows them before scheduling.
- **FR-H1** **(V2)** Native OAuth: Meta (Facebook Page + Instagram Business via Graph API),
  LinkedIn (Page), later TikTok and X. Store tokens encrypted (AES-256-GCM, key from
  `TOKEN_ENCRYPTION_KEY`), refresh before expiry, show status (`connected`, `expiring`, `revoked`)
  and required scopes. Same `Publisher` interface, so a brand can be moved off the aggregator.
- **FR-H2** `Publisher` interface per platform: `validate(variant)` (media size/ratio/duration/
  text limits), `publish(variant, idempotency_key) -> remote_id`, `fetch_metrics(remote_id)`.
  Implementations: `MetaPublisher` (IG image/carousel/reel via container flow, FB Page photo/
  video), `LinkedInPublisher`; `FakePublisher` for tests; `ExportPublisher` that produces a ZIP
  (media + captions) and marks the post `exported` for unsupported platforms.
- **FR-H3** Approving a post schedules it (slot time, or "ASAP"); the worker tick publishes due
  posts; **exactly-once semantics** via a unique `(post_variant_id, attempt_no)` idempotency key
  passed to the platform where supported and a `publishing` lock state so two workers never
  double-post. *Acceptance:* a test runs two workers against one due post and asserts one
  `PublishAttempt` succeeded.
- **FR-H4** Retries with exponential backoff (1 m, 5 m, 30 m) for transient errors; permanent
  errors (token revoked, policy violation) mark the post `failed` with a human-readable reason and
  notify (FR-G6). Platform rate limits are respected with a per-account token bucket.
- **FR-H5** Media is uploaded from storage (presigned URL for Meta's URL-based flow; direct
  upload for LinkedIn). Transcode to platform specs on demand (ffmpeg).
- **FR-H6** Post page shows the live link, publish time, and attempt history. Unpublish/delete on
  the platform when the API allows, otherwise instructions.
- **FR-H7** Timezones: all times stored UTC, displayed and scheduled in the brand's timezone,
  DST-safe (tests around a DST boundary).

### Epic I — Analytics and learning
- **FR-I1** Metrics pull job: 1 h, 24 h, 72 h and 7 d after publish, then weekly for 90 days;
  stored as `MetricSnapshot`s; platform insights APIs via the `Publisher`.
- **FR-I2** Dashboard per brand: posts published, reach, engagement rate, follower delta (where
  available), best pillar / format / time-of-day, with date range and platform filters.
- **FR-I3** Per-post performance on the post page; "top 10 posts" view with their prompts.
- **FR-I4** A/B: when variants exist, record which was published; show variant performance.
- **FR-I5** **Learnings:** a weekly job summarises what worked (pillars, hooks, formats, times)
  and what was rejected and why (FR-G3) into a `BrandLearnings` text block (≤ 1 500 chars)
  injected into generation prompts (FR-E1) and calendar generation (FR-D3). Users can read, edit
  and pin learnings.
- **FR-I6** Export CSV of posts + metrics.
- **FR-I7** **Outcomes tracking (V0 clicks, V2 conversions).** Every URL in a post is rewritten to
  a short link on `APP_LINK_DOMAIN` (`/l/<code>`) carrying UTM parameters
  (`utm_source=<platform>&utm_medium=social&utm_campaign=<brand-slug>-<yyyymm>&utm_content=<post-id>`);
  clicks are logged with coarse user-agent class and referrer, bots filtered by UA list and burst
  heuristics; the post page and overview show clicks per post and per platform. V2: a conversion
  pixel/webhook ("reservation made", "order placed") attributes outcomes to posts. *Acceptance:*
  a redirect test logs one click, a `curl` with a known bot UA logs none.

### Epic J — Paid campaign planner (V2; grounded in real data)
- **FR-J1** `POST /v1/brands/{id}/campaign-plans` generates a structured paid-social plan
  (objective, platforms, placements, audience, budget split, reach estimate, notes) from
  BrandProfile + strategy. LLM failures return 502 with `error.code=provider_error`; no example
  data is ever returned as a plan (D5); numeric fields are optional and rendered safely (D6).
- **FR-J2** Plans are versioned per brand; "regenerate with tweak" takes the tweak into the prompt
  (D8) and links to the previous version.
- **FR-J3** (later) Push a plan to Meta Ads as a paused campaign.

### Epic K — Jobs platform
- **FR-K1** `JobQueue` (Postgres): `enqueue(type, payload, run_after, dedupe_key)`, worker loop
  with `SKIP LOCKED`, visibility timeout, max attempts, exponential backoff, dead-letter state,
  heartbeat, graceful shutdown (finish current job on SIGTERM). Every long operation in Epics
  B–I is a job type.
- **FR-K2** `GET /v1/jobs/{id}` returns status, progress, result or error (workspace-scoped);
  the UI polls or uses SSE `GET /v1/jobs/{id}/events`.
- **FR-K3** Cancellation: `POST /v1/jobs/{id}/cancel` sets a flag the handler checks between
  steps; ffmpeg/provider calls are killed.
- **FR-K4** Admin view of the queue (counts by type/status, oldest pending, failed with error) at
  `/v1/admin/jobs` (owner only) and as Prometheus gauges.

### Epic L — Settings, usage and limits
- **FR-L1** All configuration via environment variables (pydantic-settings), validated at startup
  with a clear error listing what's missing; `.env.example` is complete and documented; no YAML
  config file (D12).
- **FR-L2** Every provider call records a `UsageRecord` (provider, model, input/output tokens or
  images/seconds, computed `cost_usd` from a price table in `providers/pricing.py`).
- **FR-L3** Workspace quotas: monthly budget (USD) and hard caps (posts/day, renders/day); a job
  that would exceed them fails fast with `quota_exceeded` and the UI shows usage bars.
- **FR-L4** Workspace settings: default providers/models, banned words, approval mode, timezone,
  notification emails, webhook URL + secret.
- **FR-L5** Data: export workspace (JSON + media manifest) and delete workspace (hard delete after
  7-day grace), satisfying GDPR requests.
- **FR-L6** **Cost per post (V1).** `UsageRecord`s link to the post they served; the post page
  shows its total cost; the brand overview shows cost per published post and cost per click.

### Epic M — Web app (cross-cutting)
- **FR-M1** Pages: auth, onboarding wizard (URL → crawl progress → profile confirm → strategy →
  connect accounts → first calendar), brand list, brand profile editor, assets, calendar, review
  queue, post detail, analytics, settings (workspace, members, API keys, social accounts, usage).
- **FR-M2** Every list is paginated and filterable; every long action shows job progress; every
  error state is actionable (what happened, what to do).
- **FR-M3** Responsive (phone first for the review queue), WCAG 2.1 AA, keyboard-navigable,
  dark/light.
- **FR-M4** API client generated from the OpenAPI schema (`pnpm gen:api`); CI fails on drift.
- **FR-M5** Every screen is built from the approved design system (`docs/DESIGN.md`, §12) and
  its prototype; a web job that introduces a new token, colour or one-off component is a
  `CHANGES` from the UI reviewer.
- **FR-M6** The clickable prototype stays alive at `/prototype/*` on mock data (`apps/web/mocks`)
  for the life of the project, so design changes can be previewed without the API.

---

## 6. Non-functional requirements

### Security
- **NFR-S1** Every route except `/health`, `/ready`, auth and public review links requires a
  session or API key; this is a router-level dependency, not per-handler (D1). A test enumerates
  the OpenAPI routes and asserts each is protected or on the allow-list.
- **NFR-S2** No user-controlled string ever becomes a file-system path or storage key (D3).
  Storage keys are derived from ids only; a test asserts `..`, `/`, `\`, NUL in names are harmless.
- **NFR-S3** Outbound HTTP (crawler, link checks, media fetch) goes through one `SafeHttpClient`
  that enforces the SSRF rules of FR-B2, redirects ≤ 5, timeouts, size caps, and a per-host rate.
- **NFR-S4** CORS: explicit origin allow-list from settings; credentials only with explicit
  origins (D2). Security headers (HSTS, `X-Content-Type-Options`, CSP for the web app, frame-deny).
- **NFR-S5** Tenant isolation enforced in the repository layer; an integration test proves
  workspace A cannot read/modify any workspace B object by id (every aggregate).
- **NFR-S6** Secrets only from env; OAuth tokens and webhook secrets encrypted at rest; API keys
  and passwords hashed; secrets never in logs (log formatter redacts known keys), never in error
  responses, never in LLM prompts.
- **NFR-S7** Rate limiting: per IP on auth routes, per API key on all routes (token bucket in
  Postgres or in-process with a shared store when scaled), 429 with `Retry-After`.
- **NFR-S8** Retention: crawl raw data 30 d, job rows 30 d, soft-deleted assets 30 d, expired
  rate-limit counters 7 d, audit log 1 y; a daily cleanup job enforces it; job cleanup deletes only
  finished jobs, never queued or running ones.
- **NFR-S9** Dependency scanning (`pip-audit`, `pnpm audit`) and secret scanning in CI; a
  `SECURITY.md`. Uploaded files are never executed or served with their original name/MIME.
- **NFR-S10** Content moderation hook before image generation and before publishing (provider
  moderation endpoint); platform policy checks per `Publisher.validate`.

### Reliability
- **NFR-R1** Jobs are idempotent: re-running a job after a crash produces no duplicate posts,
  assets or publishes (dedupe keys, idempotency keys, upserts).
- **NFR-R2** At-least-once job execution with at-most-once external side effects for publishing
  (FR-H3).
- **NFR-R3** Graceful shutdown for API and worker; in-flight jobs are released back to the queue
  after the visibility timeout.
- **NFR-R4** Provider failover: if the configured image/text provider fails with a 5xx/429 after
  retries, and a fallback provider is configured, use it and record it; otherwise fail the job
  with a clear error. No silent degraded output (D5).
- **NFR-R5** Fallback content (e.g. template captions) is allowed only when flagged
  `is_fallback=true` in the result and shown as such in the UI.
- **NFR-R6** Error model: all errors are `{"error": {"code", "message", "details", "request_id"}}`
  with correct HTTP status (404 not found, 409 state conflict, 422 validation, 429 rate/quota,
  502 provider). No stack traces to clients (D7).
- **NFR-R7** Unsupported provider/platform combinations are rejected at configuration time with
  422, not at run time with 500 (D13).
- **NFR-R8** Database migrations are forward-only, reviewed, and run in CI against an empty DB and
  against the previous release's schema.

### Performance and scalability
- **NFR-P1** Non-generation API endpoints: p95 < 300 ms at 50 RPS on one 2-vCPU instance;
  list endpoints use keyset pagination and indexes checked by `EXPLAIN` in tests for the hot ones.
- **NFR-P2** Generation is never on the request path (D9): `POST` returns 202 within 200 ms.
- **NFR-P3** Targets: crawl of 15 pages ≤ 60 s; single image ≤ 90 s; 30 s video render ≤ 3 min
  on 2 vCPU; metrics pull for 1 000 posts ≤ 10 min. Measured by a `make bench` script.
- **NFR-P4** Horizontal scale: API and worker are stateless; N workers share one queue; media in
  object storage; no local disk assumptions outside temp dirs.
- **NFR-P5** Concurrency limits per provider and per workspace to respect API rate limits.

### Observability
- **NFR-O1** Structured JSON logs with `request_id`, `workspace_id`, `user_id`/`api_key_id`,
  `job_id`, `duration_ms`; log level from env; no f-string logging of payloads.
- **NFR-O2** OpenTelemetry traces across API → queue → worker → provider HTTP calls; trace id in
  responses (`X-Trace-Id`).
- **NFR-O3** Prometheus metrics: request latency histogram, job counts/durations by type,
  provider call latency/cost, queue depth, publish success rate.
- **NFR-O4** `/health` (liveness) and `/ready` (DB + storage + queue checks), startup fails loudly
  on bad config (D12).
- **NFR-O5** Sentry (or compatible) error reporting with PII scrubbing; alerts for publish failure
  rate > 5 %, queue age > 15 min, provider error rate > 10 %.

### Testability and quality
- **NFR-T1** Coverage ≥ 85 % on `services/`, `providers/`, `workers/`; ≥ 70 % overall; CI fails
  below.
- **NFR-T2** No network in tests: every provider has a `Fake*`; `SafeHttpClient` is replaced by a
  recorder; a test fails if a real socket is opened (`pytest-socket`).
- **NFR-T3** Test pyramid: unit (pure services), integration (Postgres via `testcontainers` or
  the compose DB, real Alembic migrations), API (httpx against the app), E2E (Playwright: signup →
  URL → approve → "published" with `FakeAggregator`), contract tests per `Publisher` against
  recorded platform fixtures.
- **NFR-T4** `ruff` + `mypy --strict` (api), `eslint` + `tsc --noEmit` (web) clean; pre-commit
  mirrors CI.
- **NFR-T5** Every bug fix ships with a regression test (factory test-writer enforces this).

### Deployability and operations
- **NFR-D1** Multi-stage Dockerfiles, non-root user, pinned base images, healthchecks, image
  < 400 MB for api/worker; `.dockerignore` excludes `data/`, tests, `.git` (D17).
- **NFR-D2** `docker compose up` gives a working local stack with seeded demo workspace and fake
  providers (`PROVIDERS=fake`), ready in < 2 min.
- **NFR-D3** Twelve-factor: config from env, logs to stdout, migrations as a separate command
  (`alembic upgrade head`) run before rollout, zero-downtime compatible.
- **NFR-D4** Versioned API (`/v1`), OpenAPI published, changelog, semantic versioning.

### Usability and accessibility
- **NFR-U1** Onboarding from URL to first approved calendar in < 10 minutes with defaults.
- **NFR-U2** WCAG 2.1 AA; Lighthouse accessibility ≥ 95 on main pages; all media has alt text.
- **NFR-U3** Copy is short and plain; errors say what to do next.

### Compliance and legal
- **NFR-C1** Only publish to accounts the workspace connected via OAuth; store the consent record.
- **NFR-C2** Crawler respects `robots.txt`, identifies itself, and keeps raw copies only
  transiently (NFR-S8). Crawled images require rights confirmation before use (FR-C2).
- **NFR-C3** Bundled music/fonts carry licences in-repo; AI-generated media is labelled in metadata
  where platforms require it.
- **NFR-C4** GDPR: export and deletion (FR-L5), DPA-ready data map in `docs/DATA_MAP.md`.

---

## 7. API surface (v1, summary)

```
POST   /v1/auth/signup | /login | /logout        GET /v1/me
GET    /v1/workspaces/{id}        PATCH …          GET/POST /v1/workspaces/{id}/members | /api-keys | /audit | /usage
POST   /v1/brands {url|manual}    GET /v1/brands   GET/PATCH /v1/brands/{id}
GET    /v1/brands/{id}/profile    PATCH … (new version)   POST /v1/brands/{id}/recrawl
GET/POST /v1/brands/{id}/assets   GET/PATCH/DELETE /v1/assets/{id}   POST /v1/assets/{id}/improve   GET /v1/assets/{id}/url
GET/PUT  /v1/brands/{id}/strategy POST /v1/brands/{id}/calendar/generate   GET /v1/brands/{id}/calendar?from&to
PATCH  /v1/calendar-slots/{id}    POST /v1/calendar-slots/{id}/generate
GET    /v1/posts?status&brand     GET/PATCH /v1/posts/{id}   POST /v1/posts/{id}/approve | /reject | /regenerate | /variants
POST   /v1/posts/{id}/schedule    POST /v1/posts/{id}/publish-now   GET /v1/posts/{id}/attempts   GET /v1/posts/{id}/metrics
GET/POST /v1/brands/{id}/social-accounts   GET /v1/oauth/{platform}/start | /callback   DELETE /v1/social-accounts/{id}
POST   /v1/brands/{id}/videos/render   (spec)    GET /v1/brands/{id}/video-templates
POST   /v1/brands/{id}/campaign-plans  GET …     POST /v1/campaign-plans/{id}/regenerate
GET    /v1/brands/{id}/analytics/overview | /posts | /export.csv   GET /v1/brands/{id}/learnings | PATCH/DELETE /v1/learnings/{id}
GET    /v1/jobs/{id}   GET /v1/jobs/{id}/events (SSE)   POST /v1/jobs/{id}/cancel   GET /v1/admin/jobs
GET    /v1/review-links/{token}  POST /v1/review-links/{token}/posts/{id}/approve
POST   /v1/approval-links/{token}  POST /v1/approval-links/{token}/undo   (public: the signed token)
GET    /health   GET /ready   GET /metrics
```

Conventions: JSON, UUIDv7 ids, RFC 3339 UTC timestamps, keyset pagination
(`?cursor=&limit=`), `Idempotency-Key` header honoured on all `POST`s that create things,
errors per NFR-R6.

---

## 8. Backlog by release (factory jobs, in order)

Each numbered line is one `/factory` job. Within a release the order is a dependency order;
items marked `∥` can run in parallel with their neighbours (separate sessions, no shared files).
"— refs" are the FR/NFR ids the spec-writer expands. A release is not done until its exit
criterion in §2.5 holds; don't start the next release's jobs before that, except design jobs.

### 8.0 Phase 0 — Seed (`/factory-seed`, not a factory job)

- Monorepo skeleton: `apps/api` (FastAPI hello + `/health`, uv, ruff, mypy strict, pytest with one
  test), `apps/web` (Next.js 15 + TS strict + Tailwind + shadcn + vitest + playwright, one page,
  one test, `/prototype` placeholder), root `Makefile` (`lint typecheck test build dev`),
  `docker-compose.yml` (postgres 16, minio, api, worker, web), multi-stage Dockerfiles,
  `.github/workflows/ci.yml` running the four make targets + `pip-audit`/`pnpm audit`,
  `.env.example`, `.dockerignore`, `LICENSE`, `SECURITY.md`.
- Add **all** Python and npm dependencies the backlog needs (§9.4) so lockfiles rarely change.
- `/factory-install`: copies `.claude/` and `factory/`, writes `factory.config.json` (§9.2),
  `CLAUDE.md` (§9.1), pastes §9.3 into `factory/backlog.md`, adds `factory/jobs/` to `.gitignore`.
- Enable branch protection on `main`. Install `gh`, `agent-browser`; confirm `python3` and `make`
  resolve in the hook shell (§11).

### 8.1 V0 — "One real brand posting weekly" (3 design + 32 build jobs)

**Exit:** a real brand runs 4 consecutive weeks: profile from URL, photos from the owner's phone,
posts approved from the email digest, published via the aggregator to IG + FB + GBP, clicks
visible. E2E (#V0-35) green. One text provider (OpenAI), one image provider (OpenAI), fakes for
tests. Roles used: owner, editor.

*Design (each stops for your approval in Docker)*
- **V0-D1** `[design]` Design system and app shell: light/dark tokens, type scale, spacing, radii,
  motion, base components, shell (sidebar, top bar, brand switcher, phone nav), `/prototype/styleguide`;
  starts `docs/DESIGN.md`. — §12.2, FR-M3, FR-M5
- **V0-D2** `[design]` Onboarding and brand: auth, onboarding wizard (URL → crawl progress →
  profile review → strategy defaults → connect accounts via aggregator → photo request → first
  calendar), brand list, profile editor, asset library, **photo request page**. — §12.3 screens
  1–6, 15
- **V0-D3** `[design]` Plan, review, approve: calendar, phone-first review queue, post detail,
  video preview, **approval email + landing pages**, social accounts settings. — §12.3 screens
  7–10, 16, 14 (social accounts part)

*Platform*
1. **V0-01** Settings & app factory: pydantic-settings from env with startup validation, structlog
   JSON logging with request id, `/health` + `/ready`, `AppError` + error envelope, CORS
   allow-list, security headers. — FR-L1, NFR-O1, NFR-O4, NFR-R6, NFR-S4
2. **V0-02** Database layer: async SQLAlchemy + Alembic, `Base` with UUIDv7/timestamps/
   `workspace_id`, Workspace/User/Membership, Postgres test fixtures with rollback. — §4, NFR-T3,
   NFR-R8
3. **V0-03** Auth: signup/login/logout/me, argon2id, server-side sessions, cookie flags, login
   rate limit, `current_user`. — FR-A1, FR-A2, NFR-S7
4. **V0-04** Authorization: roles + permission matrix at router level; OpenAPI route-protection
   test. — FR-A3, NFR-S1
5. **V0-05** Job queue + worker: `jobs` table, SKIP LOCKED, backoff, dead-letter, heartbeat,
   graceful shutdown, `GET /v1/jobs/{id}`, cancel flag, crash/retry/two-worker tests. — FR-K1..K3,
   NFR-R1, NFR-R3
6. **V0-06** Storage: `Storage` interface, local + S3 (moto), id-derived keys, signed URLs. —
   FR-C5, NFR-S2, NFR-P4
7. **V0-07** Provider registry + usage records + pricing + `TextProvider` (Fake, OpenAI) with
   `structured()` and one retry. — FR-E7, FR-L2, NFR-R4
8. **V0-08** `SafeHttpClient`: SSRF guard on every hop, redirect limit, size/time caps, per-host
   rate. — FR-B2, NFR-S3
9. **V0-09** Sentry with scrubbing + Prometheus `/metrics` (request latency, job counts, queue
   depth). — NFR-O3, NFR-O5
10. **V0-10** ∥ Web: wire the approved auth + shell to the API (OpenAPI client, sessions, error
    boundary), Playwright smoke. — FR-M1, FR-M4, FR-M5

*Brand intake and photos*
11. **V0-11** Crawler job: same-site BFS, sitemap, robots, limits, raw page store with 30-day purge,
    fixture site. — FR-B1, FR-B8, NFR-C2
12. **V0-12** Page extraction: metadata, OG, JSON-LD, readability text, images, logo candidates,
    colours, social links, contact, hours, language. — FR-B3
13. **V0-13** BrandProfile synthesis with confidence + evidence, versioned, GET/PATCH, recrawl →
    draft version. — FR-B4, FR-B5
14. **V0-14** Manual brand creation + `verticals.yaml`. — FR-B6, FR-B7
15. **V0-15** Asset pipeline: byte-sniffed MIME, Pillow re-encode, derived crops/thumbnails, soft
    delete, versions; crawled images need rights confirmation. — FR-C1, FR-C2, FR-C3 (no vision
    alt text yet), FR-C4
16. **V0-16** Photo request: signed link + PIN, email delivery (email provider interface + Fake +
    one real), public phone upload page, shot list from vertical, 410 handling. — FR-N1
17. **V0-17** ∥ Web: onboarding wizard with live crawl progress, profile editor, asset library,
    photo request creation and status. — FR-M1, FR-K2

*Content*
18. **V0-18** Strategy model, defaults from profile, content pillars. — FR-D1, FR-D2
19. **V0-19** Calendar generation job with holiday/season/offer context, timezone-aware spacing,
    calendar endpoints. — FR-D3, FR-D6 (no weather), FR-H7
20. **V0-20** `ImageProvider` (Fake, OpenAI), concurrent generation with limits, prompt/seed stored.
    — FR-E3, NFR-P5
21. **V0-21** Post generation job: platform variants (IG, FB, GBP) with limits, hashtags, visual
    plan real-photos-first with `ai_images` setting and AI badge, Post/PostVariant endpoints. —
    FR-E1, FR-E2, FR-N2
22. **V0-22** Overlay/branding templates with platform safe zones. — FR-E4
23. **V0-23** Brand-safety gate + compliance rules (`rules.yaml`) producing review flags. — FR-E5,
    FR-E9, NFR-S10
24. **V0-24** ffmpeg slideshow `VideoProvider`: Ken Burns, crossfade, text layers, 1 template,
    ffprobe-verified, progress, cancel, cleanup; silent. — FR-F1, FR-F2, FR-F8
25. **V0-25** ∥ Web: strategy page, calendar (month/week, drag, generate) with progress. — FR-D4

*Review, approve, publish*
26. **V0-26** Review API: queue with flags, approve/reject with reasons, inline edits as
    ReviewEvents, bulk approve. — FR-G1..G4 (no autopilot)
27. **V0-27** ∥ Web: review queue (phone-first, shortcuts, platform previews, edit panel, asset
    swap). — FR-G1, FR-G2, FR-M3
28. **V0-28** Email digest with one-tap Approve/Skip (signed, single-use, version-bound), landing
    pages, cadence + quiet hours, publish-failed and export-ready email (FR-H4 notify). — FR-G6 (email),
    FR-G7
29. **V0-29** `Publisher` interface + Fake + `ExportPublisher` (ZIP), scheduler tick, exactly-once
    publish state machine, retries, attempt history, two-worker race test. — FR-H2..H4, FR-H6,
    NFR-R2
30. **V0-30** `AggregatorPublisher` (IG, FB Page, GBP): encrypted profile key, hosted connect flow
    in settings, validation mapping, `FakeAggregator` server, contract fixtures, `Publisher.delete` and
    unpublish (FR-H6), per-account token bucket (FR-H4), platform text/media limits in `validate`
    (FR-H2). — FR-H8, NFR-S6, NFR-C1
31. **V0-31** Short links + UTM rewriting + click log with bot filter + per-post clicks. — FR-I7
32. **V0-32** Metrics pull via aggregator (1 h/24 h/72 h/7 d), MetricSnapshot, per-post metrics,
    minimal brand overview (posts, reach, engagement, clicks). — FR-I1, FR-I3, FR-I2 (minimal)
33. **V0-33** ∥ Web: post detail (variants, attempts, live link, metrics, clicks), social accounts
    settings, minimal overview. API: `POST /v1/posts/{post_id}/publish-now` (ASAP and Retry from
    `failed`/`scheduled`; starts a new `publish_round`). — FR-H6, FR-M1

*Ship*
34. **V0-34** Hard caps (posts/day, renders/day, requests/day) with `quota_exceeded`, retention
    cleanup job, demo seed with fake providers, `RUNBOOK.md`. — FR-L3 (caps only), NFR-S8, NFR-D2
35. **V0-35** E2E Playwright: signup → URL → photo upload → calendar → approve by email link →
    published (FakeAggregator) → click logged → visible on post page. — NFR-T3

### 8.2 V1 — "Agencies, quality, insight" (1 design + ~26 build jobs)

**Exit:** an agency runs ≥ 5 brands; cost per published post known; security, tenant-isolation and
performance sweeps green; LinkedIn and WhatsApp approval live.

- **V1-D4** `[design]` Insight and settings: analytics overview, learnings, settings (workspace,
  members, API keys, usage/quotas, notifications/webhooks), client review link page, notification
  and empty/error patterns. — §12.3 screens 11–14

*Accounts and operations*
1. **V1-01** API keys (create/list/revoke, hashed, bearer). — FR-A4
2. **V1-02** Member invites + audit log; admin/viewer roles in use. — FR-A5, FR-A6
3. **V1-03** OpenTelemetry traces API → queue → worker → providers. — NFR-O2
4. **V1-04** Quotas and budgets (monthly USD, usage endpoints, UI bars) + cost per post. — FR-L3,
   FR-L6
5. **V1-05** Workspace settings (providers, banned words, approval mode, timezone, notifications,
   webhook). — FR-L4
6. **V1-06** Webhooks with HMAC + retries. — FR-G6
7. **V1-07** Workspace export + deletion with grace. — FR-L5, NFR-C4

*Quality of content*
8. **V1-08** Instagram voice import → VoiceProfile merged into BrandProfile. — FR-N3
9. **V1-09** Voice calibration step in onboarding (few-shot examples). — FR-N4
10. **V1-10** Vision alt text for assets + asset improve (image edit with mask). — FR-C3, FR-C4
11. **V1-11** Carousels (3–5 slides) as a post format. — FR-E2
12. **V1-12** Variants + regenerate with feedback. — FR-E6, FR-E8
13. **V1-13** Video templates (3) + preview frame + script generation (text-only scenes). — FR-F3,
    FR-F7
14. **V1-14** Weather outlook in calendar context; rolling-horizon top-up for autopilot. — FR-D6,
    FR-D5
15. **V1-15** Autopilot silent-approval window (off by default, audited). — FR-G4
16. **V1-16** Second providers: Anthropic text, Stability image; per-workspace routing UI. — FR-E7,
    NFR-R4

*Channels*
17. **V1-17** LinkedIn Page via aggregator + variant rules. — FR-H8
18. **V1-18** `Messenger` interface (Fake + WhatsApp provider) for photo requests and approvals. —
    FR-N1, FR-G7
19. **V1-19** Client review links (signed, expiring, approve/comment). — FR-G5
20. **V1-20** On-demand transcode to platform specs. — FR-H5

*Insight*
21. **V1-21** Analytics dashboard endpoints (aggregates, best pillar/format/time, top 10 posts
    with their prompts (FR-I3)) + CSV. — FR-I2, FR-I3, FR-I6
22. **V1-22** Weekly learnings job + editing + prompt injection. — FR-I5
23. **V1-23** ∥ Web: analytics dashboard, learnings page, settings pages, usage bars. — FR-M1

*Hardening*
24. **V1-24** Security sweep: CSP, per-key rate limiting, `pytest-socket`, route-protection sweep,
    dependency audit gates. — NFR-S4, NFR-S7, NFR-T2, NFR-S9
25. **V1-25** Tenant-isolation test sweep across every aggregate. — NFR-S5
26. **V1-26** Performance: hot-path indexes with `EXPLAIN` tests, keyset pagination everywhere,
    `make bench`; `DATA_MAP.md`, API changelog. — NFR-P1, NFR-P3, NFR-D4

### 8.3 V2 — "Scale and depth" (decide each from V1 data)

1. **V2-01** Native `MetaPublisher` (IG container flow, FB Page) with OAuth, encrypted tokens,
   refresh; per-brand switch from aggregator. — FR-H1, FR-H2
2. **V2-02** Native LinkedIn publisher. **V2-03** TikTok. **V2-04** X. — FR-H1, FR-H2
3. **V2-05** Voice-over (`TTSProvider`) with audio-driven timing + SRT subtitles. — FR-F4, FR-F5
4. **V2-06** Music bed with ducking and loudness normalisation; licensed tracks. — FR-F6, NFR-C3
5. **V2-07** `AiVideoProvider` behind a flag and cost cap. — FR-F9
6. **V2-08** A/B variant tracking. — FR-I4
7. **V2-09** Conversion pixel/webhook attribution. — FR-I7
8. **V2-10** Paid campaign planner grounded in the brand's real metrics; versions; no fallback
   data. — FR-J1, FR-J2
9. **V2-11** Meta Ads push as paused campaign. — FR-J3
10. **V2-12** Billing (Stripe) and plan tiers. **V2-13** White-label review portal.
    **V2-14** Multi-language posts per slot. **V2-15** Comment/DM reply suggestions.
    **V2-16** PWA for the review queue.

## 9. Factory setup for AutoMarketer

### 9.1 `CLAUDE.md` for the new repo

```markdown
# AutoMarketer

## Overview
AutoMarketer turns a website into a running social-media presence: crawl → Brand Profile →
calendar → generated posts/videos → human approval → scheduled publishing → analytics →
learnings. Product requirements, architecture decisions and the backlog live in
`docs/PRODUCT.md`; read the FR/NFR ids your feature line cites before writing anything.
The UI is designed first: `docs/DESIGN.md` (tokens, components, every screen's wireframe, states
and copy; see `docs/PRODUCT.md` §12) is binding for every web change. Prototype screens live
under `apps/web/app/prototype/` on fixtures from `apps/web/mocks/`.
Monorepo: `apps/api` (Python 3.12, FastAPI, SQLAlchemy 2 async, Alembic, Postgres 16,
Postgres-backed job queue, ffmpeg), `apps/web` (Next.js 15, TypeScript strict, Tailwind,
shadcn/ui, TanStack Query), `infra/` (Docker, compose), `docs/`.

## Setup (fresh checkout)
```bash
make setup            # uv sync (apps/api) + pnpm install --frozen-lockfile (apps/web)
docker compose up -d postgres minio
make migrate          # alembic upgrade head
```

## Dev server
```bash
PORT=5110 make dev-api    # → http://localhost:5110  (docs at /docs)
PORT=5111 make dev-web    # → http://localhost:5111  (NEXT_PUBLIC_API_URL from env)
make dev-worker           # python -m app.worker
```
Agents pass `PORT` explicitly. Use `PROVIDERS=fake` (default in `.env.example`) so no real
LLM/image/social calls happen locally.

How a human runs it (design sign-off): `docker compose up web` → http://localhost:5111/prototype
(hot reload from the worktree; no API needed).

## Validation
Identical to `factory/factory.config.json`:
```bash
make lint        # ruff check + ruff format --check + eslint + pip-audit + pnpm audit --audit-level high
make typecheck   # mypy --strict (apps/api) + tsc --noEmit (apps/web)
make test        # pytest -q --cov (needs postgres from compose; testcontainers fallback) + vitest
make build       # docker build api + next build
```

## Tests
- API: `apps/api/tests/{unit,integration,api}`; pytest-asyncio auto mode; fixtures in
  `tests/conftest.py` (`db_session` with rollback, `client` httpx ASGI, `fake_providers`,
  `workspace`, `user`, `api_key`). Run one file: `cd apps/api && uv run pytest tests/api/test_posts.py -q`.
- No network in tests (`pytest-socket`); every provider has a `Fake*` in `app/providers/*/fake.py`.
- Web: `apps/web/**/*.test.tsx` (vitest), `apps/web/e2e/*.spec.ts` (playwright).
- Name tests after the acceptance criterion: `test_fr_b2_rejects_private_ip`.

## Conventions
- Routers parse and respond only; logic in `app/services`; providers behind interfaces in
  `app/providers`; long work is a job in `app/workers/handlers`.
- Errors: raise `AppError(code, status, message)`; never return example/fallback data without
  `is_fallback=true`.
- Logging: `log.info("event_name", key=value)` (structlog); never log secrets or payloads.
- Migrations: `cd apps/api && uv run alembic revision --autogenerate -m "<slug>"`, review the file,
  forward-only.
- Commits: short imperative one-liners, one per piece of work.
- UI: follow `docs/DESIGN.md` (shadcn components, design tokens, copy); no one-off colours or
  components; phone width first for the review queue. Design jobs (`[design]` lines) append their
  screens to `docs/DESIGN.md` and build them under `apps/web/app/prototype/`.

## Important paths
- `docs/PRODUCT.md` — requirements, architecture, backlog (read first)
- `docs/DESIGN.md` — the approved design system and screens (binding for web changes)
- `apps/web/app/prototype/`, `apps/web/mocks/` — clickable prototype and its fixtures
- `apps/api/app/core/permissions.py` — the permission matrix
- `apps/api/app/providers/*/base.py` — provider interfaces
- `apps/api/app/workers/queue.py` — job queue semantics
- `apps/api/app/services/strategy/verticals.yaml` — vertical guides

## Do not touch
- `uv.lock`, `pnpm-lock.yaml`: dependencies are added by a human (write STATUS: BLOCKED naming
  the package and why).
- `infra/`, `.github/`, Dockerfiles, `docker-compose.yml`, `.claude/`, `factory/factory.config.json`.
- Existing Alembic revisions: add a new one, never edit a merged one.
```

### 9.2 `factory/factory.config.json`

```json
{
  "baseBranch": "main",
  "validation": [
    { "name": "lint",      "cmd": "make lint",      "phases": ["tests", "build"] },
    { "name": "typecheck", "cmd": "make typecheck", "phases": ["tests", "build"] },
    { "name": "test",      "cmd": "make test",      "phases": ["build"] },
    { "name": "build",     "cmd": "make build",     "phases": ["build"] }
  ],
  "validationTimeoutSeconds": 1500,
  "testPaths": ["apps/api/tests/", "apps/web/e2e/", "*.test.ts", "*.test.tsx", "*.spec.ts"],
  "protectedPaths": [
    ".env", ".env.*",
    "uv.lock", "pnpm-lock.yaml", "package-lock.json", "poetry.lock",
    ".github/", "infra/", "Dockerfile", "Dockerfile.*", "docker-compose*",
    "apps/api/alembic/versions/*_merged_*",
    "*.pem", "*.key", "*.p12", "*.pfx",
    "factory/factory.config.json", ".claude/settings.json", ".claude/hooks/"
  ],
  "forbiddenCommands": [
    "git\\s+push\\b.*(--force|-f\\b|--force-with-lease)",
    "git\\s+push\\b.*\\b(main|master)\\b",
    "git\\s+add\\s+(-A|--all|\\.)(\\s|$)",
    "git\\s+reset\\s+--hard",
    "git\\s+checkout\\s+(main|master)(\\s|$)",
    "git\\s+switch\\s+(main|master)(\\s|$)",
    "git\\s+merge(?!-tree)\\b",
    "git\\s+branch\\s+-D\\b",
    "git\\s+worktree\\s+remove\\b.*--force",
    "\\brm\\s+-rf?\\s+(/|~|\\$HOME|\\.\\.)(\\s|$)",
    "--no-verify",
    "(uv|pip)\\s+(add|install)\\b",
    "(pnpm|npm|yarn)\\s+(add|install)\\b(?!.*--frozen-lockfile)",
    "alembic\\s+downgrade",
    "(terraform|pulumi)\\s+(apply|destroy)",
    "kubectl\\s+(apply|delete)",
    "(docker|fly|vercel|netlify|heroku)\\s+(push|deploy)",
    "ruff\\s+.*--fix", "eslint\\s+.*--fix"
  ],
  "pr": { "labels": ["factory"], "draft": false },
  "portBase": 5100
}
```

Differences from the stock config, and why: `alembic/versions/` is **not** protected (new
revisions are the job; only merged ones are, via a naming convention the approver checks);
dependency-install commands are forbidden so lockfiles never drift inside a job; `--fix` lint
modes are forbidden (the agents are told not to rewrite files); timeout raised for `make build`.
Keep the stock `.claude/settings.json` but extend `permissions.allow` with
`Bash(make *)`, `Bash(uv run *)`, `Bash(pnpm *)`, `Bash(docker compose *)`, `Bash(ffprobe *)`.

### 9.3 `factory/backlog.md` (paste as-is)

```markdown
# Backlog

`/factory next` builds the first unchecked item and checks it off with its job id.
Every item cites docs/PRODUCT.md; read the cited FR/NFR ids and §3 (architecture) first.
`[design]` items run the designer and stop for human approval in the browser (docs/PRODUCT.md §12).
Releases are sequential: do not claim a V1 item before V0's exit criterion (§2.5) holds.

## V0 — one real brand posting weekly

- [ ] [design] Design system and app shell: light/dark tokens, type scale, spacing, radii, motion, base components, app shell with sidebar/top bar/brand switcher/phone nav, and a /prototype/styleguide page; start docs/DESIGN.md — docs/PRODUCT.md §12.2 FR-M3 FR-M5
- [ ] [design] Onboarding and brand screens as a clickable prototype on mock data: auth, onboarding wizard (URL → crawl progress → profile review → strategy defaults → connect accounts via aggregator → photo request → first calendar), brand list, brand profile editor, asset library, public phone-first photo request page — docs/PRODUCT.md §12.3 screens 1–6 and 15
- [ ] [design] Plan, review and approve screens as a clickable prototype on mock data: calendar month/week with drag and generate, phone-first review queue with keyboard shortcuts and platform-accurate previews, post detail with variants/attempts/clicks, video preview, approval email digest and its landing pages, social accounts settings — docs/PRODUCT.md §12.3 screens 7–10, 14 (social accounts), 16
- [ ] Settings & app factory: pydantic-settings from env with startup validation, structlog JSON logging with request id, /health and /ready, AppError + error envelope, CORS allow-list, security headers — docs/PRODUCT.md FR-L1 NFR-O1 NFR-O4 NFR-R6 NFR-S4
- [ ] Database layer: async SQLAlchemy + Alembic, Base with UUIDv7/timestamps/workspace_id mixin, Workspace/User/Membership tables, Postgres test fixtures with per-test rollback — docs/PRODUCT.md §4 NFR-T3 NFR-R8
- [ ] Auth: signup/login/logout/me with argon2id, server-side sessions, secure cookies, login rate limit, current_user dependency — docs/PRODUCT.md FR-A1 FR-A2 NFR-S7
- [ ] Authorization: roles and permission matrix enforced at router level, with a test that every OpenAPI route is protected or allow-listed — docs/PRODUCT.md FR-A3 NFR-S1
- [ ] Job queue and worker: jobs table, JobQueue with SKIP LOCKED, backoff, dead-letter, heartbeat, graceful shutdown, GET /v1/jobs/{id}, cancel flag, noop job, crash/retry/two-worker tests — docs/PRODUCT.md FR-K1 FR-K2 FR-K3 NFR-R1 NFR-R3
- [ ] Storage interface with LocalDiskStorage and S3Storage (moto in tests), id-derived keys only, signed URLs — docs/PRODUCT.md FR-C5 NFR-S2 NFR-P4
- [ ] Provider registry and usage records: ProviderRegistry, UsageRecord, pricing table, TextProvider interface with Fake and OpenAI implementations and structured() JSON-schema calls with one retry — docs/PRODUCT.md FR-E7 FR-L2 NFR-R4
- [ ] SafeHttpClient: SSRF guard on every hop, redirect limit, size/time caps, per-host rate; the only outbound HTTP client — docs/PRODUCT.md FR-B2 NFR-S3
- [ ] Sentry error reporting with PII scrubbing and Prometheus /metrics for request latency, job counts and queue depth — docs/PRODUCT.md NFR-O3 NFR-O5
- [ ] Web: wire the approved auth and app-shell screens to the real API with the OpenAPI-generated client, session handling, error boundary, Playwright smoke test — docs/PRODUCT.md FR-M1 FR-M4 FR-M5
- [ ] Crawler job: same-site BFS with sitemap and robots, page/size/time limits, raw page store with 30-day purge, fixture site tests — docs/PRODUCT.md FR-B1 FR-B8 NFR-C2
- [ ] Page extraction: metadata, OG/Twitter, JSON-LD, readability text, images, logo candidates, colours, social links, contact, hours, language — docs/PRODUCT.md FR-B3
- [ ] BrandProfile synthesis via TextProvider.structured() with confidence and evidence, versioned, GET/PATCH, recrawl creates a draft version — docs/PRODUCT.md FR-B4 FR-B5
- [ ] Manual brand creation without website, and vertical guides in services/strategy/verticals.yaml — docs/PRODUCT.md FR-B6 FR-B7
- [ ] Asset pipeline: byte-sniffed MIME, Pillow re-encode, derived crops and thumbnails, soft delete, versions; crawled images become assets only after rights confirmation — docs/PRODUCT.md FR-C1 FR-C2 FR-C3 FR-C4
- [ ] Photo request: signed link with optional PIN, email delivery behind an email provider interface (Fake + one real), public phone-first upload page with a vertical shot list, 30-file cap, EXIF stripping, 410 for expired links — docs/PRODUCT.md FR-N1
- [ ] Web: onboarding wizard with live crawl progress, brand profile editor, asset library, photo request creation and status — docs/PRODUCT.md FR-M1 FR-K2
- [ ] Strategy model with defaults from the profile and content pillar generation — docs/PRODUCT.md FR-D1 FR-D2
- [ ] Calendar generation job with holiday/season/offer context, timezone-aware slots with spacing rules, calendar endpoints — docs/PRODUCT.md FR-D3 FR-D6 FR-H7
- [ ] ImageProvider interface with Fake and OpenAI implementations, concurrent generation with per-workspace limits, assets persisted with prompt/seed — docs/PRODUCT.md FR-E3 NFR-P5
- [ ] Post generation job: per-platform variants (Instagram, Facebook, Google Business Profile) with length limits and hashtags, visual plan that prefers owner photos with the ai_images setting and an AI badge, Post/PostVariant tables and endpoints — docs/PRODUCT.md FR-E1 FR-E2 FR-N2
- [ ] Overlay and branding templates with platform safe zones (Pillow) — docs/PRODUCT.md FR-E4
- [ ] Brand-safety gate with vertical and platform compliance rules from rules.yaml, producing block/warn review flags — docs/PRODUCT.md FR-E5 FR-E9 NFR-S10
- [ ] ffmpeg slideshow VideoProvider: Ken Burns, crossfade, text layers, one template, ffprobe-verified output, progress, cancel, temp cleanup, no audio — docs/PRODUCT.md FR-F1 FR-F2 FR-F8
- [ ] Web: strategy page and calendar (month/week, drag, generate) with generation progress — docs/PRODUCT.md FR-D4 FR-M1
- [ ] Review queue API: list with flags, approve/reject with structured reasons, inline edits as ReviewEvents with diffs, bulk approve — docs/PRODUCT.md FR-G1 FR-G2 FR-G3 FR-G4
- [ ] Web: review queue with platform-accurate previews, keyboard shortcuts, edit panel, asset swap, phone layout — docs/PRODUCT.md FR-G1 FR-G2 FR-M3
- [ ] Email digest with one-tap Approve/Skip links (HMAC-signed, single-use, version-bound), approved/already-approved/post-changed landing pages, daily or weekly cadence with quiet hours — docs/PRODUCT.md FR-G6 FR-G7
- [ ] Publisher interface with FakePublisher and ExportPublisher (ZIP), scheduler tick, exactly-once publish state machine with idempotency keys, retries, attempt history, two-worker race test — docs/PRODUCT.md FR-H2 FR-H3 FR-H4 FR-H6 NFR-R2
- [ ] AggregatorPublisher for Instagram, Facebook Page and Google Business Profile: encrypted profile key per brand, hosted connect flow in settings, validation mapping, FakeAggregator server and recorded contract fixtures — docs/PRODUCT.md FR-H8 NFR-S6 NFR-C1
- [ ] Short links with UTM rewriting, click log with bot filtering, clicks per post and platform — docs/PRODUCT.md FR-I7
- [ ] Metrics pull via the aggregator on the 1h/24h/72h/7d schedule, MetricSnapshot, per-post metrics, minimal brand overview (posts, reach, engagement, clicks) — docs/PRODUCT.md FR-I1 FR-I3 FR-I2
- [ ] Web: post detail with variants, attempts, live link, metrics and clicks; social accounts settings with aggregator connect; minimal overview — docs/PRODUCT.md FR-H6 FR-M1
- [ ] Hard caps (posts/day, renders/day, requests/day) with quota_exceeded, retention cleanup job, demo seed with fake providers, docs/RUNBOOK.md — docs/PRODUCT.md FR-L3 NFR-S8 NFR-D2
- [ ] E2E Playwright: signup → URL → photo upload → calendar → approve by email link → published with FakeAggregator → click logged → visible on post page — docs/PRODUCT.md NFR-T3

## V1 — agencies, quality, insight (claim only after V0 exit)

- [ ] [design] Insight and settings screens as a clickable prototype on mock data: analytics overview, learnings, settings (workspace, members, API keys, usage/quotas, notifications/webhooks), client review link page, notification and empty/error patterns — docs/PRODUCT.md §12.3 screens 11–14
- [ ] API keys: create (shown once)/list/revoke, SHA-256 hashed, bearer auth, last-used — docs/PRODUCT.md FR-A4
- [ ] Member invites by signed email link, audit log, admin and viewer roles in use — docs/PRODUCT.md FR-A5 FR-A6
- [ ] OpenTelemetry traces across API, queue, worker and provider calls with trace id in responses — docs/PRODUCT.md NFR-O2
- [ ] Quotas and monthly budgets with usage endpoints and UI bars, and cost per post on the post page and overview — docs/PRODUCT.md FR-L3 FR-L6
- [ ] Workspace settings: default providers, banned words, approval mode, timezone, notification emails, webhook URL and secret — docs/PRODUCT.md FR-L4
- [ ] Webhooks (post.needs_review, post.published, post.failed) with HMAC signatures and retries — docs/PRODUCT.md FR-G6
- [ ] Workspace export (JSON + media manifest) and deletion with 7-day grace — docs/PRODUCT.md FR-L5 NFR-C4
- [ ] Instagram voice import: last 50 posts into a VoiceProfile merged into the BrandProfile with evidence, re-runnable, exclusions — docs/PRODUCT.md FR-N3
- [ ] Voice calibration step in onboarding: three tones, pick and edit, stored as few-shot examples — docs/PRODUCT.md FR-N4
- [ ] Vision alt text for assets and asset improve (image edit with optional mask) through ImageProvider.edit() — docs/PRODUCT.md FR-C3 FR-C4
- [ ] Carousels of 3–5 slides as a post format across generation, review and publishing — docs/PRODUCT.md FR-E2
- [x] Caption and image variants, and regenerate-with-feedback — docs/PRODUCT.md FR-E6 FR-E8
- [x] Video: three YAML templates, preview frame, LLM scene script (text-only scenes) — docs/PRODUCT.md FR-F3 FR-F7
- [x] Weather outlook in calendar context and rolling-horizon top-up job for autopilot brands — docs/PRODUCT.md FR-D6 FR-D5
- [x] Autopilot silent-approval window, off by default, audited — docs/PRODUCT.md FR-G4
- [x] Second providers: Anthropic text and Stability image, per-workspace routing with 422 on unsupported combinations — docs/PRODUCT.md FR-E7 NFR-R4 NFR-R7
- [x] LinkedIn Page via the aggregator with LinkedIn variant rules — docs/PRODUCT.md FR-H8
- [x] Messenger interface (Fake + WhatsApp provider) for photo requests and one-tap approvals — docs/PRODUCT.md FR-N1 FR-G7
- [x] Client review links: signed, expiring, approve and comment only — docs/PRODUCT.md FR-G5
- [x] On-demand transcode to platform media specs — docs/PRODUCT.md FR-H5
- [x] Analytics dashboard endpoints (aggregates, best pillar/format/time, filters, top 10 posts with their prompts (FR-I3)) and CSV export — docs/PRODUCT.md FR-I2 FR-I3 FR-I6
- [x] Weekly learnings job, BrandLearnings editing, injection into generation prompts — docs/PRODUCT.md FR-I5
- [x] Web: analytics dashboard, learnings page, settings pages, usage bars — docs/PRODUCT.md FR-M1
- [ ] Security hardening: CSP, per-key rate limiting, pytest-socket guard, route-protection sweep, dependency audit in make lint — docs/PRODUCT.md NFR-S4 NFR-S7 NFR-T2 NFR-S9
- [ ] Tenant-isolation test sweep across every aggregate — docs/PRODUCT.md NFR-S5
- [ ] Performance: hot-path indexes with EXPLAIN tests, keyset pagination everywhere, make bench; docs/DATA_MAP.md and API changelog — docs/PRODUCT.md NFR-P1 NFR-P3 NFR-D4

## V2 — scale and depth (decide each from V1 data)

- [ ] Native MetaPublisher with OAuth, encrypted tokens, refresh, Instagram container flow and Facebook Page posting, per-brand switch from the aggregator — docs/PRODUCT.md FR-H1 FR-H2
- [ ] Native LinkedIn publisher — docs/PRODUCT.md FR-H1 FR-H2
- [ ] TikTok publisher — docs/PRODUCT.md FR-H1 FR-H2
- [ ] X publisher — docs/PRODUCT.md FR-H1 FR-H2
- [ ] Voice-over via TTSProvider with audio-driven scene timing and SRT subtitles — docs/PRODUCT.md FR-F4 FR-F5
- [ ] Music bed with ducking and loudness normalisation, bundled licensed tracks — docs/PRODUCT.md FR-F6 NFR-C3
- [ ] AiVideoProvider behind a feature flag and cost cap — docs/PRODUCT.md FR-F9
- [ ] A/B variant tracking — docs/PRODUCT.md FR-I4
- [ ] Conversion pixel and webhook attribution to posts — docs/PRODUCT.md FR-I7
- [ ] Paid campaign planner grounded in the brand's real metrics, versioned, tweakable, no fallback data — docs/PRODUCT.md FR-J1 FR-J2
- [ ] Meta Ads push of a plan as a paused campaign — docs/PRODUCT.md FR-J3
- [ ] Billing with Stripe and plan tiers — docs/PRODUCT.md §2.5
- [ ] White-label client review portal — docs/PRODUCT.md §2.5
- [ ] Multi-language posts per slot — docs/PRODUCT.md §2.5
- [ ] Comment and DM reply suggestions — docs/PRODUCT.md §2.5
- [ ] PWA for the review queue — docs/PRODUCT.md §2.5
```

### 9.3.1 Factory additions this project relies on

Two user-level skills (in `~/.claude/skills/`) make this a three-command start in an empty repo
that contains this file as `docs/PRODUCT.md`:
`/factory-seed` (Phase 0 skeleton, verified green, committed) → `/factory-install` (copies the
canonical factory from `~/.claude/software-factory/`, adapts config and `CLAUDE.md`, pastes the
backlog) → `/factory next`.

The factory copy at `software-factory/` (zip alongside this document) now contains:
`.claude/agents/designer.md` (new), and small additions to `SKILL.md` (design jobs, **Design
sign-off** step), `spec-writer.md`, `test-writer.md`, `builder.md`, `reviewer-ux.md`,
`reviewer-ui.md` so they read `design.md`. Copy that version, not the original zip.

### 9.4 Dependencies to pre-install in Phase 0

Python (`apps/api`): fastapi, uvicorn[standard], pydantic, pydantic-settings, sqlalchemy[asyncio],
asyncpg, alembic, uuid7 (or `uuid_utils`), argon2-cffi, itsdangerous, cryptography, httpx,
beautifulsoup4, lxml, readability-lxml, extruct (JSON-LD), tldextract, python-multipart, Pillow,
imageio-ffmpeg, holidays, aiosmtplib (email provider; or the SDK of the email service you pick),
structlog, opentelemetry-{api,sdk,instrumentation-fastapi,-sqlalchemy,-httpx,
exporter-otlp}, prometheus-fastapi-instrumentator, sentry-sdk, boto3, openai, anthropic, pyyaml,
jinja2 (emails), email-validator. Dev: pytest, pytest-asyncio, pytest-cov, pytest-socket,
testcontainers[postgres], moto[s3], respx, ruff, mypy, types-*, pip-audit.

Web (`apps/web`): next, react, typescript, tailwindcss, shadcn/ui deps (radix), @tanstack/react-query,
zod, date-fns-tz, openapi-typescript + openapi-fetch, lucide-react; dev: vitest,
@testing-library/react, playwright, eslint, prettier.

---

## 10. Definition of Done (per job) and production readiness (per release)

**Per job (the approver checks these):** every cited acceptance criterion has a test or a recorded
manual check; `make lint typecheck test build` green; new tables have a migration and a
tenant-isolation test; new endpoints appear in OpenAPI with the permission dependency; new jobs
are idempotent and have a crash/retry test; new providers have a `Fake*`; no example/fallback data
without `is_fallback`; no new dependency; docs touched (`CLAUDE.md` paths, `docs/PRODUCT.md`
status column if behaviour changed).

**Per release:** CI green on `main`; `make bench` within NFR-P3; Sentry clean for 24 h on
staging with fake providers then real providers on one demo brand; E2E (#58) green; security
checklist (NFR-S1..S10) walked; runbook updated; migration tested against the previous schema.

---

## 11. Risks, caveats and decisions a human must make

1. **Platform API approvals.** Instagram Content Publishing and LinkedIn Page posting need app
   review and business verification; expect 2–6 weeks. Build against the Graph API test apps and
   recorded fixtures (job #41) and ship `ExportPublisher` first so the product is useful before
   approval. TikTok/X are deferred for the same reason.
2. **Factory on Windows.** The hooks call `python3` and `settings.json` uses `"$CLAUDE_PROJECT_DIR"`;
   the gate runs `make`. Run Claude Code from Git Bash or WSL, confirm `python3 --version` and
   `make --version` work there, and that `$(cd .. && pwd)` worktree paths resolve. If `python3`
   is the Microsoft Store alias, replace it with `python` in `.claude/settings.json` before the
   first job (that file is protected afterwards).
3. **Validation time.** `make test` with Postgres + Playwright can take 5–10 min and the gate runs
   it after every build round. Keep Playwright behind `make test-e2e` (CI only) and let `make
   test` run unit/integration/API only, or raise `validationTimeoutSeconds`.
4. **Approver escalations.** Jobs #3, #5, #39, #40, #53 touch auth, tokens, publishing and
   deletion; the approver is told to escalate these. Plan to read those PRs yourself. The four
   design jobs (D1–D4) always stop for you by design.
4b. **Design job size.** D2–D4 each cover 3–5 screens with all states; if a builder exhausts its
   review rounds, split the line into two `[design]` lines rather than lowering the bar.
5. **Cost.** Real image/video/LLM calls are never made in tests, but staging with real providers
   will spend money; set workspace budgets (job #51) before pointing autopilot at a real brand.
6. **Decisions still open (product, not engineering):** pricing/quotas defaults; whether crawled
   images may be used without explicit rights confirmation (this doc says no); default autopilot
   behaviour (this doc says off); supported languages at launch; whether LinkedIn personal profiles
   (not only Pages) are in scope; which aggregator (Ayrshare is the reference; its per-post fee
   is a V2 trigger for native publishers).
7. **Stack decision to make before `/factory-seed`.** This document keeps Python (API) + TypeScript
   (web) for continuity with the existing code and your review comfort. The all-TypeScript
   alternative (Next.js + Hono/tRPC + Drizzle + pg-boss, `sharp` + `fluent-ffmpeg` for media) is
   equally capable, halves the toolchain and the gate's validation time per job, and lets one
   agent own a vertical slice end to end. Pick one and edit §3 before seeding; don't change it
   after.
8. **Aggregator dependency.** V0 publishing is only as reliable as the aggregator; keep
   `ExportPublisher` as the always-available fallback and watch their status page in the runbook.

---

## 12. Design-first phase: UI/UX brief and approval gate

### 12.1 How the factory runs a design job

```
[design] line → spec-writer (which screens/flows/states, mock data)
             → designer   (design.md: principles, tokens, flows, wireframes, states, copy, acceptance)
             → test-writer (Playwright: routes render, states reachable, copy present)
             → builder    (prototype under apps/web/app/prototype/* on apps/web/mocks/*; appends to docs/DESIGN.md)
             → reviewers  (ux + ui review against design.md; security + code as usual)
             → Design sign-off: decision.md = ESCALATE → needs-human
             → YOU: docker compose up web → http://localhost:5111/prototype → walk design.md "Acceptance"
             → /factory approve <id>  (PR opens)   |   /factory rework <id> "<changes>"
```

Nothing is approved by an agent. The approver is skipped for design jobs by design: the only
person who can say "this looks right" is you. V0 runs D1–D3 before any code job; D4 opens V1.

### 12.2 Visual direction (binding for the designer; refined in D1)

Modern, calm, clear — the way Apple designs software:

- **Content first.** Posts, images and numbers are the interface; chrome recedes. One obvious
  primary action per screen.
- **Hierarchy by type and space.** Large confident headings, a 5-step type scale (34/24/20/16/13),
  8-pt spacing grid, generous whitespace; group with spacing and subtle surface shifts before
  borders.
- **Few colours.** Warm neutral greys (light: `#FFFFFF / #F5F5F7 / #E8E8ED / #1D1D1F`; dark:
  `#000000 / #1C1C1E / #2C2C2E / #F5F5F7`), one accent (`#0A84FF` family) for primary actions
  and focus, semantic green/amber/red only for status. No decorative gradients.
- **Type.** System stack (`-apple-system, "SF Pro Text", "Segoe UI", Roboto, Inter`), tight
  tracking on display sizes, 1.5 line height on body, tabular numerals in metrics.
- **Depth, sparingly.** Radius scale 6/10/14/20 px; soft diffuse shadows only for floating layers
  (sheets, popovers, drag ghosts); translucent blurred bars where supported.
- **Motion.** 150–250 ms, standard easing, only for state changes, sheets and reorders;
  `prefers-reduced-motion` honoured.
- **Copy.** Sentence case, short labels, no jargon or exclamation marks; empty states = one
  line + one button; errors say what happened and what to do.
- **Dark mode** is a designed theme, not an inversion. **Touch + keyboard** both native: 44 px
  targets, visible focus rings, shortcuts on frequent actions (review queue: A/R/E/J/K).
- **Platform previews are pixel-honest.** The IG/FB/LinkedIn post previews mirror the real
  apps' layout, truncation ("…more") and safe zones so what you approve is what gets posted.

### 12.3 Screens the design jobs must cover

| # | Screen | Route (prototype) | Must show | Key states |
|---|---|---|---|---|
| 1 | Landing / sign in / sign up | `/prototype/auth` | value prop, email+password, invite accept | error, rate-limited |
| 2 | Onboarding wizard | `/prototype/onboarding` | URL entry → live crawl progress (pages found, profile forming) → profile review/edit → strategy defaults → connect accounts (skip allowed) → first calendar preview | crawl failed (bad URL, blocked, timeout), low-confidence fields, no website path |
| 3 | Brand list | `/prototype/brands` | cards with next post, needs-review count, health (tokens expiring) | empty (first brand CTA), 40 brands |
| 4 | Brand profile editor | `/prototype/brands/[id]/profile` | sections per profile field with confidence + evidence popover, colours/logo, tone do/don't, versions & diff, re-crawl | draft version pending, conflicting edit |
| 5 | Asset library | `/prototype/brands/[id]/assets` | grid, filters (source, tag, type), upload drop-zone with progress, detail sheet (alt text, crops, versions, rights) | empty, upload error, rights unconfirmed |
| 6 | Strategy | `/prototype/brands/[id]/strategy` | objective, platforms, cadence per platform, pillars (editable), language, content mix | defaults proposed, autopilot toggle (off) |
| 7 | Calendar | `/prototype/brands/[id]/calendar` | month/week, slot chips (platform, pillar, status), drag to move, slot sheet, "generate all" with progress | empty horizon, generating, slot failed |
| 8 | Review queue | `/prototype/review` | phone-first card stack + desktop split view, platform-accurate preview, flags, approve/reject/edit, keyboard shortcuts, bulk select | empty ("all caught up"), 1, 25 items, flagged item |
| 9 | Post detail | `/prototype/posts/[id]` | variants per platform, visual plan, review history, schedule, publish attempts, live link, metrics | failed publish with reason, published, scheduled |
| 10 | Video preview | `/prototype/posts/[id]/video` | script scenes, template picker, preview frame, voice/music toggles, render progress | rendering, failed, cancelled |
| 11 | Analytics overview | `/prototype/brands/[id]/analytics` | KPI tiles, trend, best pillar/format/time, top posts, filters, export | no data yet, partial platforms |
| 12 | Learnings | `/prototype/brands/[id]/learnings` | current learnings text, history, pin/edit | empty |
| 13 | Campaign plan | `/prototype/brands/[id]/campaigns` | plan sections, regenerate with tweak, versions | provider error |
| 14 | Settings | `/prototype/settings/*` | workspace, members & roles, API keys (shown once), social accounts (aggregator connect, status, reconnect), usage & quotas, notifications/webhooks, danger zone | key created, token expiring, quota near limit |
| 15 | Photo request page (public, phone) | `/prototype/p/[token]` | shot list from the vertical, camera-roll multi-select, per-file progress, "done" screen | expired (410), PIN, upload error, 30-file cap |
| 16 | Approval email + landing pages | `/prototype/email/digest`, `/prototype/a/[token]` | digest with per-post preview and Approve/Skip, "approved" / "already approved" / "post changed — approve again" pages | stale token, used token |

V0 design jobs cover screens 1–10, 15–16 (D1–D3); D4 (V1) covers 11–14.

Cross-cutting (D1 + D4): app shell, command palette (⌘K), toasts, confirm dialogs, skeletons,
offline/timeout banner, 404/500 pages.

### 12.4 Mock data the prototype ships with

`apps/web/mocks/`: 3 workspaces; brands "Nori Kitchen" (restaurant, 40 posts, connected IG+FB),
"Pulse Club" (nightlife, 3 posts, LinkedIn only, token expiring), "Fresh Start" (new, 0 posts, no
website); posts in every status; a failed publish; metrics for 90 days; a crawl in progress and a
failed crawl; an over-quota workspace. Every state in §12.3 must be reachable by navigation alone.

### 12.5 What you check before `/factory approve` (the designer copies this into Acceptance)

1. Every route in §12.3 renders at phone (375 px) and desktop (1280 px) with no horizontal scroll.
2. Each listed state is reachable from the UI and reads clearly.
3. Light and dark both look designed; contrast passes AA (reviewer-ui records the check).
4. Keyboard only: you can complete onboarding and approve a post without a mouse.
5. The review queue approval takes ≤ 3 interactions per post on a phone.
6. Copy is sentence case, plain, consistent; no lorem ipsum.
7. `docs/DESIGN.md` describes what you see (tokens, components, screens) — later jobs will be
   held to it.

---

*Appendix: mapping from the current repo to the new one*

| Current | New home |
|---|---|
| `services/crawler.py` | jobs #13–14 (`services/brand_intake/crawl.py`, `extract.py`) via `SafeHttpClient` |
| `services/brief.py` verticals | `services/strategy/verticals.yaml` (#16) + PromptSpec (#23) |
| `services/captions.py` | post generation (#23) |
| `services/campaign.py` | `services/campaign/` (#49) |
| `services/video.py` (moviepy) | `providers/video/ffmpeg_slideshow.py` (#28–31) |
| `providers/openai_images.py` | `providers/image/openai.py` (#22); edit → #27 |
| `services/manifests.py` + `latest.json` | Postgres aggregates (`Post`, `Asset`, `CampaignPlan`) |
| `/image/improve` | `POST /v1/assets/{id}/improve` (#27) |
| `_require_token` | sessions + API keys (#3–5) |
| `logging_config.py` | structlog + OTel (#1, #11) |
