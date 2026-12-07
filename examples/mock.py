"""Offline plumbing check; deliberately not a model and not meaningful scores."""

import json, sys

request = json.load(sys.stdin)
print(
    json.dumps(
        {
            "answer": "mock",
            "model": "offline-mock",
            "usage": {"input_tokens": len(request["prompt"].split()), "output_tokens": 1},
        }
    )
)
