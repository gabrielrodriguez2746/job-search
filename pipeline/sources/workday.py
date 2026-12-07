"""Job pages of employers on Workday: careers sites at <company>.wd<N>.myworkdayjobs.com.

Most large pharma and consumer-goods employers use Workday. Each careers site answers a public job search
(the one its own page uses), but big employers list a thousand jobs worldwide, a description costs one
request each, and the sites sit behind a bot check that trips after a burst of requests. So this source asks
for as little as it can, slowly:

1. one search to learn the site's location filters, then only the jobs in the person's country;
2. a description only for jobs whose title passes the profile's title filter;
3. a pause between requests, and a stop at the first bot check. It never tries to get past one: those jobs
   still reach the person through LinkedIn and Indeed, or Claude can open the careers page in the browser.

In companies.toml the slug is the careers page address, e.g.
    {name = "Novartis", ats = "workday", slug = "https://novartis.wd3.myworkdayjobs.com/en-US/Novartis_Careers"}
"""

from __future__ import annotations

import re
import sys
import time

from pipeline.filters import title_in_scope
from pipeline.profile import Rules
from pipeline.sources import BotCheck, get_json, html_to_text, make_row, post_json

PAGE = 20  # the most a Workday search returns at once
MAX_JOBS = 200  # per employer, when its site has no location filter to narrow the search
PAUSE = 1.5  # seconds between requests to the same site

# A location facet by name: locations, locationCountry, Location_Country, primaryLocation... but not a word that
# merely contains "location", such as workerSubTypeAllocation.
_LOCATION_FACET = re.compile(r"(?:^|[_\W])(?:location|country|city)|Location|Country|City|LOCATION|COUNTRY")
_ADDRESS = re.compile(
    r"^(?:https?://)?(?P<host>(?P<tenant>[\w-]+)\.wd\d+\.myworkdayjobs\.com)/(?:[a-z]{2}-[A-Z]{2}/)?(?P<site>[\w-]+)/?$"
)


def api_base(address: str) -> str | None:
    """The job-search API behind a careers page address; None when it isn't a Workday careers page."""
    match = _ADDRESS.match(address.strip().split("?")[0])
    if not match:
        return None
    return f"https://{match['host']}/wday/cxs/{match['tenant']}/{match['site']}"


def page_url(base: str, external_path: str) -> str:
    """The job's page for people, from the API address and the job's path."""
    host, tenant_site = base.split("/wday/cxs/")
    return f"{host}/{tenant_site.split('/', 1)[1]}{external_path}"


def location_filter(facets: list[dict], country: str | None,
                    home_area: re.Pattern | None) -> dict[str, list[str]] | None:
    """The search filter for jobs in the person's country, from the facets a Workday search returns.

    Sites name their location facets differently (locationCountry, Location_Country, locations, nested in a
    locationMainGroup...), so this looks for any value whose name is the country, preferring a country facet
    over a list of cities. With no country value it falls back to the home-area cities. Empty when the site
    has location filters but none for this place; None when it has no location filter at all.
    """
    found: dict[str, list[str]] = {}
    location_params: set[str] = set()

    def walk(items):
        for item in items:
            values = item.get("values") or []
            if any("facetParameter" in v for v in values):
                walk(v for v in values if "facetParameter" in v)
                continue
            param = item.get("facetParameter") or ""
            if not _LOCATION_FACET.search(param):
                continue
            location_params.add(param)
            for value in values:
                name = value.get("descriptor") or ""
                if (country and re.search(rf"\b{re.escape(country)}\b", name, re.IGNORECASE)) or (
                        home_area is not None and home_area.search(name)):
                    found.setdefault(param, []).append(value["id"])

    walk(facets)
    if not location_params:
        return None
    country_params = [p for p in found if "country" in p.lower()]
    if country_params:
        return {country_params[0]: found[country_params[0]]}
    return found


def parse(info: dict, company: str, url: str) -> dict:
    places = [info.get("location")] + list(info.get("additionalLocations") or [])
    location = "; ".join(dict.fromkeys(p for p in places if p))
    remote = info.get("remoteType") or ""
    return make_row(
        site="workday",
        title=info.get("title"),
        company=company,
        location=f"{location} ({remote})" if remote else location,
        is_remote="remote" in remote.lower() or "remote" in location.lower(),
        date_posted=info.get("startDate"),
        job_type=info.get("timeType"),
        job_url=info.get("externalUrl") or url,
        description=html_to_text(info.get("jobDescription")),
        search=f"company: {company}",
    )


def fetch_company(company: dict, rules: Rules, country: str | None, sleep=time.sleep) -> list[dict]:
    """The in-country jobs of one Workday employer whose titles pass the filter, with descriptions."""
    base = api_base(company["slug"])
    if base is None:
        raise ValueError(f"{company['slug']!r} is not a Workday careers page address")

    def search(facets: dict, offset: int) -> dict:
        body = {"appliedFacets": facets, "limit": PAGE, "offset": offset, "searchText": ""}
        return post_json(f"{base}/jobs", body, sleep=sleep) or {}

    first = search({}, 0)
    facets = location_filter(first.get("facets") or [], country, rules.home_area)
    if facets is None:
        facets = {}  # no location filter: read up to MAX_JOBS and let the location check sort them out
    elif not facets:
        return []  # the site filters by location and has nothing in this place
    page = first
    if facets:
        sleep(PAUSE)
        page = search(facets, 0)
    total = min(page.get("total") or 0, MAX_JOBS)  # only the first page reports the total
    postings = list(page.get("jobPostings") or [])
    while len(postings) < total:
        sleep(PAUSE)
        more = search(facets, len(postings)).get("jobPostings") or []
        if not more:
            break
        postings += more

    rows = []
    for posting in postings:
        if not title_in_scope(posting.get("title"), rules):
            continue
        sleep(PAUSE)
        url = page_url(base, posting["externalPath"])
        detail = get_json(f"{base}{posting['externalPath']}", sleep=sleep)
        rows.append(parse(detail.get("jobPostingInfo") or {}, company["name"], url))
    return rows


def fetch_all(companies: list[dict], rules: Rules, country: str | None, sleep=time.sleep) -> list[dict]:
    """All Workday employers, one after another. A bot check on one stops the rest for this run."""
    rows = []
    for number, company in enumerate(companies):
        try:
            rows += fetch_company(company, rules, country, sleep)
        except BotCheck as exc:
            skipped = ", ".join(c["name"] for c in companies[number:])
            print(f"  ! Workday: {exc}. Not read this run: {skipped}. Their jobs still come through LinkedIn and "
                  f"Indeed; Claude can also open a careers page in the browser and add a job by hand.",
                  file=sys.stderr)
            break
        except Exception as exc:
            print(f"  ! {company['name']}: {exc}", file=sys.stderr)
    return rows
