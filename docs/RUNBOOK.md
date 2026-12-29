# AutoMarketer runbook

The operator guide: running, deploying, configuring, backing up and fixing AutoMarketer.
`CLAUDE.md` is the reference for agents working on the code; the two agree.

## Run locally

```bash
make setup                          # uv sync (apps/api) + pnpm install (apps/web)
docker compose up -d postgres minio
make migrate                        # alembic upgrade head
make seed                           # the demo workspace, on the fake providers
PORT=5110 make dev-api              # http://localhost:5110 (docs at /docs)
PORT=5111 make dev-web              # http://localhost:5111
make dev-worker                     # python -m app.worker
```

Keep `PROVIDERS=fake` locally: no real LLM, image, email or social call happens.

`make seed` builds a demo workspace: a user, `Demo workspace`, the brand Nori Kitchen with its
profile, a saved strategy, a 4-week calendar and 3 posts waiting in the review queue, each with an
image. It is idempotent: a step whose result exists is skipped, so a second run (also after you
edited or approved the demo posts) changes nothing and prints the same workspace id, and a run
that was interrupted or failed carries on from that step. It refuses to run unless
`PROVIDERS=fake`.

Sign in at http://localhost:5111/auth with `app.seed.DEMO_EMAIL` and `app.seed.DEMO_PASSWORD`;
`make seed` prints both values and the workspace id. This login is public, because it is in the
repository, so run the seed only on local or throwaway stacks, never on one anyone else can reach.

The clickable prototype needs no API: `docker compose up web`, then
http://localhost:5111/prototype.

## The compose stack

```bash
docker compose up -d
docker compose logs setup               # the sign-in URL and the demo login
```

The `setup` service runs once before the api and the worker start: `alembic upgrade head`, then the
demo seed unless `PROVIDERS=real`. Both are safe to repeat, so every `up` runs them. When it fails,
the api and the worker do not start; its log says why. With `STORAGE_BACKEND=local` all three share
the `apphome` volume, so images the worker makes are visible to the api.

## Deploy

1. Build: `make build` (the api Docker image and the Next.js build).
2. Configure from the environment only (see Environment). A bad value stops the process at
   startup with `Invalid configuration:` and one line per variable.
3. Migrate before rollout: `alembic upgrade head` (migrations are forward-only). A migration that adds an
   index holds back writes to that table while it builds, so with a lot of data pick a quiet hour.
4. Run two kinds of process from the api image: the API (`uvicorn app.main:app`) and the worker
   (`python -m app.worker`). Run any number of workers: jobs are claimed with `SKIP LOCKED`, and
   the scheduler tick and the cleanup are safe to run side by side. An API process uses one CPU, so run
   one per CPU: `WEB_CONCURRENCY=2` (read by uvicorn) on two. One process alone answers 50 requests a
   second only just within NFR-P1. The processes share nothing in memory, so with `STORAGE_BACKEND=local`
   set `STORAGE_SIGNING_KEY` (else one refuses the media links another signed), and a scrape of
   `/metrics` reads the request times of whichever process answers it (the queue's numbers are the same
   from all). For exact request times, run one process per container and scrape each. Each process also
   counts the per-address limits on short links for itself, so two allow up to twice as many, and opens
   its own connections to Postgres (up to 15).
5. Probes: `GET /health` (liveness, no dependencies) and `GET /ready` (database, storage and the
   queue (jobs table); 503 `not_ready` when one fails). `/ready` also reports
   `queue_oldest_age_seconds`: seconds since the oldest due queued job became due, 0 when none is
   due. It never fails the probe; alert on it from `/metrics` instead.
6. Stop with SIGTERM: a worker finishes its in-flight job, claims nothing new and exits 0.

Before a release, `make bench` (with Postgres up, on a machine that does nothing else; best with 4 CPUs
or more) measures the performance targets (NFR-P1 with two API processes, NFR-P3) in a throwaway
database and exits 1 when one is missed. It runs on the fake providers, so an image's or a website's own
time comes on top.

