"""Rebuild publication figures from aggregate data; no inference or credentials."""

import json
from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

ROOT = Path(__file__).resolve().parents[1]
RUNS = json.loads((ROOT / "findings/results.json").read_text())["runs"]
LENIENT = json.loads((ROOT / "findings/lenient-scores.json").read_text())["runs"]
COLORS = {
    "OpenAI": "#2875bb",
    "Anthropic": "#e47e29",
    "DeepSeek": "#8055ae",
    "Alibaba / Qwen": "#168e89",
    "Moonshot / Kimi": "#c44d84",
    "Z.ai / GLM": "#548b37",
}
plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 11,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "axes.edgecolor": "#c4cbd3",
        "text.color": "#18202a",
        "axes.labelcolor": "#344254",
        "xtick.color": "#536172",
        "ytick.color": "#344254",
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
    }
)
OUT = ROOT / "docs/figures"
OUT.mkdir(exist_ok=True)


def name(r):
    label = (
        r["label"]
        .replace("gpt-", "GPT-")
        .replace("-sol", " Sol")
        .replace("-luna", " Luna")
        .replace("-terra", " Terra")
        .replace("-astra", " Astra")
        .replace(" · legacy default", "")
    )
    if r["effort"] != "medium":
        label += " (" + r["effort"] + ")"
    if r["anomaly"]:
        label += " *"
    return label


def row(model, panel="one-edit", effort=None):
    return next(
        r
        for r in RUNS
        if r["model"] == model and r["panel"] == panel and (effort is None or r["effort"] == effort)
    )


def save(fig, file):
    fig.savefig(OUT / file, dpi=180, bbox_inches="tight")
    plt.close(fig)


def bar_rows(ax, rs, limit, annotate_qwen=False):
    vals = [(r["summary"][-1]["paired_output_token_ratio"] - 1) * 100 for r in rs]
    for i, (r, v) in enumerate(zip(rs, vals)):
        ax.barh(
            i,
            v,
            color=COLORS[r["company"]],
            alpha=0.45 if r["anomaly"] else 0.9,
            height=0.62,
            hatch="//" if r["anomaly"] else None,
        )
        label = f"+{v:.0f}%"
        if annotate_qwen and r["model"] == "qwen/qwen4-35b-a3b":
            scores = next(
                x["summary"]
                for x in LENIENT
                if x["model"] == r["model"]
                and x["panel"] == r["panel"]
                and x["effort"] == r["effort"]
            )
            clean, noisy = scores
            label += f"  ({clean['lenient_correct']}/{clean['requests']} → {noisy['lenient_correct']}/{noisy['requests']} correct*)"
        ax.text(v + limit * 0.014, i, label, va="center", fontsize=10)
    ax.set_yticks(range(len(rs)), [name(r) for r in rs])
    ax.invert_yaxis()
    ax.set_xlim(0, limit)
    ax.xaxis.set_major_formatter(PercentFormatter(100))
    ax.grid(axis="x", alpha=0.15)
    ax.set_axisbelow(True)
    ax.tick_params(axis="y", length=0)


r = row("deepseek/deepseek-v4.1-flash-1017")
a, b = r["summary"]
fig, ax = plt.subplots(figsize=(8, 3.7))
vals = [a["mean_output_tokens"], b["mean_output_tokens"]]
ax.barh(
    ["Clean prompt", "One typo per eligible word"],
    vals,
    color=["#aab7c7", COLORS["DeepSeek"]],
    height=0.55,
)
for i, v in enumerate(vals):
    ax.text(v + 12, i, f"{v:.0f} tokens", va="center")
ax.invert_yaxis()
ax.set_xlim(0, 900)
ax.set_xlabel("Mean reported output tokens, including reasoning")
ax.set_title("Same correct answers. 3.6× the output tokens.", loc="left", weight="bold", pad=18)
fig.text(
    0.02,
    -0.15,
    "DeepSeek V4.1 Flash 1017 · high reasoning · OpenRouter / Wafer\n48/48 correct in both conditions. 24 questions, two repetitions.",
    fontsize=10,
    color="#536172",
)
save(fig, "01-token-tax.png")

