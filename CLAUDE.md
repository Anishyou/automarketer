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
make seed             # demo workspace on PROVIDERS=fake (python -m app.seed; refuses PROVIDERS=real)
```
`make seed` prints the sign-in URL and the demo login, `app.seed.DEMO_EMAIL` / `app.seed.DEMO_PASSWORD`
(public, so only local or throwaway stacks). Operators: `docs/RUNBOOK.md`.

## Dev server
```bash
PORT=5110 make dev-api    # → http://localhost:5110  (docs at /docs)
PORT=5111 make dev-web    # → http://localhost:5111  (NEXT_PUBLIC_API_URL from env)
make dev-worker           # python -m app.worker
```
Agents pass `PORT` explicitly. Use `PROVIDERS=fake` (default in `.env.example`) so no real
LLM/image/social calls happen locally. A bad env stops the API (and worker) at startup with
`Invalid configuration:` and one line per offending variable; under `make dev-api` the reloader
then idles, so fix the env and restart.
`SENTRY_DSN` unset (or empty) means Sentry is off. `OTEL_EXPORTER_OTLP_ENDPOINT` unset means no traces are recorded. `WEATHER_API_KEY` unset (or empty) means real calendars plan without the weather. `METRICS_TOKEN` unset means `GET /metrics`
answers 404; when set (at least 32 characters) a scraper sends `Authorization: Bearer <token>`.
Storage env: `STORAGE_BACKEND` (`local` default, or `s3`), `STORAGE_LOCAL_ROOT` (default under the
temp dir), `STORAGE_SIGNING_KEY` (local signed URLs, at least 32 chars; random per process when unset),
`PUBLIC_API_URL`, and for s3 `S3_BUCKET` (required), `S3_ENDPOINT_URL`, `S3_REGION`; AWS
credentials come from the standard `AWS_*` env vars.
Provider env: `PROVIDERS` (`fake` default, or `real`), `OPENAI_API_KEY` (required with `real`),
`ANTHROPIC_API_KEY`, `STABILITY_API_KEY` (each needed when a provider variable names it, and what lets a workspace
choose it), `TEXT_PROVIDER` (`openai` default, or `anthropic`), `TEXT_MODEL` (default `gpt-6-luna`), `IMAGE_PROVIDER`
(`openai` default, or `stability`), `IMAGE_MODEL` (default `gpt-image-2.6-flare`), and `TEXT_FALLBACK_PROVIDER`/
`TEXT_FALLBACK_MODEL` and `IMAGE_FALLBACK_PROVIDER`/`IMAGE_FALLBACK_MODEL` (both of a pair or neither); every model must
be priced for its provider (`PRICES`, `IMAGE_PRICES`); `fake` checks the models at startup but doesn't use them.
Web env: `NEXT_PUBLIC_API_URL` (inlined by `next build`) and, with `STORAGE_BACKEND=s3`, `MEDIA_ORIGIN` (read at
runtime by the web server; the exact origin of the signed S3 URLs, or the Content-Security-Policy blocks them).
Email env (photo requests): `PUBLIC_WEB_URL` (default `http://localhost:5111`, an exact origin; the
links point there), `EMAIL_FROM` and `SMTP_HOST` (both required with `PROVIDERS=real`), `SMTP_PORT`
(default 587, STARTTLS), `SMTP_USERNAME`, `SMTP_PASSWORD`; `fake` ignores all but `PUBLIC_WEB_URL`.
WhatsApp env (photo requests, approvals): `WHATSAPP_PHONE_NUMBER_ID` and `WHATSAPP_ACCESS_TOKEN` (both or neither; unset
means email only), `WHATSAPP_API_VERSION` (default `v24.0`); Meta must have approved the templates in `docs/RUNBOOK.md`.
Approval links: `APPROVAL_LINK_KEY` (required with `PROVIDERS=real`, at least 32 characters; the api and the
worker must share it) signs the approval email's one-tap links; `fake` without it uses a fixed development key.
Short links: `APP_LINK_DOMAIN` (optional, an exact origin; defaults to `PUBLIC_API_URL` and must reach the API);
published links look like `<origin>/l/<code>`.
Publishing env (FR-H8, NFR-S6): `TOKEN_ENCRYPTION_KEY` (exactly 32 bytes in strict standard base64, e.g.
`openssl rand -base64 32`; encrypts stored aggregator profile keys), `AGGREGATOR_API_URL` (an exact
`https://host[:port]` origin), `AGGREGATOR_API_KEY` (header-safe: printable ASCII, no spaces or line breaks),
`AGGREGATOR_DOMAIN`, `AGGREGATOR_PRIVATE_KEY`: all five
required with `PROVIDERS=real` and format-checked whenever set. `fake` publishes to the in-process
`FakeAggregator` and, with `TOKEN_ENCRYPTION_KEY` unset, uses a fixed fake-mode key. With `PROVIDERS=real` and
`STORAGE_BACKEND=local` the aggregator fetches media from signed URLs, so `STORAGE_SIGNING_KEY` is required and
`PUBLIC_API_URL` must be a public https origin (not `localhost`, `127.0.0.1` or `[::1]`).
Daily caps per workspace per UTC day (FR-L3), each 1 to 100000: `CAP_POSTS_PER_DAY` (default 50),
`CAP_RENDERS_PER_DAY` (20), `CAP_REQUESTS_PER_DAY` (1000). Monthly budget per workspace: `CAP_BUDGET_USD_PER_MONTH`
(default 50); a workspace's own `monthly_budget_usd` only lowers it.

How a human runs it (design sign-off): `docker compose up web` → http://localhost:5111/prototype
(hot reload from the worktree; no API needed).

## Validation
Identical to `factory/factory.config.json`:
```bash
make lint        # ruff check + ruff format --check + eslint/prettier + pip-audit + pnpm audit (AUDIT=0 skips audits offline)
make typecheck   # mypy --strict (apps/api) + tsc --noEmit (apps/web)
make test        # pytest --cov in one process per CPU, at most 4 (needs postgres from compose; testcontainers fallback) + vitest
make build       # docker build api + next build
```

## Tests
- API: `apps/api/tests/{unit,integration,api}`; pytest-asyncio auto mode; fixtures in
  `tests/conftest.py` (`db_session` with rollback, `client` httpx ASGI, `fake_providers`,
  `workspace`, `user`, `api_key`, `auth_client` (app whose `get_db` is `db_session`, https base URL so
  Secure cookies round-trip)). Run one file: `cd apps/api && uv run pytest tests/api/test_posts.py -q`.
- No network in tests (`pytest-socket`); every provider has a `Fake*` in `app/providers/*/fake.py`.
- Web: `apps/web/**/*.test.tsx` (vitest, in `make test`), `apps/web/e2e/*.spec.ts` (playwright, `make test-e2e`, CI only).
  Playwright also starts the API (port 5110) for `e2e/auth-smoke.spec.ts`, so Postgres must be up
  and migrated (`make migrate`) first. `e2e/v0-journey.spec.ts` is the V0 journey (NFR-T3).
  Playwright now also starts `tests.e2e.worker`: the real worker with HTTP handlers on the
  `example.com` fixture site, digests written to the `E2E_OUTBOX` JSONL, and a 1 s tick. The tick also runs
  035's once-per-UTC-day retention purge on the worker's database, and writes posts for the slots in the next 8 days
  (the V0 journey turns `auto_write` off after sign-up and writes its posts with Write posts).
  `tests.e2e.ctl` offers `digest-due`, `publish-due`, `short-link` and `invite-link`. Both tools run only with
  `PROVIDERS=fake` and a loopback `DATABASE_URL`. Locally, stop `make dev-worker` before
  `make test-e2e`, or it claims the journey's jobs without the fixture site.
- E2E specs import `test` and `expect` from `e2e/fixtures.ts`, never `@playwright/test`: it fails a test when the
  Content-Security-Policy blocked anything.
- Name tests after the acceptance criterion: `test_fr_b2_rejects_private_ip`.
- `make test` runs the API suite through `python -m tests.parallel`: each process takes every nth test
  (`TEST_SHARD`, in `tests/conftest.py`) on a database it creates and drops, so a test must not rely on another one
  having run before it.
- `make bench` (`python -m tests.bench`, NFR-P1/P3) measures the performance targets in a throwaway database next to
  `DATABASE_URL`'s (`PROVIDERS=fake`, loopback only) and exits 1 when one is missed; run it alone on the machine.
  `tests/bench/data.py` `fill` writes its big workspace, which `tests/integration/test_query_plans.py` reads too: a new
  list or dashboard route gets a line in its `ROUTES`, and a new big table one in `BIG`.
- `tests/integration/test_tenant_isolation.py` (NFR-S5) reads the routes, tables and id fields from the app and fails on
  one it doesn't cover: a new table with a `workspace_id` needs a row in its `seed()`, and a new uuid query or body field a
  test with another workspace's id plus an `ID_FIELDS` entry.

## Conventions
- Routers parse and respond only; logic in `app/services`; providers behind interfaces in
  `app/providers`; long work is a job in `app/workers/handlers`.
- Errors: raise `AppError(code, status, message)`; never return example/fallback data without
  `is_fallback=true`.
- Authorization: every router outside `health`/`auth` declares
  `dependencies=[Depends(authorize(read=…, write=…))]` and gets the workspace from the `{workspace_id}`
  path parameter; routes for a workspace-owned resource (`/v1/jobs/{job_id}`) get it from that row
  through `authorize(..., resource=Job)` (unknown, foreign and malformed ids all give 404
  `job_not_found`); a multi-word resource takes a snake_case parameter and code
  (`resource=CalendarSlot`: `{calendar_slot_id}`, `calendar_slot_not_found`). A new public route is added to `PUBLIC` in `tests/api/test_route_protection.py`
  in the same PR. Never use `include_in_schema=False`.
