import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from pipeline.add_job import check, merge
from pipeline.collect import linkedin_plan, run_searches
from pipeline.sources import linkedin

ROOT = Path(__file__).resolve().parent.parent
LONG = "Lideras el plan de marketing y los lanzamientos de la marca en España. " * 4
CONFIG = {
    "sites": ["linkedin", "indeed"],
    "terms": ["Brand Manager", "Marketing Manager", "Jefe de producto"],
    "locations": [{"name": "Barcelona", "location": "Barcelona, Spain", "is_remote": False},
                  {"name": "Remote Spain", "location": "Spain", "is_remote": True}],
    "linkedin_max_searches": 2,
}


class FakeScrape:
    """Returns two jobs per search. LinkedIn jobs come without a description, as when asked for titles only."""

    def __init__(self):
        self.calls, self.kwargs = [], []

    def __call__(self, site_name, search_term, location, **kwargs):
        site = site_name[0]
        self.calls.append((site, search_term, location))
        self.kwargs.append(kwargs)
        return pd.DataFrame([{"site": site, "title": f"{search_term} {i}", "company": "X",
                              "job_url": f"https://www.linkedin.com/jobs/view/{search_term}-{location}-{i}",
                              "description": None if site == "linkedin" else LONG} for i in range(2)])


class FakePages:
    """Job pages: LinkedIn refuses those of the searches listed in `blocked`, and reads the rest."""

    def __init__(self, blocked=()):
        self.opened, self.blocked = [], blocked

    def __call__(self, url):
        self.opened.append(url)
        if any(f"/{term}-{place}-" in url for term, place in self.blocked):
            raise linkedin.Refused("429")
        return LONG


def _run(config, state, scrape, pages, **kwargs):
    return run_searches(config, state, scrape=scrape, sleep=lambda s: None, describe=pages, **kwargs)


def test_plan_carries_on_and_wraps():
    combos = list(range(6))
    assert linkedin_plan(combos, 0, 2) == [0, 1]
    assert linkedin_plan(combos, 5, 3) == [5, 0, 1]
    assert linkedin_plan(combos, 0, 10) == [0, 1, 2, 3, 4, 5]
    assert linkedin_plan([], 0, 3) == []


def test_indeed_runs_everything_and_linkedin_takes_turns(tmp_path):
    state = tmp_path / "linkedin.json"
    first = FakeScrape()
    df = _run(CONFIG, state, first, FakePages())
    indeed = [c for c in first.calls if c[0] == "indeed"]
    linkedin = [c[1:] for c in first.calls if c[0] == "linkedin"]
    assert len(indeed) == 6 and len(df) == (6 + 2) * 2
    assert linkedin == [("Brand Manager", "Barcelona, Spain"), ("Marketing Manager", "Barcelona, Spain")]
    assert df["description"].notna().all()

    second = FakeScrape()
    _run(CONFIG, state, second, FakePages())
    assert [c[1:] for c in second.calls if c[0] == "linkedin"] == [("Jefe de producto", "Barcelona, Spain"),
                                                                   ("Brand Manager", "Spain")]


def test_linkedin_searches_ask_for_titles_only_and_their_own_number_of_results(tmp_path):
    scrape = FakeScrape()
    _run({**CONFIG, "results_wanted": 40, "linkedin_results_wanted": 15}, tmp_path / "s.json", scrape, FakePages())
    asked = {(c[0], k["results_wanted"], k["fetch_description"]) for c, k in zip(scrape.calls, scrape.kwargs)}
    assert asked == {("indeed", 40, True), ("linkedin", 15, False)}


def test_only_new_jobs_with_a_fitting_title_are_opened(tmp_path):
    pages = FakePages()
    config = {**CONFIG, "sites": ["linkedin"], "linkedin_max_searches": 1}
    df = _run(config, tmp_path / "s.json", FakeScrape(), pages,
              worth_opening=lambda title, company: title.endswith(" 1"))
    assert pages.opened == ["https://www.linkedin.com/jobs/view/Brand Manager-Barcelona, Spain-1"]
    assert list(df["description"].isna()) == [True, False]  # the other job stays, and the filters drop it later


