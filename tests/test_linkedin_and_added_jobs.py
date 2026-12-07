import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from pipeline.add_job import check, merge
from pipeline.collect import linkedin_plan, run_searches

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
    """Returns two jobs per search; LinkedIn searches listed in `blocked` come back without descriptions."""

    def __init__(self, blocked=()):
        self.calls, self.blocked = [], set(blocked)

    def __call__(self, site_name, search_term, location, **kwargs):
        site = site_name[0]
        self.calls.append((site, search_term, location))
        cut = site == "linkedin" and (search_term, location) in self.blocked
        return pd.DataFrame([{"site": site, "title": f"{search_term} {i}", "company": "X",
                              "description": None if cut else LONG} for i in range(2)])


def test_plan_carries_on_and_wraps():
    combos = list(range(6))
    assert linkedin_plan(combos, 0, 2) == [0, 1]
    assert linkedin_plan(combos, 5, 3) == [5, 0, 1]
    assert linkedin_plan(combos, 0, 10) == [0, 1, 2, 3, 4, 5]
    assert linkedin_plan([], 0, 3) == []


def test_indeed_runs_everything_and_linkedin_takes_turns(tmp_path):
    state = tmp_path / "linkedin.json"
    first = FakeScrape()
    df = run_searches(CONFIG, state, scrape=first, sleep=lambda s: None)
    indeed = [c for c in first.calls if c[0] == "indeed"]
    linkedin = [c[1:] for c in first.calls if c[0] == "linkedin"]
    assert len(indeed) == 6 and len(df) == (6 + 2) * 2
    assert linkedin == [("Brand Manager", "Barcelona, Spain"), ("Marketing Manager", "Barcelona, Spain")]

    second = FakeScrape()
    run_searches(CONFIG, state, scrape=second, sleep=lambda s: None)
    assert [c[1:] for c in second.calls if c[0] == "linkedin"] == [("Jefe de producto", "Barcelona, Spain"),
                                                                   ("Brand Manager", "Spain")]


def test_linkedin_stops_when_cut_off_and_retries_that_search_next_time(tmp_path):
    state = tmp_path / "linkedin.json"
    config = {**CONFIG, "sites": ["linkedin"], "linkedin_max_searches": 4}
    scrape = FakeScrape(blocked={("Marketing Manager", "Barcelona, Spain")})
    run_searches(config, state, scrape=scrape, sleep=lambda s: None)
    assert [c[1] for c in scrape.calls] == ["Brand Manager", "Marketing Manager"]
    assert json.loads(state.read_text(encoding="utf-8")) == {"next": 1}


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