- Jobs: enqueue with `JobQueue.enqueue(db, workspace_id=…, type=…, payload=…)` inside the caller's
  transaction (it never commits); a job type is a handler in `app/workers/handlers/` registered in
  `HANDLERS`. Handlers must be idempotent (NFR-R1), use `dedupe_key` for one-per-thing jobs, and
  call `ctx.raise_if_cancelled()` between steps.
- Call LLMs only through `ProviderRegistry.structured()` (this is the `TextProvider.structured()`
  FR-B4 refers to); it records a `UsageRecord` per call; add a model to `PRICES` before using it.
- Caps (FR-L3): charge them only through `quotas.charge(engine, workspace_id, kind, limit)`; a job
  that raises `quota_exceeded` goes `dead` without a retry, except `video_render`, which falls back to
  one photo (outcome `fallback`, code `quota_exceeded`) and ends `succeeded`. A job that renders a video calls
  `quotas.charge(engine, workspace_id, "renders", get_settings().cap_renders_per_day)` before
  `VideoProvider.render`.
- Logging: `log.info("event_name", key=value)` (structlog); never log secrets or payloads.
- Outbound HTTP: fetch every external URL with `SafeHttpClient` (SSRF guard on every hop, ≤ 5
  redirects, size/time caps, per-host rate); never import `httpx` or another HTTP client elsewhere
  in `app/`. Tests pass a fake `resolver` (hosts → public IPs such as `93.184.216.34`) and an
  `httpx.MockTransport`.
- Crawling: crawlers identify as `AutoMarketerBot/1.0 (+PUBLIC_API_URL)` and check robots.txt with
  `brand_intake.robots.Robots` (RFC 9309 matching) on a robots.txt fetched through `SafeHttpClient`;
  never `urllib.robotparser` (first-match rules, literal `*`/`$`, and `read()` fetches outside it).
  Registrable domains come from the offline `TLDExtract(suffix_list_urls=(), cache_dir=None)`. Raw
  crawl data lives in `crawl_pages` for 30 days. Page HTML is read only by streamed `html.parser`
  readers (chunked, event-capped, deadline-checked); never `beautifulsoup4`, `readability-lxml` or
  `extruct` on it. Crawled images are decoded by Pillow only behind the format allowlist and the
  pixel cap (`brand_intake.extract`), after the robots.txt of their origin allows them.
- Migrations: `cd apps/api && uv run alembic revision --autogenerate -m "<slug>"`, review the file,
  forward-only (new revisions keep the template's raising `downgrade()`).
- Commits: short imperative one-liners, one per piece of work.
- Security headers (NFR-S4): the API's are `SECURITY_HEADERS` in `app/core/middleware.py`; the web app's are in
  `apps/web/next.config.ts`, and its Content-Security-Policy in `apps/web/lib/csp.ts`, sent by `apps/web/middleware.ts`
  with a nonce per request. An inline `<script>` needs the nonce (`x-nonce` request header); a new outside origin
  needs a directive there. Pages are never prerendered, because a nonce needs a request.
- Request limits (NFR-S7): `current_session` charges `rate_limit.limit_requests` per user on every signed-in route
  (300 at once, then 5 a second) and `caller` per API key.
- API keys (FR-A4): `authorize` accepts `Authorization: Bearer am_live_…` as well as the session cookie (a bearer
  header decides alone). A key reaches only its own workspace, needs the permission in its own role and in its
  creator's current one, and the `Membership` it yields is its creator's. Pass `allow_keys=False` for a route that
  only a signed-in person may call, such as managing keys.
- UI: follow `docs/DESIGN.md` (shadcn components, design tokens, copy); no one-off colours or
  components; phone width first for the review queue. Design jobs (`[design]` lines) append their
  screens to `docs/DESIGN.md` and build them under `apps/web/app/prototype/`.

## Important paths
- `docs/PRODUCT.md` — requirements, architecture, backlog (read first)
- `docs/DESIGN.md` — the approved design system and screens (binding for web changes)
- `docs/API_CHANGELOG.md` — the `/v1` contract's versions (`API_VERSION` in `apps/api/app/main.py`): a changed
  `openapi.json` adds a line; `docs/DATA_MAP.md` — every table's personal data, period and receivers: a new table gets a row
- `docs/RUNBOOK.md` — the operator guide (run, deploy, env table, limits and retention, backups, incidents)
- `apps/web/app/prototype/`, `apps/web/mocks/` — clickable prototype and its fixtures
- `apps/api/tests/e2e/` — the V0 journey's e2e worker launcher (`worker.py`, `OutboxEmail`) and control CLI (`ctl.py`)
- `apps/web/components/shell/` — the app shell (data in as props); `/prototype/styleguide` — the living styleguide
- `apps/web/lib/api/` — the typed API client (`api` in `client.ts`; the only way the web calls the API).
  `openapi.json` and `schema.d.ts` are generated: run `pnpm gen:api` in `apps/web` after any API
  schema change; drift tests in `make test` fail otherwise. `apps/api/app/openapi_export.py` writes
  `openapi.json`.
- `apps/web/app/(app)/` — the session-gated shell (`GET /v1/me`; 401 → `/auth`, set once in
  `app/providers.tsx`); `apps/web/app/(public)/auth/` — the real sign in / sign up page;
  `apps/web/app/(public)/p/[token]/` — the real public photo request page (`PhotoRequestScreen` on the
  API; uploads with progress through `lib/api/upload.ts`); `apps/web/app/(public)/a/[token]/` — the real approval
  landing page (`ApprovalScreen` in `components/approval/approval-screen.tsx` on `POST /v1/approval-links/{token}`,
  sent once per page load and only while the page is visible)
- Real brand screens on the API, each a shared screen in `components/` with data and async
  callbacks as props (the prototype passes fixtures and simulated callbacks):
  `apps/web/app/(public)/onboarding/` — the onboarding wizard (`OnboardingWizard`);
  `apps/web/app/(app)/brands/[id]/profile/` — the brand profile editor (`ProfileEditor`);
  `apps/web/app/(app)/brands/[id]/assets/` — the asset library (`AssetLibrary`, uploads with
  credentials through `upload(…, withCredentials)`); `apps/web/lib/api/jobs.ts` — `useJob(jobId)`,
  `GET /v1/jobs/{job_id}` polled every second until the job finishes (FR-K2; `jobQuery` to
  prefetch); `apps/web/lib/api/profile.ts` — `toFields`/`toPatch` between the API profile and the
  view's `ProfileFields`
- `apps/web/app/(app)/brands/` — the brand list (`BrandList` in `components/brand/brand-list.tsx`, the Wall of
  `FeedRow`s with `tiles="photos"` and the List; a brand without a saved profile is a "Setting up" row);
  `apps/web/lib/api/brands.ts` — `useBrands(workspaceIds)` (every page of every workspace, one query shared with the
  shell switcher in `app/(app)/layout.tsx`) and `toBrand`
- `apps/web/app/(app)/review/` — the review queue (`ReviewQueue` in `components/post/review-queue.tsx`,
  with `edit-form.tsx`, `reject-dialog.tsx` and `photo-picker.tsx`; the prototype passes fixtures);
  `apps/web/lib/api/review.ts` — `toReviewPost` and `toPostEdit(opened, draft, tz)` (the PATCH body:
  only changed fields, the time from the brand zone); `apps/web/lib/api/assets.ts` — `toAsset`
- `apps/web/app/(app)/brands/[id]/strategy/` — the strategy page (`StrategyScreen`);
  `apps/web/app/(app)/brands/[id]/calendar/` — the calendar (`CalendarScreen`: slots as text cards in
  the brand zone from `GET …/calendar`, generation through its job; a future slot without a post moves by
  drag or the Sheet's Move post through `PATCH /v1/calendar-slots/{calendar_slot_id}`, at once, put back when refused;
  Add post, New idea and Remove post are its optional `slotEditing` prop, `SlotEditing` in
  `components/brand/add-post-sheet.tsx`, not passed for a viewer; a slot's post links to Review or, past review, to
  its page; a line says until when the drafts are held);
  `apps/web/lib/api/strategy.ts` — `toStrategy`/`toStrategyIn`/`toSlot` between the API and the view
  types, `useStrategy` (load, edits, one pillar suggestion per visit; a save PATCHes a changed brand country, then
  PUTs) shared by the strategy page and the onboarding wizard (which passes the browser's country as the guess), `strategyQuery`, `useBrandHeader` (masthead from the profile);
  `apps/web/lib/api/workspace.ts` — `workspaceQuery` (`auto_write`);
  `apps/web/lib/countries.ts` — `countries` (the codes of the API's `holidays` library, kept equal by
  `tests/unit/test_countries.py`) and `browserCountry`
- `apps/web/app/(app)/posts/[id]/` — the post page (`PostDetail` in `components/post/post-detail.tsx`, with
  `BackLink` and `TryAgainBanner`): `GET /v1/posts/{post_id}` and `…/attempts`, then the brand header and zone
  (`GET …/calendar`), and `GET /v1/posts/{post_id}/metrics` (034) and `…/clicks` (033) only once a variant is live;
  Retry calls publish-now and polls every 2 s for up to 2 minutes; Remove (FR-H6, `onRemove`) confirms in an
  AlertDialog, calls `unpublish` and writes the answer into the cached attempts before refetching them;
  a `rejected` or `generating` post follows its `pending_job_id` with `useJob` and offers Try again (`retryPost`) once
  that job ended and the post still waits for it (`rewrite` prop);
  `apps/web/lib/api/post-detail.ts` — the reads, `toDetail`/`toPublish`/`toResults` (attempt-keyed live and export
  links, http(s) only; `removable`/`removed`, `allRemoved`), `publishNow` and `unpublish`
- `apps/web/app/(app)/posts/[id]/video/` — the video page (`VideoEditor` in `components/post/video-editor.tsx`, with the
  drawn scene as its `frame` prop; the prototype draws it with CSS); `apps/web/lib/api/video.ts` — `getVideo`,
  `getFrame` (a data URL) and `renderVideo`
- `apps/web/app/(app)/settings/social-accounts/` — social accounts for `?brand={id}` (`SocialAccountsSettings` in
  `components/settings/social-accounts-settings.tsx`; `SettingsHeader`/`Rows` in `components/settings/section.tsx`):
  032's `GET …/social-accounts`, one `POST …/sync` per visit (and on a back/forward-cache return), `POST …/connect`
  with `{"return_to":"settings"}`; `lib/api/social-accounts.ts` — the one client for both
  (`socialAccountsQuery`, `useSocialAccountsSync`: only the latest sync applies, `connectSocialAccount`: the URL or
  the toast). The onboarding wizard's Accounts step (`useAccounts` in `app/(public)/onboarding/api-onboarding.tsx`)
  lists and syncs on every arrival; its Connect opens a new window, calls connect and points the window at the partner,
  and each return to the tab sends one sync until that account is connected; `apps/web/app/(app)/settings/` — the `/settings` index (`settings-index.tsx`: `SectionList` from
  `components/settings/section.tsx` with Social accounts for the shell's brand, `useShellBrand()` from
  `components/shell/app-shell.tsx`, Members, API keys and Usage)
- `apps/web/app/(app)/settings/api-keys/` — API keys for the workspace of the shell's brand (`ApiKeysSettings` in
  `components/settings/api-keys-settings.tsx`; the prototype passes fixtures); `apps/web/lib/api/api-keys.ts` —
  `apiKeysQuery`
- `apps/web/app/(app)/settings/usage/` — usage and the monthly budget (`UsageSettings` in
  `components/settings/usage-settings.tsx`, `usageQuery` in `lib/api/usage.ts`)
- `apps/web/app/(app)/settings/workspace/` — name, default time zone, AI images and banned words (`WorkspaceSettings` in
  `components/settings/workspace-settings.tsx`); `apps/web/app/(app)/settings/notifications/` — the digest of the
  shell's brand and who gets it (`EmailSettings` in `components/settings/email-settings.tsx`), and the webhooks
  (`WebhooksSettings` in `components/settings/webhooks-settings.tsx`, `webhooksQuery` in `lib/api/webhooks.ts`)
- `apps/web/app/(app)/settings/client-links/` — client review links for the shell's brand (`ClientLinksSettings` in
  `components/settings/client-links-settings.tsx`, `clientLinksQuery` in `lib/api/client-links.ts`);
  `apps/web/app/(public)/c/[token]/` — the client's public page (`ClientReviewScreen` in
  `components/approval/client-review-screen.tsx`); `lib/api/approval-post.ts` — `toApprovalPost`, shared with `/a/[token]`
