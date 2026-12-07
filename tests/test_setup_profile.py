import copy
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from pipeline import profile as profiles
from pipeline.filters import in_scope, location_ok
from pipeline.setup_profile import check, create, words_pattern

ROOT = Path(__file__).resolve().parent.parent
ANSWERS = {
    "name": "ana",
    "full_name": "Ana Prueba",
    "summary": "Brand manager, 15 years in consumer health.",
    "discreet": True,
    "home": {"city": "Barcelona", "country": "spain", "nearby": ["Sant Cugat"]},
    "work_modes": ["hybrid", "remote"],
    "salary": {"floor": 70000, "currency": "EUR"},
    "search_terms": ["Brand Manager", "Jefe de producto"],
    "title_words": ["brand", "marketing", "jefe de producto"],
    "exclude_title_words": ["chef"],
    "red_flags": ["Agencies"],
    "assumptions": ["Salary floor"],
    "description_rules": [{"when_title_has": ["jefe de producto"], "when_title_lacks": ["marketing"],
                           "description_needs": ["lanzamiento"], "description_avoids": ["sprint"]}],
    "companies": [{"name": "Typeform", "ats": "greenhouse", "slug": "typeform"}],
    "remote_boards": {"remotive": {"category": "marketing"}},
}


def answers(**changes):
    out = copy.deepcopy(ANSWERS)
    for key, value in changes.items():
        if value is None:
            out.pop(key)
        else:
            out[key] = value
    return out


def test_good_answers_pass():
    assert check(ANSWERS, set()) == []


@pytest.mark.parametrize("bad, problem", [
    (answers(name=None), "missing name"),
    (answers(name="Ana P"), "name: folder name"),
    (answers(work_modes=["remote", "office"]), "work_modes"),
    (answers(work_modes=[]), "work_modes"),
    (answers(salary={"floor": "70k", "currency": "EUR"}), "salary"),
    (answers(salary={"floor": 70000, "currency": "euros"}), "salary"),
    (answers(title_words=[]), "title_words: needs at least one"),
    (answers(red_flags="agencies"), "red_flags: must be a list"),
    (answers(home={"city": "Barcelona"}), "home"),
    (answers(home={"city": "Barcelona", "country": "catalonia"}), "Indeed has no site"),
    (answers(companies=[{"name": "Puig", "ats": "workday", "slug": "puig"}]), "not a Workday careers page"),
    (answers(companies=[{"name": "Nestlé", "ats": "successfactors", "slug": "nestle"}]), "companies[1]"),
    (answers(remote_boards={"linkedin": {}}), "unknown board"),
    (answers(remote_boards={"remotive": {"queries": ["x"]}}), "remote_boards.remotive"),
    (answers(description_rules=[{"when_title_has": ["x"]}]), "description_rules[1]"),
    (answers(salary_floor=70000), "unknown field salary_floor"),
    ([ANSWERS], "one JSON object"),
])
def test_each_problem_is_named(bad, problem):
    assert any(problem in p for p in check(bad, set())), check(bad, set())


def test_an_existing_profile_is_never_overwritten():
    assert any("already exists" in p for p in check(ANSWERS, {"ana"}))


def test_words_become_whole_word_patterns():
    pattern = re.compile("|".join(words_pattern(["brand", "C++", "P&L", "jefe de producto"])), re.I)
    assert pattern.search("Senior Brand Manager") and not pattern.search("Brandy sales")
    assert pattern.search("C++ developer") and pattern.search("owns the P&L")
    assert pattern.search("Jefe de producto OTC")


def test_created_profile_loads_and_filters(tmp_path):
    folder = create(ANSWERS, tmp_path)
    assert sorted(p.name for p in folder.iterdir()) == ["companies.toml", "criteria.md", "data", "profile.toml"]
    assert (folder / "data" / "decisions.jsonl").read_text() == ""
    profile = profiles.load("ana", base=tmp_path)
    rules = profile.rules
    assert in_scope("Senior Brand Manager", "", rules)
    assert not in_scope("Jefe de cocina / chef", "", rules)
    assert not in_scope("Junior Brand Manager", "", rules)  # senior_only defaults to true
    assert in_scope("Jefe de producto", "Plan de lanzamiento", rules)
    assert not in_scope("Jefe de producto", "Trabajo en sprint con el equipo", rules)
    assert location_ok("Sant Cugat del Vallès", False, "Brand Manager", "", rules)
    assert [loc["is_remote"] for loc in profile.search["locations"]] == [False, True]
    assert profile.search["country_indeed"] == "spain"
    assert profile.config["person"]["discreet"] is True
    assert profile.source_on("remotive") and "himalayas" not in profile.sources

    criteria = (folder / "criteria.md").read_text(encoding="utf-8")
    assert "Discreet" in criteria and "70,000 EUR" in criteria and "On-site: discard" in criteria
    assert "## To confirm" in criteria and "- Salary floor" in criteria


def test_remote_only_searches_only_remote(tmp_path):
    create(answers(work_modes=["remote"], senior_only=False), tmp_path)
    profile = profiles.load("ana", base=tmp_path)
    assert [loc["is_remote"] for loc in profile.search["locations"]] == [True]
    assert in_scope("Junior Brand Manager", "", profile.rules)


def _run(args: list[str], stdin: str, profiles_dir: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0", "JOB_PROFILES_DIR": str(profiles_dir)}
    return subprocess.run([sys.executable, "-m", "pipeline.setup_profile", *args], cwd=ROOT, env=env,
                          input=stdin.encode("utf-8"), capture_output=True)


def test_command_previews_then_creates_with_accents(tmp_path):
    spoken = json.dumps(answers(full_name="Ana Núñez", cv_markdown="# Ana Núñez\nLanzó 3 marcas ✓\n"),
                        ensure_ascii=False)
    preview = _run(["--preview"], spoken, tmp_path)
    assert preview.returncode == 0, preview.stderr.decode("utf-8", "replace")
    assert "Ana Núñez" in preview.stdout.decode("utf-8") and not (tmp_path / "ana").exists()

    made = _run([], spoken, tmp_path)
    assert made.returncode == 0, made.stderr.decode("utf-8", "replace")
    assert (tmp_path / "ana" / "cv.md").read_text(encoding="utf-8").endswith("Lanzó 3 marcas ✓\n")

    again = _run([], spoken, tmp_path)
    assert again.returncode != 0 and "already exists" in again.stderr.decode("utf-8")


def test_command_reads_answers_from_a_file(tmp_path):
    file = tmp_path / "answers.json"
    file.write_text(json.dumps(ANSWERS), encoding="utf-8-sig")
    profiles_dir = tmp_path / "profiles"
    made = _run([str(file)], "", profiles_dir)
    assert made.returncode == 0, made.stderr.decode("utf-8", "replace")
    assert (profiles_dir / "ana" / "profile.toml").exists()
