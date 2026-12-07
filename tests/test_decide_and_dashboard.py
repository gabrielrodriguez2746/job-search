import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from pipeline import dashboard
from pipeline import profile as profiles
from pipeline.decide import parse
from pipeline.shortlist import build, current_decisions, ranked, read_decisions, render

ROOT = Path(__file__).resolve().parent.parent
JOBS = [
    {"key": "a" * 12, "title": "Brand Manager Oncology", "company": "Novartis", "job_url": "https://n/1"},
    {"key": "b" * 12, "title": "Senior Marketing Manager", "company": "Timup", "job_url": "https://t/2",
     "via_recruiter": True},
    {"key": "c" * 12, "title": "Head of <script>alert(1)</script>", "company": "X & Co",
     "job_url": "javascript:alert(1)", "also_posted_by": ["Agency"]},
]
SCORES = {
    "a" * 12: {"key": "a" * 12, "score": 82, "why": "Strong fit.", "where": "Barcelona", "salary": "unknown"},
    "b" * 12: {"key": "b" * 12, "score": 70, "why": "Employer unknown.", "flags": ["recruiter: employer unknown"]},
    "c" * 12: {"key": "c" * 12, "score": 30, "why": "Wrong level."},
}
RANKED = ranked(JOBS, SCORES)


def test_numbers_follow_the_score_and_match_the_markdown():
    assert [job["key"][0] for job, _ in RANKED] == ["a", "b", "c"]
    md = render(JOBS, SCORES, {}, "2026-12-06")
    assert "| 1 | 82 | [Brand Manager Oncology]" in md and "| 3 | 30 |" in md


def test_equal_scores_keep_a_stable_order():
    tied = {k: {**v, "score": 70} for k, v in SCORES.items()}
    assert [j["key"] for j, _ in ranked(JOBS, tied)] == ["a" * 12, "b" * 12, "c" * 12]


def test_parse_takes_numbers_keys_and_clear():
    changes, lines, problems = parse(["1=apply", "#2=Maybe", "c" * 12 + "=clear"], RANKED)
    assert problems == []
    assert changes == {"a" * 12: "apply", "b" * 12: "maybe", "c" * 12: None}
    assert lines[0] == "1. Brand Manager Oncology · Novartis → apply"


@pytest.mark.parametrize("pair, problem", [
    ("4=apply", "no job 4"), ("0=apply", "no job 0"), ("1=later", "must be one of"),
    ("apply 1", "NUMBER=DECISION"), ("d" * 12 + "=skip", "no job"),
])
def test_parse_names_problems(pair, problem):
    _, _, problems = parse([pair], RANKED)
    assert problem in problems[0]


def test_the_same_job_twice_is_refused():
    _, _, problems = parse(["1=apply", "a" * 12 + "=skip"], RANKED)
    assert "named twice" in problems[0]


def test_page_shows_jobs_safely():
    page = dashboard.render(RANKED, {"a" * 12: "apply"}, "2026-12-06", "ana")
    assert '<span class="n">1</span>' in page and 'class="tag apply">Apply' in page
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page
    assert "javascript:" not in page  # a link that isn't a web address is dropped
    assert "X &amp; Co" in page and "Also posted by Agency" in page
    assert 'class="tag">recruiter' in page and "Notes: recruiter: employer unknown" in page
    assert "apply to 2 and 5" in page
    assert "http" not in page.replace("https://n/1", "").replace("https://t/2", "")  # nothing loaded from elsewhere


def make_profile(tmp_path, shown: dict[str, str]) -> Path:
    """A profile with JOBS scored and a shortlist.md showing `shown`, from before decisions.jsonl existed."""
    folder = tmp_path / "ana"
    (folder / "data").mkdir(parents=True)
    (folder / "profile.toml").write_text("[filter]\n", encoding="utf-8")
    (folder / "data" / "jobs.jsonl").write_text("".join(json.dumps(j) + "\n" for j in JOBS), encoding="utf-8")
    (folder / "data" / "scores.jsonl").write_text("".join(json.dumps(s) + "\n" for s in SCORES.values()),
                                                  encoding="utf-8")
    (folder / "shortlist.md").write_text(render(JOBS, SCORES, shown, "2026-12-01"), encoding="utf-8")
    return folder