Never seed a reachable stack. If a stack seeded with fake providers is about to be exposed, delete
the demo user and its `Demo workspace` first.

Before go-live with `PROVIDERS=real`, confirm with the publishing partner what this release checked
only against the FakeAggregator and the contract fixtures in `apps/api/tests/fixtures/aggregator/`:
the delete contract (`DELETE /api/post` with `{"id", "platforms"}`, used by Remove on the post page),
that Instagram posts can't be removed through it (Remove is offered for every other platform), LinkedIn's
media limits and the names of its numbers (`MEDIA_RULES` and `METRIC_FIELDS`), and that the publish bucket (5 at once, then one every 72 minutes per profile and platform)
fits the partner's per-profile limits.

A brand whose profile at the partner already has LinkedIn linked starts publishing there on its own at the
next account sync after the release that added LinkedIn; before, its LinkedIn posts came as a ZIP.

## Security headers

The API and the web app send HSTS, `X-Content-Type-Options`, `X-Frame-Options` and a
Content-Security-Policy (NFR-S4). The web app's policy (`apps/web/lib/csp.ts`) has a new nonce per
response, so a proxy or CDN must not cache its pages. It allows photos and videos only from the web
app itself, the API and `MEDIA_ORIGIN`.

With `STORAGE_BACKEND=s3`, set `MEDIA_ORIGIN` on the web server to the scheme and host of the `url`
that `GET /v1/brands/{brand_id}/assets` returns; unset, the browser blocks every photo and video. A
malformed value makes every page answer 500, with the reason in the web server's log.

With `STORAGE_BACKEND=local` the signed photo and video URLs use `PUBLIC_API_URL`, so it must be the same
origin as the web build's `NEXT_PUBLIC_API_URL` (`localhost` and `127.0.0.1` differ), or the policy blocks them.

## API keys

Owners and admins create and revoke keys under Settings, API keys (or `/v1/workspaces/{workspace_id}/api-keys`,
signed in). A key is shown once and stored only as its SHA-256, so a lost one can't be recovered: revoke it and
create another. Send it as a bearer token:

```bash
curl -H "Authorization: Bearer $AUTOMARKETER_API_KEY" "$PUBLIC_API_URL/v1/workspaces/$WORKSPACE_ID/brands"
```

A key works in one workspace, with its role and never more than its creator's current role; it stops working while
its creator isn't a member. A leaked key stops the moment it is revoked.

## Webhooks

Owners and admins add up to 10 https addresses under Settings, Notifications. Each gets a POST for the events it
chose: `post.needs_review` (written, rewritten, or its video is ready), `post.published` and `post.failed`. A post
that was exported to be posted by hand sends none.

```json
{"id":"<delivery>","type":"post.published","occurred_at":"2026-10-22T08:40:00+00:00","workspace_id":"…",
 "data":{"post_id":"…","brand_id":"…","status":"published","platforms":["facebook"],"starts_at":"…","failure_reason":null}}
```

The signing secret is shown once, when the webhook is added. To check a request, take `t` and `v1` from
`X-AutoMarketer-Signature: t=<unix seconds>,v1=<hex>`, compute the HMAC-SHA256 of `<t>.<raw body>` with the secret,
compare it with `v1` in constant time, and refuse a `t` older than a few minutes:

```python
expected = hmac.new(secret.encode(), t.encode() + b"." + raw_body, hashlib.sha256).hexdigest()
ok = hmac.compare_digest(expected, v1) and abs(time.time() - int(t)) < 300
```

Any answer outside 200 to 299 (a redirect too), or none within 5 seconds, is tried again, 12 times over 3 to 4 hours.
After 50 failed attempts in a row a webhook is switched off: its events are dropped until a Send test gets through.
Deliveries wait until the worker has no other work due. A repeat has
the same `id` and `X-AutoMarketer-Delivery`, so a receiver can ignore one it has seen; events can arrive out of order.
Only public addresses are called. Secrets are encrypted with `TOKEN_ENCRYPTION_KEY`: after changing it, remove each
webhook and add it again.

