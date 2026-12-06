from pipeline.filters import company_location_ok, region_ok
from pipeline.sources import html_to_text, make_row
from pipeline.sources.company_boards import parse_ashby, parse_greenhouse, parse_lever
from pipeline.sources.remote_boards import parse_himalayas, parse_jobicy, parse_remotive

import pytest


def test_html_to_text_unescapes_and_keeps_list_items():
    assert html_to_text("&lt;p&gt;Hi &amp;amp; welcome&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Kotlin&lt;/li&gt;&lt;/ul&gt;") == "Hi & welcome\n* Kotlin"
    assert html_to_text(None) == ""


def test_make_row_rejects_unknown_fields():
    with pytest.raises(ValueError):
        make_row(titel="typo")


def test_region_ok(android):
    for allowed in ["Remote", "Remote - EMEA", "Europe", "Spain", "Anywhere", "CET (+/- 3 hours)", ""]:
        assert region_ok(allowed, android), allowed
    for blocked in ["USA", "Remote, US", "LATAM", "Remote (Canada)", "United Kingdom"]:
        assert not region_ok(blocked, android), blocked


def test_company_location_ok(android):
    assert company_location_ok("Barcelona, Spain", False, android)
    assert company_location_ok("Remote - Europe", False, android)
    assert company_location_ok("Spain", True, android)
    assert not company_location_ok("London, UK", False, android)
    assert not company_location_ok("Madrid, Spain", False, android)
    assert not company_location_ok("New York", True, android)


def test_parse_himalayas_shows_country_and_time_zone():
    row = parse_himalayas(
        {
            "title": "Staff Android Engineer", "companyName": "Acme", "locationRestrictions": ["Spain", "Portugal"],
            "timezoneRestrictions": [0, 1, 2], "pubDate": 1793265274, "minSalary": 90000, "maxSalary": 120000,
            "currency": "EUR", "salaryPeriod": "year", "employmentType": "Contractor",
            "applicationLink": "https://h/1", "description": "<p>Kotlin</p>",
        },
        "android",
    )
    assert row["location"] == "Remote (Spain; UTC+0..+2)"
    assert row["is_remote"] and row["job_type"] == "Contractor"
    assert row["min_amount"] == 90000 and row["description"] == "Kotlin"
    assert row["date_posted"].startswith("2026")


def test_parse_jobicy_and_remotive_put_region_in_location():
    jobicy = parse_jobicy({"jobTitle": "Android Engineer", "companyName": "A", "jobGeo": "Europe", "url": "u"})
    assert jobicy["location"] == "Remote (Europe)"
    remotive = parse_remotive({"title": "Mobile", "company_name": "B", "candidate_required_location": "USA",
                               "salary": "$100k", "description": "<p>x</p>", "url": "u"})
    assert remotive["location"] == "Remote (USA)"
    assert remotive["description"].startswith("Salary: $100k")


def test_parse_greenhouse():
    row = parse_greenhouse(
        {"title": "Senior Android Engineer", "location": {"name": "Remote - EMEA"},
         "absolute_url": "https://g/1", "content": "&lt;p&gt;Compose&lt;/p&gt;", "updated_at": "2026-11-01T10:00:00Z"},
        "Acme",
    )
    assert row["company"] == "Acme" and row["is_remote"] and row["description"] == "Compose"
    assert row["date_posted"] == "2026-11-01"


def test_parse_lever_uses_workplace_type_and_salary():
    row = parse_lever(
        {"text": "Android Engineer", "categories": {"allLocations": ["Barcelona", "Madrid"]}, "workplaceType": "hybrid",
         "salaryRange": {"min": 70000, "max": 90000, "currency": "EUR", "interval": "per-year-salary"},
         "hostedUrl": "https://l/1", "descriptionPlain": "Intro", "lists": [{"text": "You", "content": "<li>Kotlin</li>"}]},
        "Acme",
    )
    assert row["location"] == "Barcelona; Madrid (hybrid)" and not row["is_remote"]
    assert row["max_amount"] == 90000 and "* Kotlin" in row["description"]


def test_parse_ashby_includes_compensation():
    row = parse_ashby(
        {"title": "Senior Mobile Engineer", "location": "Barcelona", "secondaryLocations": [{"location": "Remote - EU"}],
         "workplaceType": "Hybrid", "isRemote": False, "compensation": {"compensationTierSummary": "€80K – €95K"},
         "descriptionPlain": "Kotlin", "jobUrl": "https://a/1", "publishedAt": "2026-10-30T00:00:00Z"},
        "Acme",
    )
    assert row["location"] == "Barcelona; Remote - EU (Hybrid)"
    assert row["description"].startswith("Compensation: €80K – €95K")
