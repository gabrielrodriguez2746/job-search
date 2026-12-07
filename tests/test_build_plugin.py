import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_plugin", ROOT / "tools" / "build_plugin.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def test_the_package_holds_no_personal_files():
    paths = [p.relative_to(ROOT) for p in build.files()]
    assert not [p for p in paths if p.parts[0] in {"profiles", "tests", "docs", ".venv", "dist"}]
    assert Path("scripts/job-helper") in paths and Path(".claude-plugin/plugin.json") in paths
    # claude.ai refuses an uploaded plugin with a top-level bin/ folder (it would be added to PATH)
    assert not any(p.parts[0] == "bin" for p in paths)
    assert build.problems(build.files()) == []


def test_a_profile_or_an_email_stops_the_build(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "ROOT", tmp_path)
    (tmp_path / "skills" / "profiles" / "ana").mkdir(parents=True)
    (tmp_path / "skills" / "profiles" / "ana" / "cv.md").write_text("# Ana\n", encoding="utf-8")
    (tmp_path / "skills" / "note.md").write_text("Write to ana.lopez@example.com\n", encoding="utf-8")
    found = build.problems(build.files())
    assert any("a profile folder" in p for p in found) and any("ana.lopez@example.com" in p for p in found)
