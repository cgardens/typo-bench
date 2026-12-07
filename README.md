# typo-bench

**LLMs can read through your typos. How many extra tokens does that take?**

A small, dependency-free Python runner with fixed, checkable questions and exact
replay plans. Connect your own Codex/ChatGPT subscription, Claude Code subscription,
OpenRouter key, or custom model adapter. No credentials or private account logs are
included. Nothing calls a model until you run a live command.

Read the [blog draft](docs/article.md) or jump to [past findings](#past-findings).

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

Each run requires a new output directory, so it cannot overwrite another result.
The fixed data contains 24 questions: six each for arithmetic, registers, list
ordering, and filtering. Answers stay in the scorer and are never sent to adapters.

## Connect a subscription

Install the relevant provider's CLI and sign in using its normal interactive login.
You need an account with access to that CLI and the model you choose. These requests
use your plan allowance; availability and additional billing depend on the provider
and account. A subscription login is not an API key.

### Codex / ChatGPT

```sh
codex login
codex login status
python3 typo_bench.py --replay plans/one-edit \
  --codex-model YOUR_AVAILABLE_MODEL --effort medium \
  --capture-logs --out results/codex-one-edit
```

The adapter requires ChatGPT authentication, removes API-key overrides, uses an
isolated temporary directory, and disables model tools. It does not choose another
model if yours is unavailable. The integration was exercised with Codex CLI 0.174.0;
CLI flags can change, so check compatibility before a long run.

### Claude Code

```sh
claude auth login
claude auth status
python3 typo_bench.py --replay plans/one-edit \
  --claude-model YOUR_AVAILABLE_MODEL --effort medium \
  --capture-logs --out results/claude-one-edit
```

The adapter requires a stored `claude.ai` login and removes inherited API-key and
routing overrides. It disables model tools, user/project customization, and model
fallbacks. Built-in or account-managed behavior may still apply. Tested with Claude
Code 2.1.332. Use `--effort default` for a model that does not accept an effort flag.
Some models, including Fable in the historical experiment, can use separately billed
credits in noninteractive mode: check your account before selecting them.

## Connect OpenRouter

Keep your key **outside this repository**. The example also accepts the
`OPENROUTER_API_KEY` environment variable. Never put a literal key in the command.

Choose an exact model ID and a provider endpoint tag from OpenRouter's model catalog.
The adapter verifies the responding model/provider and disables fallback routing.
This example matches the historical DeepSeek hosting choice; replace it with your own.

```sh
python3 typo_bench.py --replay plans/one-edit --timeout 130 --min-interval 3.5 \
  --command 'python3 examples/openrouter.py --model deepseek/deepseek-v4.1-flash-1017 --provider wafer/us --effort high --key-file /path/outside/repo/key.txt' \
  --model-label 'DeepSeek V4.1 Flash 1017; high; Wafer; OpenRouter API' \
  --out results/openrouter-one-edit
```

This is paid API usage. The example caps completions at 16,384 tokens and uses a
110-second HTTP-worker deadline. The outer 130-second timeout includes catalog
lookup and process startup. `--min-interval 3.5` spaces request starts to stay below
20 requests/minute; your limits may differ. The runner never automatically retries.
The small example adapter retains normalized results, usage, and reported cost,
not full HTTP event logs. Historical API runs used a 120-second deadline; this
example's transport envelope is intentionally documented rather than claimed identical.

## Plug in any other model

Use `--command 'python3 your_adapter.py' --model-label 'model + provider + settings'`.
The runner starts one process per request, without shell expansion. Your adapter
reads one JSON object from stdin and prints exactly one JSON object to stdout:

```json
{"id":"question-id","repeat":0,"requested_rate":1.0,"prompt":"The exact prompt to send"}
```

```json
{"answer":"42","model":"your-model-id","usage":{"input_tokens":100,"output_tokens":80,"reasoning_output_tokens":60}}
```

`output_tokens` should include reasoning if your provider includes it; do not add
reasoning twice. Omit unavailable usage fields instead of reporting zero. On failure,
return `{"answer":null,"error":"timeout"}`. Optional fields include `provider_usage`
and `reported_cost_usd`. Do not print credentials or diagnostic text to stdout.
See [the offline example](examples/mock.py) and [OpenRouter adapter](examples/openrouter.py).

## Same cases, different models

The plans are inputs only, not historical model responses:

| Plan | Conditions | Requests per model |
|---|---|---:|
| `plans/one-edit` | Clean and one typo in every eligible word; two repetitions | 96 |
| `plans/three-edits` | Three typos per selected word; 0%, 40%, 80%, 100% affected; one repetition | 96 |

Use the same `--replay` path for each model. Replay verifies SHA-256 fingerprints
and preserves order, typo variants, question IDs, and corruption seeds. You can also
replay any completed run directory later. The seed fixes the **inputs**, not model outputs.

To create a new grid instead:

```sh
python3 typo_bench.py --dataset data/tasks.jsonl --rates 0,0.05,0.1,0.2 \
  --repeats 2 --seed 103 --dry-run --out results/my-plan
```

Replay `results/my-plan` on each model. Custom datasets use one JSON object per line
with `id`, `prompt`, `answers` (a list of strings), and optional `suffix` and `family`.
Only the prompt is corrupted. Numbers and the appended suffix remain intact.
Words with at least two ASCII letters are eligible. Typos are generated by letter insertion, deletion,
substitution, or adjacent transposition; three typos can severely damage a short word.

## Read your results

```sh
python3 summarize.py results/codex-one-edit
```

Every run saves the request plan, dataset snapshot, manifest, trial responses, and
summary JSON/CSV. The token summary uses matched clean/noisy requests with reported
usage and includes known usage from failed attempts when available. Unknown timeout
usage is not zero. Errors remain separate from incorrect answers.

**Grading is generous by default.** The runner extracts the final number, accepting
explanation, Markdown, Unicode minus, thousands separators, and equivalent numeric
forms. It does not count an intermediate correct number followed by a wrong final
number as correct. This suits the bundled integer tasks; it is not a semantic judge
for arbitrary prose. Review ambiguous cases. `strict_correct` remains available for
inspection. Choose `--scorer exact` or `--scorer terminal-period` when generating a
new plan if you need those rules. Frozen plans in this repo use lenient grading;
the input fingerprints match the original experiment, but historical strict scores
are not silently rewritten. Changing grading does not change token measurements.

## Past findings

These figures use saved aggregate measurements, not new model calls. The experiment
found a token penalty even when answers stayed correct. Compare changes within each
configuration: CLI harnesses, tokenizers, hosting, and reasoning labels differ.

![Same correct DeepSeek answers; 3.6 times the output tokens with typos.](docs/figures/01-token-tax.png)

### OpenAI and Claude families

Blue is OpenAI; orange is Anthropic. Shared scale, family/generation ordering.
Luna 6 uses its high-effort follow-up here; its anomalous medium condition is shown
in the complete reference figure below. Haiku 4.5 uses its legacy default.

![OpenAI and Claude token overhead side by side.](docs/figures/02-families.png)

### Severe corruption and failed attempts

This panel is deliberately extreme: three typos in every selected word. The API
curves include known usage from capped responses; unreported timeout usage is absent.
A low token penalty alone does not imply useful answers.

![Reported token multipliers under severe corruption.](docs/figures/03-severity.png)

### Complete one-typo-per-word reference

Every model with one-typo-per-word data is represented, including the anomalous Luna medium
configuration. The separate high/low effort experiments on severe prompts are in the
CSV, not mixed into this one-typo-per-word figure.

![All one-typo-per-word configurations, colored by company.](docs/figures/04-all-models.png)

[Download aggregate CSV](findings/results.csv) · [Structured data and notes](findings/results.json)

The original investigation had 3,899 trials across 44 runs, including pilots and
diagnostics-related experiments. This compact repository includes the two reusable
validation input plans and aggregate findings, **not** that entire raw-log archive.
Historical accuracy fields keep their original definitions; use the blog's token
figures and inspect definitions before comparing those fields. No key, personal
account identifier, or original machine path is required to run this repository.

## Development and plot regeneration

```sh
python3 -m unittest discover -s tests -v
# Optional plotting dependency only; running benchmarks needs no Python packages.
python3 -m venv .venv
.venv/bin/pip install '.[plots]'
.venv/bin/python scripts/plot_findings.py
```

The public package installs the runner; examples and bundled data are used from this
checkout. No model requests occur during tests, installation, summarization, or plots.
MIT licensed. Repository: [cgardens/typo-bench](https://github.com/cgardens/typo-bench) (currently private).
