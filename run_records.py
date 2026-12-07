"""Portable prompt plans and provenance helpers (never includes credentials)."""

import hashlib
import json
from pathlib import Path


REQUEST_FIELDS = (
    "id",
    "repeat",
    "requested_rate",
    "typo_seed",
    "text",
    "prompt",
    "eligible_words",
    "edited_words",
    "actual_rate",
    "edits",
    "edit_operations",
    "edits_per_word",
)


def jsonl(records):
    return "".join(json.dumps(r, sort_keys=True, ensure_ascii=True) + "\n" for r in records)


def fingerprint(records):
    return hashlib.sha256(jsonl(records).encode()).hexdigest()


def request_plan(rows):
    return [{key: row[key] for key in REQUEST_FIELDS if key in row} for row in rows]


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def load_replay(directory):
    from typo_bench import load_dataset

    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text())
    items = load_dataset(directory / "dataset.jsonl")
    source = directory / "requests.jsonl"
    if not source.exists():
        source = directory / "trials.jsonl"
    trials = request_plan(read_jsonl(source))
    if len(trials) != manifest["trial_count"] or not trials:
        raise ValueError("Replay requires a complete saved request plan")
    ids = {i["id"] for i in items}
    keys = [(r["id"], r["repeat"], r["requested_rate"]) for r in trials]
    if len(set(keys)) != len(keys) or any(r["id"] not in ids for r in trials):
        raise ValueError("Replay contains duplicate trials or unknown question IDs")
    for row in trials:
        if not isinstance(row.get("prompt"), str) or not row["prompt"].strip():
            raise ValueError("Replay contains an invalid prompt")
    for key, records in (("request_plan_sha256", trials), ("dataset_snapshot_sha256", items)):
        if manifest.get(key) and manifest[key] != fingerprint(records):
            raise ValueError(f"Replay integrity check failed: {key}")
    return manifest, items, trials
