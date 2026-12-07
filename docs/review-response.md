# Repository review: changes and decisions

Addressed the supplied pre-publication review without model calls. Frozen plans,
datasets, historical measured values, and corruption/replay behavior are unchanged.

| Finding | Resolution |
|---|---|
| H1 — private label | Removed the stale label. GitHub reports the repository is public; no visibility setting was changed. |
| H2 — misleading historical accuracy | Renamed `correct`/`accuracy` to `strict_correct`/`strict_accuracy`, including family entries. Related success-rate and paired-accuracy fields also get explicit strict names. Explained the historical terminal-period scorer and formatting penalties in the JSON scope and README. All numeric values are preserved. |
| M1 — anomalous Luna bar | Excluded medium-effort Luna runs from charts. Retained their data and anomaly flags, and updated chart footnotes, README, and article. This does not claim a specific API failure caused the anomaly. |
| M2 — low overhead can hide wrong answers | Added a Qwen correctness annotation to figure 4 and a short article counterexample. Used **47/48 → 33/48 with generous grading**, rather than the proposed strict 47/48 → 28/48. The original responses recover five formatting-only failures. Historical strict counts remain in the data and chart footnote. Figure 2 stays focused on tokens. |
| M3 — OpenRouter wording | Replaced “direct API” wording in the article and figure 3 with API access via OpenRouter. |
| M4 — trend strength | Described the Sol pattern as a rough trend from individual runs with overlapping uncertainty. Reported the reviewer's Haiku +83% versus +96% and Astra +13% versus +21% replays. |
| M4b — reproduction expectations | Added variation notes to the README results sections and article methods. Kept the distinction between fixed inputs and variable outputs. **Did not promise stable rankings or a universal ±10-point range:** two checks cannot establish either, and one observed difference is 13 points. Reviewer-supplied rerun figures are attributed, not presented as new locally verified runs. |
| M5 — formatting | Formatted Python with Ruff, added its configuration and optional development dependency. Checked AST equivalence for adapters and replay/corruption code. |
| L1 — draft wording | Changed the README link to “write-up.” |
| L2 — README length | Trimmed repeated cautions and explanations while retaining every existing command, flag, and JSON example. Added concise reproduction and raw-data instructions. |
| L3 — manifest paths | Paths inside the checkout are relative to the working directory. External paths retain their supplied form. Added a focused test. |
| L4 — Haiku default | Both family/reference chart footnotes explain that Haiku 4.5 ran without an effort flag. |
| L5 — CLI versions | Added reviewer-verified Codex 0.172.0 and Claude Code 2.1.337 alongside the original tested versions. |
| L6 — mock answer | Changed the dummy answer to `mock`, so plumbing checks cannot accidentally score correctly. |
| L7 — original responses | Added sanitized exports for all 36 summarized configurations: 3,456 trials, about 2.7 MB. Preserved prompts, answers, scores, and numeric usage. Omitted account/event logs, IDs, local paths, and error text. Index entries carry checksums and exact-plan fingerprints. |

The separate `findings/lenient-scores.json` can be regenerated with
`python3 scripts/rescore_findings.py`. It applies the existing generous numeric
scorer to saved responses; it does not rewrite original accuracy or token data.
`strict_correct` in historical exports means the old terminal-period score;
`exact_correct` preserves the old exact-only diagnostic. Fresh runner trials retain
their existing schema (`correct` uses the selected scorer; `strict_correct` is exact-only).

Validation: nine offline tests pass; both frozen plans replay in tests; the README
dry run and mock pipeline pass; all four regenerated PNGs were visually inspected.
Checks confirm byte-identical plans/data/aggregate CSV, unchanged historical numeric
values, unchanged README command blocks, and formatting-only adapter changes.
No model calls or new inference costs were incurred.
