"""Read and write a profile's job files: data/jobs.jsonl (collected), data/scores.jsonl (scored) and
data/decisions.jsonl (the person's decisions)."""

from __future__ import annotations

import json
from pathlib import Path


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def latest_scores(rows: list[dict]) -> dict[str, dict]:
    """One score per job key; a later line overrides an earlier one (re-scoring appends)."""
    return {row["key"]: row for row in rows}
