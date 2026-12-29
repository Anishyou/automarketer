"""A big workspace for `make bench` and the plan tests (NFR-P1): one agency with many brands and
years of posts, next to other workspaces, written with a few INSERT … SELECT statements."""

import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.security import hash_token
from app.providers.text.fake import CANNED

WORKSPACE = uuid.UUID("0190c000-0000-7000-8000-000000000001")
BRAND = uuid.UUID("0190c000-0000-7000-8000-000000100001")  # its first brand


@dataclass(frozen=True)
class Size:
    brands: int  # of the big workspace
    posts: int  # per brand; one in twenty is still ahead
    others: int  # other workspaces, with one brand and 50 posts each
    users: int = 1  # owners of the big workspace, each with a session: see token()


def token(user: int) -> str:
    return f"bench-session-{user}"


# A time-ordered id: the milliseconds of `at`, then what makes it unique.
ID = """
CREATE FUNCTION pg_temp.bid(at timestamptz, key text) RETURNS uuid LANGUAGE sql IMMUTABLE AS $$
  SELECT (lpad(to_hex((extract(epoch FROM at) * 1000)::bigint), 12, '0') || '7'
          || substr(md5(key), 1, 3) || '8' || substr(md5(key), 4, 15))::uuid $$
"""

# (n, workspace, brand, i, at): one row per post; i counts from the brand's newest. In time order,
# so the workspaces' rows lie mixed on disk as they do once the app has run for years.
PLAN = """
CREATE TEMP TABLE plan ON COMMIT DROP AS
SELECT row_number() OVER () AS n, b.workspace_id, b.id AS brand_id, i,
       date_trunc('hour', now()) + (CAST(:ahead AS int) * interval '1 day')
         - (i * interval '12 hours') AS at
FROM brands b
CROSS JOIN LATERAL generate_series(
  1, CASE WHEN b.workspace_id = :ws THEN CAST(:posts AS int) ELSE 50 END) i
ORDER BY at, b.id
"""

