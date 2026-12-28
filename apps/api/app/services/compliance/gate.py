"""The brand-safety gate (FR-E5): checks a post before review and again before publishing, and
returns review flags; it never raises for content. Compliance rules come from rules.yaml (FR-E9);
text and images are moderated (NFR-S10)."""

import asyncio
import functools
import json
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, get_args
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.errors import AppError
from app.core.safe_http import FetchError, SafeHttpClient
from app.domain.brands import BrandProfile
from app.domain.strategy import Platform
from app.providers.registry import ProviderRegistry
from app.providers.text.base import ProviderError
from app.services import quotas

Level = Literal["block", "warn"]

RULES_PATH = Path(__file__).with_name("rules.yaml")
MAX_LINKS = 5

# Built-in flag codes; a rule id may not reuse one.
BANNED_WORD = "banned_word"
COMPETITOR_NAME = "competitor_name"
HASHTAG_COUNT = "hashtag_count"
UNSUPPORTED_CLAIM = "unsupported_claim"
CLAIMS_CHECK_FAILED = "claims_check_failed"
TOO_MANY_LINKS = "too_many_links"
LINK_UNREACHABLE = "link_unreachable"
MODERATION_TEXT = "moderation_text"
MODERATION_IMAGE = "moderation_image"
MODERATION_FAILED = "moderation_failed"
NO_VISUAL = "no_visual"  # set by post generation (FR-N2) when a post has no image
# Set by post_generation.check_variant from Publisher.validate on the route a publish would take.
PLATFORM_VALIDATION = "platform_validation"
# Set on a variant a reviewer edited until the review_check job has run the gate again (FR-G2).
RECHECK_PENDING = "recheck_pending"
RECHECK_MESSAGE = "Checking your changes. Try again in a moment."
BUILT_IN = {
    BANNED_WORD,
    COMPETITOR_NAME,
    HASHTAG_COUNT,
    UNSUPPORTED_CLAIM,
    CLAIMS_CHECK_FAILED,
    TOO_MANY_LINKS,
    LINK_UNREACHABLE,
    MODERATION_TEXT,
    MODERATION_IMAGE,
    MODERATION_FAILED,
    NO_VISUAL,
    PLATFORM_VALIDATION,
    RECHECK_PENDING,
}

URL = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)
URL_TRAILING = ".,;:!?)]}'\""  # sentence punctuation after a link is not part of it
WHITESPACE = re.compile(r"\s+")

CLAIMS_SYSTEM = (
    "You check a social media post for a brand. List every superlative, guarantee and factual "
    "claim in the post that the brand facts do not support. Quote each one exactly as it appears "
    "in the post and give a short reason. Return an empty list when every claim is supported."
)

Phrase = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Vertical = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlatformRules(_Strict):
    max_hashtags: int = Field(ge=0)


