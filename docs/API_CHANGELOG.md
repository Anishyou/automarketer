# API changelog

The API under `/v1` follows [semantic versioning](https://semver.org). `GET /openapi.json` publishes the schema and
`/docs` the browsable reference; `info.version` is the version below.

- **Major:** a change that can break a client: a route, field or error code removed or renamed, a new required
  input, a narrower limit. It gets a new path (`/v2`), and `/v1` keeps working next to it.
- **Minor:** new routes, optional inputs, answer fields and enum values. Clients must ignore fields and values they
  don't know.
- **Patch:** a fix that changes no contract.

A pull request that changes `apps/web/lib/api/openapi.json` raises `API_VERSION` (`apps/api/app/main.py`) and adds its
line here, unless the version on top isn't released yet.

Lists that grow by themselves (brands, posts, the review queue, assets, the audit log, profile versions) come in pages. The
others answer whole, because a person or a constant keeps them short: members and invites, API keys, webhooks, client
links, connected accounts, learnings, voice posts and one post's publish attempts.

## 1.1.0

Added:

- **API keys** (`Authorization: Bearer am_live_…`): `GET/POST /v1/workspaces/{workspace_id}/api-keys`,
  `DELETE /v1/api-keys/{api_key_id}`.
- **Members, invites and the audit log:** `GET …/members`, `POST …/invites`, `PATCH/DELETE /v1/memberships/{membership_id}`
  and `/v1/invites/{invite_id}`, the public `/v1/invite-links/{token}` with `/accept` and `/decline`, `GET …/audit`.
- **Webhooks:** `GET/POST …/webhooks`, `DELETE /v1/webhooks/{webhook_id}`, `POST /v1/webhooks/{webhook_id}/test`.
- **Budgets and costs:** `GET …/usage`, `GET /v1/posts/{post_id}/cost`, `monthly_budget_usd` on the workspace, `cost_usd`
  in the analytics overview.
- **Workspace settings:** `timezone`, `banned_words`, `text_route` and `image_route`; `GET …/providers` lists the models to
  choose from.
- **Export and deletion:** `GET/POST …/export`, `POST/DELETE …/deletion`, `delete_after` on a membership.
- **Brand voice:** `GET /v1/brands/{brand_id}/voice`, `…/voice/import`, `…/voice/samples`,
  `PATCH /v1/voice-posts/{voice_post_id}`, `voice_example` on the brand; `GET /v1/brands/{brand_id}`.
- **Posts:** carousels (`slide_ids`), `…/alternatives`, `…/regenerate`, `…/video` and `…/video/preview`,
  `auto_approve_at` for autopilot, `comments` from clients.
- **Photos:** `POST /v1/assets/{asset_id}/improve`, `version_of` on an asset.
- **Client review links:** `GET/POST /v1/brands/{brand_id}/client-links`, `DELETE /v1/client-links/{client_link_id}`, the
  public `/v1/client-reviews/{token}` with `/posts/{post_id}/approve` and `/posts/{post_id}/comments`.
- **WhatsApp:** `GET/PUT/DELETE …/whatsapp`, `POST …/whatsapp/confirm`, and `phone` instead of `email` in a photo request.
- **Analytics:** `…/analytics/breakdown`, `…/analytics/top-posts`, `…/analytics/posts.csv`, and `platform` in the overview.
- **Learnings:** `GET /v1/brands/{brand_id}/learnings`, `PATCH/DELETE /v1/learnings/{learning_id}`.
- **Profile versions** page with `before` and `limit`.
- LinkedIn is a value of a social account's `platform`.

## 1.0.0

The first version: sign-in, brands, profiles, assets, strategy, calendar, posts, review, approval links, publishing, short
links, social accounts and the analytics overview. Its schema said `0.1.0`.
