"""Render the README hero figure: judge latency and accuracy per deployment round.

Source: docs/history.md §03 (judge.md §7), measured 2026-08-24 with --fresh.
Styled to match guadian-ondevice's README charts (grey + one blue accent, transparent background).
    python scripts/make_figures.py   # -> docs/images/deploy-latency{,-dark}.png
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "docs" / "images"

# round, x label, median, p90, max, correct, total  (None = not measured)
ROUNDS = [
    ("0", "0\nbaseline", 7.3, 11.1, 27.6, 33, 42),
    ("1", "1\noutage", None, None, None, None, 42),
    ("2", "2", 7.9, 11.4, 17.1, 27, 42),
    ("3", "3", 8.0, 12.3, 42.9, 30, 42),
    ("4", "4\ninstrumented", None, None, None, None, 42),
    ("5a", "5\nagent", 4.4, 7.7, 10.8, 32, 42),
    ("5b", "5\nsingle RT", 3.8, 5.7, 7.2, 33, 42),
    ("6", "6\ncriteria v2", 3.8, 5.3, 6.9, 38, 45),
    ("7", "7\ncurrent", 3.6, 5.4, 7.3, 37, 45),
]
DEADLINE = 12.0
YMAX = 30.0       # round 3 max (42.9s) is drawn at the top edge and labeled
V3_FROM = 6       # index of "5 single round trip"

THEMES = {
    "light": dict(ink="#0b0b0b", ink2="#52514e", muted="#8a8984", grid="#e6e5e0",
                  accent="#2a78d6", neutral="#a9a8a2", faint="#d3d2cc", zone="#2a78d6"),
    "dark": dict(ink="#f0efec", ink2="#c3c2b7", muted="#8f8e88", grid="#30363d",
                 accent="#3987e5", neutral="#6e6d68", faint="#45443f", zone="#3987e5"),
}


def style(a, t):
    a.set_facecolor("none")
    for s in ("top", "right", "left"):
        a.spines[s].set_visible(False)
    a.spines["bottom"].set_color(t["grid"])
    a.tick_params(colors=t["ink2"], labelsize=9, length=0)
    a.grid(axis="y", color=t["grid"], linewidth=0.8)
    a.set_axisbelow(True)


def segments(xs, vals):
    seg = []
    for x, v in zip(xs, vals):
        if v is None:
            if seg:
                yield seg
            seg = []
        else:
            seg.append((x, v))
    if seg:
        yield seg


def draw(mode, t):
    xs = list(range(len(ROUNDS)))
    fig, (ax, bx) = plt.subplots(2, 1, figsize=(7.6, 5.6), dpi=200, sharex=True,
                                 gridspec_kw={"height_ratios": [2.3, 1], "hspace": 0.18})
    fig.patch.set_alpha(0)
    for a in (ax, bx):
        style(a, t)
        a.axvspan(V3_FROM - 0.5, len(ROUNDS) - 0.5, color=t["zone"], alpha=0.08, lw=0, zorder=0)

    # --- latency: max (faint) → p90 (grey) → median (accent) -----------------
    series = [("max", 4, t["faint"], 1.2, 18), ("p90", 3, t["neutral"], 1.4, 22), ("median", 2, t["accent"], 2.2, 34)]
    for name, col, color, lw, s in series:
        vals = [r[col] for r in ROUNDS]
        for seg in segments(xs, vals):
            sx = [p[0] for p in seg]
            sy = [min(p[1], YMAX) for p in seg]
            ax.plot(sx, sy, color=color, lw=lw, zorder=3, solid_capstyle="round")
            ax.scatter(sx, sy, s=s, color=color, edgecolor="none", zorder=4)
        last = ROUNDS[-1][col]
        bold = name == "median"
        ax.annotate(f"{name} {last}s", (xs[-1], last), xytext=(9, 0), textcoords="offset points",
                    va="center", fontsize=8.5, color=t["ink"] if bold else t["ink2"],
                    fontweight="bold" if bold else "normal")
    # capped max values
    for x, r in zip(xs, ROUNDS):
        if r[4] is not None and r[4] > 15:
            label = f"{r[4]}s ↑" if r[4] > YMAX else f"{r[4]}s"
            ax.annotate(label, (x, min(r[4], YMAX)), xytext=(7, 0), textcoords="offset points",
                        va="center", fontsize=7.5, color=t["muted"])

    ax.axhline(DEADLINE, color=t["muted"], lw=1, ls=(0, (4, 3)), zorder=2)
    ax.text(len(ROUNDS) - 0.55, DEADLINE + 0.35, "app deadline 12s", fontsize=8, color=t["ink2"], ha="right")
    for i, txt in ((1, "not measurable\n(streaming outage)"), (4, "n = 4\n5–14s")):
        ax.text(i, 2.0, txt, ha="center", fontsize=7.5, color=t["muted"], linespacing=1.3)
    ax.text(-0.4, YMAX + 3.2, "v2  tool agent", fontsize=8.5, color=t["ink2"])
    ax.text(V3_FROM - 0.4, YMAX + 3.2, "v3  single round trip + parallel prefetch", fontsize=8.5, color=t["ink2"])

    ax.set_ylim(0, YMAX + 1)
    ax.set_yticks(range(0, int(YMAX) + 1, 5))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}s"))
    ax.set_ylabel("Judge latency, cache off", color=t["ink2"], fontsize=9)
    ax.set_title("Median judge latency fell from 7.3s to 3.6s", loc="left",
                 color=t["ink"], fontsize=11, fontweight="bold", pad=26)

    # --- accuracy ------------------------------------------------------------
    pts = [(x, r[5] / r[6] * 100, r) for x, r in zip(xs, ROUNDS) if r[5] is not None]
    # connected across unmeasured rounds (1, 4) to show the trend, as in the original figure
    bx.plot([p[0] for p in pts], [p[1] for p in pts], color=t["neutral"], lw=1.4, zorder=3)
    for x, v, r in pts:
        hi = x == xs[-1]
        bx.scatter(x, v, s=34 if hi else 22, color=t["accent"] if hi else t["neutral"], edgecolor="none", zorder=4)
        bx.annotate(f"{r[5]}/{r[6]}", (x, v), xytext=(0, 7), textcoords="offset points", ha="center",
                    fontsize=7.5, color=t["ink"] if hi else t["ink2"], fontweight="bold" if hi else "normal")
    bx.set_ylim(55, 95)
    bx.set_yticks([60, 70, 80, 90])
    bx.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    bx.set_ylabel("Eval accuracy", color=t["ink2"], fontsize=9)
    bx.set_xticks(xs)
    bx.set_xticklabels([r[1] for r in ROUNDS], fontsize=8)
    bx.set_xlim(-0.5, len(ROUNDS) - 0.5 + 0.9)

    fig.text(0.02, -0.01, "Deployed 2026-08-24 · judge model fixed: claude-haiku-4-5 · eval 42 cases in rounds 0–5, 45 from round 6",
             fontsize=7.5, color=t["muted"])
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / ("deploy-latency.png" if mode == "light" else "deploy-latency-dark.png")
    fig.savefig(path, bbox_inches="tight", transparent=True)
    plt.close(fig)
    return path


if __name__ == "__main__":
    for m, t in THEMES.items():
        print(draw(m, t))
