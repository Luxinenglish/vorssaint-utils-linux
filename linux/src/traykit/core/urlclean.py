# SPDX-License-Identifier: GPL-3.0-or-later
"""Strip tracking parameters from links (port of the macOS URLCleaning)."""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit

TRACKED_PARAMETERS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "utm_name", "utm_reader", "utm_viz_id", "utm_pubreferrer",
    "fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "yclid",
    "mc_cid", "mc_eid", "igshid", "twclid", "ttclid", "li_fat_id",
    "mkt_tok", "_hsenc", "_hsmi", "__twitter_impression",
    "fb_action_ids", "fb_action_types", "fb_source", "mibextid",
})

# Trackers only one site uses: `si` is a share token on YouTube but a real
# parameter elsewhere, `t` is a tracker on X but a timestamp on YouTube.
HOST_PARAMETERS: dict[str, frozenset[str]] = {
    "youtube.com": frozenset({"si", "pp", "feature", "kw"}),
    "youtu.be": frozenset({"si", "pp", "feature", "kw"}),
    "twitter.com": frozenset({"s", "t", "cn", "src", "refsrc", "ref_src", "ref_url"}),
    "x.com": frozenset({"s", "t", "cn", "src", "refsrc", "ref_src", "ref_url"}),
    "instagram.com": frozenset({"igsh"}),
    "spotify.com": frozenset({"si"}),
    "reddit.com": frozenset({
        "correlation_id", "ref_campaign", "ref_source", "rdt", "share_id",
        "_branch_match_id", "$deep_link", "$3p", "$original_url",
    }),
    "tiktok.com": frozenset({
        "u_code", "preview_pb", "_d", "_t", "_r", "timestamp", "user_id",
        "share_app_name", "share_iid",
    }),
    "bilibili.com": frozenset({
        "spm_id_from", "from_spmid", "from_source", "share_source", "share_from",
        "share_medium", "share_plat", "share_tag", "share_session_id", "msource",
        "refer_from", "seid", "unique_k", "vd_source", "plat_id", "buvid", "bbid",
        "up_id", "is_story_h5", "timestamp", "ts", "visit_id", "session_id",
        "broadcast_type", "is_room_feed",
    }),
    "xiaohongshu.com": frozenset({
        "xhsshare", "author_share", "xsec_source", "share_from_user_hidden",
        "shareredid", "share_id", "exsource", "app_version", "app_platform",
        "apptime", "appuid",
    }),
}

ALL_SITES = ""
UTM_WILDCARD = "utm_*"


@dataclass(frozen=True)
class Result:
    url: str
    removed: list[str]


@dataclass
class Rules:
    """User changes: names added and built-in names switched off, per site."""

    added: dict[str, set[str]] = field(default_factory=dict)
    disabled: dict[str, set[str]] = field(default_factory=dict)


def _split(value: str | None) -> list[str]:
    parts = (value or "").replace("\n", ",").split(",")
    return [p.strip() for p in parts if p.strip()]


def tokens(value: str | None) -> dict[str, set[str]]:
    """Parse `host|name` tokens separated by commas."""
    result: dict[str, set[str]] = {}
    for token in _split(value):
        site, sep, name = token.partition("|")
        if not sep or not name:
            continue
        result.setdefault(site.lower(), set()).add(name.lower())
    return result


def storage_value(tokens_map: dict[str, set[str]]) -> str:
    return ",".join(f"{site}|{name}" for site in sorted(tokens_map) for name in sorted(tokens_map[site]))


def rules_from(global_names: str | None, site_names: str | None, disabled_names: str | None) -> Rules:
    added = tokens(site_names)
    added[ALL_SITES] = {n.lower() for n in _split(global_names)}
    return Rules(
        added={k: v for k, v in added.items() if v},
        disabled={k: v for k, v in tokens(disabled_names).items() if v},
    )


def site_key(text: str) -> str | None:
    """Turn a host, `www.` host or full link into the key rules are stored under."""
    value = text.strip().lower()
    if "://" in value:
        value = value.split("://", 1)[1]
    for i, ch in enumerate(value):
        if ch in "/?#":
            value = value[:i]
            break
    if "@" in value:
        value = value.rsplit("@", 1)[1]
    search_from = value.find("]") if value.startswith("[") else 0
    if search_from >= 0:
        colon = value.find(":", search_from)
        if colon >= 0:
            value = value[:colon]
    if value.startswith("www."):
        value = value[4:]
    if "." not in value or value.startswith(".") or value.endswith("."):
        return None
    if any(c.isspace() or c in "|," for c in value):
        return None
    return value


def parameter_name(text: str) -> str | None:
    value = text.strip().lower()
    if not value or any(c.isspace() or c in "|,&=" for c in value):
        return None
    return value


def _site_keys(host: str, rules: Rules) -> list[str]:
    host = host.lower()
    keys = set(HOST_PARAMETERS) | set(rules.added) | set(rules.disabled)
    return sorted(k for k in keys if k and (host == k or host.endswith("." + k)))


def _matcher(host: str, rules: Rules):
    disabled_globally = rules.disabled.get(ALL_SITES, set())
    names = {n for n in TRACKED_PARAMETERS if not n.startswith("utm_") and n not in disabled_globally}
    names |= rules.added.get(ALL_SITES, set()) - disabled_globally
    for site in _site_keys(host, rules):
        disabled = rules.disabled.get(site, set())
        names |= {n for n in HOST_PARAMETERS.get(site, ()) if n not in disabled}
        names |= rules.added.get(site, set()) - disabled
    utm = UTM_WILDCARD not in disabled_globally

    def matches(name: str) -> bool:
        lowered = name.lower()
        return lowered in names or (utm and lowered.startswith("utm_"))

    return matches


def _decoded_name(pair: str) -> str:
    raw = pair.split("=", 1)[0]
    if "%" not in raw:
        return raw
    try:
        return unquote(raw, errors="strict")
    except UnicodeDecodeError:
        return raw


def clean(text: str, rules: Rules | None = None) -> Result | None:
    """Return the link without trackers, or None when `text` is not an http(s) link."""
    rules = rules or Rules()
    trimmed = text.strip()
    if not trimmed or any(c.isspace() for c in trimmed):
        return None
    try:
        parts = urlsplit(trimmed)
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return None

    fragment_start = trimmed.find("#")
    if fragment_start < 0:
        fragment_start = len(trimmed)
    query_start = trimmed.find("?", 0, fragment_start)
    if query_start < 0:
        return Result(trimmed, [])

    matches = _matcher(parts.hostname, rules)
    removed: list[str] = []
    kept: list[str] = []
    for pair in trimmed[query_start + 1:fragment_start].split("&"):
        name = _decoded_name(pair)
        if matches(name):
            if name not in removed:
                removed.append(name)
        else:
            kept.append(pair)
    if not removed:
        return Result(trimmed, [])
    url = trimmed[:query_start] + ("?" + "&".join(kept) if kept else "") + trimmed[fragment_start:]
    return Result(url, removed)
