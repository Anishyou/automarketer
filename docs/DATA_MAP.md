# Data map

What AutoMarketer stores, about whom, for how long and who else receives it (NFR-C4). It is written to be the technical
annex of a data processing agreement; the operator of an installation adds who they are, the legal basis, the hosting
region and the contracts with the services they switch on. It is not legal advice.

The people in the data: **members** (they have an account), **contacts** (an owner asked for photos, someone invited, a
client with a review link), **visitors** (they open a published short link) and whoever appears in a customer's photos,
website or posts.

## What is stored

Everything below is in Postgres. "Workspace" as a period means: until the workspace is deleted, which is 7 days after its
owner asks for it (`docs/RUNBOOK.md`, "Exporting and deleting a workspace"). "Export" says whether the owner's export has it.

| Table | Personal data | Kept | Export |
|---|---|---|---|
| `users` | email, password (Argon2 hash) | until the last workspace they are in is deleted | email |
| `sessions` | none (hash of the session token) | with the user | no |
| `memberships` | role, WhatsApp number | until they leave, or workspace | yes |
| `invites` | email, who invited | until accepted, declined, cancelled or replaced; an expired one stays till then | yes |
| `api_keys` | name, who made it (hash of the key) | workspace | without the hash |
| `audit_events` | who did what; names and emails in the details | 1 year | yes |
| `workspaces` | a name | workspace | yes |
| `brands`, `brand_profile_versions`, `strategies`, `calendar_slots` | what a website says about people; who edited | workspace | yes |
| `crawl_pages` | what the website's pages say | 30 days | no |
| `assets` (and the files in storage) | people in photos and videos | workspace; 30 days after a delete | yes |
| `photo_requests` | email or phone, the sender's name and email | workspace | without token and PIN |
| `voice_profiles`, `voice_posts` | captions of the brand's own Instagram posts | workspace; posts until the next import drops them | yes |
| `posts`, `post_variants`, `post_alternatives` | whatever the text says | workspace | yes |
| `review_events` | who approved, rejected or edited; a client's name | workspace | yes |
| `post_comments` | a client's name and words | workspace | yes |
| `client_links` | a client's name, when they last opened it | until removed, or workspace | no |
| `approval_links` | which member got which email, what they decided | workspace | no |
| `publish_attempts`, `metric_snapshots`, `learnings` | none (counts per post, no followers) | workspace | yes |
| `social_accounts` | handle, who connected it and when (the consent record) | workspace | yes |
| `aggregator_profiles` | none (the partner's key, encrypted) | workspace | no |
| `short_links` | none | workspace | yes |
| `link_clicks` | time, kind of device, the referring site's host; no IP, user agent or cookie | workspace | yes |
| `webhooks` | none (address and signing secret) | workspace | without the secret |
| `usage_records` | none (which model, tokens, cost) | workspace | yes |
| `jobs` | ids and results; what a form or link passed on | 30 days after they finish | no |
| `rate_limits` | IP address (sign-in, public links), user id | 7 days | no |

Logs hold ids, paths without tokens, and durations; secrets and message contents are never logged. How long they stay, and
how long database backups do, is up to the operator.

## Who else receives data

Only the services the operator configured. With `PROVIDERS=fake` none of the first six is called.

| Service | When | What it receives |
|---|---|---|
| OpenAI | always with `PROVIDERS=real` | website text, brand profile, captions, reviewers' reasons, post results, image descriptions; photos for alt text, improving and safety checks |
| Anthropic | when set as a text provider | the same texts, and photos for alt text |
| Stability AI | when set as an image provider | image descriptions, never a photo |
| Publishing partner (`AGGREGATOR_API_URL`) | on connecting an account and publishing | the brand's id, posts with their media; it returns handles, results and past Instagram posts |
| Meta (WhatsApp) | when `WHATSAPP_*` is set | a member's or an owner's phone number, sender and brand name, the post to approve |
| Email server (`SMTP_HOST`) | on invites, photo requests, approvals and notices | email addresses, post texts and pictures |
| Open-Meteo | when the weather is configured | the town of the brand's first address and its country |
| Object storage (`S3_*`) | with `STORAGE_BACKEND=s3` | photos, videos, exports |
| Sentry, OpenTelemetry | when `SENTRY_DSN` or `OTEL_EXPORTER_OTLP_ENDPOINT` is set | errors and timings with ids; emails, request bodies and addresses are removed |
| Customers' own webhooks | when they add one | the events of their posts |

The websites we read and the links we check see our address and `AutoMarketerBot/1.0`.

## A person's rights

- **Access and portability:** the owner's export (Settings, Export and delete) covers a workspace. A member or a contact
  asks the workspace's owner.
- **Deletion:** deleting the workspace removes all of the above and its files (`rate_limits` within 7 days), and the
  partner's profiles, unless the partner can't be reached for a day: then the log names the one to delete there by hand.
  Posts already published stay on the networks. Removing a member ends their access; their account stays while they have another
  workspace, and what they did stays in the record.
- **Correction:** the owner edits it in the app. An account's email can't be changed there yet.

## Not automatic yet

- `usage_records`, `review_events`, `publish_attempts`, `photo_requests` and `approval_links` have no period of their own.
- The account of a member who was removed and is in no other workspace.
- One contact's data, such as a phone number in an old photo request, can only be removed by the operator in the database.
