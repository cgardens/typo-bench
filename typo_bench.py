"""Dependency-free, provider-neutral typo robustness benchmark."""

import argparse
import csv
import hashlib
import json
import math
import random
import re
import shlex
import subprocess
import sys
import time
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from run_records import fingerprint, jsonl, load_replay, request_plan


WORD = re.compile(r"\b[A-Za-z]{2,}\b")
OPERATIONS = ("delete", "insert", "substitute", "transpose")
DEFAULT_SUFFIX = "\n\nReply with only the answer, without explanation."


def stable_seed(*parts):
    value = json.dumps(parts, ensure_ascii=True).encode()
    return int.from_bytes(hashlib.sha256(value).digest()[:8], "big")


def edit_word(word, rng, operation):
    """Apply exactly one non-identity edit to an ASCII word."""
    if not word:
        return rng.choice("abcdefghijklmnopqrstuvwxyz"), "insert"
    if operation == "mixed":
        operation = rng.choice(OPERATIONS)
    if operation == "transpose":
        positions = [i for i in range(len(word) - 1) if word[i] != word[i + 1]]
        if positions:
            i = rng.choice(positions)
            return word[:i] + word[i + 1] + word[i] + word[i + 2 :], operation
        operation = "substitute"
    i = rng.randrange(len(word))
    if operation == "delete":
        return word[:i] + word[i + 1 :], operation
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if word[i].isupper() else "abcdefghijklmnopqrstuvwxyz"
    if operation == "insert":
        return word[:i] + rng.choice(alphabet) + word[i:], operation
    letter = rng.choice(alphabet.replace(word[i], ""))
    return word[:i] + letter + word[i + 1 :], "substitute"


def corrupt(prompt, rate, seed, operation="mixed", edits_per_word=1):
    if not 0 <= rate <= 1:
        raise ValueError("Typo rates must be between 0 and 1")
    if operation not in (*OPERATIONS, "mixed"):
        raise ValueError("Unknown typo operation")
    if edits_per_word < 1:
        raise ValueError("Edits per word must be positive")
    matches = list(WORD.finditer(prompt))
    rng = random.Random(seed)
    order = list(range(len(matches)))
    rng.shuffle(order)
    count = math.floor(rate * len(matches) + 0.5)
    # Generate every edit before selecting a severity, so higher rates preserve
    # all edits from lower rates for the same question and repetition.
    edits = {}
    for index in order:
        match = matches[index]
        # Multiple edits can cancel (two transpositions on a two-letter word
        # always do). Replace the final step with substitution in that case.
        replacement = match.group()
        chain = []
        for _ in range(edits_per_word):
            previous = replacement
            replacement, kind = edit_word(previous, rng, operation)
            chain.append({"before": previous, "after": replacement, "operation": kind})
        while replacement == match.group():
            replacement, kind = edit_word(previous, rng, "substitute")
            chain[-1] = {"before": previous, "after": replacement, "operation": kind}
        edits[index] = {
            "start": match.start(),
            "end": match.end(),
            "original": match.group(),
            "replacement": replacement,
            "operation": kind if edits_per_word == 1 else "multiple",
            "chain": chain,
        }
    selected = sorted((edits[i] for i in order[:count]), key=lambda e: e["start"])
    text = prompt
    for edit in reversed(selected):
        text = text[: edit["start"]] + edit["replacement"] + text[edit["end"] :]
    return {
        "text": text,
        "eligible_words": len(matches),
        "edited_words": count,
        "actual_rate": count / len(matches) if matches else 0.0,
        "edit_operations": count * edits_per_word,
        "edits_per_word": edits_per_word,
        "edits": selected,
    }


def load_dataset(path):
    items, seen = [], set()
    for line_number, line in enumerate(Path(path).read_text().splitlines(), 1):
        if not line.strip():
            continue
        item = json.loads(line)
        if not isinstance(item, dict):
            raise ValueError(f"Line {line_number}: expected an object")
        if not isinstance(item.get("id"), str) or not item["id"] or item["id"] in seen:
            raise ValueError(f"Line {line_number}: id must be a unique nonempty string")
        if not isinstance(item.get("prompt"), str) or not item["prompt"].strip():
            raise ValueError(f"Line {line_number}: prompt must be nonempty")
        answers = item.get("answers")
        if (
            not isinstance(answers, list)
            or not answers
            or not all(isinstance(answer, str) and answer.strip() for answer in answers)
        ):
            raise ValueError(f"Line {line_number}: answers must be nonempty strings")
        if "suffix" in item and not isinstance(item["suffix"], str):
            raise ValueError(f"Line {line_number}: suffix must be a string")
        seen.add(item["id"])
        items.append(item)
    if not items:
        raise ValueError("Dataset is empty")
    return items


