"""Rescore saved responses generously, without model calls or changing historical results."""

import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from typo_bench import normalize, score_answer


def rescore(root=ROOT):
    index = json.loads((root / "findings/raw/index.json").read_text())
    runs = []
    for run in index["runs"]:
        path = root / "findings" / run["file"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != run["sha256"]:
            raise ValueError(f"Trial export checksum mismatch: {run['file']}")
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        items = [
            json.loads(line)
            for line in (root / "plans" / run["panel"] / "dataset.jsonl").read_text().splitlines()
        ]
        answers = {item["id"]: [normalize(a) for a in item["answers"]] for item in items}
        summary = []
        for rate in sorted({row["requested_rate"] for row in rows}):
            group = [row for row in rows if row["requested_rate"] == rate]
            returned = [row for row in group if row["error"] is None]
            summary.append(
                {
                    "rate": rate,
                    "requests": len(group),
                    "returned": len(returned),
                    "errors": len(group) - len(returned),
                    "lenient_correct": sum(
                        score_answer(row["answer"], answers[row["id"]], "lenient")
                        for row in returned
                    ),
                }
            )
        runs.append(
            {
                **{key: run[key] for key in ["panel", "model", "effort", "anomaly"]},
                "summary": summary,
            }
        )
    return {
        "scope": "Post-hoc generous rescoring of saved responses, not new model runs. Final numeric answer accepts prose, Markdown, Unicode minus and equivalent numeric forms. Errors remain separate. Original strict scores and all token measurements remain in results.json unchanged. This numeric heuristic is not a semantic judge.",
        "scorer_sha256": hashlib.sha256((root / "typo_bench.py").read_bytes()).hexdigest(),
        "runs": runs,
    }


if __name__ == "__main__":
    output = ROOT / "findings/lenient-scores.json"
    output.write_text(json.dumps(rescore(), indent=2) + "\n")
    print("Wrote", output)
