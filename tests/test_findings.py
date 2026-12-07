"""Check public trial exports against frozen inputs and published aggregates, offline."""

import hashlib
import json
from pathlib import Path
import statistics
import unittest

from scripts.rescore_findings import rescore

ROOT = Path(__file__).resolve().parents[1]


class FindingsTests(unittest.TestCase):
    def test_exports_match_inputs_and_historical_measurements(self):
        index = json.loads((ROOT / "findings/raw/index.json").read_text())
        historical = json.loads((ROOT / "findings/results.json").read_text())["runs"]
        key = lambda r: (r["panel"], r["model"], r["effort"])
        aggregates = {key(r): r for r in historical}
        self.assertEqual({key(r) for r in index["runs"]}, set(aggregates))
        for run in index["runs"]:
            with self.subTest(run=key(run)):
                path = ROOT / "findings" / run["file"]
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), run["sha256"])
                rows = [json.loads(line) for line in path.read_text().splitlines()]
                plan = ROOT / "plans" / run["panel"]
                manifest = json.loads((plan / "manifest.json").read_text())
                self.assertEqual(run["request_plan_sha256"], manifest["request_plan_sha256"])
                self.assertEqual(
                    run["dataset_snapshot_sha256"], manifest["dataset_snapshot_sha256"]
                )
                trial_key = lambda r: (r["id"], r["repeat"], r["requested_rate"])
                prompts = {
                    trial_key(r): r["prompt"]
                    for r in map(json.loads, (plan / "requests.jsonl").read_text().splitlines())
                }
                self.assertEqual(len(rows), len(prompts))
                self.assertEqual(len({trial_key(r) for r in rows}), len(rows))
                for row in rows:
                    self.assertEqual(row["prompt"], prompts[trial_key(row)])
                for summary in aggregates[key(run)]["summary"]:
                    group = [row for row in rows if row["requested_rate"] == summary["rate"]]
                    returned = [row for row in group if row["error"] is None]
                    self.assertEqual(len(returned), summary["n"])
                    self.assertEqual(len(group) - len(returned), summary["errors"])
                    self.assertEqual(
                        sum(r["strict_correct"] for r in returned), summary["strict_correct"]
                    )
                    tokens = [
                        r["usage"]["output_tokens"]
                        for r in returned
                        if r.get("usage") and r["usage"].get("output_tokens") is not None
                    ]
                    self.assertAlmostEqual(statistics.mean(tokens), summary["mean_output_tokens"])

    def test_lenient_scores_reproduce_without_changing_historical_data(self):
        path = ROOT / "findings/results.json"
        before = path.read_bytes()
        computed = rescore()
        saved = json.loads((ROOT / "findings/lenient-scores.json").read_text())
        self.assertEqual(computed, saved)
        self.assertEqual(path.read_bytes(), before)
        qwen = next(
            r
            for r in computed["runs"]
            if r["model"] == "qwen/qwen4-35b-a3b" and r["panel"] == "one-edit"
        )
        self.assertEqual([s["lenient_correct"] for s in qwen["summary"]], [47, 33])


if __name__ == "__main__":
    unittest.main()
