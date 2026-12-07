"""Render a profile's shortlist from its data/jobs.jsonl, data/scores.jsonl and data/decisions.jsonl.

Writes shortlist.md (the jobs as text, with the decisions) and shortlist.html (the same jobs as a page to read
in a browser). Both number the jobs the same way, best score first, so the person can say "apply to 2 and 5".

Decisions live in data/decisions.jsonl, which only pipeline.decide adds to. The shortlist files only show
them: a decision typed into shortlist.md, by hand or by an assistant, is not kept. Profiles made before that
file existed had their decisions in shortlist.md only; those are carried over once, the first time the
shortlist is rebuilt.

Run: python -m pipeline.shortlist [--profile NAME]
"""

from __future__ import annotations

import argparse
import re
from datetime import date
from html import escape

from pipeline import dashboard
from pipeline import profile as profiles
from pipeline.console import utf8_output
from pipeline.links import job_link, markdown_url
from pipeline.store import append_jsonl, latest_scores, read_jsonl

SHORTLIST_MIN = 60  # scores at or above this go in the main table
DECISIONS = {"apply", "maybe", "skip"}

# A table row in shortlist.md: | decision | score | ... | `key` |
_ROW = re.compile(r"^\|\s*(?P<decision>[^|]*?)\s*\|.*`(?P<key>[0-9a-f]{12})`\s*\|\s*$")


def read_decisions(markdown: str) -> dict[str, str]:
    decisions = {}
    for line in markdown.splitlines():
        match = _ROW.match(line)
        if match and match["decision"].lower() in DECISIONS:
            decisions[match["key"]] = match["decision"].lower()
    return decisions


def _cell(text: str | None) -> str:
    """One table cell: on one line, no "|", and no raw HTML, since Markdown previews would render it."""
    return escape(re.sub(r"\s+", " ", text or "").replace("|", "/").strip(), quote=False)


def _company(job: dict) -> str:
    name = _cell(job["company"])
    return f"{name} (recruiter)" if job.get("via_recruiter") else name


def ranked(jobs: list[dict], scores: dict[str, dict]) -> list[tuple[dict, dict]]:
    """Scored jobs as (job, score), best first; job number N in the shortlist is item N-1 here."""
    by_key = {job["key"]: job for job in jobs}
    scored = sorted((s for s in scores.values() if s["key"] in by_key), key=lambda s: (-s["score"], s["key"]))
    return [(by_key[s["key"]], s) for s in scored]


def _title(job: dict) -> str:
    """The title, linked to the job when it has a web address. Job data never becomes another kind of link."""
    title = _cell(job["title"]).replace("[", "(").replace("]", ")")
    url = job_link(job)
    return f"[{title}]({markdown_url(url)})" if url else title


def render(jobs: list[dict], scores: dict[str, dict], decisions: dict[str, str], today: str) -> str:
    numbered = list(enumerate(ranked(jobs, scores), 1))
    top = [(n, s) for n, (_, s) in numbered if s["score"] >= SHORTLIST_MIN]
    rest = [(n, s) for n, (_, s) in numbered if s["score"] < SHORTLIST_MIN]
    by_key = {job["key"]: job for job in jobs}

    def row(item: tuple[int, dict]) -> str:
        number, s = item
        job = by_key[s["key"]]
        role = _title(job)
        return (
            f"| {decisions.get(s['key'], '')} | {number} | {s['score']} | {role} | {_company(job)} "
            f"| {_cell(s.get('where'))} | {_cell(s.get('salary'))} | {_cell(s.get('why'))} | `{s['key']}` |"
        )

    header = (
        "| Decision | # | Score | Role | Company | Where | Salary | Why | Key |\n"
        "|---|---|---|---|---|---|---|---|---|"
    )
    lines = [
        "# Shortlist",
        "",
        f"Updated {today}. Mark the **Decision** column with `apply`, `maybe` or `skip`; it is kept when this file is rebuilt.",
        "",
        f"## Worth a look (score ≥ {SHORTLIST_MIN}): {len(top)}",
        "",
        header,
        *[row(item) for item in top],
        "",
        f"## Below the bar: {len(rest)}",
        "",
        header,
        *[row(item) for item in rest],
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    utf8_output()
    parser = argparse.ArgumentParser()
    profiles.add_argument(parser)
    build(profiles.load(parser.parse_args().profile))


def replay(rows: list[dict]) -> dict[str, str]:
    """The decision per job key after every recorded change; a later line overrides an earlier one."""
    decisions = {}
    for row in rows:
        if row.get("decision") in DECISIONS:
            decisions[row["key"]] = row["decision"]
        elif row.get("decision") == "clear":
            decisions.pop(row["key"], None)
    return decisions


def current_decisions(profile: profiles.Profile) -> dict[str, str]:
    """The person's decisions, from data/decisions.jsonl. Setup creates that file empty. On a profile made
    before it existed, the decisions in shortlist.md are carried over into it, once; after that shortlist.md is
    never read."""
    if profile.decisions.exists():
        return replay(read_jsonl(profile.decisions))
    shortlist = profile.shortlist
    found = read_decisions(shortlist.read_text(encoding="utf-8")) if shortlist.exists() else {}
    profile.decisions.parent.mkdir(parents=True, exist_ok=True)
    profile.decisions.touch()
    append_jsonl(profile.decisions, [{"key": k, "decision": d, "from": "shortlist.md"} for k, d in found.items()])
    return found


def build(profile: profiles.Profile, changes: dict[str, str | None] | None = None) -> None:
    """Rebuild shortlist.md and shortlist.html with the person's decisions. `changes` (a decision per job key;
    None clears it) come from pipeline.decide and are recorded first."""
    decisions = current_decisions(profile)
    today = date.today().isoformat()
    if changes:
        append_jsonl(profile.decisions, [{"key": key, "decision": decision or "clear", "date": today}
                                         for key, decision in changes.items()])
        decisions = replay(read_jsonl(profile.decisions))
    jobs, scores = read_jsonl(profile.jobs), latest_scores(read_jsonl(profile.scores))
    profile.shortlist.write_text(render(jobs, scores, decisions, today), encoding="utf-8")
    page = profile.shortlist.with_suffix(".html")
    page.write_text(dashboard.render(ranked(jobs, scores), decisions, today, profile.name, SHORTLIST_MIN), encoding="utf-8")
    print(f"Wrote {profile.shortlist} and {page}")


if __name__ == "__main__":
    main()
