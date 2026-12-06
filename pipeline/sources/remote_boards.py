"""Remote-only job boards with public feeds: Himalayas, Jobicy, Remotive and Working Nomads.

RemoteOK (stale feed) and We Work Remotely (blocks automated requests) were tried and left out.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone

from pipeline.filters import region_ok
from pipeline.profile import Profile
from pipeline.sources import get_json, html_to_text, make_row

HIMALAYAS_PAGE_SIZE = 20


def _date(value) -> str | None:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc).date().isoformat()
    return str(value)[:10] if value else None


def _utc_span(offsets: list | None) -> str:
    if not offsets or len(offsets) > 20:  # all time zones listed = no restriction
        return ""
    return f"UTC{min(offsets):+g}..{max(offsets):+g}"


def parse_himalayas(job: dict, query: str) -> dict:
    countries = job.get("locationRestrictions") or []
    where = "Spain" if "Spain" in countries else (", ".join(countries[:5]) or "Worldwide")
    zone = _utc_span(job.get("timezoneRestrictions"))
    return make_row(
        site="himalayas",
        title=job.get("title"),
        company=job.get("companyName"),
        location=f"Remote ({where}{'; ' + zone if zone else ''})",
        is_remote=True,
        date_posted=_date(job.get("pubDate")),
        job_type=job.get("employmentType"),
        min_amount=job.get("minSalary"),
        max_amount=job.get("maxSalary"),
        currency=job.get("currency"),
        interval=job.get("salaryPeriod"),
        job_url=job.get("applicationLink") or job.get("guid"),
        description=html_to_text(job.get("description")),
        search=f"himalayas: {query}",
    )


def parse_jobicy(job: dict, label: str = "jobicy") -> dict:
    return make_row(
        site="jobicy",
        title=html_to_text(job.get("jobTitle")),
        company=job.get("companyName"),
        location=f"Remote ({job.get('jobGeo') or 'unspecified'})",
        is_remote=True,
        date_posted=_date(job.get("pubDate")),
        job_type=", ".join(job.get("jobType") or []) or None,
        min_amount=job.get("salaryMin"),
        max_amount=job.get("salaryMax"),
        currency=job.get("salaryCurrency"),
        interval=job.get("salaryPeriod"),
        job_url=job.get("url"),
        description=html_to_text(job.get("jobDescription")),
        search=label,
    )


def parse_remotive(job: dict, label: str = "remotive") -> dict:
    salary = job.get("salary")
    description = html_to_text(job.get("description"))
    return make_row(
        site="remotive",
        title=job.get("title"),
        company=job.get("company_name"),
        location=f"Remote ({job.get('candidate_required_location') or 'unspecified'})",
        is_remote=True,
        date_posted=_date(job.get("publication_date")),
        job_type=job.get("job_type"),
        job_url=job.get("url"),
        description=f"Salary: {salary}\n{description}" if salary else description,
        search=label,
    )


def parse_nomads(job: dict, label: str = "workingnomads: latest") -> dict:
    return make_row(
        site="workingnomads",
        title=job.get("title"),
        company=job.get("company_name"),
        location=f"Remote ({job.get('location') or 'unspecified'})",
        is_remote=True,
        date_posted=_date(job.get("pub_date")),
        job_url=job.get("url"),
        description=html_to_text(job.get("description")),
        search=label,
    )


def _region_of(row: dict) -> str:
    return row["location"].removeprefix("Remote (").removesuffix(")")


def fetch_all(profile: Profile) -> list[dict]:
    """Read the remote boards the profile names in [sources.*]. A board with no settings there is skipped,
    except Working Nomads, which has no search settings and only needs enabled = true."""
    rules, sources = profile.rules, profile.sources
    rows: list[dict] = []

    himalayas = sources.get("himalayas")
    if himalayas and himalayas.get("enabled", True):
        for query in himalayas.get("queries", []):
            for page in range(1, himalayas.get("max_pages", 5) + 1):
                params = {"q": query, "page": page}
                if himalayas.get("country"):
                    params["country"] = himalayas["country"]
                try:
                    data = get_json("https://himalayas.app/jobs/api/search", **params)
                except Exception as exc:
                    print(f"  ! himalayas {query} p{page}: {exc}", file=sys.stderr)
                    break
                jobs = data.get("jobs") or []
                rows += [parse_himalayas(job, query) for job in jobs]  # the country filter already applies
                if len(jobs) < HIMALAYAS_PAGE_SIZE:
                    break

    feeds = []
    jobicy = sources.get("jobicy")
    if jobicy and jobicy.get("enabled", True):
        params = {"count": 100, **{k: v for k, v in jobicy.items() if k in ("industry", "geo", "tag")}}
        label = "jobicy: " + ", ".join(str(v) for k, v in params.items() if k != "count")
        feeds.append(("jobicy", "https://jobicy.com/api/v2/remote-jobs", params,
                      lambda d: d.get("jobs") or [], lambda j, l=label: parse_jobicy(j, l)))
    remotive = sources.get("remotive")
    if remotive and remotive.get("enabled", True):
        params = {k: v for k, v in remotive.items() if k in ("category", "search")}
        label = "remotive: " + ", ".join(str(v) for v in params.values())
        feeds.append(("remotive", "https://remotive.com/api/remote-jobs", params,
                      lambda d: d.get("jobs") or [], lambda j, l=label: parse_remotive(j, l)))
    if sources.get("workingnomads", {}).get("enabled", False):
        feeds.append(("workingnomads", "https://www.workingnomads.com/api/exposed_jobs/", {},
                      lambda d: d if isinstance(d, list) else [], parse_nomads))

    for name, url, params, items, parse in feeds:
        try:
            parsed = [parse(job) for job in items(get_json(url, **params))]
        except Exception as exc:
            print(f"  ! {name}: {exc}", file=sys.stderr)
            continue
        rows += [row for row in parsed if region_ok(_region_of(row), rules)]

    print(f"  remote boards: {len(rows)}")
    return rows
