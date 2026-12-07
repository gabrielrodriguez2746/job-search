"""Add a job by hand, or fill in the description of one already collected.

The fallback when a job site doesn't give the tool what it needs: LinkedIn cut a description off, the person
pastes a link to a job they found, or a job alert email mentions one. Claude reads the job page (browser or
web fetch) and sends the details here, as one JSON object or a list:

    {"url": "https://www.linkedin.com/jobs/view/4479340846", "title": "Brand Manager", "company": "Menarini",
     "location": "Badalona", "description": "...", "is_remote": false}

title, company and description are required. url is the job's web address; leave it out for a pasted ad
that has none, rather than making one up. A job already collected (same link, or same company and
title) gets its description filled in when it had none, and is otherwise left as it is. A new job is added
as unscored, without the profile's filters: the person chose it. Nothing is saved if any job has a problem.

Run: python -m pipeline.add_job [--profile NAME] [jobs.json]   (default: stdin)
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from pipeline import profile as profiles
from pipeline.console import utf8_output
from pipeline.filters import job_key
from pipeline.review import MIN_DESCRIPTION
from pipeline.sources import repair_text
from pipeline.store import latest_scores, read_jsonl

REQUIRED = {"title", "company", "description"}
OPTIONAL = {"url", "location", "is_remote", "salary"}


def check(items) -> list[str]:
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list) or not items:
        return ["send one job object or a list of them"]
    problems = []
    for number, item in enumerate(items, 1):
        where = f"job {number}"
        if not isinstance(item, dict):
            problems.append(f"{where}: expected an object")
            continue
        missing, unknown = REQUIRED - item.keys(), item.keys() - REQUIRED - OPTIONAL
        if missing:
            problems.append(f"{where}: missing {', '.join(sorted(missing))}")
        if unknown:
            problems.append(f"{where}: unknown field {', '.join(sorted(unknown))}")
        for name in (REQUIRED | {"url", "location", "salary"}) & item.keys():
            if not isinstance(item[name], str) or not item[name].strip():
                problems.append(f"{where}: {name} must be text")
        if isinstance(item.get("url"), str) and not item["url"].startswith(("https://", "http://")):
            problems.append(f"{where}: url must be a web address")
        if isinstance(item.get("description"), str) and len(item["description"].strip()) < MIN_DESCRIPTION:
            problems.append(f"{where}: the description is too short to score; send the full job text")
        if "is_remote" in item and not isinstance(item["is_remote"], bool):
            problems.append(f"{where}: is_remote must be true or false")
    return problems


def _same_link(a: str | None, b: str | None) -> bool:
    return bool(a and b) and a.split("?")[0].rstrip("/") == b.split("?")[0].rstrip("/")


def merge(jobs: list[dict], items: list[dict], today: str) -> tuple[list[dict], dict[str, list[str]]]:
    """Return the updated job list and what happened to each item (added, filled, already there)."""
    jobs = [dict(job) for job in jobs]
    report = {"added": [], "filled": [], "unchanged": []}
    for item in items:
        title, company = repair_text(item["title"].strip()), repair_text(item["company"].strip())
        description = repair_text(item["description"].strip())
        key = job_key(company, title)
        url = item["url"].strip() if item.get("url") else None
        existing = next((j for j in jobs if j["key"] == key or _same_link(j.get("job_url"), url)
                         or _same_link(j.get("job_url_direct"), url)), None)
        label = f"{title} · {company}"
        if existing is not None:
            if len((existing.get("description") or "").strip()) < MIN_DESCRIPTION:
                existing["description"] = description
                report["filled"].append(label)
            else:
                report["unchanged"].append(label)
            continue
        if item.get("salary"):
            description = f"Salary: {item['salary'].strip()}\n{description}"
        jobs.append({
            "key": key, "found": today, "status": "new", "site": "added by hand", "title": title,
            "company": company, "location": (item.get("location") or "").strip(), "is_remote": item.get("is_remote"),
            "date_posted": None, "job_type": None, "min_amount": None, "max_amount": None, "currency": None,
            "interval": None, "job_url": url, "job_url_direct": None, "company_industry": None,
            "description": description, "search": "added by hand",
        })
        report["added"].append(label)
    return jobs, report


def main() -> None:
    utf8_output()
    sys.stdin.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    profiles.add_argument(parser)
    parser.add_argument("jobs", nargs="?", type=Path, help="JSON file with the job(s) (default: stdin)")
    args = parser.parse_args()
    profile = profiles.load(args.profile)

    text = args.jobs.read_text(encoding="utf-8-sig") if args.jobs else sys.stdin.read()
    try:
        items = json.loads(text)
    except json.JSONDecodeError as err:
        raise SystemExit(f"Nothing saved: not valid JSON ({err.msg}, line {err.lineno}).")
    problems = check(items)
    if problems:
        raise SystemExit("Nothing saved. Fix these and send them again:\n- " + "\n- ".join(problems))
    items = [items] if isinstance(items, dict) else items

    jobs, report = merge(read_jsonl(profile.jobs), items, date.today().isoformat())
    profile.data.mkdir(parents=True, exist_ok=True)
    tmp = profile.jobs.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(j, ensure_ascii=False) + "\n" for j in jobs), encoding="utf-8")
    tmp.replace(profile.jobs)  # never leave a half-written jobs file
    for what, labels in report.items():
        for label in labels:
            print(f"{what}: {label}")
    scored = latest_scores(read_jsonl(profile.scores))
    rescore = [j for j in jobs if j["key"] in scored and f"{j['title']} · {j['company']}" in report["filled"]]
    if rescore:
        print("Scored before without a description; score again: " + ", ".join(j["key"] for j in rescore))
    if report["added"]:
        print("Score the new ones next: they show up in review.")


if __name__ == "__main__":
    main()