## Exporting and deleting a workspace

Settings > Export and delete, for the workspace's owner only (FR-L5).

- **Export:** a `workspace_export` job writes a ZIP with one JSON file per table, `people.json` and `media.json`,
  which has a download link per photo and video. It leaves out sessions, passwords, keys, tokens and raw crawl
  pages. The owner gets an email that points to the page; the file and the links work for 7 days, then
  `workspace_export_cleanup` deletes the file. With `STORAGE_BACKEND=s3`, links signed with temporary AWS
  credentials stop working when those expire.
- **Planning a deletion** needs the workspace's name typed. From then on only the owner gets in, and only to look,
  export or cancel; other members, API keys, and photo, invite and approval links answer 404. Jobs wait, nothing is
  written or published, and no digest goes out.
- **Cancelling**, for 7 days: jobs go on. Posts whose time passed meanwhile are marked failed, with a note, so
  they don't all go out at once.
- **After 7 days** the worker's tick deletes the files, the profiles at the publishing partner (which disconnects the
  social accounts) and then every row, with the accounts of members who are in no other workspace. Published posts
  stay on the social networks, but their short links answer 404. Nothing brings it back except a database and
  storage backup.
- A storage error is logged as `workspace_deletion_failed` and tried again at the next tick. An unreachable partner
  holds a deletion up for a day at most; then `partner_profile_left` names the brand whose profile you must delete
  at the partner by hand.

## Environment

