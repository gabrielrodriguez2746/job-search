"""Pure rules for cleaning collected jobs: identity, dedupe and a cheap first-pass filter.

The real judgement (level, culture, fit) is done later by the scoring step. These rules only
drop jobs that are clearly out of scope, so the scorer doesn't waste time on them.
"""

from __future__ import annotations

import hashlib
import re
from typing import Iterable

from pipeline.profile import Rules


def _norm(text: str | None) -> str:
    text = (text or "").lower()
    text = re.sub(r"\(.*?\)", " ", text)  # "(m/f/d)", "(remote)"
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def job_key(company: str | None, title: str | None) -> str:
    """Stable id for a job across boards: same company + same title = same job."""
    raw = f"{_norm(company)}|{_norm(title)}"
    return hashlib.sha1(raw.encode(), usedforsecurity=False).hexdigest()[:12]


def title_in_scope(title: str | None, rules: Rules) -> bool:
    """The title part of in_scope, for sources that charge a request per description."""
    title = title or ""
    if rules.title_include and not rules.title_include.search(title):
        return False
    if rules.title_exclude and rules.title_exclude.search(title):
        return False
    return not any(rule.exclude.search(title) and not (rule.unless and rule.unless.search(title))
                   for rule in rules.exclude_unless)


def in_scope(title: str | None, description: str | None, rules: Rules) -> bool:
    title, description = title or "", description or ""
    if not title_in_scope(title, rules):
        return False
    return all(rule.accepts(description) for rule in rules.description_rules if rule.applies_to(title))


def location_ok(
    location: str | None, is_remote: bool | None, title: str | None, description: str | None, rules: Rules
) -> bool:
    """Keep home-area jobs, country-only locations (usually remote) and anything that mentions remote work.

    Boards don't apply the remote filter reliably, so this drops the obvious misses: an office job in another
    city with no word about remote. The scorer checks whether remote really covers where the person lives.
    """
    location = location or ""
    if (rules.home_area and rules.home_area.search(location)) or is_remote:
        return True
    if "," not in location:  # "Spain", "Italy", "Remote": no city given
        return True
    return bool(rules.remote_words.search(f"{title or ''} {location} {description or ''}"))


def dedupe(jobs: Iterable[dict], seen: set[str] | None = None) -> list[dict]:
    """Keep the first job per key, skipping keys already seen in earlier runs.

    When the same job appears on several boards, keep the copy with the longest description.
    """
    seen = seen or set()
    best: dict[str, dict] = {}
    for job in jobs:
        key = job_key(job.get("company"), job.get("title"))
        if key in seen:
            continue
        current = best.get(key)
        if current is None or len(job.get("description") or "") > len(current.get("description") or ""):
            best[key] = {**job, "key": key}
    return list(best.values())


_REMOTE_LABEL_WORDS = re.compile(r"\b(remote|remoto|fully|100%|work from home|wfh)\b|[-–—,;:()/|]", re.IGNORECASE)


def region_ok(text: str | None, rules: Rules) -> bool:
    """Whether a remote job's allowed region covers where the person lives (profile `remote_regions`).

    No region at all ("Remote") passes and is left to the scorer; a named region outside the list
    ("US only", "Remote - Canada", "LATAM") fails.
    """
    text = text or ""
    if rules.remote_regions and rules.remote_regions.search(text):
        return True
    return not _REMOTE_LABEL_WORDS.sub(" ", text).strip()


def company_location_ok(location: str | None, remote: bool, rules: Rules) -> bool:
    """For company job pages, whose location fields are precise: home area, or remote open to the person."""
    location = location or ""
    if rules.home_area and rules.home_area.search(location):
        return True
    is_remote = remote or bool(rules.remote_words.search(location))
    return is_remote and region_ok(location, rules)
