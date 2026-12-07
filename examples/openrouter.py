"""OpenRouter custom adapter: one request on stdin, one result on stdout."""

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openrouter_adapter import run_openrouter

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--model", required=True)
parser.add_argument("--provider", required=True, help="Pinned endpoint tag from OpenRouter catalog")
parser.add_argument("--effort", default="high")
parser.add_argument("--key-file", type=Path)
parser.add_argument("--timeout", type=float, default=110, help="Keep below the runner timeout")
args = parser.parse_args()
try:
    key = (
        args.key_file.expanduser().read_text().strip()
        if args.key_file
        else os.environ.get("OPENROUTER_API_KEY", "").strip()
    )
    if not key:
        raise ValueError("Provide --key-file or OPENROUTER_API_KEY")
    request = json.load(sys.stdin)
    with urllib.request.urlopen(
        "https://openrouter.ai/api/v1/models/" + args.model + "/endpoints", timeout=15
    ) as f:
        catalog = json.load(f)["data"]
    endpoint = next((e for e in catalog["endpoints"] if e["tag"] == args.provider), None)
    if endpoint is None:
        raise ValueError("Pinned provider tag not listed for this model")
    case = {
        "model": args.model,
        "provider_tag": args.provider,
        "provider_name": endpoint["provider_name"],
        "effort": args.effort,
        "accepted_response_models": [args.model, endpoint["name"].split(" | ")[-1]],
    }
    with tempfile.TemporaryDirectory(prefix="typo-api-") as tmp:
        result = run_openrouter(request["prompt"], case, key, args.timeout, Path(tmp) / "request")
    print(json.dumps(result))
except Exception as exc:
    # Do not expose request headers, key values, or arbitrary service exceptions.
    print(
        json.dumps(
            {
                "error": str(exc) if isinstance(exc, ValueError) else type(exc).__name__,
                "answer": None,
            }
        )
    )