| Variable | Default | Required | Purpose |
|---|---|---|---|
| `DATABASE_URL` | local compose Postgres | always (`postgresql+asyncpg://`) | Postgres connection |
| `LOG_LEVEL` | `INFO` | no | `DEBUG`, `INFO`, `WARNING` or `ERROR` |
| `PROVIDERS` | `fake` | no | `fake` (no outside calls) or `real` |
| `CORS_ORIGINS` | `["http://localhost:5111"]` | no | exact web origins allowed to call the API |
| `STORAGE_BACKEND` | `local` | no | `local` disk or `s3` |
| `STORAGE_LOCAL_ROOT` | `automarketer-storage` under the temp dir | no | local storage root |
| `STORAGE_SIGNING_KEY` | random per process | for local signed URLs across processes | at least 32 characters |
| `PUBLIC_API_URL` | `http://localhost:5110` | no | the API's public origin (signed URLs, crawler user agent) |
| `S3_BUCKET` | empty | with `STORAGE_BACKEND=s3` | bucket for assets and exports |
| `S3_ENDPOINT_URL` | AWS | no | S3-compatible endpoint (minio) |
| `S3_REGION` | `us-east-1` | no | S3 region; credentials come from the standard `AWS_*` variables |
| `OPENAI_API_KEY` | none | with `PROVIDERS=real` | text, image and moderation calls; every new photo, those sent through a photo request link too, goes to the text model for its alt text |
| `ANTHROPIC_API_KEY` | none | when a `TEXT_*PROVIDER` is `anthropic` | Claude models for text; once set, a workspace can also choose them |
| `STABILITY_API_KEY` | none | when an `IMAGE_*PROVIDER` is `stability` | Stability AI models for images; once set, a workspace can also choose them |
| `TEXT_PROVIDER` | `openai` | no | text provider, `openai` or `anthropic`, for workspaces that chose none |
| `TEXT_MODEL` | `gpt-6-luna` | with `TEXT_PROVIDER=anthropic` | text model; must be priced for the provider |
| `TEXT_FALLBACK_PROVIDER` | none | with `TEXT_FALLBACK_MODEL` | fallback text provider after a 429, a 5xx, no answer or a refusal (NFR-R4) |
| `TEXT_FALLBACK_MODEL` | none | with `TEXT_FALLBACK_PROVIDER` | fallback text model; must be priced |
| `IMAGE_PROVIDER` | `openai` | no | image provider, `openai` or `stability`; photos are always edited by OpenAI |
| `IMAGE_MODEL` | `gpt-image-2.6-flare` | with `IMAGE_PROVIDER=stability` | image model; must be in `IMAGE_PRICES` for the provider |
| `IMAGE_FALLBACK_PROVIDER` | none | with `IMAGE_FALLBACK_MODEL` | fallback image provider (NFR-R4) |
| `IMAGE_FALLBACK_MODEL` | none | with `IMAGE_FALLBACK_PROVIDER` | fallback image model; must be priced |
| `SENTRY_DSN` | unset (off) | no | Sentry for api and worker |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | unset (nothing recorded) | no | where the api and worker send traces over HTTP, to `/v1/traces` under it |
| `WEATHER_API_KEY` | unset (no weather) | no | Open-Meteo commercial API key: the calendar's ideas then see a 7-day outlook for the brand's first address, once its country is set |
| `METRICS_TOKEN` | unset (`/metrics` is 404) | no | bearer token for `GET /metrics`, at least 32 characters |
| `PUBLIC_WEB_URL` | `http://localhost:5111` | no | the web origin that emailed links point to |
| `NEXT_PUBLIC_API_URL` | `http://localhost:5110` | no | web build: the API origin the browser calls; `next build` inlines it, so a change needs a rebuild |
| `MEDIA_ORIGIN` | unset | with `STORAGE_BACKEND=s3` | web server, read at runtime: the exact origin of the signed S3 URLs, without the bucket path (see Security headers) |
| `EMAIL_FROM` | none | with `PROVIDERS=real` | sender of photo request, approval and publish notice (failed / export ready) emails |
| `SMTP_HOST` | none | with `PROVIDERS=real` | SMTP server |
| `SMTP_PORT` | `587` | no | SMTP port (STARTTLS) |
| `SMTP_USERNAME` | none | no | SMTP login |
| `SMTP_PASSWORD` | none | no | SMTP password |
| `WHATSAPP_PHONE_NUMBER_ID` | unset (no WhatsApp) | with the token | the sending number's id at Meta (digits) |
| `WHATSAPP_ACCESS_TOKEN` | unset (no WhatsApp) | with the id | a permanent system user token that may send messages |
| `WHATSAPP_API_VERSION` | `v24.0` | no | Meta's Graph API version |
| `APPROVAL_LINK_KEY` | fixed development key with `fake` | with `PROVIDERS=real` | signs the approval email's one-tap links, at least 32 characters; api and worker share it |
| `APP_LINK_DOMAIN` | `PUBLIC_API_URL` | no | origin of published short links (`<origin>/l/<code>`); an exact origin that must reach the API |
| `TOKEN_ENCRYPTION_KEY` | fixed fake-mode key with `fake` | with `PROVIDERS=real` | 32 bytes in strict standard base64 (`openssl rand -base64 32`); encrypts stored aggregator profile keys |
| `AGGREGATOR_API_URL` | none | with `PROVIDERS=real` | the publishing aggregator's exact `https://host[:port]` origin |
| `AGGREGATOR_API_KEY` | none | with `PROVIDERS=real` | aggregator API key (printable ASCII, no spaces or line breaks) |
| `AGGREGATOR_DOMAIN` | none | with `PROVIDERS=real` | aggregator domain |
| `AGGREGATOR_PRIVATE_KEY` | none | with `PROVIDERS=real` | aggregator private key |
| `CAP_POSTS_PER_DAY` | `50` | no | daily cap on post generations per workspace (1 to 100000) |
| `CAP_RENDERS_PER_DAY` | `20` | no | daily cap on video renders per workspace (1 to 100000) |
| `CAP_REQUESTS_PER_DAY` | `1000` | no | daily cap on provider requests per workspace (1 to 100000) |
| `CAP_BUDGET_USD_PER_MONTH` | `50` | no | the most a workspace may spend on AI providers in a UTC month, in USD (1 to 100000) |

## WhatsApp