class Rule(_Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    level: Level
    kind: Literal["required", "forbidden", "ai_label"]
    verticals: list[Vertical] | None = None
    platforms: list[Platform] | None = None
    phrases: list[Phrase] | None = Field(None, min_length=1)
    message: str = Field(min_length=1)

    @model_validator(mode="after")
    def _phrases_fit_kind(self) -> "Rule":
        if (self.phrases is None) != (self.kind == "ai_label"):
            raise ValueError(f"rule {self.id}: phrases are required for {self.kind!r} rules only")
        return self


class Rules(_Strict):
    platforms: dict[Platform, PlatformRules]
    rules: list[Rule]

    @model_validator(mode="after")
    def _consistent(self) -> "Rules":
        if missing := set(get_args(Platform)) - set(self.platforms):
            raise ValueError(f"platforms missing: {sorted(missing)}")
        ids = [r.id for r in self.rules]
        if dupes := {i for i in ids if ids.count(i) > 1}:
            raise ValueError(f"duplicate rule ids: {sorted(dupes)}")
        if clash := set(ids) & BUILT_IN:
            raise ValueError(f"rule ids reuse built-in codes: {sorted(clash)}")
        return self


class ReviewFlag(BaseModel):
    level: Level
    code: str
    message: str
    match: str | None = None

    @property
    def key(self) -> str:
        return f"{self.level}:{self.code}"


@dataclass(frozen=True)
class GateImage:
    data: bytes
    ai_generated: bool


class Claim(BaseModel):
    quote: str
    reason: str


class ClaimCheck(BaseModel):
    claims: list[Claim] = Field(max_length=10)


def load_rules(path: Path) -> Rules:
    """The rules file, validated; raises ValueError naming the problem."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"{path.name} is not valid YAML: {exc}") from None
    return Rules.model_validate(data)  # a ValidationError is a ValueError


@functools.cache
def shipped_rules() -> Rules:
    return load_rules(RULES_PATH)


def _norm(text: str) -> str:
    """NFKC, format characters (zero-width, soft hyphen) dropped, casefolded, one space per run."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return WHITESPACE.sub(" ", text.casefold())


@functools.lru_cache(maxsize=256)
def _pattern(phrases: tuple[str, ...]) -> tuple[re.Pattern[str], dict[str, str]]:
    """One pattern for a phrase list (literal, whole words) and normalised phrase -> phrase."""
    by_norm: dict[str, str] = {}
    for p in phrases:
        by_norm.setdefault(_norm(p).strip(), p)
    alternatives = "|".join(re.escape(p) for p in sorted(by_norm, key=len, reverse=True))
    return re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)"), by_norm


def _found(phrases: Sequence[str], norm_text: str) -> list[str]:
    """The phrases found in `norm_text` (already normalised), distinct, in match order."""
    # A phrase of nothing but invisible characters would match every text.
    phrases = tuple(p.strip() for p in phrases if _norm(p).strip())
    if not phrases:
        return []
    pattern, by_norm = _pattern(phrases)
    return list(dict.fromkeys(by_norm[m.group()] for m in pattern.finditer(norm_text)))


async def check(
    registry: ProviderRegistry,
    http: SafeHttpClient,
    *,
    workspace_id: UUID,
    profile: BrandProfile,
    platform: Platform,
    text: str,
    hashtags: Sequence[str] = (),
    link: str | None = None,
    images: Sequence[GateImage] = (),
    banned_words: Sequence[str] = (),
    job_id: UUID | None = None,
) -> list[ReviewFlag]:
    """Every finding as a flag, in check order; [] for a clean post. `text` is everything the post
    says (caption, first comment, alt text)."""
    rules = shipped_rules()
    checked = " ".join([text, *hashtags])
    norm = _norm(checked)
    vertical = profile.industry.value.vertical.strip().casefold()
    flags = [
        ReviewFlag(level="block", code=BANNED_WORD, message="Uses a banned word.", match=m)
        for m in _found(banned_words, norm)
    ]
    flags += [
        ReviewFlag(level="warn", code=COMPETITOR_NAME, message="Names a competitor.", match=m)
        for m in _found(profile.competitors.value, norm)
    ]
    flags += _rule_flags(rules, vertical, platform, norm, images)
    limit = rules.platforms[platform].max_hashtags
    if len(hashtags) > limit:
        message = f"Has {len(hashtags)} hashtags; {platform} allows at most {limit}."
        flags.append(ReviewFlag(level="warn", code=HASHTAG_COUNT, message=message))
    flags += await _claim_flags(registry, workspace_id, job_id, profile, checked, norm)
    flags += await _link_flags(http, checked, link)
    flags += await _moderation_flags(registry, checked, images)
    seen: set[tuple[str, str, str | None]] = set()
    unique = []
    for flag in flags:
        if (flag.level, flag.code, flag.match) not in seen:
            seen.add((flag.level, flag.code, flag.match))
            unique.append(flag)
    return unique