FILL = [
    """INSERT INTO workspaces (id, name)
    SELECT ('0190c000-0000-7000-8000-' || lpad(to_hex(n), 12, '0'))::uuid, 'Workspace ' || n
    FROM generate_series(1, 1 + CAST(:others AS int)) n""",
    """INSERT INTO brands (id, workspace_id, timezone, website_url, learnings_due_at, digest_due_at)
    SELECT ('0190c000-0000-7000-8000-' || lpad(to_hex(x'100000'::int + n), 12, '0'))::uuid,
      ('0190c000-0000-7000-8000-'
       || lpad(to_hex(GREATEST(0, n - CAST(:brands AS int)) + 1), 12, '0'))::uuid,
      'Europe/London', 'https://example.com/' || n, now() + interval '3 days',
      now() + interval '1 day'
    FROM generate_series(1, CAST(:brands AS int) + CAST(:others AS int)) n""",
    """INSERT INTO brand_profile_versions (id, workspace_id, brand_id, version, fields)
    SELECT gen_random_uuid(), workspace_id, id, v, CAST(:profile AS jsonb)
    FROM brands, generate_series(1, 5) v""",
    """INSERT INTO social_accounts (id, workspace_id, brand_id, platform, handle, consented_at)
    SELECT gen_random_uuid(), workspace_id, id, p, 'nori', now()
    FROM brands, unnest(ARRAY['instagram', 'facebook']) p""",
    PLAN,
    """INSERT INTO calendar_slots (id, workspace_id, brand_id, platform, starts_at, pillar, format,
      idea, why_now, cites_kind, cites_label, created_at)
    SELECT pg_temp.bid(at, 's' || n), workspace_id, brand_id,
      CASE i % 2 WHEN 0 THEN 'instagram' ELSE 'facebook' END, at,
      (ARRAY['Menu hero', 'Offers', 'Behind the scenes'])[1 + i % 3],
      (ARRAY['image', 'carousel', 'video'])[1 + i % 3], 'Tonkotsu, 18 hours in the pot',
      'First cold week', 'season', 'winter', at FROM plan""",
    """INSERT INTO posts (id, workspace_id, brand_id, slot_id, status, publish_at, created_at)
    SELECT pg_temp.bid(at, 'p' || n), workspace_id, brand_id, pg_temp.bid(at, 's' || n),
      CASE WHEN at <= now() THEN CASE i % 20 WHEN 0 THEN 'skipped' ELSE 'published' END
           WHEN i % 2 = 0 THEN 'scheduled' ELSE 'needs_review' END,
      CASE WHEN at <= now() OR i % 2 = 0 THEN at END, at FROM plan""",
    """INSERT INTO assets (id, workspace_id, brand_id, parent_id, variant, type, source, name, ext,
      size_bytes, width, height, created_at)
    SELECT pg_temp.bid(at, k || n), workspace_id, brand_id,
      CASE k WHEN 'thumbnail' THEN pg_temp.bid(at, 'original' || n) END, k, 'image', 'uploaded',
      'photo.jpg', 'jpg', 100000, 1080, 1350, at
    FROM plan, unnest(ARRAY['original', 'thumbnail']) WITH ORDINALITY t (k, o) ORDER BY o""",
    """INSERT INTO post_variants (id, workspace_id, post_id, platform, text, hashtags, alt_text,
      language, visual_source, asset_id, ai_generated, visual_reason, review_flags, created_at)
    SELECT pg_temp.bid(at, 'v' || n), workspace_id, pg_temp.bid(at, 'p' || n),
      CASE i % 2 WHEN 0 THEN 'instagram' ELSE 'facebook' END,
      'Tonkotsu ramen: 18 hours in the pot.', '["ramen"]', 'A bowl of ramen', 'en', 'uploaded',
      pg_temp.bid(at, 'original' || n), false, 'Your photo.', '[]', at FROM plan""",
    """INSERT INTO publish_attempts (id, workspace_id, post_id, post_variant_id, platform,
      attempt_no, round, idempotency_key, status, remote_id, url, finished_at, created_at,
      via_aggregator)
    SELECT pg_temp.bid(at, 'a' || n), workspace_id, pg_temp.bid(at, 'p' || n),
      pg_temp.bid(at, 'v' || n), CASE i % 2 WHEN 0 THEN 'instagram' ELSE 'facebook' END, 1, 0,
      pg_temp.bid(at, 'v' || n) || ':' || 1, 'succeeded',
      'fake-post-' || substr(md5('a' || n), 1, 16), 'https://example.com/p/' || n, at, at, false
    FROM plan WHERE at <= now() AND i % 20 > 0""",
    """INSERT INTO metric_snapshots (id, workspace_id, post_id, post_variant_id, platform, horizon,
      reach, likes, saves, created_at)
    SELECT gen_random_uuid(), workspace_id, pg_temp.bid(at, 'p' || n),
      pg_temp.bid(at, 'v' || n), CASE i % 2 WHEN 0 THEN 'instagram' ELSE 'facebook' END, h,
      500 + n % 700, n % 90, n % 20, at + interval '7 days'
    FROM plan, unnest(ARRAY['1h', '24h', '72h', '7d']) h WHERE at <= now() AND i % 20 > 0""",
    """INSERT INTO review_events (id, workspace_id, post_id, kind, version, created_at)
    SELECT pg_temp.bid(at, 'e' || n), workspace_id, pg_temp.bid(at, 'p' || n), 'approve', 2,
      at - interval '1 day' FROM plan WHERE at <= now()""",
    """INSERT INTO jobs (id, workspace_id, type, status, run_after, dedupe_key, created_at)
    SELECT pg_temp.bid(at, h || n), workspace_id, 'metrics_pull',
      CASE WHEN at + interval '7 days' <= now() THEN 'succeeded' ELSE 'queued' END,
      GREATEST(at, now()) + interval '7 days', 'metrics:' || n || '-' || h, at
    FROM plan, unnest(ARRAY['1h', '24h', '72h', '7d']) h WHERE at <= now()""",
    """INSERT INTO audit_events (id, workspace_id, action, created_at)
    SELECT pg_temp.bid(at, 'u' || n), workspace_id, 'member.role_changed', at FROM plan
    WHERE workspace_id <> :ws OR i % 10 = 0""",
]


async def fill(conn: AsyncConnection, size: Size) -> None:
    """Writes the data and analyses it, in the caller's transaction."""
    params = {
        "ws": WORKSPACE,
        "brands": size.brands,
        "posts": size.posts,
        "others": size.others,
        "ahead": size.posts // 40,
        "profile": CANNED["BrandProfile"],
    }
    await conn.execute(text(ID))
    for statement in FILL:
        used = {k: v for k, v in params.items() if f":{k}" in statement}
        await conn.execute(text(statement), used)
    for n in range(size.users):
        user = uuid.uuid4()
        await conn.execute(
            text("INSERT INTO users (id, email) VALUES (:u, :e)"),
            {"u": user, "e": f"bench-{n}@example.com"},
        )
        await conn.execute(
            text(
                "INSERT INTO memberships (id, workspace_id, user_id, role)"
                " VALUES (gen_random_uuid(), :w, :u, 'owner')"
            ),
            {"w": WORKSPACE, "u": user},
        )
        await conn.execute(
            text(
                "INSERT INTO sessions (id, user_id, token_hash, expires_at)"
                " VALUES (gen_random_uuid(), :u, :t, now() + interval '1 day')"
            ),
            {"u": user, "t": hash_token(token(n))},
        )
    await conn.execute(text("ANALYZE"))