With `WHATSAPP_PHONE_NUMBER_ID` and `WHATSAPP_ACCESS_TOKEN` set, photo requests can go to a phone number and members can
get their approvals as messages (Settings, Notifications). A business may only open a chat with a template that Meta
approved, so create these in English (`en`) in the WhatsApp Manager first; `{{n}}` are the values we send, in this order.
A URL button's address ends in `{{1}}`, and its fixed part must be `PUBLIC_WEB_URL` as shown.

| Template | Header | Body values | Buttons |
|---|---|---|---|
| `automarketer_photo_request` | none | who asks, the brand, the last day the link works | URL "Send photos": `{PUBLIC_WEB_URL}/p/{{1}}` |
| `automarketer_approval` | image | brand, when it goes out, where, the caption (up to 600 characters) | URL "Approve": `{PUBLIC_WEB_URL}/a/{{1}}`, then URL "Skip": the same |
| `automarketer_approval_text` | none | as above | as above |
| `automarketer_code` (category authentication) | none | the code | copy code |

A missing template or a wrong number of values makes Meta refuse the message: `whatsapp_send_failed` (photo requests,
codes) or `digest_message_failed` in the logs, with the status. A message Meta accepted can still fail to arrive; we don't
read its delivery reports. Limits per UTC day: 5 messages to one number and 5 codes per member, 20 photo requests per
workspace. Digest messages are not limited beyond the 10 posts of a digest. This was only tested against a stand-in, so
send yourself one of each before you rely on it.

## Client review links

Anyone who may approve posts can make a link for one brand under Settings, Client links (FR-G5). Whoever opens it, without
an account, sees that brand's posts in review and those already approved, and can approve or comment; nothing else. It
works for 1 to 90 days, at most 20 per brand. The token is signed with `APPROVAL_LINK_KEY`, so a new key ends every link.
A link also stops when it is removed and while the workspace is being deleted, and it is removed for good when its maker
leaves or may no longer approve. An approval through it is recorded as the channel `client` with the name the link was made for
(`review_events.client`); making and removing one are audited as `client_link.created` and `client_link.removed`. A
comment (at most 100 a day per link) keeps autopilot off that post, and shows on it in Review; nobody is emailed about it.

## Members and the audit log

Owners and admins invite people under Settings, Members. The link goes out by email (`EMAIL_FROM`, `SMTP_*`), works
once and for 7 days, and inviting the same address again replaces it; a workspace sends at most 50 invites a UTC day
(`invites.DAILY_LIMIT`). Removing someone also revokes the API keys they made in that workspace
and cancels the invites they sent. The owner can't be
changed or removed.

`GET /v1/workspaces/{workspace_id}/audit` (owners and admins, newest first, `cursor` and `limit`) lists sign-ins, API
keys created and revoked, invites, joins, role changes and removals, social accounts connected and disconnected, and
posts published, sent by hand or removed. `actor` is null for what AutoMarketer did itself, and `api_key` names the key
that acted for the actor.

## Limits and retention

Daily hard caps (FR-L3) hold per workspace per UTC day, on the database clock; every counter
resets at 00:00 UTC. There is no unlimited value.

- `CAP_POSTS_PER_DAY`: every post generation and every regeneration after a reject or retry.
  Jobs that find their work already done are not charged. A charge is never refunded.
- `CAP_REQUESTS_PER_DAY`: every text call (the retry after invalid output and the fallback call
  each count) and every image call. Content moderation is free and not counted.
- `CAP_RENDERS_PER_DAY`: every `video_render` attempt that reaches the render, just before it
  starts. A job that skips, reuses the video an earlier attempt stored or falls back before the
  render is not charged; a retried attempt is charged again, so one video can use up to 3.

A job over a cap fails at once without a retry: it ends `dead`, and `GET /v1/jobs/{job_id}` shows
`error.code` `quota_exceeded` (HTTP 429 in the error envelope) with the limit in the message. The
worker logs `job_dead` with `error_code=quota_exceeded`. The exception is `video_render`: over the
renders cap it falls back to the post's one photo (outcome `fallback`, code `quota_exceeded`) and
the job ends `succeeded`, not `dead`. Recover after the reset with the normal routes: retry a
rejected post, retry a recheck, or generate the slot again. To raise a cap, change the env
variable and restart the API and the workers.

