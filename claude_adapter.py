"""Isolated Claude Code requests using the stored claude.ai subscription login."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

ADAPTER_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def subscription_environment():
    env = os.environ.copy()
    for key in list(env):
        if (
            key.startswith("ANTHROPIC_")
            or key.startswith("CLAUDE_CODE_USE_")
            or key
            in (
                "CLAUDECODE",
                "CLAUDE_CODE_EFFORT_LEVEL",
                "MAX_THINKING_TOKENS",
                "CLAUDE_CODE_MAX_OUTPUT_TOKENS",
                "CLAUDE_CODE_SIMPLE",
                "CLAUDE_CODE_BARE",
                "CLAUDE_CODE_SYSTEM_PROMPT_PREFIX",
            )
        ):
            env.pop(key, None)
    return env


def check_login():
    result = subprocess.run(
        ["claude", "auth", "status"],
        env=subscription_environment(),
        capture_output=True,
        text=True,
        timeout=20,
    )
    data = json.loads(result.stdout)
    if result.returncode or not data.get("loggedIn") or data.get("authMethod") != "claude.ai":
        raise ValueError(
            "Claude Code must be logged in with a claude.ai subscription; API-key fallback is disabled"
        )
    return {key: data.get(key) for key in ("authMethod", "apiProvider", "subscriptionType")}


def matches_model(actual, requested):
    return actual == requested or (
        isinstance(actual, str)
        and re.fullmatch(re.escape(requested) + r"-\d{8}", actual) is not None
    )


def parse_result(events, model):
    init = next(
        (e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), None
    )
    if not init or not matches_model(init.get("model"), model):
        raise ValueError("Claude init model does not match requested model")
    if (
        init.get("tools")
        or init.get("mcp_servers")
        or init.get("apiKeySource") not in ("none", None)
    ):
        raise ValueError("Unexpected tools, MCP servers, or API-key authentication")
    messages = [e["message"] for e in events if e.get("type") == "assistant"]
    for message in messages:
        if not matches_model(message.get("model"), model):
            raise ValueError(
                "Provider-reported model differs from requested model; fallback excluded"
            )
        if any(b.get("type") == "tool_use" for b in message.get("content", [])):
            raise ValueError("Tool use detected; response excluded")
    results = [e for e in events if e.get("type") == "result"]
    if len(results) != 1:
        raise ValueError("Expected one final Claude result")
    result = results[0]
    if (
        result.get("is_error")
        or result.get("subtype") != "success"
        or result.get("terminal_reason") not in (None, "completed")
    ):
        raise ValueError(
            "Claude request failed: "
            + str(result.get("result") or result.get("errors") or result.get("subtype"))[:1000]
        )
    if (
        result.get("num_turns") != 1
        or result.get("permission_denials")
        or result.get("subagent_stats", {}).get("spawned", 0)
    ):
        raise ValueError("Unexpected multi-turn, permissions, or subagent activity")
    models = result.get("modelUsage", {})
    if not models or not any(matches_model(m, model) for m in models):
        raise ValueError("Usage does not identify the requested response model")
    text = "".join(
        b.get("text", "") for m in messages for b in m.get("content", []) if b.get("type") == "text"
    ).strip()
    answer = result.get("result", "").strip()
    if not answer or text != answer:
        raise ValueError("Final result does not match assistant text")
    raw = result.get("usage", {})
    if "output_tokens" not in raw:
        raise ValueError("Missing output-token usage")
    usage = {
        "input_tokens": raw.get("input_tokens", 0)
        + raw.get("cache_read_input_tokens", 0)
        + raw.get("cache_creation_input_tokens", 0),
        "cached_input_tokens": raw.get("cache_read_input_tokens", 0),
        "cache_write_input_tokens": raw.get("cache_creation_input_tokens", 0),
        "output_tokens": raw["output_tokens"],
    }
    thinking = raw.get("output_tokens_details", {}).get("thinking_tokens")
    if thinking is not None:
        usage["reasoning_output_tokens"] = thinking
    return {
        "answer": answer,
        "error": None,
        "usage": usage,
        "reported_model": messages[-1]["model"],
        "provider_usage": raw,
        "provider_model_usage": models,
        "auxiliary_usage_models": [m for m in models if not matches_model(m, model)],
        "usage_scope": "Final result usage for the responding turn; aggregate modelUsage may include auxiliary CLI calls",
        "cli_estimated_cost_usd": result.get("total_cost_usd"),
        "cost_note": "CLI list-price estimate; not proof of subscription billing",
        "reported_effort_active": init.get("per_turn_effort_active"),
        "rate_limit_events": [
            e.get("rate_limit_info") for e in events if e.get("type") == "rate_limit_event"
        ],
        "builtin_plugins": [p.get("name") for p in init.get("plugins", [])],
    }


def run_claude(prompt, model, effort, timeout, log_dir=None):
    start = time.perf_counter()
    try:
        with tempfile.TemporaryDirectory(prefix="typo-claude-") as cwd:
            command = [
                "claude",
                "-p",
                "--model",
                model,
                "--output-format",
                "stream-json",
                "--verbose",
                "--no-session-persistence",
                "--tools",
                "",
                "--disable-slash-commands",
                "--safe-mode",
                "--restricted",
                "--strict-mcp-config",
                "--mcp-config",
                '{"mcpServers":{}}',
                "--setting-sources",
                "",
                "--permission-mode",
                "dontAsk",
                "--settings",
                '{"fallbackModel":[]}',
            ]
            if effort != "default":
                command += ["--effort", effort]
            if log_dir is not None:
                log_dir = Path(log_dir)
                log_dir.mkdir(parents=True, exist_ok=False)
                (log_dir / "command.json").write_text(json.dumps(command, indent=2) + "\n")
                (log_dir / "prompt.txt").write_text(prompt)
            result = subprocess.run(
                command,
                input=prompt,
                cwd=cwd,
                env=subscription_environment(),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            # Remove per-machine temporary paths from portable logs; never save environment or auth status.
            stdout = result.stdout.replace(cwd, "RUN_TEMP").replace(
                os.path.realpath(cwd), "RUN_TEMP"
            )
            stderr = result.stderr.replace(cwd, "RUN_TEMP").replace(
                os.path.realpath(cwd), "RUN_TEMP"
            )
            if log_dir is not None:
                (log_dir / "stdout.jsonl").write_text(stdout)
                (log_dir / "stderr.txt").write_text(stderr)
                (log_dir / "exit-code.txt").write_text(str(result.returncode))
            events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
            response = parse_result(events, model)
            if result.returncode:
                raise ValueError(f"Claude process exited {result.returncode}")
            return {**response, "latency_seconds": time.perf_counter() - start}
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        if log_dir is not None and isinstance(exc, subprocess.TimeoutExpired):
            (Path(log_dir) / "timeout.json").write_text(
                json.dumps({"timeout_seconds": timeout}) + "\n"
            )
        return {
            "answer": None,
            "error": str(exc) if isinstance(exc, ValueError) else type(exc).__name__,
            "usage": None,
            "latency_seconds": time.perf_counter() - start,
        }
