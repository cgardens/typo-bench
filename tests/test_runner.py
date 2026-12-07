import contextlib
import io
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

import typo_bench as bench
from run_records import load_replay, fingerprint
from summarize import summarize_run

ROOT = Path(__file__).resolve().parents[1]


class RunnerTests(unittest.TestCase):
    def test_manifest_paths_are_portable_within_checkout(self):
        path = ROOT / "data/tasks.jsonl"
        with unittest.mock.patch("pathlib.Path.cwd", return_value=ROOT):
            self.assertEqual(bench.portable_path(path), "data/tasks.jsonl")
            outside = ROOT.parent / "external.jsonl"
            self.assertEqual(bench.portable_path(outside), str(outside))
            self.assertEqual(bench.portable_path("../external.jsonl"), "../external.jsonl")

    def test_generous_numeric_grading(self):
        for answer in ["**−9**", "The answer is -9.", "-9.0", "-9e0"]:
            self.assertTrue(bench.score_answer(answer, ["-9"]), answer)
        self.assertTrue(bench.score_answer("**1,403**.", ["1403"]))
        self.assertFalse(bench.score_answer("Intermediate -9; final answer -10", ["-9"]))
        self.assertFalse(bench.score_answer("**9**", ["9"], "exact"))

    def test_fixed_replay_integrity_and_overwrite_guard(self):
        for plan in ["one-edit", "three-edits"]:
            manifest, items, trials = load_replay(ROOT / "plans" / plan)
            self.assertEqual(len(items), 24)
            self.assertEqual(len(trials), 96)
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "run"
                args = ["--replay", str(ROOT / "plans" / plan), "--dry-run", "--out", str(out)]
                with contextlib.redirect_stdout(io.StringIO()):
                    bench.main(args)
                _, copied_items, copied_trials = load_replay(out)
                self.assertEqual(fingerprint(items), fingerprint(copied_items))
                self.assertEqual(fingerprint(trials), fingerprint(copied_trials))
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    bench.main(args)

    def test_corruption_preserves_numbers_and_suffix(self):
        item = {
            "id": "one",
            "prompt": "Start with 12. Add 23. Subtract 8.",
            "answers": ["27"],
            "suffix": " FINAL ANSWER",
        }
        rows = bench.make_trials([item], [0, 1], 1, 103, "mixed", 3)
        for row in rows:
            self.assertTrue(row["prompt"].endswith(item["suffix"]))
            for number in ["12", "23", "8"]:
                self.assertIn(number, row["prompt"])
        self.assertEqual(rows, bench.make_trials([item], [0, 1], 1, 103, "mixed", 3))

    def test_mock_pipeline_and_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "run"
            command = shlex.join([sys.executable, str(ROOT / "examples/mock.py")])
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "typo_bench.py"),
                    "--dataset",
                    str(ROOT / "data/tasks.jsonl"),
                    "--limit",
                    "2",
                    "--rates",
                    "0,1",
                    "--repeats",
                    "1",
                    "--command",
                    command,
                    "--model-label",
                    "offline-mock",
                    "--out",
                    str(out),
                ],
                check=True,
                capture_output=True,
                text=True,
                cwd=ROOT,
            )
            rows = [json.loads(s) for s in (out / "trials.jsonl").read_text().splitlines()]
            self.assertEqual(len(rows), 4)
            self.assertTrue(all(r["answer"] == "mock" and not r["correct"] for r in rows))
            self.assertTrue(
                all(
                    r["usage"]["output_tokens"] == 1 and r["reported_model"] == "offline-mock"
                    for r in rows
                )
            )
            self.assertEqual(summarize_run(out)[-1]["tokens_over_matched_clean"], 1)

    def test_failed_usage_is_counted_unknown_usage_is_not_zero(self):
        rows = [
            {
                "id": "one",
                "repeat": 0,
                "requested_rate": 0,
                "error": None,
                "correct": True,
                "usage": {"output_tokens": 10},
            },
            {
                "id": "one",
                "repeat": 0,
                "requested_rate": 1,
                "error": "cap",
                "correct": False,
                "provider_usage": {"completion_tokens": 100},
            },
            {
                "id": "two",
                "repeat": 0,
                "requested_rate": 0,
                "error": None,
                "correct": True,
                "usage": {"output_tokens": 10},
            },
            {"id": "two", "repeat": 0, "requested_rate": 1, "error": "timeout", "correct": False},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "trials.jsonl").write_text("\n".join(map(json.dumps, rows)))
            result = summarize_run(path)[-1]
            self.assertEqual(result["errors"], 2)
            self.assertEqual(result["usage_observations"], 1)
            self.assertEqual(result["tokens_over_matched_clean"], 10)

    def test_adapter_receives_no_reference_answer(self):
        trial = {
            "id": "one",
            "repeat": 0,
            "requested_rate": 0,
            "prompt": "hello",
            "answers": ["secret-reference"],
        }
        command = [
            sys.executable,
            "-c",
            'import json,sys; r=json.load(sys.stdin); assert set(r)=={"id","repeat","requested_rate","prompt"}; print(json.dumps({"answer":"0","usage":{"output_tokens":2}}))',
        ]
        result = bench.call_adapter(command, trial, 10)
        self.assertIsNone(result["error"])
        self.assertEqual(result["usage"]["output_tokens"], 2)


if __name__ == "__main__":
    unittest.main()
