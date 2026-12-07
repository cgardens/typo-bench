# typo-bench

**LLMs can read through your typos. How many extra tokens does that take?**

A dependency-free Python runner with fixed questions and exact replay plans.
Connect a Codex/ChatGPT or Claude Code subscription, an OpenRouter key, or your own
model adapter. Quick-start commands run offline.

Read the [blog post](https://blog.cgardens.dev/p/typo-bench), browse the
[article source](docs/article.md), or jump to [past findings](#past-findings).

## Quick start: no account, no model calls

Python 3.10+ is enough. Run commands from the repository root.

```sh
# Write the exact 96-request plan without inference.
python3 typo_bench.py --replay plans/one-edit --dry-run --out results/preview

# Exercise the full pipeline locally. These are mock answers, NOT benchmark results.
python3 typo_bench.py --dataset data/tasks.jsonl --limit 2 --rates 0,1 \
  --repeats 1 --command 'python3 examples/mock.py' --model-label offline-mock \
  --out results/mock
python3 summarize.py results/mock
```

Each run needs a new output directory. The 24 questions cover arithmetic, registers,
list ordering, and filtering. Reference answers never reach the model.

## Connect a subscription

Install the provider's CLI and sign in. Your account must support the selected model
and CLI; requests use its allowance or applicable usage credits.

### Codex / ChatGPT

```sh
codex login
codex login status
python3 typo_bench.py --replay plans/one-edit \
  --codex-model YOUR_AVAILABLE_MODEL --effort medium \
  --capture-logs --out results/codex-one-edit
```

Requires ChatGPT login. Removes API-key overrides, isolates each request, disables
tools, and never substitutes models. Tested on CLI 0.174.0; a reviewer also verified 0.172.0.

### Claude Code

```sh
claude auth login
claude auth status
python3 typo_bench.py --replay plans/one-edit \
  --claude-model YOUR_AVAILABLE_MODEL --effort medium \
  --capture-logs --out results/claude-one-edit
```

Requires `claude.ai` login. Removes API/routing overrides and disables tools,
user/project customization, and fallbacks. Tested on 2.1.332; a reviewer also verified
2.1.337. Use `--effort default` when a model cannot accept an effort flag.
Fable and some other models can spend separately billed credits in noninteractive mode.

## Connect OpenRouter

Keep your key **outside this repository**. The example also accepts the
`OPENROUTER_API_KEY` environment variable. Never put a literal key in the command.

Choose an exact model ID and provider endpoint tag. The adapter verifies both and
disables fallback routing. Replace the historical DeepSeek/Wafer choice below as needed.

```sh
python3 typo_bench.py --replay plans/one-edit --timeout 130 --min-interval 3.5 \
  --command 'python3 examples/openrouter.py --model deepseek/deepseek-v4.1-flash-1017 --provider wafer/us --effort high --key-file /path/outside/repo/key.txt' \
  --model-label 'DeepSeek V4.1 Flash 1017; high; Wafer; OpenRouter API' \
  --out results/openrouter-one-edit
```

Paid API usage: 16,384-token cap, 110-second worker deadline, 130-second overall
timeout (historical runs: 120 seconds). `--min-interval 3.5` keeps starts below
20/minute; adjust for your limits. No automatic retries. Saves responses, usage,
and reported costs; omits HTTP event logs.

## Plug in any other model

Use `--command 'python3 your_adapter.py' --model-label 'model + provider + settings'`.
Each request starts a process without shell expansion: JSON in via stdin, JSON out via stdout:

```json
{"id":"question-id","repeat":0,"requested_rate":1.0,"prompt":"The exact prompt to send"}
```

```json
{"answer":"42","model":"your-model-id","usage":{"input_tokens":100,"output_tokens":80,"reasoning_output_tokens":60}}
```

`output_tokens` includes reasoning when reported; never count it twice. Omit unknown
usage. Failures return `{"answer":null,"error":"timeout"}`. Optional: `provider_usage`,
`reported_cost_usd`. Keep diagnostics and credentials off stdout.
See [the offline example](examples/mock.py) and [OpenRouter adapter](examples/openrouter.py).

## Same cases, different models

| Plan | Conditions | Requests per model |
|---|---|---:|
| `plans/one-edit` | Clean and one typo in every eligible word; two repetitions | 96 |
| `plans/three-edits` | Three typos per selected word; 0%, 40%, 80%, 100% affected; one repetition | 96 |

Use the same `--replay` path for each model, or replay any completed run directory.
SHA-256 checks protect the exact inputs and ordering. The seed fixes the **inputs**,
not model outputs: [expect variation](#past-findings).

To create a new grid instead:

```sh
python3 typo_bench.py --dataset data/tasks.jsonl --rates 0,0.05,0.1,0.2 \
  --repeats 2 --seed 103 --dry-run --out results/my-plan
```

Replay `results/my-plan` on each model. Dataset JSONL requires `id`, `prompt`,
`answers` (strings); optional `suffix`, `family`. Typos insert, delete, replace, or
swap adjacent letters in words with at least two ASCII letters. Numbers and the
appended suffix stay intact. Three typos can severely damage short words.

## Read your results

```sh
python3 summarize.py results/codex-one-edit
```

Runs save inputs, manifests, responses, and summary JSON/CSV. Token summaries pair
clean/noisy requests and include known usage from failures. Missing usage is not
zero; request errors stay separate from wrong answers. **Exact replay does not mean
identical outputs**—compare your results with the [variation note below](#past-findings).

**Grading is generous by default.** The final-number scorer accepts prose, Markdown,
Unicode minus, and equivalent numeric forms. A correct intermediate number does not
override a wrong final answer. Review ambiguous prose manually. `strict_correct`
retains an exact-match diagnostic; `--scorer exact` and `--scorer terminal-period`
are available for new plans. Bundled plans use lenient grading with the original inputs.

## Past findings

These saved runs show a token penalty even when answers stayed correct. Compare
within configurations: harnesses, tokenizers, hosting, and reasoning settings differ.
Historical `strict_*` accuracy fields penalize bold text and explanations; they can
understate correctness. [Generous scores](findings/lenient-scores.json) are separate.

**Expect your numbers to differ.** A reviewer replayed the saved plan: Haiku 5.5
returned +83% overhead versus +96% originally; Astra 6.2 returned +13% versus +21%.
Both kept the same direction. These two checks do not establish a general noise
range or guarantee model rankings; model and CLI versions can also change.

![Same correct DeepSeek answers; 3.6 times the output tokens with typos.](docs/figures/01-token-tax.png)

### OpenAI and Claude families

OpenAI is blue; Anthropic orange. Luna 6 uses high effort; anomalous medium runs
are excluded from charts but retained as `anomaly: true`. Haiku 4.5 used no effort flag.

![OpenAI and Claude token overhead side by side.](docs/figures/02-families.png)

### Severe corruption and failed attempts

Three typos per selected word. Includes known usage from capped responses;
excludes unreported timeout usage. Low overhead alone does not imply useful answers.

![Reported token multipliers under severe corruption.](docs/figures/03-severity.png)

### Complete one-typo-per-word reference

Qwen’s annotation shows declining correctness despite low overhead, using generous
grading. The CSV also contains severe-prompt reasoning experiments.

![All one-typo-per-word configurations, colored by company.](docs/figures/04-all-models.png)

[Download aggregate CSV](findings/results.csv) · [Structured data and notes](findings/results.json)

The full investigation had 3,899 trials across 44 runs. This repo includes fixed
plans, aggregates, and [sanitized trial exports](findings/raw/index.json) for the
36 configurations summarized here (3,456 trials). Answers and usage are preserved;
account logs and identifiers are omitted. [Rescore them](scripts/rescore_findings.py)
offline with `python3 scripts/rescore_findings.py`; historical measurements stay unchanged.

## Development and plot regeneration

```sh
python3 -m unittest discover -s tests -v
# Optional plotting dependency only; running benchmarks needs no Python packages.
python3 -m venv .venv
.venv/bin/pip install '.[plots]'
.venv/bin/python scripts/plot_findings.py
```

Use examples and data from this checkout. Tests, rescoring, and plots make no model calls.
For code formatting: `pip install ".[dev]"` then `ruff format .`.
MIT licensed. Repository: [cgardens/typo-bench](https://github.com/cgardens/typo-bench).