Banned words (Settings, Workspace) apply to posts written or edited after they are saved; posts already checked keep
their result until someone edits them. Who gets the approval emails is set under Settings, Notifications.

The monthly budget (FR-L3) holds per workspace per UTC month. It is `CAP_BUDGET_USD_PER_MONTH`, or less when an
owner or admin set a lower one under Settings, Usage. Before every paid text or image call the month's
`usage_records` are added up; once they reach the budget the call is refused with the same `quota_exceeded`. A call's
cost is known only afterwards, so calls already running can go a little over it. A post that is already written can
still be edited and approved: the check for unsupported claims, a paid call, is then left out with a warning on the
post. Prices come from
`app/providers/pricing.py`: also set a spending limit at the provider itself.

`GET /v1/workspaces/{workspace_id}/usage` shows each limit and what was used. A usage record names the calendar slot
of the post it was made for (FR-L6): `GET /v1/posts/{post_id}/cost` adds them up. Usage from before this column
existed counts towards the month but not towards a post.

Signed-in API requests (NFR-S7): each user has a token bucket, whatever the number of sessions, and so
has each API key: 300 requests at once, then 5 a second (`rate_limit.REQUEST_BUCKET_CAPACITY` and
`REQUEST_BUCKET_INTERVAL`; `requests:user:{user_id}` and `requests:key:{api_key_id}` in
`rate_limits`). Over it every such route answers 429 `rate_limited` with `Retry-After`. Sign-in and
sign-up are limited per IP instead: 20 a minute.

Slideshow videos (FR-F1): a video slot with at least 3 real photos is written in `generating` and
waits for its `video_render` job, which renders the video and moves the post to `needs_review`.
A render that can't be made falls back to the interim photo (outcome `fallback`, job `succeeded`)
and logs `video_render_fallback` with `code` (`too_few_photos`, `photo_unusable`, `moderation_unavailable`,
`quota_exceeded`, `request_limit`, `cancelled`, `photo_deleted`, `render_failed`, `output_invalid`)
and `error_code` (the provider or app error code, else the exception class).
`error_code=ffprobe_not_found` means the worker image lacks ffprobe: install it, then reject each
affected post (a fallen-back post is in `needs_review`, so `/retry` answers `nothing_to_retry`); its
rewrite is planned as a video again. Deleting a photo also deletes the rendered videos made from
it, so their posts are blocked until they are rejected and rewritten.

A post left in `generating` (its `video_render` job was cancelled while still queued, or ended
`dead` after a worker crash on its last attempt) goes to `needs_review` on its one photo at the
worker's next tick, logged as `video_render_fallback`. Before that tick,
`POST /v1/posts/{post_id}/retry` queues a new `video_render` job for its current version instead.

A rejected post whose rewrite died (a provider error, the posts cap, a crash) is queued again by the
tick, 10 minutes later and at most once per UTC day, while its slot is more than 10 minutes ahead; a rewrite
someone cancelled is not. Try again on the post page (`POST /v1/posts/{post_id}/retry`) queues it at
once, unless one is already waiting.

Publishing rate (FR-H4): each connected account has a token bucket, per brand and platform: 5 at
once, then one every 72 minutes (at most 25 sends in any 24 hours, in the `rate_limits` table as
`publish_bucket:{brand_id}:{platform}`). Every call to the partner takes a token, re-sends
included; exports never do. A post whose account is out of tokens is deferred, not failed: nothing
is sent, the job ends `succeeded` with outcome `deferred`, the worker logs `post_publish_deferred`
with `wait_seconds`, and the post waits until a token is free (back in `scheduled`, or still
`publishing` when another platform is live). The post page shows its new time under "Goes out".