- `apps/web/app/(app)/settings/members/` — members and invites (`MembersSettings` in
  `components/settings/members-settings.tsx`, `membersQuery` in `lib/api/members.ts`);
  `apps/web/app/(public)/invite/[token]/` — the public invite page (`AuthScreen` with `invite` and `onDecline`)
- `apps/web/lib/api/me.ts` — `meQuery` and `useMembership(brandId?)`: the membership (role) in the workspace of that
  brand, else of the shell's brand. Never read a role from `memberships[0]`
- `apps/web/app/(app)/brands/[id]/analytics/` — the dashboard (`AnalyticsScreen` in
  `components/insights/analytics-screen.tsx`): `GET …/analytics/overview` (first without a window; its `to`
  gives the server's today), then the window's and the previous window's overview and breakdown and the top posts in one
  query, the 90-day breakdown for What works best, the social accounts for the platform Select and the disconnected
  Banner, `GET …/posts?status=published|exported&limit=1` and the overview's `posts_published` for the empty state;
  `apps/web/lib/api/overview.ts` — `windows`, `shift`, `overviewTiles`, `getOverview`; `apps/web/lib/api/insights.ts` —
  `getBreakdown`, `getTopPosts`, `getCsv`, `toBest`, `toTrend`
- `apps/web/app/(app)/brands/[id]/learnings/` — the learnings (`LearningsScreen` in
  `components/insights/learnings-screen.tsx`; the prototype passes fixtures); `apps/web/lib/api/learnings.ts` —
  `learningsQuery`, `toLearnings`

- `apps/api/app/core/settings.py` — env config (`Settings`, `get_settings()`, `ConfigError`)
- `apps/api/app/core/errors.py` — `AppError` and the error envelope
- `apps/api/app/core/safe_http.py` — `SafeHttpClient`, `FetchError`, `FetchResponse`, `is_public_ip`;
  the only outbound HTTP client; `post()`, `delete()` and `get(follow_redirects=False)` never follow a redirect (a
  3xx is returned), so credential headers stay on the vetted host
- `apps/api/app/core/logging.py` — structlog JSON logging (`configure_logging`)
- `apps/api/app/core/sentry.py` — `init_sentry` (api and worker) and `scrub_event` (request reduced to
  its method, user to its id, emails and URL credentials masked; `AppError` is never reported)
- `apps/api/app/core/tracing.py` — traces (NFR-O2): `span(name, kind, *, root, parent, **attributes)` is the only way to
  make a span (no auto-instrumentation: it would record URLs and tokens; never pass a URL, a prompt or an email);
  `X-Trace-Id` and the logs' `trace_id` from `RequestContextMiddleware`; `Job.trace_parent`, written by
  `JobQueue.enqueue`, puts a job in the trace of the request or job that queued it
- `apps/api/app/api/metrics.py` — `GET /metrics` behind `METRICS_TOKEN` (bearer): `http_request_duration_seconds`,
  `automarketer_jobs{type,status}`, `automarketer_queue_depth{type}`, `automarketer_queue_oldest_age_seconds`;
  one registry per app in `app/core/metrics.py`
- `apps/api/app/core/permissions.py` — the permission matrix (`Permission`, `MATRIX`, `allows`)
- Auth: `apps/api/app/core/security.py` (password hashing, session tokens, `SecretBox`/`secret_box`/
  `SecretUnreadable`: AES-256-GCM for stored secrets), `apps/api/app/db/session.py` (`get_db`), `apps/api/app/api/deps.py` (`current_user`, `authorize`, `auth_ip_limit`), `apps/api/app/services/auth.py` / `rate_limit.py`
- API keys: `ApiKey` in `app/domain/accounts.py` (`api_keys`, the SHA-256 only), `apps/api/app/services/api_keys.py`
  (`create`, `list_active`, `revoke`, `authenticate`; at most `MAX_KEYS` (25) active per workspace, `last_used_at`
  written at most once a minute), `apps/api/app/api/api_keys.py` (`GET/POST /v1/workspaces/{workspace_id}/api-keys`,
  `DELETE /v1/api-keys/{api_key_id}`)
- Workspace settings (FR-L4): `Workspace.timezone` (NULL = none; what a new brand starts in, else UTC) and
  `Workspace.banned_words` (checked by the gate in `check_variant` and named in the post prompt, for posts written or
  edited from then on), set by `PATCH /v1/workspaces/{workspace_id}`; `Membership.approval_emails` (default true: gets
  the digest), set by `PATCH /v1/memberships/{membership_id}`, the owner's too; `GET /v1/brands/{brand_id}` reads a brand's settings
- Webhooks (FR-G6): `Webhook` in `app/domain/webhooks.py` (`webhooks`, the secret as a `SecretBox` blob under
  `secret_aad(id)`), `apps/api/app/services/webhooks.py`: `enqueue(s, post_id, event)` in the transaction that changed
  the post (a savepoint, never raises), called where a post becomes ready to review (`post_generation.generate`,
  `review.regenerate`, `video_render`), is published or fails (`publishing.settle`, `scheduler._reconcile`; never for
  `exported`); one `webhook_delivery` job per address, its id the delivery id, claimed only when no other
  work is due; `signature`; `failures` at `OFF_AFTER` (50) in a row switch an address off until a test gets through; an address may hold a secret,
  so log and audit only its host. Router `apps/api/app/api/webhooks.py` (`GET/POST
  /v1/workspaces/{workspace_id}/webhooks`, `DELETE /v1/webhooks/{webhook_id}`, `POST …/test`; no API keys)
- Members and invites (FR-A3/A5): `Invite` in `app/domain/accounts.py` (`invites`, one open per (workspace, email), the
  SHA-256 of its token only; the row is deleted on accept, decline, cancel or a new invite), `apps/api/app/services/invites.py` and `members.py` (the owner's row is fixed: 409 `owner_fixed`; removing a member revokes their keys and cancels the invites they sent),
  router `apps/api/app/api/members.py` (`GET /v1/workspaces/{workspace_id}/members`, `POST …/invites`, `PATCH`/`DELETE
  /v1/memberships/{membership_id}` and `/v1/invites/{invite_id}`, and the public `/v1/invite-links/{token}`,
  `…/accept`, `…/decline`; no API keys)
- Workspace export and deletion (FR-L5, NFR-C4): `Workspace.delete_after` (NULL = not planned) and
  `not_deleting(workspace_id_col)` in `app/domain/accounts.py`: every query that starts work for a workspace (the queue's
  claim, each tick step, a public link) must filter on it. While a deletion is planned only the owner has a membership;
  their reads work and their writes answer 409 `workspace_deleting` unless the route passes `authorize(…,
  while_deleting=True)`. `app/services/workspace_deletion.py` (`plan`, `cancel`, `run_due` in the worker's tick after
  `GRACE`), `app/services/workspace_export.py` (the `workspace_export` job; a new workspace table goes in `EXPORTED` or
  `LEFT_OUT`, a column that proves something in `HIDDEN`; tests fail otherwise), router `app/api/workspace_data.py`
  (owner only, no API keys); web `apps/web/app/(app)/settings/data/` with `components/settings/data-settings.tsx`
  (`DataSettings`, and `DeletionBanner`, which the app layout shows on every page) and `lib/api/workspace-data.ts`
- Audit log (FR-A6): `AuditEvent`/`AuditAction` in `app/domain/audit.py` (`audit_events`, kept 1 year by retention),
  `audit.record(db, workspace_id, action, actor_id, **details)` in `app/services/audit.py`, called in the action's own
  transaction (it never commits; `actor_id` None for the system; the API key comes from `db.info`, set by `deps.caller`);
  `GET /v1/workspaces/{workspace_id}/audit`. A new security-relevant action adds its name to `AuditAction` and a call
- `apps/api/app/db/base.py` — `Base` (UUIDv7 ids, timestamps) and the `WorkspaceScoped` mixin
- `apps/api/app/domain/` — models per aggregate; import new model modules in `app/domain/__init__.py`
- `apps/api/app/providers/*/base.py` — provider interfaces
- `apps/api/app/providers/storage/` — object storage (`Storage`, `asset_key`/`validate_key`, `build_storage`); storage keys come only from `asset_key`, never from a supplied name
- `apps/api/app/providers/registry.py` — `ProviderRegistry` (routing, usage records, failover, one retry on invalid output), `build_registry`,
  `Route`, `choices(settings)` (FR-E7: the instance's routes, every priced model of a provider with a key). A call without
  a `provider` takes the workspace's `text_provider`/`text_model` (or `image_…`; NULL = the instance's), set through
  `text_route`/`image_route` of `PATCH /v1/workspaces/{workspace_id}` (422 `unsupported_provider`; offered by `GET
  …/providers`); one the instance lost logs `provider_choice_unavailable` and uses the instance's. After a retryable error
  one failover, only with a fallback configured (`_next`)
- `apps/api/app/providers/pricing.py` — `PRICES` per (provider, model) and `cost_usd`
- `apps/api/app/providers/text/` — `TextProvider`, `ProviderError` (base), `FakeTextProvider` and its `CANNED` outputs (fake), `OpenAITextProvider` (openai),
  `AnthropicTextProvider` (anthropic: `output_config` JSON schema, a refusal is a retryable `refused`)
- `apps/api/app/providers/video/` — `VideoProvider`, `SlideshowSpec`, `RenderedVideo`, `RenderControl` (base),
  `FakeVideoProvider` (fake), `FfmpegSlideshowProvider` (ffmpeg); ffmpeg comes from `imageio-ffmpeg`, ffprobe from
  PATH, so the end-to-end render tests in `tests/integration/test_video_ffmpeg.py` skip when ffprobe is absent;
  `build_video(settings)`; `ffmpeg.check_image`/`check_font` raise what a render would for an image or a font
- Video render (FR-E2, FR-F1, FR-F2, FR-F8): service `app/services/video_render.py`, the `video_render` job in
  `app/workers/handlers/video_render.py` (payload `{post_id, version, avoid}`, `max_attempts`
  `post_generation.RENDER_ATTEMPTS` (3), queued by `post_generation.enqueue_render`, which sets `pending_job_id`). A
  video post waits in `generating` on its interim photo; the job skips unless the post is still `generating` at its
  version with this job as `pending_job_id`, reuses its own earlier video by name (`slideshow-{post_id}-v{version}.mp4`), else takes 3 to 5 real photos
  (the interim first; row, storage, `ffmpeg.check_image` and moderation checks), the brand name, `@handle`, newest
  logo (moderated too) and ttf/otf font as text layers, `VIDEO_ASPECT` per platform, charges `renders` and renders with the
  `JobContext` as `RenderControl` (progress, cancel), stores it with `assets.create_rendered` (marker
  `RENDER_PROVIDER`/`RENDER_MODEL` in `provider`/`model`, `prompt_used` holding the script as JSON; read with
  `assets.is_rendered`/`scene_ids`), runs `check_variant` (no image bytes for a rendered video) and attaches it,
  moving the post to `needs_review` without an event. Fallback codes (outcome `fallback`, the interim photo stays):
  `too_few_photos`, `photo_unusable` (a reviewer's scene), `moderation_unavailable`, `quota_exceeded`, `request_limit` (the gate hit the requests cap),
  `cancelled` (also a cancel during an error), `photo_deleted`, `render_failed`, `output_invalid`, logged as
  `video_render_fallback`. `assets.soft_delete` of a photo also deletes the rendered videos made from it. MEDIA_RULES `video_max_bytes` (Instagram 300 MiB, Facebook 1024 MiB, LinkedIn 500 MiB, GBP None, so
  exported) lets an MP4 through the aggregator; the digest shows a video as a note, never an `<img>`, and so
  does the approval landing page (`ApprovalPostOut.video_note`, from `links.video_note`, shared with the digest).
  `VariantOut.video` and `poster_asset_id` (the first scene photo; built by `posts.post_outs`, one asset query per
  response) let the review queue and the post page play the MP4 via `PlatformPreview`'s `video`
- Video script and templates (FR-F3, FR-F7): the templates are `app/providers/video/templates/{clean,bold,story}.yaml`,
  read by `templates.py` (`templates()`, `template(id)` with the default for an unknown id; `SlideshowSpec.template` and
  `colour`); `ffmpeg.frame(spec, scene)` draws one scene as a PNG with the code the render uses. `VideoScript`/`VideoScene`
  in `app/domain/video.py` are stored as the rendered asset's `prompt_used` (`assets.script_of`; a video from before
  scripts holds a JSON list of photo ids). `app/services/video_script.py` `write` asks the text model for one scene per
  photo (always `SCENES` (5), photos repeat in order; a provider error gives a video without text, `quota_exceeded` is
  raised); a new video takes the template of the brand's newest one. The text on the photos goes through the gate in
  `check_variant` and into the approval email (`links.video_note`). Router `app/api/video.py`: `GET /v1/posts/{post_id}/video`
  (409 `not_a_video`), `POST …/video/preview` (a PNG, nothing stored; a viewer may call it) and `POST …/video` (`{base_version, template, scenes}`,
  3 to 8 scenes of real photos): `review.rerender` adds an `edit` event with a `video` diff and queues the render with
  `script` in its payload; until it works, and for good when it fails, the post keeps the earlier video (`EARLIER_FOR`)
- `apps/api/app/services/overlay.py` — overlay/branding step (FR-E4): `compose`/`render` (CPU-bound, run in a
  thread) an `OverlaySpec` onto a base image with the `band`, `caption` or `corner` template inside the
  placement's `SAFE_ZONES` box; text is laid out by `app/core/text_layout.py` (`load_font`, `wrap`, `text_image`,
  `SHRINK_STEPS`), the shared Pillow text layout the video text layers use too. `post_generation.draft()` applies it
  to the chosen photo or AI image of a non-video draft on the platforms in `OVERLAY_PLACEMENTS` (instagram, facebook,
  gbp; each canvas has the platform's aspect): `band` with the brand's first colour when the brand's `brand_bar` is on
  (default off; the hook in it when `hook_on_image` and `can_render` allow, else the thin bar), else `caption` with the
  hook, else none, so the plain photo (`overlay_spec`);
  the composite is stored by `assets.create_overlaid` as an `overlay` child of its base with the base's provenance
  (source, rights, prompt/provider/model/seed), so it is deleted and restored with the base and never listed in
  `derived`; a failed render keeps the plain photo (`overlay_skipped`), every exit that stores no variant discards it
  (`discard_overlay`), and a review text edit reverts the variant to the base
- `apps/api/app/providers/image/` — `ImageProvider`, `PromptSpec`, `build_prompt` (base), `FakeImageProvider` (fake),
  `OpenAIImageProvider` (openai), `StabilityImageProvider` (stability, over `SafeHttpClient`, priced per image; `edits` is
  False, so photo edits go to a route that can, else `edit_route`), all priced in `IMAGE_PRICES`; call them only through
  `ProviderRegistry.images()`, which first moderates the built prompt (flagged → 422 `prompt_rejected`) and then holds a
  Postgres advisory-lock slot per workspace and per provider for each call; `ProviderRegistry.edit_image()` does the same
  for `ImageProvider.edit` (one photo, an optional mask, `build_edit_prompt`)
- `apps/api/app/providers/moderation/` — `ModerationProvider`, `ModerationResult` (base), `FakeModerationProvider` (fake),
  `OpenAIModerationProvider` (openai, omni-moderation-latest, free so no `UsageRecord`); call it only through
  `ProviderRegistry.moderate()`, which raises 422 `unsupported_provider` when none is configured
- `apps/api/app/services/image_generation.py` — `generate`: up to 5 `PromptSpec`s run concurrently, stored as
  `source="generated"` assets with `prompt_used`/provider/model/seed only when every call succeeded
- `apps/api/app/providers/weather/` — `WeatherProvider.outlook(place, country)` (`{local date: "Rain, 8 to 12 °C"}` for
  7 days, only with a country; `WeatherError`), `FakeWeatherProvider`, `OpenMeteoProvider` (`WEATHER_API_KEY`), `build_weather` (None without
  a key). `calendar_generation` and `slot_idea` give each slot in reach its `weather`; the idea's `weather: true` makes
  the slot cite it (`cites_kind` `weather`); any failure plans without it (`weather_skipped`)
- Calendar top-up (FR-D5): `calendar.top_up`, the tick's seventh step (`"top_ups"`): an autopilot brand without a slot 14 to
  21 days from now gets a `calendar_generation` job for the whole weeks from the day after its last slot before that to at
  least 28 days ahead, with `replace: false` (no slot is removed; skipped once autopilot is off, and cancelled by a
  calendar someone asks for), dedupe key `calendar_top_up:{brand_id}:{YYYY-MM-DD}`
- `apps/api/app/providers/messenger/` — `Messenger`, `Message` (a template with its values, button links and image),
  `MessengerError`, `normalize_phone` (E.164) (base), `FakeMessenger` (fake, keeps `sent`), `WhatsAppMessenger` (Meta's Cloud
  API over `SafeHttpClient.post`), `build_messenger` (None when not set up); `app.state.messenger`.
  `app/services/whatsapp.py`: a member's own number (`Membership.whatsapp`, `whatsapp_check` until its code is typed),
  `charge` (daily limits per caller and per number; commits), `deliver`; router `app/api/whatsapp.py`
  (`GET/PUT/DELETE /v1/workspaces/{workspace_id}/whatsapp`, `POST …/confirm`; no API keys)
- `apps/api/app/providers/email/` — `EmailProvider`, `Email`, `EmailError` (base), `FakeEmailProvider` (fake,
  keeps `sent`), `SmtpEmailProvider` (aiosmtplib, STARTTLS), `build_email`; `app.state.email`
- `apps/api/app/services/quotas.py` — daily caps (`charge`, `Kind`, `QUOTA_EXCEEDED`: 429 `quota_exceeded`) on
  `rate_limit.take_daily`/`daily_count` (keys `quota:{kind}:{workspace_id}` in `rate_limits`, UTC day); charged in
  `post_generation.draft` (posts) and in the registry before each text or image call (requests)
  Monthly budget: `check_budget` (the sum of the month's `usage_records`, before each text or image call, in
  `ProviderRegistry._admit`) and `usage` (`GET /v1/workspaces/{workspace_id}/usage`)
- Cost per post (FR-L6): work done for one post runs inside `registry.serving(slot_id)`, which puts the calendar slot on
  each `UsageRecord`; a new job that calls a provider for a post must do the same. `analytics.post_cost`
  (`GET /v1/posts/{post_id}/cost`) and the overview's `cost_usd`; `apps/web/lib/money.ts` — `usd`
- `apps/api/app/services/retention.py` — NFR-S8 cleanup: `purge` (crawl pages, finished jobs and soft-deleted assets
  after 30 d, rate limits after 7 d; `SKIP LOCKED` batches within `TICK_BUDGET` seconds; an asset whose bytes fail
  waits for the next day's pass) and `run_daily` (once per UTC day, marker
  `retention:daily`), run after `scheduler.tick` by the worker's `tick` in `app/worker.py`
- `apps/api/app/seed.py` — the demo seed (`seed`, `main`; `make seed`): runs the real handlers on jobs it holds
- `apps/api/app/workers/queue.py` — job queue semantics (`JobQueue`, `JobContext`, `backoff_seconds`; `fail(..., retry=False)` ends a job `dead`)
- `apps/api/app/workers/runner.py` — the worker loop (`Worker`: claim, heartbeat, retry, graceful stop)
- `apps/api/app/workers/handlers/` — job handlers by type (`HANDLERS`; `noop` is the reference)
- `apps/api/app/services/brand_intake/crawl.py` — the crawler (`crawl`), raw page store (`store_pages`)
  and 30-day purge (`purge_expired_pages`); `brand_intake/robots.py` — the robots.txt rules (`Robots`);
  `brand_intake/extract.py` — page extraction (`extract_page`) and home-page colours (`brand_colours`),
  stored as `crawl_pages.extraction` and validated by `PageExtraction` in `app/domain/brands.py`;
  `apps/api/app/workers/handlers/crawl.py` — the `crawl` job (crawl, extract, store, then profile synthesis)
- `apps/api/app/services/brand_profile.py` — brand profile synthesis (`synthesise`, `build_prompt`; and
  `synthesise_manual` from the manual form, run by the `manual_profile` job in
  `app/workers/handlers/manual_profile.py`), versions, edits and re-crawl drafts; the `BrandProfile` model (`ProfileField` value/confidence/evidence) and
  `BrandProfileVersion` (version NULL = the draft) live in `app/domain/brands.py`;
  `apps/api/app/api/brand_profile.py` — `/v1/brands/{brand_id}/profile…` and `/recrawl` (`services/brands.recrawl`);
  `apps/api/app/api/brands.py` — `POST /v1/workspaces/{workspace_id}/brands` (`services/brands.create_from_url`, a
  `crawl` job), `POST /v1/workspaces/{workspace_id}/brands/manual` (`services/brands.create_manual`, no website,
  a `manual_profile` job) and `PATCH /v1/brands/{brand_id}` (`brand_router`, `services/brands.update_settings`) for
  the brand's `timezone` (IANA name, default `UTC`), `country` (holidays alpha-2, null at creation) and `region`
  (a subdivision of it; set together with `country`), and `brand_bar` (FR-E4: the brand-colour band on image posts,
  default false); `GET /v1/workspaces/{workspace_id}/brands` (keyset by id,
  `services/brands.list_for_workspace`: each card's profile fields, next post, review count, connected accounts and
  up to 5 signed photo covers, in a fixed number of statements per page)
- Voice from Instagram (FR-N3): models `VoicePost` (`voice_posts`, the brand's last 50 posts, `excluded`) and
  `VoiceProfile` (`voice_profiles`, one `VoiceReading` per brand) in `app/domain/voice.py`; service
  `app/services/voice.py`: `request` (one import at a time; 409
  `instagram_not_connected`, `draft_pending`, and `profile_busy` while a re-crawl runs, as a re-crawl gets while an
  import runs: `brand_profile.refuse_busy`), `learn`
  (the `voice_import` job: `AggregatorClient.recent_posts`, counts in code (`read`), tone and themes from the model
  (`VoiceAnalysis`); outcomes `draft`, `unchanged`, `too_few_posts`, `failed`), which leaves tone and hashtags as a
  profile draft through `brand_profile.suggest` (note `NOTE`, never over a field the user edited), and `for_prompt`,
  the voice and example captions `post_generation.build_post_prompt` gets. Router `app/api/voice.py`:
  `GET /v1/brands/{brand_id}/voice`, `POST …/voice/import`, `PATCH /v1/voice-posts/{voice_post_id}`. Web: `VoicePanel`
  in `components/brand/voice-panel.tsx` (the profile editor's `voice` slot) and `lib/api/voice.ts` (`useVoice`).
  Calibration (FR-N4): `POST /v1/brands/{brand_id}/voice/samples` queues `voice_samples` (`voice.samples`,
  `max_attempts=1`, stores only its result `{idea, captions: [{tone, caption}]}`); the pick is saved as
  `Brand.voice_example` through `PATCH /v1/brands/{brand_id}` (null clears) and comes first in `for_prompt`'s examples;
  the wizard's Voice step is `WizardVoice` (`voiceSteps`), fed by `useVoiceSamples` in `api-onboarding.tsx`
- `apps/api/app/services/assets.py` — assets: upload, rights-confirmed crawled import, derived set,
  soft delete/restore (a parent's delete sets `deleted_with_parent` on the children it removed; a restore brings back only those), signed URLs; `app/services/asset_media.py` — byte sniffing, Pillow re-encode,
  focal point, dominant colours
- `apps/api/app/services/asset_ai.py` — AI on library photos: `describe` (FR-C3), the `asset_alt_text` job that every new
  photo and improved version queues in `assets._create` (not logos, nor images made for a post, whose alt text is their subject): a small JPEG goes
  to `ProviderRegistry.structured(image=…)` and the answer is written only while the alt text is empty; `request_improve`/`improve`
  (FR-C4), `POST /v1/assets/{asset_id}/improve` (`{instruction, area?}`, 422 `not_a_photo`, `image_too_narrow`, 409
  `ai_images_off`, `improve_running`) and its `asset_improve` job (`max_attempts=1`): pixels outside the area are kept by
  compositing, and the result is a new top-level `generated` asset (`assets.create_version`) whose `version_of` is the
  first photo of the chain. A post on a real photo takes the photo's own alt text (`assets.alt_text_ok`)
- `apps/api/app/services/photo_requests.py` — photo request links (FR-N1): create and send (`email` or `phone`), public
  read, PIN check, owner uploads (`assets.upload_from_owner`), `SHOT_LISTS`; the token is stored only
  as its sha256 and logged as `{token}`. The draft hold (FR-E1): `Brand.drafts_held_until` (NULL = not held) is
  `LIFETIME` (7 days) after creation for a brand made by `services/brands`, moves to a new request's `expires_at`
  unless a file already came, ends `SETTLE` (10 minutes) after each received file, and is cleared by `POST
  /v1/brands/{brand_id}/photo-requests/skip` (the wizard's "Skip for now"); a brand that is not held is never held
  again. Each file also queues the `photo_repick` job (`app/workers/handlers/photo_repick.py`, one waiting per brand,
  `SETTLE` later): `review.repick` reads the `needs_review` ids (`_repick_candidates`), then locks and re-reads each
  post in id order and puts the next owner photo on variants showing a crawled visual, or an AI image or nothing for
  lack of a real photo (`NO_PHOTO_GENERATED`/`NO_PHOTO_NONE`), as a system `edit` event (`actor_id` NULL) with the
  reason `post_generation.OWNER_PHOTO_ARRIVED` and a `review_check`. The alt text becomes the
  photo's when it has one. It never touches the text, hashtags or time, nor a rendered video, a deliberate AI image, an owner or uploaded photo, or a reviewer's choice
  (`CHOSEN_BY_REVIEWER`)
- `apps/api/app/services/strategy/verticals.yaml` — vertical guides (`must`/`avoid`/`angles` per vertical, plus
  `default`), read by `strategy/verticals.py` (`guide_for(profile.industry.value.vertical)`, `load_guides`)
- Strategy (FR-D1/D2): model and schemas in `app/domain/strategy.py` (one `strategies` row per brand, `saved_at`
  NULL = proposed; `Platform` lives here), service `app/services/strategy/strategies.py` (`propose(profile)` reads
  only the current BrandProfile: objective by vertical, cadence, languages, mix), router `app/api/strategy.py`
  (`GET/PUT /v1/brands/{brand_id}/strategy`; GET without a row returns the defaults and writes nothing;
  `StrategyOut.country` is the brand's country, read only here and set by `PATCH /v1/brands/{brand_id}`;
  `POST …/strategy/pillars` queues the `strategy_pillars` job, 409 `strategy_saved` once saved, because the job
  only fills a proposed strategy); control-character checks for JSONB text in `app/api/validation.py`
- Calendar (FR-D3/D6/H7): model `CalendarSlot` in `app/domain/calendar.py` (`calendar_slots`, UTC `starts_at`, the
  unit posts attach to), service `app/services/strategy/calendar.py` (`plan` is pure: days, times, pillars, formats,
  holiday pull and season are code, the LLM writes only ideas via `ideas_model(n)`; local times become UTC only
  through dateutil's bundled zones, `get_zonefile_instance()` + `resolve_imaginary`, never `zoneinfo`), router
  `app/api/calendar.py` (`POST /v1/brands/{brand_id}/calendar/generate` queues `calendar_generation`, 409
  `strategy_not_saved` without a saved strategy; without `weeks` it plans `calendar.default_weeks`: 5 while
  `Brand.drafts_held_until` is in the future, else 4, and the answer's `weeks` is what the job plans; `GET …/calendar?from=&to=` in local dates, by default
  `default_weeks` (also in the answer) from tomorrow in the brand zone, the default generation window (the window a
  default generate requested now would plan); each `SlotOut` has `post_id` and `post_status`, the slot's post or null, and
  `drafts_held_until` is the brand's draft hold, which may be past); the job in
  `app/workers/handlers/calendar_generation.py` replaces only the brand's slots inside its window that have no post
  and writes nothing when the strategy was saved again meanwhile. Slot editing (FR-D4): a slot is editable when it
  starts after `calendar.now()` (else 409 `slot_started`) and has no post and no `post_pending()` (a queued or running
  post_generation job; else 409 `slot_has_post`), checked under `_lock_slot` (brand lock, then the slot `FOR UPDATE`,
  404 `calendar_slot_not_found`). `PATCH /v1/calendar-slots/{calendar_slot_id}` (`slot_router`, `{starts_at?,
  regenerate_idea?}` → `{slot, job_id}`): a move from now to 366 days ahead (422 `invalid_slot_time`), 2 h from the
  brand's other slots of the platform (409 `slot_too_close`), re-cites a holiday or a changed season to the season with
  an empty `why_now`, and re-queues a pending idea; `regenerate_idea` queues (or returns) the `slot_idea` job
  (`app/workers/handlers/slot_idea.py`, `calendar.new_idea`, `max_attempts=1`: one idea through `ideas_model(1)` and
  `SLOT_IDEA_SYSTEM` with `previous_idea`, written only if the slot is still editable at the same time and the strategy
  has the same `saved_at`, else `skipped`). `POST /v1/brands/{brand_id}/calendar/slots` adds a slot (the saved
  strategy's platforms and pillars, `gbp` only `image`, empty `why_now`, the season); `DELETE
  /v1/calendar-slots/{calendar_slot_id}` removes an editable one (204)
- Posts (FR-E1/E2/N2): models `Post` (one per slot, `status`) and `PostVariant` (one platform's copy, hashtags without
  `#`, `link`, visual, `ai_generated`, `review_flags`) in `app/domain/posts.py`; `Workspace.ai_images`
  (`allowed | fallback_only | never`, default `fallback_only`) and `Workspace.auto_write` (default true: the tick
  writes posts; turning it off cancels the queued keyed jobs) in `app/domain/accounts.py`, set by
  `PATCH /v1/workspaces/{workspace_id}`; service `app/services/post_generation.py` (`PLATFORM_RULES` per platform:
  caption limit, hashtag counts, link, first comment, image aspect; `compose` builds the caption; `post_copy_model`
  caps every field so the worst case fits; `PostCopy.hook_on_image` asks for the hook on the image (FR-E4;
  the colour band only with the brand's `brand_bar`);
  `plan_visual` picks real photo / AI image / none; `_real_photos`: owner, uploaded, then crawled photos, least used
  first (by variants on the photo or its overlay composites, and live rendered videos); a `video` slot with plan
  real and `MIN_SCENES` (3) photos is a video plan: the first photo is the interim visual, the post is written in
  `generating` and waits for its `video_render` job; the gate's flags plus `no_visual` are stored, then `platform_validation`:
  `check_variant` runs `Publisher.validate` on the spec a new attempt would send, its media and route from
  `publishing.route_for` and its text, first comment and link from `links.as_sent`, reading and validating before
  the gate; it writes only the fitted photo of `publishing.fit_media`); the `post_generation` job
  (`app/workers/handlers/post_generation.py`, payload `{slot_id}`) writes the post in `needs_review` under the brand
  lock the calendar write takes; router `app/api/posts.py` (`POST /v1/calendar-slots/{calendar_slot_id}/generate`,
  409 `post_exists`; `POST /v1/brands/{brand_id}/posts/generate` ("Write posts", 202 `{brand_id, queued, over_limit}`:
  `post_generation.request_all`, every open future slot, no dedupe key, ignores `auto_write`); `GET /v1/posts/{post_id}`;
  `GET /v1/brands/{brand_id}/posts?status=&cursor=&limit=`). The tick's fifth step `post_generation.schedule`
  (`"post_jobs"`) queues one job per open slot within `WRITE_AHEAD` (8 days) in workspaces with `auto_write` on, except
  for a brand whose `drafts_held_until` is in the future (Write posts and the single-slot generate ignore it), dedupe
  key `post_generation:{slot_id}:{YYYY-MM-DD}` (the database's UTC day), at most `SCHEDULE_LIMIT` (100) a tick; both
  take the per-workspace advisory lock `WRITE_LOCK` (`post_writing:{workspace_id}`) and queue at most `room(db,
  workspace_id)` (the posts cap left today less queued or running post_generation/post_regeneration jobs); only
  `draft()` charges the cap
- Carousels (FR-E2): `PostVariant.slides` holds the asset ids after the cover (`asset_id`), in order. A carousel slot
  with 3 to 5 real photos (`MIN_SLIDES`/`MAX_SLIDES`, `PlatformRule.carousel`: not gbp) gets them all, else one image with
  the reason in `visual_reason`; the overlay goes on the cover only and every photo is moderated. The photos of a
  post are all or nothing: a deleted slide blocks the approval (`block:slide_deleted`) and the send
  (`publishing.media_for_all`) like a deleted cover, until an edit takes it out or it is restored, and `review_check`
  moderates it meanwhile. An edit of the slides sets `CHOSEN_BY_REVIEWER`, so `review.repick` leaves the post alone.
  `PATCH /v1/posts/{post_id}` takes a variant's `slide_ids` (`carousel_not_supported`, `carousel_needs_photo`,
  `photo_repeated`); `PostSpec.slides`/`all_media` carry them to the publishers, the aggregator as `mediaUrls` and the
  export as `media-1`… with the order in `post.json`; the email and the landing page get them as `more_photos`
- Review (FR-G1..G4, FR-G7): model `ReviewEvent` in `app/domain/reviews.py` (`review_events`: `approve|reject|edit|
  undo|regenerated|skip`, `channel` `app|email|auto`, reject `reasons`/`note`, edit `diff`); `review.skip` moves
  `needs_review` → `skipped` (this version won't go out; undoable for 10 minutes, final after); every event adds 1
  to `posts.version`, which approve, reject and
  edit send as `base_version` (409 `post_version_conflict`); `posts.pending_job_id` is the job the post waits for.
  Service `app/services/review.py` (`now()` is the patchable clock; every write locks `with_for_update(of=Post)`),
  routers in `app/api/review.py`: `GET /v1/workspaces/{workspace_id}/review-queue` (keyset on `(starts_at, id)`,
  `waiting` per brand with its `timezone`), `POST /v1/workspaces/{workspace_id}/posts/approve` (bulk), and `POST /v1/posts/{post_id}/approve`
  (block flags or a gone visual → 409 `post_blocked`), `/reject` (queues `post_regeneration`), `PATCH /v1/posts/{post_id}`
  (edited variants get the `recheck_pending` block flag and a `review_check` job), `/undo` (10 minutes), `/retry`
  (also re-checks a variant holding `moderation_failed` or `platform_validation`: reset to `recheck_pending`, a new
  `review_check`). `/retry` on a `generating` post re-queues its `video_render` job; a waiting job
  it finds starts now. The tick's
  sixth step `review.recover` (`"recovered"`, at most `RECOVER_LIMIT` (100) posts) takes posts whose pending job
  finished without delivering or is gone: a `rejected` one gets `post_regeneration` again after
  `RECOVER_DELAY` (10 minutes; its slot must be further ahead), dedupe key `post_regeneration:{post_id}:{YYYY-MM-DD}` (once per UTC day), unless
  someone cancelled the job; a `generating` one goes to `needs_review` on its interim photo
  (`video_render.recover`, `render_failed` or `cancelled`), never a new render. Jobs
  `app/workers/handlers/review_check.py` and `post_regeneration.py` (payload
  `{post_id, version}`; another version skips); both run the gate and `Publisher.validate` through
  `post_generation.check_variant`, and regeneration reuses `post_generation.draft`. The three handlers
  (`post_generation`, `review_check`, `post_regeneration`) take an optional `publishers` mapping, built with
  `build_publishers` when None, as `publish` does.
  Review owns the moves into and out of `needs_review` (approve, reject, edit, undo, regeneration, skip); approved →
  scheduled → publishing → published/exported/failed belongs to the publisher (job 029)
- Alternatives (FR-E6): model `PostAlternative` (`post_alternatives`, kind `caption|image`), service
  `app/services/alternatives.py` (`request`, `make`, `offered`, `mark_chosen`), `POST`/`GET /v1/posts/{post_id}/alternatives`
  (`{platform, kind}` → the `post_alternatives` job, one waiting per post, platform and kind). It makes 3 captions
  (`captions_model`), or the next real photos the post doesn't show, topped up with AI images when `ai_images` is
  `allowed`, or `fallback_only` without such a photo. The post never changes: choosing one is an ordinary `PATCH
  /v1/posts/{post_id}` (`review.edit` stamps `chosen_at`); the others stay for A/B tests
- Rewrite with feedback (FR-E8): `POST /v1/posts/{post_id}/regenerate` (`{base_version, feedback}`) is `review.rewrite`: a
  `regenerate` event with the feedback as `note`, status `rejected` and the `post_regeneration` job, so undo, retry and
  recovery work as for a reject (`SENT_BACK`). The job passes the current copy and the feedback as `changes` and keeps the
  photos, their alt text and the visual's reason (`post_generation.Kept`), except for a video or a cover that is gone
- Approval email (FR-G6, FR-G7): `ApprovalLink` in `app/domain/approvals.py` (`approval_links`, one row per post per
  recipient per digest and `channel` (`email|whatsapp`); `shown` snapshot, `total`/`blocked` counts, `used_*` the standing decision);
  `app/services/approval/links.py` (`token`/`url` HMAC-signed from the row, `tap` walks the decision table under a
  lock on the link then the post and decides through `review.approve`/`review.skip` with the link's `channel`, `undo`;
  `now()` is the patchable clock), router `app/api/approval_links.py` (public `POST /v1/approval-links/{token}` and
  `/undo`; the token is redacted from logged paths); `app/services/approval/digest.py` (`next_digest_at` 08:00
  brand-local daily or Mondays, moved past quiet hours (`send_slot`), `schedule` the tick's fourth step, `send` the job (an email per
  member with `approval_emails`, and a WhatsApp message per post, `message_of`, for a member with a number), `render` from
  `templates/digest.{html,txt}`; `now()` is patchable); the `digest` job in `app/workers/handlers/digest.py`; brand
  `digest` (`daily|weekly|off`), `quiet_start`/`quiet_end` and `digest_due_at`, set by `PATCH /v1/brands/{brand_id}`
  (`digest`, `quiet_hours`). `uv run python -m app.services.approval.preview` prints a sample digest's HTML;
  `--links <post_id> --user <email>` (PROVIDERS=fake only) prints a real Approve and Skip URL
- Client review links (FR-G5): `ClientLink` (`client_links`, per brand) and `PostComment` (`post_comments`) in
  `app/domain/client_links.py`; `app/services/client_links.py`: the token (`{id.hex}.c.{sig}`) is signed with
  `APPROVAL_LINK_KEY` from the row, and works only while its maker may approve (`_maker_may_approve`); `show`, `approve`
  (through `review._approve`, `channel="client"`, `ReviewEvent.client` the link's name, `actor_id` NULL) and `comment`.
  Router `app/api/client_links.py`: `GET/POST /v1/brands/{brand_id}/client-links`, `DELETE
  /v1/client-links/{client_link_id}` (edit, no API keys), and the public `/v1/client-reviews/{token}`,
  `…/posts/{post_id}/approve` and `…/comments` (the token is redacted from logged paths). A post with a comment is never
  taken by autopilot; `PostOut.comments` shows them. `end_all` deletes a member's
  links when they leave or may no longer approve
- Autopilot (FR-G4): `app/services/approval/autopilot.py`: `run`, the tick's eighth step (`"auto_approved"`), queues one
  `autopilot_notice` job per brand with flagless `needs_review` posts whose saved strategy has `autopilot`, and approves
  the announced ones once `posts.auto_approve_at` passes (`review._approve`, no actor, channel `auto`); `send` (the job)
  emails first (an approver whose email failed gets it on a retry; `Announcement` in the job's payload), then sets that time
  (`WINDOW`, 24 h, plus `RETRY_ROOM`). Every ReviewEvent clears it, and so does switching autopilot; a post
  whose latest event is an `undo` is left to people. `strategies.save` audits the switch
- Publish notices (FR-H4): `app/services/approval/notices.py` (`enqueue(s, post_id, kind)`, called inside the
  terminal write's transaction by `publishing._publish`'s `settle` and `scheduler._reconcile`; a savepoint, never
  raises; `release_at` holds `failed` notices to the end of the brand's quiet hours, `exported` never; `now()` is
  patchable; imports neither `publishing`, `digest` nor `links`) enqueues one `publish_notice` job per owner, admin
  and editor (`dedupe_key` `publish_notice:{post_id}:{round}:{user_id}`, `max_attempts=8`): once per post per round;
  `app/services/approval/notice_email.py` (`render`, `send`: skipped once the post's status or round moved on or the
  user may no longer approve) is the job in `app/workers/handlers/publish_notice.py`, templates
  `templates/publish_notice.{html,txt}`; tests call `tests.helpers.park_notices` before a `run_once`
- Publishing (FR-H2..H4, FR-H6, NFR-R2): publishers in `app/providers/publishers/` (`Publisher`, `PostSpec`,
  `PublishResult`, `PublishError(code, message, retryable)` in `base.py`; `FakePublisher` (fake); `ExportPublisher`, a
  byte-stable ZIP at `storage.keys.export_key`; `build_publishers` maps every platform to one `AggregatorPublisher` in both
  modes; unlinked platforms and media outside `MEDIA_RULES` export too; the whole
  route (connection and `MEDIA_RULES`, `publishers.aggregator.route_key`) is decided once in `publishing._spec` before
  the write-ahead, recorded as `publish_attempts.via_aggregator`, and kept by a re-send (`PostSpec.route_fixed`: the
  publisher never derives it again); `PLATFORM_NAMES` lives in
  `app/domain/strategy.py`); the state machine and its constants (`RETRY_DELAYS`, `MAX_RECOVERIES`, the
  failure reasons, `UNDO_WINDOW`) in `app/services/publishing.py` (`publish_post`: per-post advisory lock,
  write-ahead attempts, guarded writes; an in-doubt attempt is only ever re-sent with its own key; a post that is or
  may be live (`possibly_live`) never returns to `scheduled`, it stays `publishing` under a new job from `requeue`);
  `app/workers/scheduler.py` `tick` (schedule approved, publishes_ahead posts and those of `AHEAD_UNCONNECTED` platforms
  (LinkedIn) the brand has not connected at the slot or after `UNDO_WINDOW`, whichever is sooner; the latter are
  marked `posts.export_ahead`, and a run that finds the platform connected by then defers to the slot;
  reconcile stopped runs; claim due posts with SKIP LOCKED; then the digests, the post jobs and
  `review.recover`, `calendar.top_up`, `autopilot.run` and `weekly_learnings.schedule`: nine steps), run by the worker every 30 s (`Worker(tick=…)`); storage
  errors in `ExportPublisher` are retryable `PublishError`s; the `publish` job in
  `app/workers/handlers/publish.py`; `PublishAttempt` (`publish_attempts`, key `"{post_variant_id}:{attempt_no}"`)
  in `app/domain/publishing.py`; `GET /v1/posts/{post_id}/attempts` in `app/api/publishing.py`;
  `POST /v1/posts/{post_id}/publish-now` (same router, body `{confirm_unknown}`) runs `publish_now` in
  `app/services/publish_now.py`: failed or scheduled → a new round (scheduled and due now, or publishing under a
  new job when `possibly_live`); 409 `post_not_publishable`, `nothing_to_publish`, `outcome_unknown` (an unknown
  attempt needs `confirm_unknown`); a scheduled post already due is returned unchanged. Publish rate (FR-H4): every
  aggregator send (re-sends too, never exports) first takes a token with `take_bucket`
  (`app/services/rate_limit.py`, GCRA in `rate_limits`, key `bucket_key` = `publish_bucket:{brand_id}:{platform}`,
  `PUBLISH_BUCKET_CAPACITY` 5, `PUBLISH_BUCKET_INTERVAL` 72 minutes) after the refusals pass; an empty bucket writes no attempt (and discards a new
  attempt's links) and ends the run with outcome `deferred`: `scheduled` at now + wait, or `publishing` under
  `requeue` when `possibly_live`; no recovery or notice is counted. Unpublish (FR-H6): `Publisher.delete` (the base
  raises `unpublish_unsupported`; `AggregatorPublisher` sends it for `UNPUBLISHABLE` = all but Instagram), `POST
  /v1/posts/{post_id}/unpublish` (same router, write = edit, body `{platform}`) runs `app/services/unpublish.py` under
  the post's publish lock (409 `publish_busy`, `not_unpublishable`, `account_disconnected`; a partner error is a 502
  with its code) and stamps `publish_attempts.unpublished_at` (the attempt stays `succeeded`; the post's status, links
  and counts are left alone); `…/attempts` items carry `unpublished_at` and `unpublishable`
- Media fit (FR-H5): `publishing.fit_media` makes the rendition a platform takes (`assets.fit_variant` = `fit:<platform>`,
  a JPEG from `asset_media.fit_image`: cropped to the platform's aspect, made smaller for its byte limit) of each photo
  whose own ones break `MEDIA_RULES`, once, in `check_variant` and at the start of each publish run; `media_for` prefers
  it. It never raises: a photo that can't fit (too small) or whose transcode fails is exported as before. Rendered
  videos and overlay composites are already made to the platforms' specs, so they are never fitted
- Short links (FR-I7): models `ShortLink` (`short_links`, one per (variant, original URL): `code`, `url_hash`, the
  `short_url` as sent, the UTM'd `target_url`) and `LinkClick` (`link_clicks`) in `app/domain/links.py`; service
  `app/services/links.py`: `rewrite` runs in `publishing._spec` (text, first comment and link; rows commit with the
  write-ahead attempt and are reused on every later send, so content never changes; an in-doubt re-send whose variant
  has no rows was sent before this job and goes out unchanged; a refused variant keeps no rows, `discard`); text URLs
  are its own `URL` cut by `_url` (at non-ASCII punctuation/symbols, keeping balanced parentheses), `rewritable`
  (http(s), valid host/port, no userinfo, no IDNA 2003 deviation such as `ß`/`ς`, not already `/l/<11 chars>`) and
  `published_length` (the caption with links at their short length, used by review,
  generation and the publish refusal); `BOT_UA_TOKENS` (bots redirect but log nothing); limits per IP: 100 misses in
  10 min (then 429), 60 logged clicks in 10 min, 10 per (IP, UA) a minute, keyed by an HMAC under a per-process key; a
  click stores only post, variant, brand, platform, `ua_class` (`in_app|mobile|desktop|other`) and the referrer's
  host. Router `app/api/links.py`: public `GET /l/{code}` (302 `no-store`, 404 `link_not_found`),
  `GET /v1/posts/{post_id}/clicks`, `GET /v1/brands/{brand_id}/clicks?from=&to=` (local dates, 28 days by default).
- Aggregator (FR-H8, NFR-C1, NFR-S6): `app/providers/aggregator/` — `AggregatorClient` (`client.py`: the
  Ayrshare-compatible contract over `SafeHttpClient.post`/`delete`/`get(follow_redirects=False)`; `delete` is
  `DELETE /api/post` with `{"id", "platforms"}`; `AggregatorError(code, retryable)`, `AggregatorInDoubt`,
  `ERROR_CODES`, `post_text`: the text with the link at its end on the `LINK_IN_TEXT` platforms, Facebook and LinkedIn), `FakeAggregator` (`fake.py`: in-process server, `linked`, `fail_next`,
  `fail_after_record`, `deleted`), `build_aggregator` (`app.state.aggregator`; `.fake` in fake mode);
  `app/providers/publishers/aggregator.py` — `AggregatorPublisher` (`MEDIA_RULES`, `MESSAGES`, the export fallback;
  `validate` refuses an Instagram caption with more than `INSTAGRAM_HASHTAGS` (10) hashtags, typed ones included);
  `app/domain/social_accounts.py` — `AggregatorProfile` (`aggregator_profiles`, the profile key as a `SecretBox` blob
  under `profile_key_aad(brand_id)`), `SocialAccount` (`social_accounts`, one row per connection, the consent record);
  `app/services/social_accounts.py` — `connect`, `sync`, `list_accounts`, `publish_key`, `profile_key` (advisory
  `lock_key(brand_id)`); `app/api/social_accounts.py` — `GET /v1/brands/{brand_id}/social-accounts`, `POST
  …/connect` (`return_to`), `POST …/sync`; contract fixtures in `apps/api/tests/fixtures/aggregator/` (the single
  source of truth for the client and the fake); log values under `REDACTED_KEYS` (`app/core/logging.py`) print
  `"[redacted]"`
- Analytics (FR-I1/I2/I3): `MetricSnapshot` (`metric_snapshots`, one per (variant, `horizon`), nullable metrics where
  the platform gave no value, `created_at` = `fetched_at`) and `Horizon` in `app/domain/analytics.py`; service
  `app/services/analytics.py`: `HORIZONS` (`1h`, `24h`, `72h`, `7d`, then weekly `14d`…`84d`; horizon order is the
  position in `list(HORIZONS)`, never the text), `analytics.schedule` (called from `publishing._publish` on success when
  the result has a `remote_id` and no `export_key`: 15 `metrics_pull` jobs, `dedupe_key` `metrics:{variant}:{h}`,
  `max_attempts=8`), `pull` (the `metrics_pull` job in `app/workers/handlers/metrics_pull.py`; outcomes `stored`,
  `skipped` (missing, not live, or already stored attempt; post deleted or a concurrent insert during the fetch),
  `no_metrics`, `failed` with `code` (a permanent `PublishError`, or `account_disconnected` for an aggregator attempt
  without a profile row); a retryable error raises `AppError` for the queue; it writes only `metric_snapshots`, by an
  `INSERT … SELECT FROM publish_attempts … ON CONFLICT DO NOTHING`), `engagements` (likes + comments + shares + saves,
  the non-null ones), `engagement_rate` (engagements / reach, 4 decimals, null for reach 0) and `latest` (the last
  horizon). `Publisher.fetch_metrics(remote_id, *, brand_id, platform, aggregator_profile_key)` returns `PostMetrics`
  (every field `int | None`) or None (never seven Nones); `AggregatorClient.post_analytics` (`POST /api/analytics/post`,
  `METRIC_FIELDS`, an int in int4 range or null) and the fake's `analytics` script (`DEFAULT_ANALYTICS` otherwise).
  Router `app/api/analytics.py`: `GET /v1/posts/{post_id}/metrics` and `GET /v1/brands/{brand_id}/analytics/overview`
  (reuses `links.brand_clicks` for its window, defaults, errors and `link_clicks`; posts and metrics count by publish
  time). `app/services/insights.py` (same router and window, `links.window`, every read takes `platform`):
  `…/analytics/breakdown` (`best_pillar`/`best_format`/`best_hour`, null until two values have `MIN_POSTS` (3) measured
  posts; the groups, and the numbers per publish day), `…/analytics/top-posts` (10 by engagements, with the idea and the
  image prompt) and `…/analytics/posts.csv` (exports and removed posts too; `_cell` disarms formulas). Queued pulls sit up to 84 days out, so retention cleanup (NFR-S8) must purge only finished jobs (`succeeded`,
  `dead`, `cancelled`), by finish time. The pull skips an attempt with `unpublished_at` (outcome `skipped`, and its
  insert requires it unset), and `GET …/metrics` gives such a variant `next_pull_at` null (its numbers stay)
- Learnings (FR-I5): `Learning` in `app/domain/learnings.py` (`learnings`; the current ones, `ended_at` NULL, are the
  brand's BrandLearnings block, at most `LIMIT` (1500) characters together; the rest are its history).
  `app/services/weekly_learnings.py`: `schedule` (the tick's ninth step; `Brand.learnings_due_at`, Mondays 06:00 in the
  brand zone, NULL = the tick computes it) queues the `weekly_learnings` job, `learn` gathers 8 weeks of results
  (`insights.sent_posts`) and rejects in code, asks for `WeeklyLearnings`, and `_store` ends what isn't repeated, never a
  pinned one or one edited while it ran, and never adds one that someone removed (`learnings.removed`); `show` is the page. `app/services/learnings.py`: `for_prompt` (in every post,
  caption-options, video-script and calendar prompt as `learnings`), `edit`, `remove`. Router `app/api/learnings.py`
  (`GET /v1/brands/{brand_id}/learnings`, `PATCH`/`DELETE /v1/learnings/{learning_id}`)
- `apps/api/app/services/compliance/` — the brand-safety gate (FR-E5): `gate.check(registry, http, …)` returns
  `ReviewFlag`s (`level` block/warn, `code`, `message`, `match`) and never raises for content; compliance rules (FR-E9)
  in `rules.yaml` (rule id = flag code, validated by `load_rules`); built-in codes `banned_word`, `moderation_text`,
  `moderation_image`, `moderation_failed`, `no_visual`, `recheck_pending`, `platform_validation` (block: set by
  `check_variant` from `Publisher.validate` on the route a new attempt would take, cleared by an edit or
  `POST …/retry`) and `competitor_name`, `hashtag_count`, `unsupported_claim`,
  `claims_check_failed`, `too_many_links`, `link_unreachable` (warn); links are checked with `SafeHttpClient.head`

## Do not touch
- `uv.lock`, `pnpm-lock.yaml`: dependencies are added by a human (write STATUS: BLOCKED naming
  the package and why).
- `infra/`, `.github/`, Dockerfiles, `docker-compose.yml`, `.claude/`, `factory/factory.config.json`.
- Existing Alembic revisions: add a new one, never edit a merged one.
