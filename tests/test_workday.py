import re

import pytest

from pipeline.profile import Rules
from pipeline.sources import BotCheck
from pipeline.sources import workday
from pipeline.sources.workday import api_base, location_filter, page_url

BASE = "https://novartis.wd3.myworkdayjobs.com/wday/cxs/novartis/Novartis_Careers"
RULES = Rules.from_config({"title_include": ["brand|marketing"], "title_exclude": ["junior"],
                           "home_area": ["barcelona"]})
FACETS = [
    {"facetParameter": "jobFamilyGroup", "values": [{"descriptor": "Marketing", "id": "m1", "count": 40}]},
    {"facetParameter": "locationMainGroup", "values": [
        {"facetParameter": "locationCountry", "values": [{"descriptor": "Spain", "id": "es", "count": 12},
                                                         {"descriptor": "India", "id": "in", "count": 300}]},
        {"facetParameter": "locations", "values": [{"descriptor": "Barcelona Gran Vía", "id": "bcn", "count": 9}]},
    ]},
]


@pytest.mark.parametrize("address", [
    "https://novartis.wd3.myworkdayjobs.com/en-US/Novartis_Careers",
    "https://novartis.wd3.myworkdayjobs.com/Novartis_Careers/",
    "novartis.wd3.myworkdayjobs.com/Novartis_Careers?locationCountry=es",
])
def test_careers_page_address_gives_the_api(address):
    assert api_base(address) == BASE


@pytest.mark.parametrize("address", ["puig", "https://careers.puig.com/jobs", "https://jobs.lever.co/acme"])
def test_other_addresses_are_refused(address):
    assert api_base(address) is None


def test_page_url_is_the_address_people_open():
    assert page_url(BASE, "/job/Barcelona/Brand-Manager_R1") == \
        "https://novartis.wd3.myworkdayjobs.com/Novartis_Careers/job/Barcelona/Brand-Manager_R1"


def test_location_filter_prefers_the_country():
    assert location_filter(FACETS, "spain", RULES.home_area) == {"locationCountry": ["es"]}


def test_location_filter_falls_back_to_home_cities():
    no_country = [{"facetParameter": "locations", "values": [
        {"descriptor": "Barcelona Gran Vía", "id": "bcn"}, {"descriptor": "Basel", "id": "bsl"}]}]
    assert location_filter(no_country, "spain", RULES.home_area) == {"locations": ["bcn"]}
    assert location_filter(no_country, "spain", None) == {}  # filters by place, nothing here


def test_location_filter_tells_no_location_facet_apart():
    assert location_filter([FACETS[0]], "spain", RULES.home_area) is None
    assert location_filter([], "spain", RULES.home_area) is None
    allocation = {"facetParameter": "workerSubTypeAllocation", "values": [{"descriptor": "Regular", "id": "r"}]}
    assert location_filter([allocation], "spain", RULES.home_area) is None


class FakeSite:
    """A Workday site with the given postings; `block_after` requests trip the bot check."""

    def __init__(self, postings, facets=FACETS, block_after=None):
        self.postings, self.facets, self.block_after = postings, facets, block_after
        self.searches, self.details = [], []

    def _count(self):
        if self.block_after is not None and len(self.searches) + len(self.details) >= self.block_after:
            raise BotCheck("novartis.wd3.myworkdayjobs.com asked for a human check")

    def post(self, url, body, sleep):
        self._count()
        self.searches.append(body)
        wanted = self.postings if body["appliedFacets"] or not self.facets else self.postings + [
            {"title": "Brand Manager India", "externalPath": "/job/Mumbai/x"}]
        page = wanted[body["offset"]:body["offset"] + body["limit"]]
        return {"total": len(wanted) if body["offset"] == 0 else 0, "facets": self.facets, "jobPostings": page}

    def get(self, url, sleep):
        self._count()
        self.details.append(url)
        title = next(p["title"] for p in self.postings if url.endswith(p["externalPath"]))
        return {"jobPostingInfo": {"title": title, "location": "Barcelona Gran Vía",
                                   "additionalLocations": ["Madrid"], "startDate": "2026-12-01",
                                   "timeType": "Full time", "jobDescription": "<p>Lead the <b>brand</b> plan</p>",
                                   "externalUrl": f"https://novartis.wd3.myworkdayjobs.com/en-US/x{url[-3:]}"}}


