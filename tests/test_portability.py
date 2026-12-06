"""Checks for running on Windows (and anywhere that isn't the machine the tool was built on)."""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from pipeline import profile as profiles
from pipeline.render_cv import find_browser, render

ROOT = Path(__file__).resolve().parent.parent
WINDOWS_ENV = {"PROGRAMFILES": r"C:\Program Files", "PROGRAMFILES(X86)": r"C:\Program Files (x86)",
               "LOCALAPPDATA": r"C:\Users\ana\AppData\Local"}


def test_find_browser_falls_back_to_edge_on_windows():
    edge_only = lambda p: str(p).endswith("msedge.exe") and "(x86)" in str(p)
    assert str(find_browser("Windows", WINDOWS_ENV, edge_only)).endswith(r"Microsoft\Edge\Application\msedge.exe")


def test_find_browser_prefers_chrome_then_honours_override():
    assert str(find_browser("Windows", WINDOWS_ENV, lambda p: True)).endswith("chrome.exe")
    assert "Google Chrome.app" in str(find_browser("Darwin", {}, lambda p: True))
    assert find_browser("Windows", {**WINDOWS_ENV, "CV_BROWSER": r"D:\edge\msedge.exe"}, lambda p: False) == Path(
        r"D:\edge\msedge.exe")


def test_find_browser_explains_when_there_is_none():
    with pytest.raises(SystemExit, match="CV_BROWSER"):
        find_browser("Windows", WINDOWS_ENV, lambda p: False)


def test_profiles_can_live_outside_the_code_folder(tmp_path, monkeypatch):
    (tmp_path / "ana").mkdir()
    (tmp_path / "ana" / "profile.toml").write_text("[filter]\n", encoding="utf-8")
    monkeypatch.setenv("JOB_PROFILES_DIR", str(tmp_path))
    monkeypatch.delenv("JOB_PROFILE", raising=False)
    assert profiles.load().dir == tmp_path / "ana"


def _text_io_without_encoding(path: Path) -> list[str]:
    """Calls that open a text file but leave the encoding to the operating system."""
    problems = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
        if name not in {"open", "read_text", "write_text", "NamedTemporaryFile"}:
            continue
        mode = next((a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)), "")
        mode = next((k.value.value for k in node.keywords if k.arg == "mode"), mode)
        if "b" in str(mode) or any(k.arg == "encoding" for k in node.keywords):
            continue
        problems.append(f"{path.relative_to(ROOT)}:{node.lineno} {name}()")
    return problems


def test_every_text_file_is_read_and_written_as_utf8():
    problems = [p for f in sorted((ROOT / "pipeline").rglob("*.py")) for p in _text_io_without_encoding(f)]
    assert not problems, problems


def _run_with_windows_console(module: str, profiles_dir: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0",
           "JOB_PROFILES_DIR": str(profiles_dir), "JOB_PROFILE": "ana"}
    return subprocess.run([sys.executable, "-m", module], cwd=ROOT, env=env, capture_output=True)


def test_commands_survive_a_windows_console_encoding(tmp_path):
    folder = tmp_path / "ana"
    (folder / "data").mkdir(parents=True)
    (folder / "profile.toml").write_text("[filter]\n", encoding="utf-8")
    job = {"key": "a1b2c3d4e5f6", "title": "Brand Manager 💻", "company": "Ñandú Labs", "location": "Sant Cugat del Vallès",
           "is_remote": False, "description": "Lanzamiento “global” 🚀 — 東京 office", "job_url": "https://example.com"}
    (folder / "data" / "jobs.jsonl").write_text(json.dumps(job, ensure_ascii=False) + "\n", encoding="utf-8")

    review = _run_with_windows_console("pipeline.review", tmp_path)
    assert review.returncode == 0, review.stderr.decode("utf-8", "replace")
    assert "Brand Manager 💻" in review.stdout.decode("utf-8")

    score = {"key": job["key"], "score": 80, "where": "Vallès", "salary": "—", "why": "Sector fit ✓"}
    (folder / "data" / "scores.jsonl").write_text(json.dumps(score, ensure_ascii=False) + "\n", encoding="utf-8")
    shortlist = _run_with_windows_console("pipeline.shortlist", tmp_path)
    assert shortlist.returncode == 0, shortlist.stderr.decode("utf-8", "replace")
    assert "Ñandú Labs" in (folder / "shortlist.md").read_text(encoding="utf-8")


def test_cv_pdf_from_a_folder_with_spaces_and_accents(tmp_path):
    try:
        browser = find_browser()
    except SystemExit:
        pytest.skip("no Chrome or Edge on this machine")
    folder = tmp_path / "Mis documentos" / "Candidatura Ñandú"
    folder.mkdir(parents=True)
    source = folder / "cv.md"
    source.write_text("# Ana López\n**Brand Manager**\nBarcelona\n\n## Experiencia\n- Lanzó 3 marcas\n",
                      encoding="utf-8")
    out = render(source, browser)
    assert out.exists() and out.read_bytes().startswith(b"%PDF")