Automatic post writing (FR-E1): the worker writes posts for every brand's calendar slots in the
next 8 days (`post_generation.WRITE_AHEAD`) without a click, one `post_generation` job per slot
per UTC day at most (dedupe key `post_generation:{slot_id}:{YYYY-MM-DD}`, at most 100 jobs a
tick). Under `PROVIDERS=real` this spends LLM and image money, limited by the posts cap: the tick
and the calendar's "Write posts" (`POST /v1/brands/{brand_id}/posts/generate`, every future slot of
the brand) queue only as many jobs as today's posts cap leaves, after the jobs already waiting. A
job that still dies `quota_exceeded` is queued again by a later day's tick while its slot is in
the window.

The off switch is `Workspace.auto_write`, on by default for every workspace:

- set it with the calendar's "Write posts automatically" or `PATCH /v1/workspaces/{workspace_id}`
  `{"auto_write": false}` (owner or admin);
- off stops the tick's writing and the provider spend it causes, and cancels the workspace's
  queued automatic jobs (those with a `post_generation:` key); running jobs finish. Rewrites of
  rejected posts still run, and the tick still queues a failed one again;
- "Write posts" still works when the switch is off, and still spends;
- under `PROVIDERS=real`, switch it off before a brand's calendar is planned if no drafts should
  be written: with `PATCH /v1/workspaces/{workspace_id}` `{"auto_write": false}`, or from the
  calendar of a brand that already has slots (the switch is not shown on an empty calendar). A
  brand created through the onboarding wizard is held until its photos arrive (below).

Autopilot (FR-G4) is off for every brand until someone turns on "Post without asking me" on its strategy page (audited as
`autopilot.turned_on`). The tick then queues an `autopilot_notice` job, at most one per brand and hour and after the
brand's quiet hours; the job emails the approvers (the owner when nobody wants approval emails) and sets
`posts.auto_approve_at` 24.5 hours ahead; the tick approves the post then, logged as `post_approved` with `channel=auto`.
An email that fails (`autopilot_notice_failed`) is sent again to that person on the job's retries, over about 21 minutes;
only then, or once everyone was told, is the time set, and never when nobody was told. A post with any flag, or that goes
out before that time, waits for a person; one that gets a flag after its email is logged as `autopilot_held`. To stop it at once, turn autopilot off: posts already approved still go out.

A new brand's drafts are held (`Brand.drafts_held_until`) until its photo request is answered (10
minutes after the last file), expires or is skipped, and at most 7 days from creation when no photo
request is sent. The tick writes nothing for a held brand; Write posts still writes during the hold.
Owner photos re-pick the visuals of unapproved drafts 10 minutes after they arrive (the
`photo_repick` job): those drafts go back through the check and still need an approval. While the hold
is on, the calendar says until when under "Write posts automatically".

A calendar generated without `weeks` covers 4 weeks from tomorrow, and 5 while the brand's drafts are
held, so waiting for photos costs none of the 4 weeks. Its public holidays are the national ones of
the brand's country, set in onboarding or on the strategy page (a region only through `PATCH
/v1/brands/{brand_id}`); without a country there are none and the seasons are northern. A changed
country counts from the next generation on; slots already planned stay.

Retention (NFR-S8), enforced by the worker:

- raw crawl pages (`crawl_pages`): 30 days;
- finished jobs (`succeeded`, `dead`, `cancelled`): 30 days after their last update; queued and
  running jobs are never deleted;
- soft-deleted assets: 30 days after the delete (the restore window), rows and bytes, children
  before their original;
- rate-limit and cap counters: 7 days after their window started;
- audit events: 1 year.

The cleanup starts at the first worker tick after 00:00 UTC and drains in bounded batches: at most
20 batches per kind and about 5 seconds per tick (`retention.TICK_BUDGET`, plus one storage call
in flight), so publishing is never held up for long and a backlog takes several ticks. Once a run
completes, nothing runs until the next UTC day. An asset whose bytes cannot be deleted keeps its
row (and its original), is logged once as `retention_asset_failed` and is retried the next day; it
never keeps the day's run from completing. With
`STORAGE_BACKEND=local` and separate containers, the worker cannot delete bytes the API stored.

`docs/DATA_MAP.md` lists every table with the personal data in it, how long it stays and who else receives it.

Not purged yet: `usage_records`, `review_events`, `publish_attempts`, `photo_requests` and
`approval_links`.

## Traces

Every API response has an `X-Trace-Id`, and the log lines of the request, of the jobs it queued and of the calls they
made carry the same `trace_id`. With `OTEL_EXPORTER_OTLP_ENDPOINT` set (such as `http://collector:4318`) the api and the
worker also send spans: the request by its route, `job {type}`, and each outbound HTTP and provider call. Spans never
hold a URL, a token or an error's text. The other standard OpenTelemetry variables, such as
`OTEL_EXPORTER_OTLP_HEADERS` and `OTEL_TRACES_SAMPLER`, must be in the process environment, not only in `.env`.
Set the endpoint for the api and the worker together: a job queued by a process that records nothing isn't recorded either.
While the collector is down nothing else waits for it, except that a stop takes up to 5 seconds longer.

