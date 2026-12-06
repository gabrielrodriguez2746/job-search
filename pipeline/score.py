"""Save scores for collected jobs, checking each one first, then rebuild the shortlist.

Claude reads jobs with pipeline.review, scores them against the profile's criteria.md, and sends the scores
here instead of writing data/scores.jsonl by hand. Input on stdin, either one JSON object per line or a
JSON list:

    {"key": "04c190fb8550", "score": 85, "why": "...", "where": "Remote (Spain)", "salary": "unknown", "flags": []}

key, score (0-100) and why are required; where, salary and flags are optional. If any score has a problem,
nothing is saved and every problem is listed, so the batch can be fixed and sent again. Scoring a job a
second time replaces its earlier score.

Run: python -m pipeline.score [--profile NAME] [--no-shortlist] [scores.jsonl]   (default: stdin)
A file works the same in every shell; PowerShell has no < redirection.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from pipeline import profile as profiles
from pipeline import shortlist
from pipeline.console import utf8_output
from pipeline.store import append_jsonl, read_jsonl

REQUIRED = {"key", "score", "why"}
OPTIONAL = {"where", "salary", "flags"}


def parse(text: str) -> list:
    """A JSON list, or one JSON value per line."""
    text = text.strip()
    if not text:
        return []
    if text.startswith("["):
        return json.loads(text)
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as err:
                raise ValueError(f"line {number} is not valid JSON: {err.msg}") from err
    return rows


def check(rows: list, known_keys: set[str], today: str) -> tuple[list[dict], list[str]]:
    """Return the cleaned scores and a list of problems; save only when there are no problems."""
    clean, problems, seen = [], [], set()
    for number, row in enumerate(rows, 1):
        where = f"score {number}"
        if not isinstance(row, dict):
            problems.append(f"{where}: expected an object like {{\"key\": ..., \"score\": ..., \"why\": ...}}")
            continue
        key = row.get("key")
        if isinstance(key, str):
            where = f"score {number} ({key})"
        missing = REQUIRED - row.keys()
        unknown = row.keys() - REQUIRED - OPTIONAL
        if missing:
            problems.append(f"{where}: missing {', '.join(sorted(missing))}")
        if unknown:
            problems.append(f"{where}: unknown field {', '.join(sorted(unknown))} (allowed: "
                            f"{', '.join(sorted(REQUIRED | OPTIONAL))})")
        if "key" in row and key not in known_keys:
            problems.append(f"{where}: no collected job has this key")
        elif key in seen:
            problems.append(f"{where}: scored twice in this batch")
        seen.add(key)
        score = row.get("score")
        if "score" in row and (isinstance(score, bool) or not isinstance(score, int) or not 0 <= score <= 100):
            problems.append(f"{where}: score must be a whole number from 0 to 100, got {score!r}")
        if "why" in row and (not isinstance(row["why"], str) or not row["why"].strip()):
            problems.append(f"{where}: why must be a sentence saying why it fits or doesn't")
        for name in ("where", "salary"):
            if name in row and not isinstance(row[name], str):
                problems.append(f"{where}: {name} must be text")
        flags = row.get("flags", [])
        if not isinstance(flags, list) or not all(isinstance(f, str) and f.strip() for f in flags):
            problems.append(f"{where}: flags must be a list of short texts")
        if not problems:
            clean.append({
                "key": key, "score": score, "where": row.get("where", "").strip(),
                "salary": row.get("salary", "").strip(), "why": row["why"].strip(),
                "flags": [f.strip() for f in flags], "scored": today,
            })
    return ([] if problems else clean), problems


def main() -> None:
    utf8_output()
    sys.stdin.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    profiles.add_argument(parser)
    parser.add_argument("--no-shortlist", action="store_true", help="save only; don't rebuild shortlist.md")
    parser.add_argument("scores", nargs="?", type=Path, help="file with the scores (default: stdin)")
    args = parser.parse_args()
    profile = profiles.load(args.profile)

    try:
        rows = parse(args.scores.read_text(encoding="utf-8-sig") if args.scores else sys.stdin.read())
    except (ValueError, json.JSONDecodeError) as err:
        raise SystemExit(f"Nothing saved: {err}")
    if not rows:
        raise SystemExit("Nothing saved: no scores were given.")
    known = {job["key"] for job in read_jsonl(profile.jobs)}
    clean, problems = check(rows, known, date.today().isoformat())
    if problems:
        raise SystemExit("Nothing saved. Fix these and send the whole batch again:\n- " + "\n- ".join(problems))

    append_jsonl(profile.scores, clean)
    left = len(known - {s["key"] for s in read_jsonl(profile.scores)})
    print(f"Saved {len(clean)} score(s) for {profile.name}. {left} job(s) still unscored.")
    if not args.no_shortlist:
        shortlist.build(profile)


if __name__ == "__main__":
    main()
