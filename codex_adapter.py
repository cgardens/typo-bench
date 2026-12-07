"""Use the supported Codex CLI with an existing ChatGPT login."""

import json
import hashlib
import os
import subprocess
import tempfile
import time
from pathlib import Path

ADAPTER_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def subscription_environment():
    env = os.environ.copy()
    for key in ("OPENAI_API_KEY", "CODEX_API_KEY"):
        env.pop(key, None)
    return env


def check_login():
    result = subprocess.run(
        ["codex", "login", "status"],
        capture_output=True,
        text=True,
        timeout=15,
        env=subscription_environment(),
    )
    if result.returncode or "Logged in using ChatGPT" not in result.stdout + result.stderr:
        raise ValueError(
            "Run `codex login` with ChatGPT first; this adapter requires subscription authentication"
        )


def run_codex(prompt, model, effort, timeout, log_dir=None):
    start = time.perf_counter()
    try:
        with tempfile.TemporaryDirectory(prefix="typo-bench-") as directory:
            output = Path(directory) / "answer.txt"
            command = [
                "codex",
                "exec",
                "--ignore-user-config",
                "--ephemeral",
                "--skip-git-repo-check",
                "--sandbox",
                "read-only",
                "--model",
                model,
                "--cd",
                directory,
                "--json",
                "--output-last-message",
                str(output),
                "-c",
                'forced_login_method="chatgpt"',
                "-c",
                f'model_reasoning_effort="{effort}"',
                "-c",
                "project_doc_max_bytes=0",
                "-c",
                'web_search="disabled"',
                "-c",
                'approval_policy="never"',
            ]
            for feature in (
                "shell_tool",
                "apps",
                "plugins",
                "remote_plugin",
                "multi_agent",
                "browser_use",
                "computer_use",
                "view_image",
                "memory_tool",
                "hooks",
            ):
                command.extend(["--disable", feature])
            command.append("-")
            if log_dir is not None:
                log_dir = Path(log_dir)
                log_dir.mkdir(parents=True, exist_ok=False)
                portable_command = [str(arg).replace(directory, "RUN_TEMP") for arg in command]
                (log_dir / "command.json").write_text(json.dumps(portable_command, indent=2) + "\n")
                (log_dir / "prompt.txt").write_text(prompt)
            result = subprocess.run(
                command,
                input=prompt,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=subscription_environment(),
            )
            if log_dir is not None:
                (log_dir / "stdout.jsonl").write_text(result.stdout)
                (log_dir / "stderr.txt").write_text(result.stderr)
                (log_dir / "exit-code.txt").write_text(str(result.returncode))
            if result.returncode:
                raise ValueError(
                    f"Codex exited with status {result.returncode}; check model access and subscription limits"
                )
            events = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
            usage = None
            completed = any(event.get("type") == "turn.completed" for event in events)
            if not completed:
                raise ValueError("Codex returned no completed turn")
            for event in events:
                if event.get("type") == "turn.failed" or (
                    event.get("type") == "error" and not completed
                ):
                    detail = event.get("message") or event.get("error", {}).get("message")
                    raise ValueError(
                        "Codex reported a failed turn"
                        + (f": {detail[:1000]}" if isinstance(detail, str) else "")
                    )
                item = event.get("item", {})
                if item.get("type") in (
                    "command_execution",
                    "mcp_tool_call",
                    "web_search",
                    "file_change",
                    "collab_tool_call",
                ):
                    raise ValueError(
                        "Tool use detected; trial excluded to avoid contaminating the benchmark"
                    )
                if event.get("type") == "turn.completed":
                    usage = event.get("usage")
            if not output.exists():
                raise ValueError("Codex returned no final answer")
            return {
                "answer": output.read_text().strip(),
                "error": None,
                "latency_seconds": time.perf_counter() - start,
                "usage": usage,
            }
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        return {
            "answer": None,
            "error": str(exc) if isinstance(exc, ValueError) else type(exc).__name__,
            "latency_seconds": time.perf_counter() - start,
            "usage": None,
        }