openai = [row(m) for m in ["gpt-6-sol", "gpt-6.1-sol", "gpt-6.2-sol", "gpt-5.6-luna"]] + [
    row("gpt-6-luna", effort="high"),
    row("gpt-6.1-terra"),
    row("gpt-6.2-astra"),
]
claude = [
    row(m)
    for m in [
        "claude-haiku-4-5-20251001",
        "claude-haiku-5-5",
        "claude-sonnet-4-6",
        "claude-sonnet-5-5",
        "claude-opus-5-5",
        "claude-fable-5-2",
    ]
]
fig, axes = plt.subplots(1, 2, figsize=(14, 6.5))
for ax, rs, title, color in zip(
    axes,
    [openai, claude],
    ["OpenAI · Codex", "Anthropic · Claude Code"],
    [COLORS["OpenAI"], COLORS["Anthropic"]],
):
    bar_rows(ax, rs, 120)
    ax.set_title(title, color=color, loc="left", weight="bold")
    ax.set_xlabel("Extra output tokens versus matched clean prompts")
fig.suptitle(
    "The typo tax varies across families and generations", weight="bold", fontsize=17, y=0.98
)
fig.subplots_adjust(left=0.16, right=0.97, bottom=0.23, top=0.84, wspace=0.70)
fig.text(
    0.015,
    0.02,
    "One typo in every eligible word · identical saved questions · medium reasoning unless labeled\nLuna 6: high effort. Medium runs excluded from charts; retained in JSON/CSV with anomaly: true.\nHaiku 4.5 ran without an effort flag (legacy default). Product tiers are not parameter-size measurements.",
    fontsize=10,
    color="#536172",
)
save(fig, "02-families.png")

fig, ax = plt.subplots(figsize=(10, 5.3))
for r in RUNS:
    if r["panel"] != "three-edits" or r["harness"] != "OpenRouter API":
        continue
    ss = r["summary"]
    ax.plot(
        [s["rate"] * 100 for s in ss],
        [s["paired_all_reported_output_token_ratio"] for s in ss],
        marker="o",
        lw=2.4,
        color=COLORS[r["company"]],
        label=name(r),
    )
ax.set_yscale("log", base=2)
ax.set_yticks([1, 2, 4, 8, 16, 32, 64], [f"{n}×" for n in [1, 2, 4, 8, 16, 32, 64]])
ax.set_xticks([0, 40, 80, 100])
ax.set_xlabel("Words with three typos (% of eligible words)")
ax.set_ylabel("Reported output tokens / matched clean")
ax.grid(alpha=0.18)
ax.legend(frameon=False, loc="upper left", fontsize=10)
ax.set_title(
    "Heavy corruption can turn the tax into a multiplier", loc="left", weight="bold", pad=15
)
fig.text(
    0.02,
    -0.07,
    "API runs via OpenRouter · high reasoning · 24 requests per point · 16,384-token cap\nIncludes known usage from capped responses. Unreported timeout usage is excluded.",
    fontsize=10,
    color="#536172",
)
save(fig, "03-severity.png")

rs = (
    openai
    + claude
    + [r for r in RUNS if r["panel"] == "one-edit" and r["harness"] == "OpenRouter API"]
)
fig, ax = plt.subplots(figsize=(12, 10))
bar_rows(ax, rs, 350, annotate_qwen=True)
ax.set_xlabel("Extra output tokens versus matched clean prompts")
ax.set_title("Every model: one typo per eligible word", loc="left", weight="bold", pad=20)
from matplotlib.patches import Patch

ax.legend(
    handles=[Patch(color=c, label=l) for l, c in COLORS.items()],
    frameon=False,
    ncol=2,
    loc="upper right",
    fontsize=9,
)
fig.text(
    0.01,
    0.01,
    "* Qwen: generously rescored saved answers, clean → typos; historical strict counts are 47/48 → 28/48.\nLuna 6 medium runs excluded from charts; retained in JSON/CSV with anomaly: true.\nHaiku 4.5 ran without an effort flag (legacy default). Other CLI runs: medium unless labeled; API runs: high.\nToken ratios use matched returned responses, not only correct answers. Severe and effort experiments are in the CSV.",
    fontsize=9,
    color="#536172",
)
fig.subplots_adjust(left=0.30, bottom=0.16)
save(fig, "04-all-models.png")
print("Wrote four figures to", OUT)