def test_command_records_decisions_and_rebuilds_both_files(tmp_path):
    folder = make_profile(tmp_path, {"b" * 12: "skip"})
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "JOB_PROFILES_DIR": str(tmp_path), "JOB_PROFILE": "ana"}

    def decide(*pairs):
        return subprocess.run([sys.executable, "-m", "pipeline.decide", *pairs], cwd=ROOT, env=env,
                              capture_output=True, stdin=subprocess.DEVNULL)

    bad = decide("1=apply", "9=skip")
    assert bad.returncode != 0 and b"Nothing saved" in bad.stderr
    assert read_decisions((folder / "shortlist.md").read_text(encoding="utf-8")) == {"b" * 12: "skip"}

    run = decide("1=apply", "3=maybe")
    assert run.returncode == 0, run.stderr.decode("utf-8", "replace")
    assert "1. Brand Manager Oncology · Novartis → apply" in run.stdout.decode("utf-8")
    decisions = read_decisions((folder / "shortlist.md").read_text(encoding="utf-8"))
    assert decisions == {"a" * 12: "apply", "b" * 12: "skip", "c" * 12: "maybe"}  # earlier ones kept
    assert 'class="tag apply">Apply' in (folder / "shortlist.html").read_text(encoding="utf-8")
    recorded = [json.loads(line) for line in (folder / "data" / "decisions.jsonl").read_text().splitlines()]
    assert [(r["key"][0], r["decision"]) for r in recorded] == [("b", "skip"), ("a", "apply"), ("c", "maybe")]

    run = decide("3=clear")
    assert run.returncode == 0
    assert read_decisions((folder / "shortlist.md").read_text(encoding="utf-8")) == {"a" * 12: "apply",
                                                                                      "b" * 12: "skip"}


def test_first_decision_on_a_profile_with_no_record_yet(tmp_path):
    folder = make_profile(tmp_path, {})
    (folder / "shortlist.md").unlink()
    profile = profiles.load("ana", base=tmp_path)
    build(profile, {"a" * 12: "apply"})
    recorded = [json.loads(line) for line in profile.decisions.read_text().splitlines()]
    assert [(r["key"], r["decision"]) for r in recorded] == [("a" * 12, "apply")]
    assert read_decisions((folder / "shortlist.md").read_text(encoding="utf-8")) == {"a" * 12: "apply"}


def test_only_clear_removes_a_decision(tmp_path):
    from pipeline.shortlist import replay
    rows = [{"key": "k", "decision": "apply"}, {"key": "k", "decision": "Apply"}, {"key": "j", "decision": "skip"},
            {"key": "j", "decision": "clear"}]
    assert replay(rows) == {"k": "apply"}


def test_a_decision_typed_into_the_shortlist_is_not_kept(tmp_path):
    folder = make_profile(tmp_path, {"a" * 12: "apply"})
    profile = profiles.load("ana", base=tmp_path)
    build(profile)  # carries the old decision over into data/decisions.jsonl
    edited = render(JOBS, SCORES, {"a" * 12: "skip", "b" * 12: "apply", "c" * 12: "skip"}, "2026-12-02")
    (folder / "shortlist.md").write_text(edited, encoding="utf-8")

    assert current_decisions(profile) == {"a" * 12: "apply"}
    build(profile)
    assert read_decisions((folder / "shortlist.md").read_text(encoding="utf-8")) == {"a" * 12: "apply"}
    assert 'class="tag skip">' not in (folder / "shortlist.html").read_text(encoding="utf-8")


def test_old_decisions_are_carried_over_once(tmp_path):
    make_profile(tmp_path, {"a" * 12: "apply", "c" * 12: "maybe"})
    profile = profiles.load("ana", base=tmp_path)
    assert current_decisions(profile) == {"a" * 12: "apply", "c" * 12: "maybe"}
    assert current_decisions(profile) == {"a" * 12: "apply", "c" * 12: "maybe"}
    assert len(profile.decisions.read_text().splitlines()) == 2  # not copied a second time


def test_a_profile_with_no_shortlist_starts_with_no_decisions(tmp_path):
    folder = make_profile(tmp_path, {})
    (folder / "shortlist.md").unlink()
    profile = profiles.load("ana", base=tmp_path)
    assert current_decisions(profile) == {}
    assert profile.decisions.exists()  # so a shortlist.md written later is never read for decisions
    (folder / "shortlist.md").write_text(render(JOBS, SCORES, {"b" * 12: "apply"}, "2026-12-02"), encoding="utf-8")
    assert current_decisions(profile) == {}
