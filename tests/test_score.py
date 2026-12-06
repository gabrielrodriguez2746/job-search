import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from pipeline.score import check, parse

ROOT = Path(__file__).resolve().parent.parent
KEYS = {"aaaaaaaaaaaa", "bbbbbbbbbbbb"}
GOOD = {"key": "aaaaaaaaaaaa", "score": 82, "why": " Pharma brand role, Badalona hybrid. ", "where": "Badalona",
        "flags": [" agency "]}


def test_parse_accepts_lines_or_a_list():
    assert parse('{"a": 1}\n\n{"b": 2}\n') == [{"a": 1}, {"b": 2}]
    assert parse('[{"a": 1}, {"b": 2}]') == [{"a": 1}, {"b": 2}]
    with pytest.raises(ValueError, match="line 2"):
        parse('{"a": 1}\n{oops}\n')


def test_check_cleans_and_stamps_a_good_score():
    clean, problems = check([GOOD], KEYS, "2026-12-05")
    assert problems == []
    assert clean == [{"key": "aaaaaaaaaaaa", "score": 82, "where": "Badalona", "salary": "",
                      "why": "Pharma brand role, Badalona hybrid.", "flags": ["agency"], "scored": "2026-12-05"}]


@pytest.mark.parametrize("row, problem", [
    ({"score": 50, "why": "x"}, "missing key"),
    ({**GOOD, "key": "cccccccccccc"}, "no collected job"),
    ({**GOOD, "score": 101}, "0 to 100"),
    ({**GOOD, "score": "80"}, "0 to 100"),
    ({**GOOD, "score": 7.5}, "0 to 100"),
    ({**GOOD, "why": "  "}, "why must be"),
    ({**GOOD, "reason": "typo"}, "unknown field reason"),
    ({**GOOD, "flags": "remote"}, "flags must be"),
    ({**GOOD, "salary": 80000}, "salary must be text"),
    ("just text", "expected an object"),
])
def test_check_names_each_problem(row, problem):
    clean, problems = check([row], KEYS, "2026-12-05")
    assert clean == []
    assert any(problem in p for p in problems), problems


def test_one_bad_score_saves_none_of_the_batch():
    clean, problems = check([GOOD, {**GOOD, "key": "bbbbbbbbbbbb", "score": -1}, GOOD], KEYS, "2026-12-05")
    assert clean == []
    assert len(problems) == 2 and "scored twice" in problems[1]


def _run(stdin: str, profiles_dir: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0",
           "JOB_PROFILES_DIR": str(profiles_dir), "JOB_PROFILE": "ana"}
    return subprocess.run([sys.executable, "-m", "pipeline.score"], cwd=ROOT, env=env,
                          input=stdin.encode("utf-8"), capture_output=True)


def test_command_saves_rescores_and_rebuilds_the_shortlist(tmp_path):
    folder = tmp_path / "ana"
    (folder / "data").mkdir(parents=True)
    (folder / "profile.toml").write_text("[filter]\n", encoding="utf-8")
    jobs = [{"key": k, "title": "Brand Manager", "company": "Ñandú", "location": "Barcelona", "is_remote": False,
             "description": "", "job_url": "https://example.com"} for k in sorted(KEYS)]
    (folder / "data" / "jobs.jsonl").write_text("".join(json.dumps(j) + "\n" for j in jobs), encoding="utf-8")

    bad = _run(json.dumps({**GOOD, "score": 200}), tmp_path)
    assert bad.returncode != 0 and "Nothing saved" in bad.stderr.decode("utf-8")
    assert not (folder / "data" / "scores.jsonl").exists()

    first = _run(json.dumps({**GOOD, "why": "Encaja bien ✓ — lanzamientos"}), tmp_path)
    assert first.returncode == 0, first.stderr.decode("utf-8", "replace")
    assert "1 job(s) still unscored" in first.stdout.decode("utf-8")
    assert "Encaja bien ✓" in (folder / "shortlist.md").read_text(encoding="utf-8")

    again = _run(json.dumps([{**GOOD, "score": 40, "why": "Rescored"}]), tmp_path)
    assert again.returncode == 0
    text = (folder / "shortlist.md").read_text(encoding="utf-8")
    assert "Rescored" in text and "Encaja" not in text


def test_command_reads_a_file_with_a_windows_bom(tmp_path):
    folder = tmp_path / "ana"
    (folder / "data").mkdir(parents=True)
    (folder / "profile.toml").write_text("[filter]\n", encoding="utf-8")
    job = {"key": "aaaaaaaaaaaa", "title": "Brand Manager", "company": "X", "location": "", "is_remote": True,
           "description": "", "job_url": "https://example.com"}
    (folder / "data" / "jobs.jsonl").write_text(json.dumps(job) + "\n", encoding="utf-8")
    scores = tmp_path / "scores.jsonl"
    scores.write_text(json.dumps({**GOOD, "why": "Sí ✓"}, ensure_ascii=False) + "\n", encoding="utf-8-sig")
    env = {**os.environ, "JOB_PROFILES_DIR": str(tmp_path), "JOB_PROFILE": "ana"}
    run = subprocess.run([sys.executable, "-m", "pipeline.score", "--no-shortlist", str(scores)], cwd=ROOT, env=env,
                         capture_output=True, stdin=subprocess.DEVNULL)
    assert run.returncode == 0, run.stderr.decode("utf-8", "replace")
    assert "Sí ✓" in (folder / "data" / "scores.jsonl").read_text(encoding="utf-8")