def portable_path(path):
    """Avoid embedding the local checkout location in portable manifests."""
    try:
        return str(Path(path).resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path)


def normalize(answer):
    return " ".join(answer.strip().casefold().split())


def score_answer(answer, accepted, scorer="lenient"):
    answer = normalize(answer or "")
    if answer in accepted:
        return True
    if (
        scorer in ("terminal-period", "lenient")
        and answer.endswith(".")
        and answer[:-1] in accepted
    ):
        return True
    if scorer == "lenient":
        # Integer tasks: tolerate prose, Markdown, Unicode minus and thousands separators.
        text = answer.replace("−", "-").replace(",", "")
        numbers = re.findall(r"(?<!\w)[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", text.rstrip("."))
        if numbers:
            try:
                return any(float(numbers[-1]) == float(a) for a in accepted)
            except ValueError:
                return False
    return False


def make_trials(items, rates, repeats, seed, operation, edits_per_word=1):
    trials = []
    for item in items:
        for repeat in range(repeats):
            typo_seed = stable_seed(seed, item["id"], repeat)
            for rate in rates:
                variant = corrupt(item["prompt"], rate, typo_seed, operation, edits_per_word)
                trials.append(
                    {
                        "id": item["id"],
                        "repeat": repeat,
                        "requested_rate": rate,
                        "typo_seed": typo_seed,
                        **variant,
                        "prompt": variant["text"] + item.get("suffix", DEFAULT_SUFFIX),
                    }
                )
    random.Random(seed).shuffle(trials)
    return trials


def call_adapter(command, trial, timeout):
    # Reference answers never enter the model adapter's input.
    request = {key: trial[key] for key in ("id", "repeat", "requested_rate", "prompt")}
    start = time.perf_counter()
    try:
        result = subprocess.run(
            command,
            input=json.dumps(request),
            text=True,
            capture_output=True,
            timeout=timeout,
            check=True,
        )
        response = json.loads(result.stdout)
        if not isinstance(response, dict):
            raise ValueError("Adapter must output a JSON object")
        if response.get("error"):
            return {
                "answer": None,
                "error": str(response["error"]),
                "usage": response.get("usage"),
                "provider_usage": response.get("provider_usage"),
                "reported_cost_usd": response.get("reported_cost_usd"),
                "latency_seconds": time.perf_counter() - start,
            }
        if not isinstance(response.get("answer"), str):
            raise ValueError("Adapter must return a string answer")
        fields = (
            "usage",
            "provider_usage",
            "reported_provider",
            "reported_cost_usd",
            "generation_id",
        )
        return {
            **{k: response[k] for k in fields if k in response},
            "answer": response["answer"],
            "error": None,
            "reported_model": response.get("reported_model") or response.get("model"),
            "latency_seconds": time.perf_counter() - start,
        }
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        # Avoid copying adapter stderr, which might contain credentials.
        message = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        return {"answer": None, "error": message, "latency_seconds": time.perf_counter() - start}


def bootstrap_delta(pairs_by_id, seed, samples=2000):
    """Resample questions, retaining all repetitions within each question."""
    clusters = list(pairs_by_id.values())
    if len(clusters) < 2:
        return None
    rng = random.Random(seed)
    values = []
    for _ in range(samples):
        selected = [rng.choice(clusters) for _ in clusters]
        values.append(sum(sum(c) for c in selected) / sum(len(c) for c in selected))
    values.sort()
    return [values[int(0.025 * (samples - 1))], values[int(0.975 * (samples - 1))]]