@pytest.fixture
def site(monkeypatch):
    def install(*args, **kwargs):
        fake = FakeSite(*args, **kwargs)
        monkeypatch.setattr(workday, "post_json", fake.post)
        monkeypatch.setattr(workday, "get_json", fake.get)
        return fake
    return install


NOVARTIS = {"name": "Novartis", "ats": "workday", "slug": "https://novartis.wd3.myworkdayjobs.com/en-US/Novartis_Careers"}


def postings(n, title="Brand Manager"):
    return [{"title": f"{title} {i}", "externalPath": f"/job/Barcelona/{i:03}"} for i in range(n)]


def test_reads_only_country_jobs_with_matching_titles(site):
    fake = site(postings(25) + [{"title": "Junior Brand Assistant", "externalPath": "/job/Barcelona/j01"},
                                {"title": "Quality Engineer", "externalPath": "/job/Barcelona/q01"}])
    rows = workday.fetch_company(NOVARTIS, RULES, "spain", sleep=lambda s: None)
    assert [s["appliedFacets"] for s in fake.searches] == [{}, {"locationCountry": ["es"]}, {"locationCountry": ["es"]}]
    assert [s["offset"] for s in fake.searches] == [0, 0, 20]
    assert len(fake.details) == 25 and len(rows) == 25  # no description fetched for the junior or quality job
    row = rows[0]
    assert row["site"] == "workday" and row["company"] == "Novartis"
    assert row["location"] == "Barcelona Gran Vía; Madrid" and row["description"] == "Lead the brand plan"
    assert row["job_type"] == "Full time" and row["date_posted"] == "2026-12-01"


def test_nothing_in_the_country_means_one_request(site):
    fake = site(postings(3), facets=[{"facetParameter": "locationCountry",
                                      "values": [{"descriptor": "India", "id": "in"}]}])
    assert workday.fetch_company(NOVARTIS, RULES, "spain", sleep=lambda s: None) == []
    assert len(fake.searches) == 1 and fake.details == []


def test_a_site_without_location_filters_is_read_up_to_a_limit(site, monkeypatch):
    monkeypatch.setattr(workday, "MAX_JOBS", 40)
    fake = site(postings(100), facets=[])
    workday.fetch_company(NOVARTIS, RULES, "spain", sleep=lambda s: None)
    assert [s["offset"] for s in fake.searches] == [0, 20]


def test_a_site_with_only_other_filters_is_read_up_to_a_limit(site, monkeypatch):
    monkeypatch.setattr(workday, "MAX_JOBS", 40)
    fake = site(postings(100), facets=[FACETS[0]])  # job family only, no location filter
    rows = workday.fetch_company(NOVARTIS, RULES, "spain", sleep=lambda s: None)
    assert [s["offset"] for s in fake.searches] == [0, 20] and len(rows) == 40


def test_requests_are_spaced_out(site):
    site(postings(2))
    waits = []
    workday.fetch_company(NOVARTIS, RULES, "spain", sleep=waits.append)
    assert waits == [workday.PAUSE] * 3  # filtered search, then two descriptions


def test_a_bot_check_stops_every_workday_employer(site, capsys):
    fake = site(postings(5), block_after=3)
    others = [{**NOVARTIS, "name": "Sanofi"}, {**NOVARTIS, "name": "Pfizer"}]
    assert workday.fetch_all([NOVARTIS] + others, RULES, "spain", sleep=lambda s: None) == []
    assert len(fake.searches) + len(fake.details) == 3  # nothing more is asked after the check
    err = capsys.readouterr().err
    assert "human check" in err and re.search(r"Not read this run: Novartis, Sanofi, Pfizer", err)


def test_other_errors_skip_only_that_employer(site):
    site(postings(1))
    bad = {"name": "Puig", "ats": "workday", "slug": "https://careers.puig.com"}
    rows = workday.fetch_all([bad, NOVARTIS], RULES, "spain", sleep=lambda s: None)
    assert [r["company"] for r in rows] == ["Novartis"]