def _rule_flags(
    rules: Rules, vertical: str, platform: Platform, norm: str, images: Sequence[GateImage]
) -> list[ReviewFlag]:
    flags = []
    for rule in rules.rules:
        if rule.verticals is not None and vertical not in rule.verticals:
            continue
        if rule.platforms is not None and platform not in rule.platforms:
            continue
        flag = ReviewFlag(level=rule.level, code=rule.id, message=rule.message)
        if rule.kind == "required" and not _found(rule.phrases or (), norm):
            flags.append(flag)
        elif rule.kind == "forbidden":
            flags += [
                flag.model_copy(update={"match": m}) for m in _found(rule.phrases or (), norm)
            ]
        elif rule.kind == "ai_label" and any(i.ai_generated for i in images):
            flags.append(flag)
    return flags


async def _claim_flags(
    registry: ProviderRegistry,
    workspace_id: UUID,
    job_id: UUID | None,
    profile: BrandProfile,
    checked: str,
    norm: str,
) -> list[ReviewFlag]:
    facts = {
        "description": profile.description.value,
        "usps": profile.usps.value,
        "products": [p.name for p in profile.products.value],
        "offers": [o.model_dump() for o in profile.offers.value],
    }
    prompt = f"Brand facts:\n{json.dumps(facts, ensure_ascii=False)}\n\nPost:\n{checked}"
    try:
        result = await registry.structured(
            ClaimCheck,
            workspace_id=workspace_id,
            job_id=job_id,
            system=CLAIMS_SYSTEM,
            prompt=prompt,
        )
    except AppError as exc:
        if exc.code == quotas.QUOTA_EXCEEDED and exc.details.get("kind") != "budget":
            raise  # a daily cap must fail the job, never become a warn flag
        # A spent budget lasts up to a month: a post that is already written must not wait for it.
        message = "The unsupported-claims check could not run; check the claims by hand."
        return [ReviewFlag(level="warn", code=CLAIMS_CHECK_FAILED, message=message)]
    return [
        ReviewFlag(
            level="warn",
            code=UNSUPPORTED_CLAIM,
            message=f"A claim the brand facts don't support: {c.reason}",
            match=c.quote,
        )
        for c in result.claims
        if c.quote.strip() and _norm(c.quote) in norm
    ]


async def _link_flags(http: SafeHttpClient, checked: str, link: str | None) -> list[ReviewFlag]:
    found = [u.rstrip(URL_TRAILING) for u in URL.findall(checked)]
    urls = list(dict.fromkeys([*found, *([link] if link else [])]))
    flags = []
    if len(urls) > MAX_LINKS:
        message = f"Has {len(urls)} links; only the first {MAX_LINKS} were checked."
        flags.append(ReviewFlag(level="warn", code=TOO_MANY_LINKS, message=message))
    checked_urls = urls[:MAX_LINKS]
    reachable = await asyncio.gather(*(_reachable(http, u) for u in checked_urls))
    flags += [
        ReviewFlag(
            level="warn", code=LINK_UNREACHABLE, message="The link does not answer 200.", match=u
        )
        for u, ok in zip(checked_urls, reachable, strict=True)
        if not ok
    ]
    return flags


async def _reachable(http: SafeHttpClient, url: str) -> bool:
    try:
        return (await http.head(url)).status == 200
    except FetchError:
        return False


async def _moderation_flags(
    registry: ProviderRegistry, checked: str, images: Sequence[GateImage]
) -> list[ReviewFlag]:
    flags = []
    try:
        result = await registry.moderate(text=checked)
        if result.flagged:
            message = f"Content moderation flagged the text ({_categories(result.categories)})."
            flags.append(ReviewFlag(level="block", code=MODERATION_TEXT, message=message))
        for image in images:
            result = await registry.moderate(image=image.data)
            if result.flagged:
                message = f"Content moderation flagged an image ({_categories(result.categories)})."
                flags.append(ReviewFlag(level="block", code=MODERATION_IMAGE, message=message))
    except (ProviderError, AppError):  # AppError: no moderation provider is configured
        message = "Content moderation could not run; the post cannot pass until it does."
        flags.append(ReviewFlag(level="block", code=MODERATION_FAILED, message=message))
    return flags


def _categories(categories: list[str]) -> str:
    return ", ".join(categories) or "no category given"
