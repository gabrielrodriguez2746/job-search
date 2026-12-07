"""A job-search profile: one person's search settings, filter rules and files, under profiles/<name>/.

profile.toml holds everything that differs between people (search terms, places, title rules, which job
boards to read). The person's own files live next to it: criteria.md, cv.md, companies.toml, data/,
shortlist.md, applications.md and applications/.

Pick a profile with --profile <name>, the JOB_PROFILE environment variable, or, when there is only one
profile, nothing at all. Profiles live in profiles/ next to the code unless JOB_PROFILES_DIR points
elsewhere, for example a folder in the user's Documents that survives updates of the code.
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def profiles_dir() -> Path:
    custom = os.environ.get("JOB_PROFILES_DIR")
    return Path(custom).expanduser() if custom else ROOT / "profiles"


def _regex(patterns: list[str] | None) -> re.Pattern | None:
    """One case-insensitive regex from a list of alternatives; None when the list is empty."""
    if not patterns:
        return None
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE)


@dataclass(frozen=True)
class DescriptionRule:
    """For titles that match `when_title_has` (if set) and miss `when_title_lacks` (if set), the description
    must mention one of `description_needs` and none of `description_avoids`."""

    when_title_has: re.Pattern | None
    when_title_lacks: re.Pattern | None
    description_needs: re.Pattern | None
    description_avoids: re.Pattern | None

    def applies_to(self, title: str) -> bool:
        if self.when_title_has and not self.when_title_has.search(title):
            return False
        if self.when_title_lacks and self.when_title_lacks.search(title):
            return False
        return True

    def accepts(self, description: str) -> bool:
        if self.description_needs and not self.description_needs.search(description):
            return False
        if self.description_avoids and self.description_avoids.search(description):
            return False
        return True


@dataclass(frozen=True)
class ExcludeUnless:
    """Titles matching `exclude` are out unless they also match `unless`."""

    exclude: re.Pattern
    unless: re.Pattern | None


_DEFAULT_REMOTE_WORDS = [
    r"\b(remote|remoto|en remoto|teletrabajo|work from home|fully distributed|anywhere)\b",
]


@dataclass(frozen=True)
class Rules:
    """The first-pass filter for one profile. Each pattern list is joined with |, case-insensitive;
    write \\b in the pattern where a whole word is meant."""

    title_include: re.Pattern | None
    title_exclude: re.Pattern | None
    exclude_unless: tuple[ExcludeUnless, ...] = ()
    description_rules: tuple[DescriptionRule, ...] = ()
    home_area: re.Pattern | None = None
    remote_words: re.Pattern = field(default_factory=lambda: _regex(_DEFAULT_REMOTE_WORDS))
    remote_regions: re.Pattern | None = None
    recruiters: re.Pattern | None = None  # more agency names, on top of the built-in list

    @classmethod
    def from_config(cls, config: dict) -> "Rules":
        return cls(
            title_include=_regex(config.get("title_include")),
            title_exclude=_regex(config.get("title_exclude")),
            exclude_unless=tuple(
                ExcludeUnless(exclude=_regex(r["exclude"]), unless=_regex(r.get("unless")))
                for r in config.get("exclude_unless", [])
            ),
            description_rules=tuple(
                DescriptionRule(
                    when_title_has=_regex(r.get("when_title_has")),
                    when_title_lacks=_regex(r.get("when_title_lacks")),
                    description_needs=_regex(r.get("description_needs")),
                    description_avoids=_regex(r.get("description_avoids")),
                )
                for r in config.get("description_rules", [])
            ),
            home_area=_regex(config.get("home_area")),
            remote_words=_regex(config.get("remote_words") or _DEFAULT_REMOTE_WORDS),
            remote_regions=_regex(config.get("remote_regions")),
            recruiters=_regex(config.get("recruiters")),
        )


@dataclass(frozen=True)
class Profile:
    name: str
    dir: Path
    config: dict

    @cached_property
    def rules(self) -> Rules:
        return Rules.from_config(self.config.get("filter", {}))

    @property
    def search(self) -> dict:
        return self.config.get("search", {})

    @property
    def sources(self) -> dict:
        return self.config.get("sources", {})

    def source_on(self, name: str) -> bool:
        """A source is on unless the profile turns it off (sources.<name>.enabled = false)."""
        return self.sources.get(name, {}).get("enabled", True)

    # The person's files
    @property
    def data(self) -> Path:
        return self.dir / "data"

    @property
    def jobs(self) -> Path:
        return self.data / "jobs.jsonl"

    @property
    def scores(self) -> Path:
        return self.data / "scores.jsonl"

    @property
    def decisions(self) -> Path:
        return self.data / "decisions.jsonl"

    @property
    def raw(self) -> Path:
        return self.data / "raw"

    @property
    def shortlist(self) -> Path:
        return self.dir / "shortlist.md"

    @property
    def companies(self) -> Path:
        return self.dir / "companies.toml"


def available(base: Path | None = None) -> list[str]:
    base = base or profiles_dir()
    if not base.exists():
        return []
    return sorted(p.name for p in base.iterdir() if (p / "profile.toml").exists())


def load(name: str | None = None, base: Path | None = None) -> Profile:
    base = base or profiles_dir()
    name = name or os.environ.get("JOB_PROFILE")
    if not name:
        names = available(base)
        if len(names) != 1:
            raise SystemExit(f"Pick a profile with --profile <name>. Profiles: {', '.join(names) or 'none yet'}")
        name = names[0]
    folder = base / name
    path = folder / "profile.toml"
    if not path.exists():
        raise SystemExit(f"No profile {name!r}: {path} is missing")
    with path.open("rb") as fh:
        return Profile(name=name, dir=folder, config=tomllib.load(fh))


def add_argument(parser) -> None:
    parser.add_argument("--profile", help="profile folder name under profiles/ (or set JOB_PROFILE)")
