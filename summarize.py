"""Summarize saved runs without making model calls."""

import argparse, json, statistics
from pathlib import Path


def summarize_run(directory):
    rows = [json.loads(s) for s in (directory / "trials.jsonl").read_text().splitlines()]
    clean = {(r["id"], r["repeat"]): r for r in rows if r["requested_rate"] == 0}

    def tokens(r):
        usage = r.get("usage") or {}
        raw = r.get("provider_usage") or {}
        return usage.get("output_tokens", raw.get("completion_tokens", raw.get("output_tokens")))

    out = []
    for rate in sorted({r["requested_rate"] for r in rows}):
        group = [r for r in rows if r["requested_rate"] == rate]
        valid = [r for r in group if r["error"] is None]
        counts = [tokens(r) for r in group if tokens(r) is not None]
        pairs = [
            (tokens(clean[(r["id"], r["repeat"])]), tokens(r))
            for r in group
            if tokens(r) is not None and tokens(clean[(r["id"], r["repeat"])]) is not None
        ]
        base = sum(a for a, b in pairs)
        out.append(
            {
                "words_edited": rate,
                "requests": len(group),
                "errors": len(group) - len(valid),
                "correct_lenient": sum(bool(r["correct"]) for r in valid),
                "returned": len(valid),
                "mean_reported_output_tokens": statistics.mean(counts) if counts else None,
                "usage_observations": len(counts),
                "tokens_over_matched_clean": sum(b for a, b in pairs) / base if base else None,
            }
        )
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    a = p.parse_args()
    print(json.dumps(summarize_run(a.directory), indent=2))
