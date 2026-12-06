"""Print unscored jobs in a compact form for Claude to read and score.

Run: python -m pipeline.review [--profile NAME] [--offset N] [--limit N] [--chars N]
     python -m pipeline.review --missing   lists jobs with no usable description, to fill with pipeline.add_job
"""

from __future__ import annotations

import argparse
import re

from pipeline import profile as profiles
from pipeline.console import utf8_output
from pipeline.store import latest_scores, read_jsonl


def salary_text(job: dict) -> str:
    low, high = job.get("min_amount"), job.get("max_amount")
    if not low and not high:
        return "not listed"
    amount = "–".join(f"{int(v):,}" for v in (low, high) if v)
    return f"{amount} {job.get('currency') or ''} / {job.get('interval') or '?'}".strip()


def compact(text: str | None, limit: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= limit else text[:limit] + " […]"


MIN_DESCRIPTION = 200


def missing_description(job: dict) -> bool:
    return len((job.get("description") or "").strip()) < MIN_DESCRIPTION


def unscored(jobs: list[dict], scores: dict[str, dict]) -> list[dict]:
    return [job for job in jobs if job["key"] not in scores]


def main() -> None:
    utf8_output()
    parser = argparse.ArgumentParser()
    profiles.add_argument(parser)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int, default=15)
    parser.add_argument("--chars", type=int, default=3500)
    parser.add_argument("--missing", action="store_true", help="list jobs with no usable description")
    args = parser.parse_args()
    profile = profiles.load(args.profile)

    if args.missing:
        jobs = [j for j in read_jsonl(profile.jobs) if missing_description(j)]
        print(f"{len(jobs)} job(s) without a usable description. Read each page and send it to add_job.\n")
        for job in jobs:
            print(f"{job['key']} · {job['title']} · {job['company']} · {job.get('job_url_direct') or job['job_url']}")
        return

    pending = unscored(read_jsonl(profile.jobs), latest_scores(read_jsonl(profile.scores)))
    print(f"{len(pending)} unscored; showing {args.offset}–{args.offset + args.limit}\n")
    for job in pending[args.offset : args.offset + args.limit]:
        print(f"### {job['key']} · {job['title']} · {job['company']}")
        print(f"Location: {job['location']} · remote flag: {job['is_remote']} · salary: {salary_text(job)}")
        if job.get("via_recruiter"):
            print("Via a recruiter or agency: the employer may not be named; pay and culture are unconfirmed.")
        if job.get("also_posted_by"):
            print(f"Also posted by: {', '.join(job['also_posted_by'])}")
        if missing_description(job):
            print(f"NO DESCRIPTION (cut off by the job site). Read {job.get('job_url_direct') or job['job_url']} "
                  "and send it to add_job.before scoring.")
        print(compact(job["description"], args.chars))
        print()


if __name__ == "__main__":
    main()
