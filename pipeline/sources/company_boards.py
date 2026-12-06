"""Job pages of chosen companies, read from the public Greenhouse, Lever, Ashby and Workday feeds (companies.toml)."""

from __future__ import annotations

import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor

from pipeline.filters import company_location_ok
from pipeline.profile import Profile
from pipeline.sources import get_json, html_to_text, make_row, workday


def parse_greenhouse(job: dict, company: str) -> dict:
    location = (job.get("location") or {}).get("name")
    return make_row(
        site="greenhouse",
        title=job.get("title"),
        company=company,
        location=location,
        is_remote="remote" in (location or "").lower(),
        date_posted=(job.get("updated_at") or "")[:10] or None,
        job_url=job.get("absolute_url"),
        description=html_to_text(job.get("content")),
        search=f"company: {company}",
    )


def parse_lever(job: dict, company: str) -> dict:
    categories = job.get("categories") or {}
    locations = categories.get("allLocations") or [categories.get("location")]
    location = "; ".join(l for l in locations if l)
    workplace = job.get("workplaceType") or ""
    salary = job.get("salaryRange") or {}
    lists = "\n".join(f"{l.get('text')}\n{html_to_text(l.get('content'))}" for l in job.get("lists") or [])
    return make_row(
        site="lever",
        title=job.get("text"),
        company=company,
        location=f"{location} ({workplace})" if workplace else location,
        is_remote=workplace == "remote",
        min_amount=salary.get("min"),
        max_amount=salary.get("max"),
        currency=salary.get("currency"),
        interval=salary.get("interval"),
        job_url=job.get("hostedUrl"),
        description=f"{job.get('descriptionPlain') or ''}\n{lists}\n{job.get('additionalPlain') or ''}".strip(),
        search=f"company: {company}",
    )


def parse_ashby(job: dict, company: str) -> dict:
    places = [job.get("location")] + [s.get("location") for s in job.get("secondaryLocations") or []]
    location = "; ".join(p for p in places if p)
    workplace = job.get("workplaceType") or ""
    compensation = (job.get("compensation") or {}).get("compensationTierSummary")
    description = job.get("descriptionPlain") or html_to_text(job.get("descriptionHtml"))
    return make_row(
        site="ashby",
        title=job.get("title"),
        company=company,
        location=f"{location} ({workplace})" if workplace else location,
        is_remote=bool(job.get("isRemote")) or workplace.lower() == "remote",
        date_posted=(job.get("publishedAt") or "")[:10] or None,
        job_type=job.get("employmentType"),
        job_url=job.get("jobUrl"),
        description=f"Compensation: {compensation}\n{description}" if compensation else description,
        search=f"company: {company}",
    )


def fetch_company(company: dict) -> list[dict]:
    name, ats, slug = company["name"], company["ats"], company["slug"]
    if ats == "greenhouse":
        data = get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", content="true")
        return [parse_greenhouse(job, name) for job in data.get("jobs") or []]
    if ats == "lever":
        return [parse_lever(job, name) for job in get_json(f"https://api.lever.co/v0/postings/{slug}", mode="json")]
    if ats == "ashby":
        data = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", includeCompensation="true")
        return [parse_ashby(job, name) for job in data.get("jobs") or []]
    raise ValueError(f"unknown ats {ats!r} for {name}")


def fetch_all(profile: Profile) -> list[dict]:
    if not profile.companies.exists():
        print("  company pages: no companies.toml in this profile")
        return []
    with profile.companies.open("rb") as fh:
        companies = tomllib.load(fh).get("companies", [])

    def safe(company):
        try:
            return fetch_company(company)
        except Exception as exc:
            print(f"  ! {company['name']}: {exc}", file=sys.stderr)
            return []

    # Workday sites are read one at a time and slowly (see workday.py); the others all at once.
    on_workday = [c for c in companies if c["ats"] == "workday"]
    others = [c for c in companies if c["ats"] != "workday"]
    with ThreadPoolExecutor(8) as pool:
        later = pool.submit(workday.fetch_all, on_workday, profile.rules, profile.search.get("country_indeed"))
        rows = [row for batch in pool.map(safe, others) for row in batch] + later.result()
    kept = [row for row in rows if company_location_ok(row["location"], row["is_remote"], profile.rules)]
    print(f"  company pages: {len(rows)} open roles, {len(kept)} in the home area or remote for it")
    return kept
