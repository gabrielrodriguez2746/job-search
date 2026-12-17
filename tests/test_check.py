import os
import subprocess
from pathlib import Path

import pytest
import requests

from pipeline import check
from pipeline.check import FIX_NETWORK, FIX_SOME, SITES, reach, report, run

ROOT = Path(__file__).resolve().parent.parent


class Answer:
    def __init__(self, status, text="", headers=None):
        self.status_code, self.text, self.headers = status, text, headers or {}


def answers(by_host):
    def get(url, **kwargs):
        answer = by_host.get(url.split("/")[2], Answer(200))
        if isinstance(answer, Exception):
            raise answer
        return answer
    return get


def test_a_site_refusing_us_still_counts_as_reachable():
    assert reach("https://www.linkedin.com/x", answers({"www.linkedin.com": Answer(429)}))[0]
    assert reach("https://es.indeed.com/", answers({"es.indeed.com": Answer(403, "Cloudflare")}))[0]


@pytest.mark.parametrize("answer", [
    Answer(403, "Access blocked by network policy", {"Server": "envoy"}),
    Answer(407, "", {"Via": "1.1 squid-proxy"}),
    requests.ConnectionError("proxy refused"),
])
def test_a_sandbox_block_is_recognised(answer):
    ok, detail = reach("https://es.indeed.com/", answers({"es.indeed.com": answer}))
    assert not ok


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("JOB_PROFILES_DIR", str(tmp_path))
    monkeypatch.setattr(check, "find_browser", lambda: (_ for _ in ()).throw(SystemExit("none")))
    return tmp_path


def test_everything_blocked_explains_the_setting(folder):
    blocked = {url.split("/")[2]: requests.ConnectionError("no") for url in SITES.values()}
    text, good = report(run(answers(blocked)))
    assert not good and FIX_NETWORK in text and FIX_SOME not in text
    assert "website: www.linkedin.com" in text and "website: apis.indeed.com" in text
    assert "-- " in text and "browser for PDF CVs" in text  # a missing browser is only a note


def test_one_site_down_still_lets_the_search_run(folder):
    (folder / "ana").mkdir()
    (folder / "ana" / "profile.toml").write_text("", encoding="utf-8")
    text, good = report(run(answers({"himalayas.app": requests.Timeout("slow")})))
    assert good and "Remote job boards" in text.splitlines()[-2]
    assert "website: himalayas.app" in text and FIX_SOME in text
    assert "(ana)" in text and FIX_NETWORK not in text


def run_launcher(*args, home):
    env = {**os.environ, "JOB_HELPER_HOME": str(home)}
    return subprocess.run(["sh", str(ROOT / "scripts" / "job-helper"), *args], env=env, capture_output=True, text=True)


def test_launcher_refuses_unknown_commands_before_any_setup(tmp_path):
    result = run_launcher("rm", home=tmp_path / "home")
    assert result.returncode == 2 and "unknown command 'rm'" in result.stderr
    assert not (tmp_path / "home").exists()


def test_launcher_without_a_command_lists_them(tmp_path):
    result = run_launcher(home=tmp_path / "home")
    assert result.returncode == 2 and "collect" in result.stdout
