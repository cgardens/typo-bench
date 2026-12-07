# Your LLM can read your typos. What does that cost?

Blog URL: https://blog.cgardens.dev/p/typo-bench

I type quickly. Sometimes badly. LLMs usually understand what I meant anyway.

Hand a person a paragraph full of typos and I'd expect them to slow down, reread, and eventually start guessing. They might also judge the person who wrote it a little harshly. I didn't run a human study, but that intuition prompted a question: when an LLM still gets the answer right, is it also paying a price to decipher the text?

For a model, one place to look for that price is token usage.

I built a small benchmark to find out. The interesting result wasn't simply that typos could produce wrong answers. It was how much extra work some models did while continuing to get the answers right.

## Same questions, increasingly damaged instructions

The benchmark uses 24 questions covering arithmetic, tracking variables, ordering lists, and filtering numbers. Each has a checkable answer. Every model receives the same saved prompts and typo variants.

Here's an actual excerpt:

> **Clean:** Start with 15. Perform these steps in order…
>
> **With typos:** Sart wcth 15. Perforb thee seps ni rorder…

Try reading the second line before looking back at the first. You may be able to reconstruct it, but that isn't the same as reading it fluently.

The first comparison puts one typo in every eligible word. A typo here means a missing, extra, replaced, or swapped letter. A separate stress test puts three typos in selected words, increasing the affected share from 0% to 40%, 80%, and 100%. Numbers and the final answer instruction stay intact.

Here are two full question texts from the harshest setting: three typos per word. Can you decipher what they're asking?

> tSrt wisth 15. Pefgozm thqee kstep itn rwdef, updatayng qtge nulmhber aftzre asch ftesp: uMttipy y 3. NA 4. kA 7. Muntigly vbby 5. eMltioly hbby 5. jda 3. Zat scb te fvnal numbprh?

**GPT-6.2 Astra and Claude Opus 5.5 both returned 1403, the correct answer.**

> Inidifll, A=7, B=11, C=2. Ezxute tiehs asgsnwents caijn nrdr, lawsa uig ucrwkent hqluyes. Pept C t A zuas B. Soe B  A niuls C. t B cn A su C. Lde C w A kimnuh B. Syl C tg B lvp A. Fta A tvo C sfpflus B. Sie B h A umixbnus C. Wfhl ss fh aibnl avaleg pouf A?

**GPT-6.2 Astra and Claude Opus 5.5 both returned 57, the correct answer.**

Both also included the unchanged instruction: “Reply with only the final integer, without explanation.” These are selected successful examples from the saved runs. I'll leave you to judge how easily you could read them.

These are deliberate stress tests, not estimates of how often people mistype. “40%” in the severe test means three typos in roughly four out of every ten eligible words—not a few stray keystrokes.

The main measurement is reported output tokens, including reasoning tokens, relative to each model's clean baseline. That's a measure of token efficiency, not a stopwatch for comprehension or a universal dollar-cost conversion. For correctness, I care whether the model reaches the right answer; extra explanation or bold formatting isn't the story.

## A correct answer can hide a token tax

DeepSeek V4.1 Flash is a particularly clear example. In the one-typo-per-word comparison, it answered **48 out of 48 requests correctly with clean prompts and 48 out of 48 with typos**.

But its average output grew from about **207 tokens to 753: 3.6 times as many**.

![DeepSeek produces the same correct answers while using 3.6 times the output tokens.](figures/01-token-tax.png)

If I'd measured only accuracy, I would have missed that change entirely.

The penalty wasn't consistent across models. In this same test, the increase was about 14% for GLM, 17% for Opus, 44% for Kimi, and 96% for Haiku 5.5. Handling messy input and handling it efficiently are different capabilities.

The reverse matters too: Qwen added only about 16% more tokens, but correct answers fell from 47/48 to 33/48 even with generous grading. Low overhead alone does not mean it understood the prompt.

## Some families absorb the tax better

Two patterns stood out. In these individual runs, Sol generations 6, 6.1, and 6.2 showed a rough downward trend: **33%, 26%, and 18%** extra tokens. Their uncertainty ranges overlap, so this is suggestive rather than a settled generational ranking. Absolute token counts also fell.

Within Claude 5.5, the progression was **Haiku 96%, Sonnet 48%, Opus 17%**.

![All tested OpenAI and Claude models, grouped by family and generation, with a shared scale.](figures/02-families.png)

Those are useful examples of newer generations and higher-capability tiers absorbing corruption more efficiently. They aren't universal rules. Sonnet 5.5 had more overhead than Sonnet 4.6, and Fable's increase was around 102%.

There wasn't a clean U.S.-versus-China pattern. The Chinese selection contained both low-overhead models and the largest outlier. Differences between individual models were more useful than a regional explanation.

## At the extreme, spending more can stop buying an answer

With three typos in every eligible word, some models kept generating reasoning until they reached the output cap, without producing a final answer.

That matters for accounting. Counting only requests that returned answers makes the experiment look more efficient than it was.

In the API stress test via OpenRouter, including reported usage from capped responses raised DeepSeek's maximum-corruption token multiplier from about **29× to 53×**, and Qwen's from about **12× to 36×**.

![Token growth under severe corruption across the four models accessed via OpenRouter, including known usage from capped responses.](figures/03-severity.png)

Those are extreme inputs. But the engineering lesson is straightforward: failed attempts can still consume substantial tokens. Extra work sometimes preserves the answer, sometimes produces a plainly wrong result, and sometimes produces no answer at all.

## What I'd measure next time

This doesn't establish whether an automatic spelling-correction step would pay for itself. That's a useful follow-up experiment.

But when evaluating a model for messy user input, I'd measure **tokens and failures alongside whether it understood the request**. A reassuring accuracy score can hide a substantial efficiency penalty.

Here's the one-typo-per-word comparison across all tested models. Luna 6 uses its high-effort run; its anomalous medium runs stay in the downloadable data, excluded from the charts:

![All model configurations with one-typo-per-word results, colored by company.](figures/04-all-models.png)

The [open-source harness](../README.md) includes the fixed cases and exact prompt plans, subscription and API connection examples, and the [aggregate findings](../findings/results.csv). You can add a model without regenerating the test inputs.

---

**Methods and context.** These are small synthetic experiments: 24 distinct questions, repeated twice in the one-typo-per-word comparison and once per condition in the severe comparison. OpenAI and Claude ran through coding-agent CLIs; the other four models used APIs via OpenRouter with high reasoning. System prompts, tokenizers, and effort labels differ. Luna 6 uses high effort; anomalous medium runs are flagged in the JSON/CSV. A reviewer replayed the same saved plan: Haiku 5.5 returned +83% overhead versus +96% originally, and Astra 6.2 +13% versus +21%. Both reproduced the direction; two reruns do not establish a general noise range. Ratios use matched prompts with reported usage; timeout usage may be missing. The severe API runs had a 16,384-token cap. Typo robustness already has a research literature, including [work on adversarial typographical errors](https://aclanthology.org/2024.emnlp-main.584/). This experiment is a practical, reproducible look at the token-efficiency side.