def test_a_job_found_by_two_searches_is_opened_once(tmp_path):
    def scrape(site_name, search_term, **kwargs):
        return pd.DataFrame([{"site": "linkedin", "title": "Brand Manager", "company": "X",
                              "job_url": "https://www.linkedin.com/jobs/view/1", "description": None}])

    pages = FakePages()
    df = _run({**CONFIG, "sites": ["linkedin"]}, tmp_path / "s.json", scrape, pages)
    assert len(pages.opened) == 1 and len(df) == 1


def test_linkedin_pauses_between_searches_and_before_each_job_page(tmp_path):
    waits = []
    config = {**CONFIG, "sites": ["linkedin"]}
    run_searches(config, tmp_path / "s.json", scrape=FakeScrape(), sleep=waits.append, describe=FakePages())
    pages, searches = [w for w in waits if w < 15], [w for w in waits if w >= 15]
    assert len(pages) == 4 and all(4 <= w <= 10 for w in pages)
    assert len(searches) == 1 and 20 <= searches[0] <= 40


def test_linkedin_stops_at_the_first_refused_page_and_retries_that_search_next_time(tmp_path):
    state = tmp_path / "linkedin.json"
    config = {**CONFIG, "sites": ["linkedin"], "linkedin_max_searches": 4}
    scrape, pages = FakeScrape(), FakePages(blocked={("Marketing Manager", "Barcelona, Spain")})
    df = _run(config, state, scrape, pages)
    assert [c[1] for c in scrape.calls] == ["Brand Manager", "Marketing Manager"]
    assert len(pages.opened) == 3  # two read, then one refused: no more requests
    assert json.loads(state.read_text(encoding="utf-8")) == {"next": 1}
    assert list(df["title"]) == ["Brand Manager 0", "Brand Manager 1"]  # refused jobs aren't saved half-read


def test_a_run_opens_a_limited_number_of_job_pages(tmp_path):
    state = tmp_path / "linkedin.json"
    pages = FakePages()
    config = {**CONFIG, "sites": ["linkedin"], "linkedin_max_searches": 4, "linkedin_max_pages": 3}
    df = _run(config, state, FakeScrape(), pages)
    assert len(pages.opened) == 3 and len(df) == 3
    assert json.loads(state.read_text(encoding="utf-8")) == {"next": 1}  # the second search comes again


def test_a_profile_can_set_the_pause_between_searches(tmp_path):
    waits = []
    config = {**CONFIG, "sites": ["linkedin"], "linkedin_pause": 60}
    run_searches(config, tmp_path / "s.json", scrape=FakeScrape(), sleep=waits.append, describe=FakePages())
    assert 60 in waits


def test_a_refused_search_keeps_what_it_got_and_stops(tmp_path):
    state = tmp_path / "linkedin.json"
    calls = []

    def scrape(site_name, search_term, **kwargs):
        calls.append(search_term)
        df = FakeScrape()(site_name, search_term, kwargs["location"])
        if search_term == "Marketing Manager":
            df = df.head(1)
            df.attrs = {"errors": {"linkedin": "response status code 429"}}
        return df

    config = {**CONFIG, "sites": ["linkedin"], "linkedin_max_searches": 4}
    df = _run(config, state, scrape, FakePages())
    assert calls == ["Brand Manager", "Marketing Manager"]
    assert list(df["title"]) == ["Brand Manager 0", "Brand Manager 1", "Marketing Manager 0"]
    assert json.loads(state.read_text(encoding="utf-8")) == {"next": 1}


def test_one_unreadable_page_keeps_the_job_without_a_description(tmp_path):
    def pages(url):
        return None if url.endswith("-0") else LONG

    df = _run({**CONFIG, "sites": ["linkedin"], "linkedin_max_searches": 1}, tmp_path / "s.json", FakeScrape(), pages)
    assert len(df) == 2 and df["description"].isna().sum() == 1


