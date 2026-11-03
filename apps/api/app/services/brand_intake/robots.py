"""robots.txt parsing and matching per RFC 9309, in-process (NFR-C2).

Not urllib.robotparser: its can_fetch takes the first matching rule in file order and treats `*`
and `$` literally, so `Allow: /` before `Disallow: /admin` allows /admin.
"""

import re
from urllib.parse import quote, unquote, urlsplit

# Reserved characters keep their meaning; everything else gets one percent-encoding.
_SAFE = "/?=&;:@!$'()*+,~"


def _norm(text: str) -> str:
    """The same encoding for rules and paths, so /café and /caf%C3%A9 compare equal."""
    return quote(unquote(text), safe=_SAFE)


def _matches(pattern: str, path: str) -> bool:
    """Whether `pattern` matches the start of `path`: `*` is any run of characters and a final
    `$` anchors the end. One str.find per segment, so no regex backtracking on hostile rules."""
    anchored = pattern.endswith("$")
    first, *rest = (pattern[:-1] if anchored else pattern).split("*")
    if not path.startswith(first):
        return False
    pos, end = len(first), len(path)
    if anchored:
        if not rest:
            return pos == end
        last = rest.pop()
        end -= len(last)
        if end < pos or not path.endswith(last):
            return False
    for segment in rest:
        found = path.find(segment, pos, end)
        if found < 0:
            return False
        pos = found + len(segment)
    return True


class Robots:
    """The rules of one robots.txt for one crawler: its own group, else the `*` group."""

    def __init__(self, text: str, agent: str) -> None:
        # Only the rules of groups naming us or `*` are kept, each once: work and memory stay
        # linear in the file size however many agents a group names.
        agent = agent.lower()
        ours: list[tuple[str, bool]] = []
        star: list[tuple[str, bool]] = []
        named_us = for_us = for_star = in_rules = False
        self.sitemaps: list[str] = []
        for line in text.splitlines():
            key, _, value = line.split("#", 1)[0].partition(":")
            key, value = key.strip().lower(), value.strip()
            if key == "user-agent":
                if in_rules:  # a user-agent line after rules starts a new group
                    for_us = for_star = in_rules = False
                # The product token: `AutoMarketerBot/1.0` names AutoMarketerBot.
                name = re.split(r"[/\s]", value, maxsplit=1)[0].lower()
                for_us |= name == agent
                for_star |= name == "*"
                named_us |= name == agent  # our groups are merged, even when they are empty
            elif key in ("allow", "disallow"):
                in_rules = True
                if value and (for_us or for_star):  # an empty Disallow matches nothing
                    rule = (_norm(value), key == "allow")
                    if for_us:
                        ours.append(rule)
                    if for_star:
                        star.append(rule)
            elif key == "sitemap" and value:
                self.sitemaps.append(value)
        self._rules = ours if named_us else star

    def allowed(self, url: str) -> bool:
        """The longest matching rule wins and Allow wins a tie; no match allows."""
        parts = urlsplit(url)
        path = _norm(parts.path or "/") + (f"?{_norm(parts.query)}" if parts.query else "")
        matched = ((len(p), allow) for p, allow in self._rules if _matches(p, path))
        return max(matched, default=(0, True))[1]
