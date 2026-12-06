import re

import pytest

from pipeline.duplicates import Fingerprint, group_reposts, is_recruiter
from pipeline.shortlist import render

TEXT = " ".join(f"word{chr(97 + i % 26)}{chr(97 + i // 26)} responsibility" for i in range(60))
OTHER = " ".join(f"thing{chr(97 + i % 26)}{chr(97 + i // 26)} different" for i in range(60))


def job(company, title, description=TEXT, **extra):
    return {"company": company, "title": title, "description": description, **extra}


@pytest.mark.parametrize("company, description", [
    ("Randstad España", ""),
    ("MCR International | Executive Search", ""),
    ("Person Headhunters", ""),
    ("GamblingCareers.com", ""),
    ("SOP Selecció", ""),
    ("Some Firm", "Desde Timup colaboramos con una destacada compañía del sector Gran Consumo"),
    ("Some Firm", "Our client is a mobile identity and security company"),
    ("Some Firm", "We are looking for an engineer on behalf of our client"),
])
def test_recruiters_are_recognised(company, description):
    assert is_recruiter(company, description)


@pytest.mark.parametrize("company, description", [
    ("Coalition Technologies", "Our client base is constantly evolving"),
    ("Accenture", "capabilities tailored to our client’s most complex business needs"),
    ("Galderma", "Lead the brand plan for our dermocosmetics portfolio"),
    ("Talentia Software", ""),  # "talent" alone is not an agency
])
def test_employers_are_not_recruiters(company, description):
    assert not is_recruiter(company, description)


def test_profile_can_name_more_agencies():
    assert is_recruiter("Bolsa Pharma Partners", "", re.compile("pharma partners", re.I))


@pytest.mark.parametrize("a, b", [
    (job("Rover", "Software Engineer"), job("Rover.com", "Software Engineer", OTHER)),
    (job("Happy Scribe", "Senior Product Engineer"), job("HappyScribe", "Senior Product Engineer")),
    (job("Aristocrat", "MLOps Engineer"), job("GamblingCareers.com", "MLOps Engineer")),
    (job("Moniepoint", "Principal Mobile Engineer (POS Terminal)"),
     job("Moniepoint Group", "Principal Mobile Engineer (POS Terminal)")),
    (job("Acme", "Senior Brand Manager, Iberia"), job("Agency", "Senior Brand Manager - Iberia")),
])
def test_reposts_are_the_same_job(a, b):
    assert Fingerprint(a).same_job(Fingerprint(b))


@pytest.mark.parametrize("a, b", [
    # Same employer, different jobs that share its "about us" text.
    (job("Canonical", "Content Marketing Manager"), job("Canonical", "Content marketing team manager")),
    (job("IKEA", "Senior Software Engineer - Android"), job("IKEA", "Software Engineer - Android")),
    # Different level at another company, even with the same text.
    (job("Acme", "Senior Brand Manager"), job("Agency", "Brand Manager")),
    # Same title, different text: two employers hiring for the same role.
    (job("Puig", "Brand Manager"), job("ISDIN", "Brand Manager", OTHER)),
    # Too little text to tell.
    (job("Timup", "Brand Manager FMCG", "Short."), job("Henkel", "Brand Manager FMCG", "Short.")),
])
def test_different_jobs_stay_apart(a, b):
    assert not Fingerprint(a).same_job(Fingerprint(b))


def test_grouping_keeps_the_employer_post_and_names_the_others():
    jobs = [job("GamblingCareers.com", "MLOps Engineer", TEXT + " extra words here", via_recruiter=True),
            job("Puig", "Brand Manager", OTHER),
            job("Aristocrat", "MLOps Engineer", via_recruiter=False)]
    kept = group_reposts(jobs)
    assert [j["company"] for j in kept] == ["Puig", "Aristocrat"]
    assert kept[1]["also_posted_by"] == ["GamblingCareers.com"]
    assert "also_posted_by" not in jobs[2]  # inputs are not changed


def test_a_repost_of_an_earlier_job_is_dropped():
    earlier = [job("Rover", "Software Engineer")]
    assert group_reposts([job("Rover.com", "Software Engineer"), job("Puig", "Brand Manager", OTHER)],
                         previous=earlier) == [job("Puig", "Brand Manager", OTHER)]


def test_shortlist_marks_recruiter_jobs():
    jobs = [{"key": "a" * 12, "title": "Brand Manager FMCG", "company": "Timup", "job_url": "https://x",
             "via_recruiter": True}]
    text = render(jobs, {"a" * 12: {"key": "a" * 12, "score": 70}}, {}, "2026-12-05")
    assert "| Timup (recruiter) |" in text