def test_a_failing_search_does_not_stop_the_run(tmp_path):
    def scrape(site_name, search_term, **kwargs):
        if search_term == "Marketing Manager":
            raise ConnectionError("boom")
        return pd.DataFrame([{"title": search_term, "company": "X", "description": LONG}])

    df = run_searches({**CONFIG, "sites": ["indeed"]}, tmp_path / "s.json", scrape=scrape, sleep=lambda s: None)
    assert len(df) == 4


JOB = {"url": "https://www.linkedin.com/jobs/view/123?trk=x", "title": "Brand Manager", "company": "Menarini",
       "location": "Badalona", "description": LONG}


@pytest.mark.parametrize("bad, problem", [
    ({**JOB, "description": "Short teaser."}, "too short"),
    ({k: v for k, v in JOB.items() if k != "company"}, "missing company"),
    ({**JOB, "url": ""}, "url must be text"),
    ({**JOB, "url": "linkedin.com/jobs/1"}, "web address"),
    ({**JOB, "remote": True}, "unknown field remote"),
    ([], "one job object"),
])
def test_check_names_problems(bad, problem):
    assert any(problem in p for p in check(bad)), check(bad)


def test_merge_fills_a_cut_off_description_and_adds_new_jobs():
    collected = [{"key": "k1", "title": "Brand Manager", "company": "Menarini", "description": None,
                  "job_url": "https://www.linkedin.com/jobs/view/123"},
                 {"key": "k2", "title": "Other", "company": "Y", "description": LONG, "job_url": "https://y/2"}]
    jobs, report = merge(collected, [JOB, {**JOB, "url": "https://y/2", "title": "Other", "company": "Y"},
                                     {**JOB, "url": "https://z/3", "title": "Head of Marketing",
                                      "company": "Isdin", "salary": "80k"}], "2026-12-05")
    assert report == {"filled": ["Brand Manager · Menarini"], "unchanged": ["Other · Y"],
                      "added": ["Head of Marketing · Isdin"]}
    assert jobs[0]["description"] == LONG.strip() and jobs[1]["description"] == LONG
    added = jobs[2]
    assert added["site"] == "added by hand" and added["description"].startswith("Salary: 80k\n")
    assert len(added["key"]) == 12 and added["found"] == "2026-12-05"


def test_a_pasted_ad_with_no_link_is_added_without_one():
    pasted = {k: v for k, v in JOB.items() if k != "url"}
    assert check(pasted) == []
    collected = [{"key": "k9", "title": "Other", "company": "Y", "description": LONG, "job_url": None}]
    jobs, report = merge(collected, [pasted], "2026-12-07")
    assert report["added"] == ["Brand Manager · Menarini"]  # a job with no link never matches another by link
    assert jobs[1]["job_url"] is None and jobs[1]["job_url_direct"] is None


def test_command_fills_and_asks_for_a_rescore(tmp_path):
    folder = tmp_path / "ana"
    (folder / "data").mkdir(parents=True)
    (folder / "profile.toml").write_text("[filter]\n", encoding="utf-8")
    job = {"key": "k1", "title": "Brand Manager", "company": "Menarini", "description": "",
           "job_url": "https://www.linkedin.com/jobs/view/123"}
    (folder / "data" / "jobs.jsonl").write_text(json.dumps(job) + "\n", encoding="utf-8")
    (folder / "data" / "scores.jsonl").write_text(json.dumps({"key": "k1", "score": 30, "why": "no text"}) + "\n",
                                                  encoding="utf-8")
    file = tmp_path / "job.json"
    file.write_text(json.dumps({**JOB, "description": "Marca líder ✓ " + LONG}, ensure_ascii=False),
                    encoding="utf-8")
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "JOB_PROFILES_DIR": str(tmp_path), "JOB_PROFILE": "ana"}
    run = subprocess.run([sys.executable, "-m", "pipeline.add_job", str(file)], cwd=ROOT, env=env,
                         capture_output=True, stdin=subprocess.DEVNULL)
    assert run.returncode == 0, run.stderr.decode("utf-8", "replace")
    out = run.stdout.decode("utf-8")
    assert "filled: Brand Manager · Menarini" in out and "score again: k1" in out
    saved = [json.loads(line) for line in (folder / "data" / "jobs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(saved) == 1 and saved[0]["description"].startswith("Marca líder ✓")
