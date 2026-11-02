# Backlog

`/factory next` builds the first unchecked item and checks it off with its job id.
Every item cites docs/PRODUCT.md; read the cited FR/NFR ids and §3 (architecture) first.
`[design]` items run the designer and stop for human approval in the browser (docs/PRODUCT.md §12). Design first: they run one at a time, in order, and together build the whole clickable prototype; nothing else is claimed until all of them are merged.
Releases are sequential: do not claim a V1 item before V0's exit criterion (§2.5) holds.

## V0 — one real brand posting weekly

- [x] [design] Design system and app shell: light/dark tokens, type scale, spacing, radii, motion, base components, app shell with sidebar/top bar/brand switcher/phone nav, and a /prototype/styleguide page; start docs/DESIGN.md — docs/PRODUCT.md §12.2 FR-M3 FR-M5 → 001-design-system-shell
- [x] [design] Onboarding and brand screens as a clickable prototype on mock data: auth, onboarding wizard (URL → crawl progress → profile review → strategy defaults → connect accounts via aggregator → photo request → first calendar), brand list, brand profile editor, asset library, public phone-first photo request page — docs/PRODUCT.md §12.3 screens 1–6 and 15 → 002-onboarding-brand-screens
- [x] [design] Plan, review and approve screens as a clickable prototype on mock data: calendar month/week with drag and generate, phone-first review queue with keyboard shortcuts and platform-accurate previews, post detail with variants/attempts/clicks, video preview, approval email digest and its landing pages, social accounts settings — docs/PRODUCT.md §12.3 screens 7–10, 14 (social accounts), 16 → 002-onboarding-brand-screens
- [x] [design] Insight and settings screens as a clickable prototype on mock data: analytics overview, learnings, settings (workspace, members, API keys, usage/quotas, notifications/webhooks), client review link page, notification and empty/error patterns — docs/PRODUCT.md §12.3 screens 11–14 → 002-onboarding-brand-screens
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
- [ ] Caption and image variants, and regenerate-with-feedback — docs/PRODUCT.md FR-E6 FR-E8
- [ ] Video: three YAML templates, preview frame, LLM scene script (text-only scenes) — docs/PRODUCT.md FR-F3 FR-F7
- [ ] Weather outlook in calendar context and rolling-horizon top-up job for autopilot brands — docs/PRODUCT.md FR-D6 FR-D5
- [ ] Autopilot silent-approval window, off by default, audited — docs/PRODUCT.md FR-G4
- [ ] Second providers: Anthropic text and Stability image, per-workspace routing with 422 on unsupported combinations — docs/PRODUCT.md FR-E7 NFR-R4 NFR-R7
- [ ] LinkedIn Page via the aggregator with LinkedIn variant rules — docs/PRODUCT.md FR-H8
- [ ] Messenger interface (Fake + WhatsApp provider) for photo requests and one-tap approvals — docs/PRODUCT.md FR-N1 FR-G7
- [ ] Client review links: signed, expiring, approve and comment only — docs/PRODUCT.md FR-G5
- [ ] On-demand transcode to platform media specs — docs/PRODUCT.md FR-H5
- [ ] Analytics dashboard endpoints (aggregates, best pillar/format/time, filters) and CSV export — docs/PRODUCT.md FR-I2 FR-I6
- [ ] Weekly learnings job, BrandLearnings editing, injection into generation prompts — docs/PRODUCT.md FR-I5
- [ ] Web: analytics dashboard, learnings page, settings pages, usage bars — docs/PRODUCT.md FR-M1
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
