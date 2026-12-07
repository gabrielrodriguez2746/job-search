from pipeline.review import salary_text, unscored
from pipeline.shortlist import read_decisions, render
from pipeline.store import latest_scores

JOBS = [
    {"key": "aaaaaaaaaaaa", "title": "Senior Android Engineer", "company": "Acme", "job_url": "https://a"},
    {"key": "bbbbbbbbbbbb", "title": "Mobile Engineer | KMP", "company": "Beta", "job_url": "https://b"},
]
SCORES = {
    "aaaaaaaaaaaa": {"key": "aaaaaaaaaaaa", "score": 82, "where": "Hybrid BCN", "salary": "unknown", "why": "Good fit."},
    "bbbbbbbbbbbb": {"key": "bbbbbbbbbbbb", "score": 40, "where": "Madrid", "salary": "unknown", "why": "On-site."},
}


def test_render_splits_by_threshold_and_keeps_decisions():
    md = render(JOBS, SCORES, {"aaaaaaaaaaaa": "apply"}, "2026-11-09")
    top, rest = md.split("## Below the bar")
    assert "| apply | 1 | 82 | [Senior Android Engineer](https://a)" in top
    assert "Mobile Engineer / KMP" in rest  # pipes in titles don't break the table


def test_decisions_survive_a_rebuild():
    md = render(JOBS, SCORES, {"aaaaaaaaaaaa": "apply", "bbbbbbbbbbbb": "skip"}, "2026-11-09")
    assert read_decisions(md) == {"aaaaaaaaaaaa": "apply", "bbbbbbbbbbbb": "skip"}


def test_read_decisions_ignores_unknown_words():
    md = "| later | 70 | x | y | z | s | w | `aaaaaaaaaaaa` |"
    assert read_decisions(md) == {}


def test_latest_score_wins_and_unscored_excludes_scored():
    scores = latest_scores([{"key": "aaaaaaaaaaaa", "score": 50}, {"key": "aaaaaaaaaaaa", "score": 70}])
    assert scores["aaaaaaaaaaaa"]["score"] == 70
    assert [j["key"] for j in unscored(JOBS, scores)] == ["bbbbbbbbbbbb"]


def test_salary_text():
    assert salary_text({}) == "not listed"
    assert salary_text({"min_amount": 60000.0, "max_amount": 80000.0, "currency": "EUR", "interval": "yearly"}) == "60,000–80,000 EUR / yearly"


def test_only_web_links_reach_the_shortlist():
    jobs = [{"key": "aaaaaaaaaaaa", "title": "Evil [x]", "company": "Acme", "job_url": "javascript:alert(1)"},
            {"key": "bbbbbbbbbbbb", "title": "Data", "company": "Beta", "job_url_direct": "data:text/html,x",
             "job_url": "https://b.example/job(1)"}]
    md = render(jobs, SCORES, {}, "2026-11-09")
    assert "javascript:" not in md and "data:" not in md
    assert "| Evil (x) |" in md  # no link at all, and brackets can't open one
    assert "[Data](https://b.example/job%281%29)" in md
    both = {"aaaaaaaaaaaa": "maybe", "bbbbbbbbbbbb": "skip"}  # with and without a link
    assert read_decisions(render(jobs, SCORES, both, "2026-11-09")) == both


def test_job_text_cant_add_html_to_the_shortlist():
    jobs = [{"key": "aaaaaaaaaaaa", "title": 'Lead <img src="https://t.example/p.png">', "job_url": "https://a",
             "company": "<a href=javascript:x()>Acme</a>"}]
    scores = {"aaaaaaaaaaaa": {**SCORES["aaaaaaaaaaaa"], "why": "R&D <script>x()</script>"}}
    md = render(jobs, scores, {}, "2026-11-09")
    assert "<img" not in md and "<a " not in md and "<script" not in md
    assert "Lead &lt;img" in md and "R&amp;D" in md
