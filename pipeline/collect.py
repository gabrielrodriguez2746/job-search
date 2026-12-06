"""Collect jobs for a profile and add the new, in-scope ones to profiles/<name>/data/jobs.jsonl.

Run: python -m pipeline.collect [--profile NAME] [--sources jobspy,remote,companies]
Re-filter a saved run without scraping again: python -m pipeline.collect --from-raw <profile>/data/raw/<date>.csv

Sources: jobspy = LinkedIn + Indeed ([search] in profile.toml); remote = remote job boards ([sources.*]);
companies = job pages in the profile's companies.toml.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from jobspy import scrape_jobs

from pipeline import profile as profiles
from pipeline.console import utf8_output
from pipeline.duplicates import group_reposts, is_recruiter
from pipeline.filters import dedupe, in_scope, location_ok
from pipeline.profile import Profile
from pipeline.sources import company_boards, remote_boards, repair_text
from pipeline.store import read_jsonl

FIELDS = [
    "site", "title", "company", "location", "is_remote", "date_posted", "job_type",
    "min_amount", "max_amount", "currency", "interval", "job_url", "job_url_direct",
    "company_industry", "description",
]


def _clean(value):
    if value is None or (isinstance(value, float) and math.isnan(value)) or value is pd.NaT:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, str):
        return repair_text(value)
    return value


def load_seen(jobs: Path) -> set[str]:
    if not jobs.exists():
        return set()
    return {json.loads(line)["key"] for line in jobs.read_text(encoding="utf-8").splitlines() if line.strip()}


LINKEDIN_MAX_SEARCHES = 6  # LinkedIn starts refusing after a handful of searches from one address
LINKEDIN_PAUSE = 8  # seconds between LinkedIn searches
OTHER_PAUSE = 2
BLOCKED_SHARE = 0.5  # a LinkedIn search with more than this share of jobs missing a description was cut off


def _search(scrape, site: str, term: str, loc: dict, config: dict) -> pd.DataFrame | None:
    label = f"{site}: {term} @ {loc['name']}"
    try:
        df = scrape(
            site_name=[site], search_term=term, location=loc["location"], is_remote=loc["is_remote"],
            results_wanted=config.get("results_wanted", 20), hours_old=config.get("hours_old", 336),
            country_indeed=config.get("country_indeed", "usa"), fetch_description=True,
            description_format="markdown", verbose=0,
        )
    except Exception as exc:  # one failing search shouldn't stop the run
        print(f"  ! {label}: {exc}", file=sys.stderr)
        return None
    df["search"] = f"{term} @ {loc['name']}"
    print(f"  {label}: {len(df)}")
    return df


def missing_descriptions(df: pd.DataFrame) -> float:
    if df is None or df.empty or "description" not in df:
        return 0.0
    return float(df["description"].fillna("").astype(str).str.strip().eq("").mean())


def linkedin_plan(combos: list, start: int, limit: int) -> list[int]:
    """Indexes of the searches to run this time: up to `limit`, starting where the last run stopped."""
    if not combos:
        return []
    return [(start + i) % len(combos) for i in range(min(limit, len(combos)))]


def run_searches(config: dict, state: Path, scrape=None, sleep=time.sleep) -> pd.DataFrame:
    """Indeed: every term in every place. LinkedIn: a few searches per run, carrying on next run where this
    one stopped, and stopping early when LinkedIn starts cutting results off."""
    scrape = scrape or scrape_jobs
    frames = []
    combos = [(term, loc) for loc in config["locations"] for term in config["terms"]]

    if "indeed" in config["sites"]:
        for term, loc in combos:
            if loc.get("indeed") is not False:
                frames.append(_search(scrape, "indeed", term, loc, config))
                sleep(OTHER_PAUSE)

    if "linkedin" in config["sites"]:
        saved = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}
        plan = linkedin_plan(combos, saved.get("next", 0), config.get("linkedin_max_searches", LINKEDIN_MAX_SEARCHES))
        next_index = (plan[-1] + 1) % len(combos) if plan else 0
        for n, index in enumerate(plan):
            if n:
                sleep(config.get("linkedin_pause", LINKEDIN_PAUSE))
            term, loc = combos[index]
            df = _search(scrape, "linkedin", term, loc, config)
            frames.append(df)
            if df is not None and len(df) and missing_descriptions(df) > BLOCKED_SHARE:
                next_index = index  # cut off: run this search again next time
                print(f"  ! LinkedIn is limiting requests; the other {len(plan) - n - 1} LinkedIn search(es) "
                      "wait for the next run", file=sys.stderr)
                break
        if len(plan) < len(combos):
            print(f"  LinkedIn: {len(plan)} of {len(combos)} searches this run; the rest come in the next runs")
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps({"next": next_index}), encoding="utf-8")

    frames = [f for f in frames if f is not None and not f.empty]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def filter_rows(raw: pd.DataFrame, profile: Profile) -> list[dict]:
    """The in-scope, well-located rows of a raw run, as clean dicts."""
    rules = profile.rules
    rows = [{f: _clean(r.get(f)) for f in FIELDS + ["search"]} for r in raw.to_dict("records")]
    kept = [
        r for r in rows
        if in_scope(r["title"], r["description"], rules)
        and location_ok(r["location"], r["is_remote"], r["title"], r["description"], rules)
    ]
    for r in kept:
        r["via_recruiter"] = is_recruiter(r["company"], r["description"], rules.recruiters)
    return kept


def main() -> None:
    utf8_output()
    today = date.today().isoformat()

    parser = argparse.ArgumentParser()
    profiles.add_argument(parser)
    parser.add_argument("--from-raw", type=Path)
    parser.add_argument("--sources", default="jobspy,remote,companies")
    args = parser.parse_args()
    profile = profiles.load(args.profile)

    if args.from_raw:
        raw = pd.read_csv(args.from_raw)
    else:
        sources = set(args.sources.split(","))
        print("Searching…")
        frames = []
        if "jobspy" in sources and profile.source_on("jobspy") and profile.search.get("terms"):
            frames.append(run_searches(profile.search, profile.data / "linkedin.json"))
        extra = (remote_boards.fetch_all(profile) if "remote" in sources else []) + (
            company_boards.fetch_all(profile) if "companies" in sources and profile.source_on("companies") else []
        )
        if extra:
            frames.append(pd.DataFrame(extra))
        raw = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        profile.raw.mkdir(parents=True, exist_ok=True)
        raw.to_csv(profile.raw / f"{datetime.now():%Y-%m-%d-%H%M}.csv", index=False)

    scoped = filter_rows(raw, profile)
    new = group_reposts(dedupe(scoped, seen=load_seen(profile.jobs)), previous=read_jsonl(profile.jobs))

    profile.data.mkdir(parents=True, exist_ok=True)
    with profile.jobs.open("a", encoding="utf-8") as fh:
        for job in new:
            fh.write(json.dumps({"key": job["key"], "found": today, "status": "new", **job}, ensure_ascii=False) + "\n")

    print(f"\nCollected {len(raw)} · in scope {len(scoped)} · new {len(new)} → {profile.jobs}")


if __name__ == "__main__":
    main()
