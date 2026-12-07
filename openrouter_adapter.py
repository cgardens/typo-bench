"""Single-turn OpenRouter API adapter; credentials are never logged."""

import hashlib
import json
from pathlib import Path
import time
import subprocess
import sys
import urllib.error
import urllib.request

ADAPTER_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
API = "https://openrouter.ai/api/v1/chat/completions"


def payload(prompt, case):
    return {
        "model": case["model"],
        "messages": [{"role": "user", "content": prompt}],
        "provider": {
            "only": [case["provider_tag"]],
            "order": [case["provider_tag"]],
            "allow_fallbacks": False,
            "require_parameters": True,
        },
        "reasoning": {"effort": case["effort"], "exclude": False},
        "max_tokens": 16384,
        "stream": False,
    }


def parse_result(data, case):
    if data.get("error"):
        raise ValueError("API error: " + str(data["error"].get("code", "unknown")))
    if data.get("model") not in case["accepted_response_models"]:
        raise ValueError("Unexpected response model")
    if data.get("provider") != case["provider_name"]:
        raise ValueError("Unexpected response provider")
    choices = data.get("choices", [])
    if len(choices) != 1:
        raise ValueError("Expected exactly one response choice")
    choice = choices[0]
    message = choice.get("message", {})
    if choice.get("finish_reason") != "stop":
        raise ValueError("Incomplete response: " + str(choice.get("finish_reason")))
    if message.get("tool_calls") or message.get("refusal"):
        raise ValueError("Tool call or refusal")
    answer = message.get("content")
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("Missing final answer")
    raw = data.get("usage", {})
    if not all(
        isinstance(raw.get(k), int) and raw[k] >= 0 for k in ("prompt_tokens", "completion_tokens")
    ):
        raise ValueError("Missing token usage")
    usage = {"input_tokens": raw["prompt_tokens"], "output_tokens": raw["completion_tokens"]}
    reasoning = (raw.get("completion_tokens_details") or {}).get("reasoning_tokens")
    if reasoning is not None:
        usage["reasoning_output_tokens"] = reasoning
    cached = (raw.get("prompt_tokens_details") or {}).get("cached_tokens")
    if cached is not None:
        usage["cached_input_tokens"] = cached
    return {
        "answer": answer.strip(),
        "error": None,
        "usage": usage,
        "provider_usage": raw,
        "reported_model": data["model"],
        "reported_provider": data["provider"],
        "generation_id": data.get("id"),
        "reported_cost_usd": raw.get("cost"),
        "finish_reason": choice["finish_reason"],
    }


def run_openrouter(prompt, case, key, timeout, log_dir):
    started = time.perf_counter()
    log = Path(log_dir)
    log.mkdir(parents=True, exist_ok=False)
    body = payload(prompt, case)
    (log / "request.json").write_text(json.dumps(body, indent=2) + "\n")
    (log / "prompt.txt").write_text(prompt)
    response = None
    try:
        process = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--request"],
            input=json.dumps({"key": key, "body": body, "timeout": timeout}),
            text=True,
            capture_output=True,
            timeout=timeout,
        )
        if process.returncode:
            raise ValueError("HTTP worker failed")
        packet = json.loads(process.stdout)
        raw = packet.get("body", "").replace(key, "REDACTED")
        if packet.get("error"):
            (log / "http-error.json").write_text(
                json.dumps(
                    {"status": packet.get("status"), "body": raw, "error": packet["error"]},
                    indent=2,
                )
                + "\n"
            )
            raise ValueError(packet["error"])
        (log / "response.json").write_text(raw)
        response = json.loads(raw)
        result = parse_result(response, case)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        result = {
            "answer": None,
            "error": str(exc) if isinstance(exc, ValueError) else type(exc).__name__,
            "usage": None,
        }
    if result["error"] and isinstance(response, dict):
        result.update(
            provider_usage=response.get("usage"),
            reported_cost_usd=(response.get("usage") or {}).get("cost"),
            generation_id=response.get("id"),
        )
    result["latency_seconds"] = time.perf_counter() - started
    (log / "outcome.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def http_worker():
    data = json.load(sys.stdin)
    try:
        request = urllib.request.Request(
            API,
            data=json.dumps(data["body"]).encode(),
            headers={"Authorization": "Bearer " + data["key"], "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=data["timeout"]) as handle:
            packet = {"body": handle.read().decode()}
    except urllib.error.HTTPError as exc:
        packet = {
            "error": "HTTP " + str(exc.code),
            "status": exc.code,
            "body": exc.read().decode(errors="replace"),
        }
    except Exception as exc:
        packet = {"error": type(exc).__name__}
    print(json.dumps(packet).replace(data["key"], "REDACTED"))


if __name__ == "__main__" and sys.argv[1:] == ["--request"]:
    http_worker()