def summarize(rows, seed):
    clean = {(r["id"], r["repeat"]): r for r in rows if r["requested_rate"] == 0}
    groups = defaultdict(list)
    for row in rows:
        groups[row["requested_rate"]].append(row)
    report = []
    for rate, group in sorted(groups.items()):
        valid = [r for r in group if r["error"] is None]
        pairs = [
            (clean[(r["id"], r["repeat"])], r)
            for r in valid
            if (r["id"], r["repeat"]) in clean and clean[(r["id"], r["repeat"])]["error"] is None
        ]
        deltas = defaultdict(list)
        for baseline, noisy in pairs:
            deltas[noisy["id"]].append(int(noisy["correct"]) - int(baseline["correct"]))
        clean_correct = [(a, b) for a, b in pairs if a["correct"]]
        report.append(
            {
                "requested_rate": rate,
                "actual_rate_mean": sum(r["actual_rate"] for r in group) / len(group),
                "attempted": len(group),
                "errors": len(group) - len(valid),
                "accuracy": sum(r["correct"] for r in valid) / len(valid) if valid else None,
                "paired_count": len(pairs),
                "paired_accuracy_delta": sum(sum(v) for v in deltas.values()) / len(pairs)
                if pairs
                else None,
                "paired_delta_95pct_ci": bootstrap_delta(deltas, stable_seed(seed, rate)),
                "clean_correct_count": len(clean_correct),
                "retention": sum(b["correct"] for _, b in clean_correct) / len(clean_correct)
                if clean_correct
                else None,
                "correct_to_wrong": sum(a["correct"] and not b["correct"] for a, b in pairs),
                "wrong_to_correct": sum(not a["correct"] and b["correct"] for a, b in pairs),
                "mean_adapter_latency_seconds": sum(r["latency_seconds"] for r in valid)
                / len(valid)
                if valid
                else None,
            }
        )
    return report


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("data/tasks.jsonl"))
    parser.add_argument("--rates", default="0,0.05,0.1,0.2,0.4")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--operation", choices=(*OPERATIONS, "mixed"), default="mixed")
    parser.add_argument("--edits-per-word", type=int, default=1)
    parser.add_argument("--command", help="Adapter executable and arguments (no shell expansion)")
    parser.add_argument("--codex-model", help="Use Codex with ChatGPT subscription authentication")
    parser.add_argument(
        "--claude-model", help="Use Claude Code with claude.ai subscription authentication"
    )
    parser.add_argument("--effort", choices=("low", "medium", "high", "default"), default="medium")
    parser.add_argument("--model-label", help="Record the model/version and decoding configuration")
    parser.add_argument(
        "--model-version", help="Optional user-declared snapshot ID; does not change model routing"
    )
    parser.add_argument(
        "--replay",
        type=Path,
        help="Replay exact prompts and scoring from an existing run directory",
    )
    parser.add_argument(
        "--capture-logs",
        action="store_true",
        help="Retain native CLI completion logs and portable command arguments",
    )
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument(
        "--min-interval", type=float, default=0, help="Minimum seconds between request starts"
    )
    parser.add_argument(
        "--workers", type=int, default=1, help="Concurrent independent model requests"
    )
    parser.add_argument(
        "--scorer", choices=("exact", "terminal-period", "lenient"), default="lenient"
    )
    parser.add_argument("--limit", type=int, help="Use the first N questions")
    parser.add_argument("--out", type=Path, required=True, help="New directory for this run")
    parser.add_argument(
        "--dry-run", action="store_true", help="Write planned requests without calling a model"
    )
    args = parser.parse_args(argv)
    replay_manifest = None
    try:
        if args.replay:
            immutable = {
                "--dataset",
                "--rates",
                "--repeats",
                "--seed",
                "--operation",
                "--edits-per-word",
                "--scorer",
                "--limit",
            }
            if any(arg.split("=")[0] in immutable for arg in argv):
                raise ValueError(
                    "--replay inherits the dataset, variants, seed and scorer; omit those overrides"
                )
            replay_manifest, items, trials = load_replay(args.replay)
            for key in ("repeats", "seed", "operation"):
                setattr(args, key, replay_manifest[key])
            args.edits_per_word = replay_manifest.get("edits_per_word", 1)
            args.scorer = replay_manifest["scorer"]
            if args.scorer == "casefold_whitespace_exact_match":
                args.scorer = "exact"
            if args.scorer not in ("exact", "terminal-period", "lenient"):
                raise ValueError("Replay uses an unsupported scorer")
            args.rates = ",".join(map(str, replay_manifest["rates"]))
            args.dataset = args.replay / "dataset.jsonl"
            if not any(arg.split("=")[0] == "--effort" for arg in argv):
                args.effort = replay_manifest.get("reasoning_effort") or args.effort
        rates = sorted(set([0.0, *(float(r) for r in args.rates.split(","))]))
        if any(not math.isfinite(r) or not 0 <= r <= 1 for r in rates):
            raise ValueError("Rates must be finite and between 0 and 1")
        if args.repeats < 1 or not math.isfinite(args.timeout) or args.timeout <= 0:
            raise ValueError("Repeats and timeout must be positive")
        if args.limit is not None and args.limit < 1:
            raise ValueError("Limit must be positive")
        if not math.isfinite(args.min_interval) or args.min_interval < 0:
            raise ValueError("Minimum interval must be finite and nonnegative")
        if args.workers < 1:
            raise ValueError("Workers must be positive")
        if args.edits_per_word < 1:
            raise ValueError("Edits per word must be positive")
        command = shlex.split(args.command or "")
        if sum(bool(x) for x in (args.codex_model, args.claude_model, command)) > 1:
            raise ValueError("Choose one of --codex-model, --claude-model, or --command")
        if args.capture_logs and not (args.codex_model or args.claude_model):
            raise ValueError("--capture-logs requires --codex-model or --claude-model")
        if args.codex_model and args.effort == "default":
            raise ValueError("Codex runs require an explicit effort level")
        if args.codex_model:
            args.model_label = f"{args.codex_model}; reasoning={args.effort}; harness=codex"
            if not args.dry_run:
                from codex_adapter import check_login

                check_login()
        if args.claude_model:
            args.model_label = f"{args.claude_model}; reasoning={args.effort}; harness=claude-code"
            if not args.dry_run:
                from claude_adapter import check_login as check_claude_login

                check_claude_login()
        if (
            not args.dry_run
            and not (args.codex_model or args.claude_model)
            and (not command or not args.model_label)
        ):
            raise ValueError("A live run requires --command and --model-label")
        if not args.replay:
            items = load_dataset(args.dataset)
            if args.limit:
                items = items[: args.limit]
            trials = make_trials(
                items, rates, args.repeats, args.seed, args.operation, args.edits_per_word
            )
        args.out.mkdir(parents=True, exist_ok=False)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    manifest = {
        "schema_version": 3,
        "model_label": args.model_label,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "dataset_sha256": hashlib.sha256(args.dataset.read_bytes()).hexdigest(),
        "dataset_path": portable_path(args.dataset),
        "rates": rates,
        "repeats": args.repeats,
        "seed": args.seed,
        "operation": args.operation,
        "edits_per_word": args.edits_per_word,
        "question_count": len(items),
        "trial_count": len(trials),
        "timeout_seconds": args.timeout,
        "dry_run": args.dry_run,
        "harness": "codex"
        if args.codex_model
        else "claude-code"
        if args.claude_model
        else "command",
        "model": args.codex_model or args.claude_model,
        "reasoning_effort": args.effort if (args.codex_model or args.claude_model) else None,
        "scorer": args.scorer,
        "workers": args.workers,
        "min_request_interval_seconds": args.min_interval,
        "corruption_scope": "prompt_only",
    }
    manifest.update(
        {
            "run_date": manifest["started_at"][:10],
            "run_date_timezone": "UTC",
            "date_precision": "exact_timestamp",
            "date_basis": "recorded_at_run_start",
            "dataset_snapshot_sha256": fingerprint(items),
            "request_plan_sha256": fingerprint(request_plan(trials)),
            "model_identity": {
                "requested": args.codex_model or args.claude_model or args.model_label,
                "declared_snapshot": args.model_version,
                "provider_reported_ids": [],
                "snapshot_status": "user_declared_unverified"
                if args.model_version
                else "not_resolved",
            },
            "python_version": sys.version.split()[0],
            "adapter_sha256": hashlib.sha256(
                Path(__file__).with_name("codex_adapter.py").read_bytes()
            ).hexdigest()
            if args.codex_model
            else None,
            "status": "prepared",
            "capture_logs": args.capture_logs,
        }
    )
    if replay_manifest:
        manifest["replay_of"] = {
            "request_plan_sha256": manifest["request_plan_sha256"],
            "source_model": replay_manifest.get("model_label"),
            "source_run_date": replay_manifest.get("run_date"),
        }
    if args.codex_model and not args.dry_run:
        from codex_adapter import ADAPTER_SHA256

        manifest["adapter_sha256"] = ADAPTER_SHA256
        manifest["codex_version"] = subprocess.run(
            ["codex", "--version"], capture_output=True, text=True, check=True, timeout=15
        ).stdout.strip()
    if args.claude_model:
        from claude_adapter import ADAPTER_SHA256 as CLAUDE_ADAPTER_SHA256

        manifest["adapter_sha256"] = CLAUDE_ADAPTER_SHA256
        manifest["authentication"] = "claude.ai subscription; API-key/routing overrides removed"
        manifest["reasoning_note"] = (
            "Requested CLI effort; not a normalized budget. default means no effort flag, for legacy Haiku 4.5."
        )
        if not args.dry_run:
            manifest["claude_version"] = subprocess.run(
                ["claude", "--version"], capture_output=True, text=True, check=True, timeout=15
            ).stdout.strip()
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (args.out / "dataset.jsonl").write_text(jsonl(items))
    # Save all requests before inference, so even interrupted runs are replayable.
    (args.out / "requests.jsonl").write_text(jsonl(request_plan(trials)))
    print(f"{len(items)} questions, {len(trials)} requests; output: {args.out}", flush=True)
    answers = {i["id"]: {normalize(a) for a in i["answers"]} for i in items}
    rows = []
    filename = "requests.jsonl" if args.dry_run else "trials.jsonl"

    pacing_lock = threading.Lock()
    last_start = [0.0]

    def evaluate(trial):
        if not args.dry_run:
            with pacing_lock:
                delay = args.min_interval - (time.monotonic() - last_start[0])
                if delay > 0:
                    time.sleep(delay)
                last_start[0] = time.monotonic()
        if not args.dry_run:
            trial["started_at"] = datetime.now(timezone.utc).isoformat()
            if args.codex_model or args.claude_model:
                from codex_adapter import run_codex
                from claude_adapter import run_claude

                options = {}
                if args.capture_logs:
                    trial["completion_log"] = "logs/" + str(
                        stable_seed(trial["id"], trial["repeat"], trial["requested_rate"])
                    )
                    options["log_dir"] = args.out / trial["completion_log"]
                adapter = run_codex if args.codex_model else run_claude
                trial.update(
                    adapter(
                        trial["prompt"],
                        args.codex_model or args.claude_model,
                        args.effort,
                        args.timeout,
                        **options,
                    )
                )
            else:
                trial.update(call_adapter(command, trial, args.timeout))
            trial["correct"] = (
                score_answer(trial["answer"], answers[trial["id"]], args.scorer)
                if trial["error"] is None
                else None
            )
            trial["strict_correct"] = (
                score_answer(trial["answer"], answers[trial["id"]], "exact")
                if trial["error"] is None
                else None
            )
            trial["completed_at"] = datetime.now(timezone.utc).isoformat()
        return trial

    with (
        (args.out / filename).open("w") as handle,
        ThreadPoolExecutor(max_workers=args.workers) as pool,
    ):
        for index, trial in enumerate(pool.map(evaluate, trials), 1):
            handle.write(json.dumps(trial) + "\n")
            handle.flush()
            rows.append(trial)
            if not args.dry_run:
                print(f"{index}/{len(trials)}: {'error' if trial['error'] else 'ok'}", flush=True)
    manifest["completed_at"] = datetime.now(timezone.utc).isoformat()
    manifest["status"] = (
        "dry_run"
        if args.dry_run
        else "completed_with_errors"
        if any(r["error"] for r in rows)
        else "completed"
    )
    manifest["model_identity"]["provider_reported_ids"] = sorted(
        {r["reported_model"] for r in rows if r.get("reported_model")}
    )
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    if not args.dry_run:
        report = summarize(rows, args.seed)
        (args.out / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
        with (args.out / "summary.csv").open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(report[0]))
            writer.writeheader()
            writer.writerows(report)
        if any(r["error"] for r in rows):
            print("Run completed with adapter errors; inspect trials.jsonl and error counts.")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
