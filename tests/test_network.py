import pytest
import requests

import pipeline.sources as sources
from pipeline.collect import _clean
from pipeline.sources import BotCheck, get_json, post_json, repair_text


class FakeResponse:
    def __init__(self, status: int, body=None, retry_after: str | None = None, headers: dict | None = None):
        self.status_code, self._body = status, body
        self.headers = {"Retry-After": retry_after} if retry_after else {}
        self.headers.update(headers or {})

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


@pytest.fixture
def server(monkeypatch):
    """Answers requests from a list, one item per call; an exception class in the list is raised."""
    calls, waits = [], []

    def install(*answers):
        queue = list(answers)

        def fake_request(method, url, **kwargs):
            calls.append(url)
            answer = queue.pop(0)
            if isinstance(answer, type) and issubclass(answer, Exception):
                raise answer("boom")
            return answer

        monkeypatch.setattr(sources.requests, "request", fake_request)
        return calls, waits

    install.sleep = waits.append
    return install


def test_retries_a_timeout_then_succeeds(server):
    calls, waits = server(requests.Timeout, FakeResponse(200, {"jobs": [1]}))
    assert get_json("https://jobicy.com/api", sleep=server.sleep) == {"jobs": [1]}
    assert len(calls) == 2 and waits == [2.0]


def test_rate_limit_waits_as_long_as_the_server_asks(server):
    calls, waits = server(FakeResponse(429, retry_after="7"), FakeResponse(503), FakeResponse(200, []))
    assert get_json("https://himalayas.app/x", sleep=server.sleep) == []
    assert waits == [7.0, 4.0]


def test_gives_up_after_three_attempts(server):
    calls, waits = server(FakeResponse(502), FakeResponse(502), FakeResponse(502))
    with pytest.raises(requests.HTTPError):
        get_json("https://remotive.com/x", sleep=server.sleep)
    assert len(calls) == 3 and len(waits) == 2

    server(requests.ConnectionError, requests.ConnectionError, requests.ConnectionError)
    with pytest.raises(requests.ConnectionError, match="after 3 attempts"):
        get_json("https://remotive.com/x", sleep=server.sleep)


def test_a_missing_board_fails_at_once(server):
    calls, waits = server(FakeResponse(404))
    with pytest.raises(requests.HTTPError):
        get_json("https://boards-api.greenhouse.io/v1/boards/nope/jobs", sleep=server.sleep)
    assert len(calls) == 1 and waits == []


def test_post_retries_like_get(server):
    calls, waits = server(FakeResponse(503), FakeResponse(200, {"total": 0}))
    assert post_json("https://acme.wd3.myworkdayjobs.com/x", {"limit": 20}, sleep=server.sleep) == {"total": 0}
    assert waits == [2.0]


def test_a_bot_check_stops_at_once(server):
    calls, waits = server(FakeResponse(429, headers={"Cf-Mitigated": "challenge"}))
    with pytest.raises(BotCheck, match="human check"):
        post_json("https://acme.wd3.myworkdayjobs.com/x", {}, sleep=server.sleep)
    assert len(calls) == 1 and waits == []


@pytest.mark.parametrize("garbled, fixed", [
    ("Sant Cugat del VallÃ¨s", "Sant Cugat del Vallès"),
    ("Lâ€™OrÃ©al â€“ Brand Manager", "L’Oréal – Brand Manager"),
    ("EspaÃ±a, 70.000â‚¬", "España, 70.000€"),
    ("Café and VallÃ¨s mixed", "Café and Vallès mixed"),
])
def test_garbled_accents_are_repaired(garbled, fixed):
    assert repair_text(garbled) == fixed


@pytest.mark.parametrize("text", ["Vallès", "Façade, naïve, Zürich", "Brand Manager 💻", "São Paulo", "â la carte"])
def test_clean_text_is_left_alone(text):
    assert repair_text(text) == text


def test_collected_rows_are_repaired():
    assert _clean("Gavà / VallÃ¨s") == "Gavà / Vallès"
    assert _clean(3) == 3 and _clean(None) is None
