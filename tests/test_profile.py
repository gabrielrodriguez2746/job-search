import pytest

from pipeline import profile as profiles
from pipeline.filters import in_scope, location_ok
from pipeline.sources import remote_boards


def _write(base, name, text="[filter]\n"):
    (base / name).mkdir(parents=True)
    (base / name / "profile.toml").write_text(text, encoding="utf-8")


def test_load_picks_the_only_profile(tmp_path, monkeypatch):
    monkeypatch.delenv("JOB_PROFILE", raising=False)
    _write(tmp_path, "ana")
    profile = profiles.load(base=tmp_path)
    assert profile.name == "ana"
    assert profile.jobs == tmp_path / "ana" / "data" / "jobs.jsonl"
    assert profile.shortlist == tmp_path / "ana" / "shortlist.md"


def test_load_needs_a_name_when_there_are_several(tmp_path, monkeypatch):
    monkeypatch.delenv("JOB_PROFILE", raising=False)
    _write(tmp_path, "ana")
    _write(tmp_path, "ben")
    with pytest.raises(SystemExit, match="ana, ben"):
        profiles.load(base=tmp_path)
    monkeypatch.setenv("JOB_PROFILE", "ben")
    assert profiles.load(base=tmp_path).name == "ben"
    with pytest.raises(SystemExit, match="missing"):
        profiles.load("carla", base=tmp_path)


def test_empty_filter_keeps_everything(tmp_path):
    _write(tmp_path, "ana")
    rules = profiles.load("ana", base=tmp_path).rules
    assert in_scope("Anything at all", "", rules)
    assert not location_ok("Berlin, Germany", False, "", "office", rules)  # no home area, no remote mention


def test_marketing_keeps_senior_brand_and_marketing_titles(marketing):
    for title in ["Brand Manager Oncology", "International Brand Acceleration Lead FMCG", "Head of Marketing",
                  "Responsable de Marketing", "Category Manager - Health, Beauty & Baby"]:
        assert in_scope(title, "", marketing), title


def test_marketing_drops_junior_and_unrelated_titles(marketing):
    for title in ["Junior Brand Manager", "Marketing Coordinator", "Jefe de cocina - Boqueria",
                  "Marketing Intern", "Senior Android Engineer"]:
        assert not in_scope(title, "", marketing), title


def test_marketing_product_manager_needs_marketing_description(marketing):
    pharma = "Lead the brand plan and launch with KOL engagement for our oncology portfolio."
    software = "Own the roadmap and backlog, run sprints with engineers and designers."
    assert in_scope("Senior Product Manager, Spain", pharma, marketing)
    assert in_scope("Jefe de producto", "Responsable del plan de marketing y lanzamiento", marketing)
    assert not in_scope("Senior Product Manager, Payments", software, marketing)
    assert in_scope("Product Marketing Manager", software, marketing)  # marketing in the title: no check


def test_remote_boards_use_the_profile_settings(marketing_profile, monkeypatch):
    calls = []

    def fake_get_json(url, **params):
        calls.append((url.split("/")[2], params))
        return {"jobs": []}

    monkeypatch.setattr(remote_boards, "get_json", fake_get_json)
    remote_boards.fetch_all(marketing_profile)
    assert ("himalayas.app", {"q": "brand manager", "page": 1, "country": "ES"}) in calls
    assert ("remotive.com", {"category": "marketing"}) in calls
    assert ("jobicy.com", {"count": 100, "industry": "marketing", "geo": "europe"}) in calls
    assert not any(host == "www.workingnomads.com" for host, _ in calls)  # not enabled in this profile