## Backups and restore

Database, compose Postgres:

```bash
docker compose exec -T postgres pg_dump -U automarketer -Fc automarketer > automarketer.dump
docker compose exec -T postgres pg_restore -U automarketer -d automarketer --clean --if-exists < automarketer.dump
```

Database, managed Postgres: use the provider's automated backups and point-in-time recovery, plus
a periodic `pg_dump -Fc "$URL"` (the `DATABASE_URL` without `+asyncpg`) kept outside the provider.

Object storage: for S3, sync the bucket to a second bucket or region (`aws s3 sync
s3://<bucket> s3://<backup-bucket>`, or bucket replication); for local storage, copy
`STORAGE_LOCAL_ROOT` (for example `rsync -a`).

Restore order: the database first, then storage, then `alembic upgrade head` with the release you
run.

Restore drill, once a quarter: restore the latest dump into a scratch database (`createdb
restore_drill && pg_restore -d restore_drill automarketer.dump`), run `alembic upgrade head`
against it, start an API on it and check `GET /ready`, a sign-in and one asset URL, then drop the
scratch database.

## Incidents

| Symptom | Check | Action |
|---|---|---|
| A process exits at startup with `Invalid configuration:` | the lines under it name each bad variable, never its value | fix the env (see Environment) and restart |
| The queue grows | `automarketer_queue_depth{type}` and `automarketer_queue_oldest_age_seconds` on `/metrics`; are workers running and logging `job_started`? | start more workers; look for one job type stuck on a provider |
| Jobs end dead | `GET /v1/jobs/{job_id}` `error.code`: `quota_exceeded` (a daily cap, see Limits), `provider_error` (the provider failed after the fallback), `lease_expired` (the worker stopped mid-job) | wait for the reset or raise the cap; check the provider; check worker crashes and restarts |
| Publishing fails | the post's `failure_reason`, `GET /v1/posts/{post_id}/attempts` | retryable failures retry on their own; use the `ExportPublisher` fallback (a ZIP to post by hand) and check the aggregator's status page (PRODUCT §11.8) |
| A provider outage | `provider_call` logs with `error`, `provider_fallback` logs | set `TEXT_FALLBACK_PROVIDER` and `TEXT_FALLBACK_MODEL` and restart; image calls have no fallback: generate or retry the posts once the provider is back |
| A storage outage | `GET /ready` shows `storage: fail`; `ready_check_failed` logs | restore the bucket or disk; exports retry on their own; uploads fail until it is back |
| Errors in Sentry | Sentry for api and worker (`SENTRY_DSN`); `AppError`s are never reported | follow the stack trace; requests are scrubbed to method and user id |
| A secret leaked or is due for rotation | which one | `STORAGE_SIGNING_KEY`: set a new key and restart (old signed URLs stop working); `METRICS_TOKEN`: set a new token, restart, update the scraper; `OPENAI_API_KEY`: create a new key, set it, restart, revoke the old one |
