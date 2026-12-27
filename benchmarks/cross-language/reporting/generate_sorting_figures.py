"""Deterministic public figure generator for Blood sorting performance research.

Reads ONLY the whitelisted summary CSV files under ``docs/research/sorting-data/``
and emits 7 publication-grade SVG + 200-DPI PNG figures under
``docs/research/sorting-figures/`` with zero local paths, timestamps, or creator metadata.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib.colors import TwoSlopeNorm
from matplotlib.lines import Line2D
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = REPO_ROOT / "docs" / "research" / "sorting-data"
DEFAULT_OUT_DIR = REPO_ROOT / "docs" / "research" / "sorting-figures"

STRAT_LABELS = {
    "s1": "S1: sort_by",
    "s2": "S2: sort_unstable_by",
    "s3": "S3: sort_by_key",
    "s4": "S4: adaptive (5%)",
    "baseline": "Baseline (no sort)",
}
# Colorblind-safe palette aligned with BloodModel research brand colors
STRAT_COLORS = {
    "s1": "#4A4E54",       # neutral slate gray (stable sort_by)
    "s2": "#0072B2",       # Okabe-Ito blue (sort_unstable_by)
    "s3": "#B22234",       # BloodModel crimson (sort_by_key)
    "s4": "#2A9D8F",       # muted teal (adaptive 5%)
    "baseline": "#94A3B8", # light slate (no-sort control)
}
DIST_ORDER = [
    "uniform_random",
    "descending",
    "ascending",
    "near_descending_1pct",
    "near_descending_5pct",
    "near_descending_10pct",
    "ties_heavy",
    "all_equal",
]
DIST_SHORT = {
    "uniform_random": "uniform\nrandom",
    "descending": "descending\n(V=0)",
    "ascending": "ascending\n(100%)",
    "near_descending_1pct": "near-desc\n1% swaps",
    "near_descending_5pct": "near-desc\n5% swaps",
    "near_descending_10pct": "near-desc\n10% swaps",
    "ties_heavy": "ties heavy\n(16 levels)",
    "all_equal": "all equal\n(V=0)",
}


def setup_style() -> None:
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 9.2,
        "axes.titlesize": 11.0,
        "axes.titleweight": "bold",
        "axes.labelsize": 9.5,
        "axes.edgecolor": "#475569",
        "axes.linewidth": 0.9,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": "#CBD5E1",
        "grid.alpha": 0.6,
        "grid.linewidth": 0.6,
        "grid.linestyle": "--",
        "legend.frameon": True,
        "legend.facecolor": "white",
        "legend.edgecolor": "#CBD5E1",
        "legend.framealpha": 0.96,
        "svg.fonttype": "path",
        "svg.hashsalt": "bloodmodel-sorting-perf-v1",
        "figure.facecolor": "white",
        "axes.facecolor": "white",
    })


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def save_fig(fig: plt.Figure, out_dir: Path, stem: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        out_dir / f"{stem}.png",
        dpi=200,
        bbox_inches="tight",
        facecolor="white",
        metadata={"Software": "", "Author": "", "CreationTime": "", "Description": ""},
    )
    fig.savefig(
        out_dir / f"{stem}.svg",
        bbox_inches="tight",
        facecolor="white",
        metadata={"Creator": "", "Date": "", "Description": ""},
    )
    plt.close(fig)


def fig1_random_1m(data_dir: Path, out_dir: Path) -> None:
    rows = [
        r for r in load_csv(data_dir / "t1_summary.csv")
        if int(r["n"]) == 1_000_000 and r["distribution"] == "uniform_random"
    ]
    lookup = {(r["compiler_version"], r["strategy"]): r for r in rows}
    fig, ax = plt.subplots(figsize=(8.6, 4.6))
    labels, meds, lo_err, hi_err, colors = [], [], [], [], []
    for s in ("s1", "s2", "s3", "s4"):
        for ver in ("0.0.23", "0.0.24"):
            r = lookup[(ver, s)]
            med = float(r["time_median_ms"])
            p25 = float(r["time_p25_ms"])
            p75 = float(r["time_p75_ms"])
            short_name = {
                "s1": "S1\nsort_by",
                "s2": "S2\nshort_u",
                "s3": "S3\nsort_by_key",
                "s4": "S4\nadaptive 5%",
            }[s]
            if s == "s2":
                short_name = "S2\nsort_unstable\n_by"
            labels.append(f"{short_name}\n({ver})")
            meds.append(med)
            lo_err.append(max(0.0, med - p25))
            hi_err.append(max(0.0, p75 - med))
            colors.append(STRAT_COLORS[s])
    x = np.arange(len(labels))
    bars = ax.bar(x, meds, color=colors, edgecolor="#1E293B", linewidth=0.5, width=0.66, alpha=0.92)
    ax.errorbar(x, meds, yerr=[lo_err, hi_err], fmt="none", ecolor="#0F172A", capsize=4, lw=1.2)
    top_pad = max(meds) * 0.03
    for b, m, hi in zip(bars, meds, hi_err):
        ax.text(b.get_x() + b.get_width() / 2, m + hi + top_pad * 0.5, f"{m:.1f} ms", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color="#0F172A")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=7.7)
    ax.set_ylabel("Sort time (ms), median & IQR (n = 10 rounds)")
    ax.set_ylim(0, max(meds) * 1.29)
    ax.set_title("1M Uniform Random Indirect f64 Index Sort (Windows 11, Single-Threaded)", pad=12)
    ax.grid(axis="x", visible=False)
    ax.text(
        0.99, 0.96,
        "Blood 0.0.24 paired geomean:\nS1 / S3 = 14.56× [13.39, 15.79]\nS4 / S3 = 5.43× [4.74, 6.08]",
        transform=ax.transAxes, ha="right", va="top", fontsize=8.0,
        bbox={"boxstyle": "round,pad=0.35", "facecolor": "#F8FAFC", "edgecolor": "#CBD5E1"},
    )
    save_fig(fig, out_dir, "01_random_1m_sorting")


def fig2_distribution_heatmap(data_dir: Path, out_dir: Path) -> None:
    ratios = [
        r for r in load_csv(data_dir / "t1_strategy_ratios.csv")
        if r["compiler_version"] == "0.0.24" and int(r["n"]) == 1_000_000
    ]
    cols = ["s1_over_s2", "s1_over_s3", "s1_over_s4"]
    col_names = ["S1 / S2\n(sort_unstable_by)", "S1 / S3\n(sort_by_key)", "S1 / S4\n(adaptive 5%)"]
    mat = np.zeros((len(DIST_ORDER), len(cols)))
    ci_txt = [["" for _ in cols] for _ in DIST_ORDER]
    for r in ratios:
        if r["distribution"] in DIST_ORDER and r["ratio_name"] in cols:
            i = DIST_ORDER.index(r["distribution"])
            j = cols.index(r["ratio_name"])
            gm = float(r["paired_geomean_ratio"])
            mat[i, j] = gm
            ci_txt[i][j] = f"{gm:.2f}×\n[{float(r['ci95_low']):.2f}, {float(r['ci95_high']):.2f}]"

    fig, ax = plt.subplots(figsize=(8.4, 5.8))
    log_mat = np.log2(np.clip(mat, 1e-3, 1e3))
    norm = TwoSlopeNorm(vmin=-1.5, vcenter=0.0, vmax=4.0)
    im = ax.imshow(log_mat, cmap="RdBu", norm=norm, aspect="auto")
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels(col_names, fontsize=9.0)
    ax.set_yticks(range(len(DIST_ORDER)))
    ax.set_yticklabels([DIST_SHORT[d].replace("\n", " ") for d in DIST_ORDER], fontsize=8.8)
    ax.grid(False)
    for i in range(len(DIST_ORDER)):
        for j in range(len(cols)):
            lv = log_mat[i, j]
            fg = "#FFFFFF" if (lv > 2.2 or lv < -1.0) else "#0F172A"
            ax.text(j, i, ci_txt[i][j], ha="center", va="center", color=fg, fontsize=8.0, fontweight="bold")
    cbar = fig.colorbar(im, ax=ax, pad=0.03)
    cbar.set_label("log2(Paired geomean ratio: T(S1) / T(candidate))")
    ax.set_title("Speedup & Regression Heatmap vs S1 sort_by (Blood 0.0.24, n = 1,000,000)")
    fig.text(
        0.5, -0.02,
        "Values > 1.0× (blue) indicate candidate is faster than S1; values < 1.0× (red) indicate regression. 95% paired bootstrap CI (10,000 resamples).",
        ha="center", fontsize=7.8, color="#475569",
    )
    save_fig(fig, out_dir, "02_distribution_speedup_heatmap")


def fig3_near_descending(data_dir: Path, out_dir: Path) -> None:
    rows_all = [r for r in load_csv(data_dir / "t1_summary.csv") if r["compiler_version"] == "0.0.24"]
    nd_dists = ["descending", "near_descending_1pct", "near_descending_5pct", "near_descending_10pct"]
    markers = {"s1": "o", "s2": "s", "s3": "D", "s4": "^"}
    styles = {"s1": "-", "s2": "--", "s3": "-", "s4": "-."}
    fig, axes = plt.subplots(1, 2, figsize=(11.4, 4.4))
    for ax, n in zip(axes, (100_000, 1_000_000)):
        lookup = {(r["distribution"], r["strategy"]): float(r["time_median_ms"]) for r in rows_all if int(r["n"]) == n}
        x = np.arange(len(nd_dists))
        for s in ("s1", "s2", "s3", "s4"):
            ax.plot(
                x, [lookup[(d, s)] for d in nd_dists],
                marker=markers[s], linestyle=styles[s], label=STRAT_LABELS[s],
                color=STRAT_COLORS[s], lw=2.0, markersize=6.5,
            )
        ax.set_xticks(x)
        ax.set_xticklabels(["0%\n(V=0)", "1% swaps\n(~1.96% adj)", "5% swaps\n(~9.07% adj)", "10% swaps\n(~16.5% adj)"], fontsize=8.0)
        ax.set_ylabel("Median sort time (ms)")
        ax.set_title(f"Near-Descending Sensitivity (n = {n:,})")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, ncol=4, loc="upper center", bbox_to_anchor=(0.5, 0.96), fontsize=8.4)
    fig.suptitle("Sensitivity to Adjacent-Order Perturbations (Blood 0.0.24, Synthetic Indirect Sort)", y=1.03, fontsize=11.5, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.90))
    save_fig(fig, out_dir, "03_near_descending_sensitivity")


def fig4_topsis_ranking_phase(data_dir: Path, out_dir: Path) -> None:
    rows = [r for r in load_csv(data_dir / "t2_ranking_summary.csv") if r["compiler_version"] == "0.0.24"]
    dists = sorted({r["distribution"] for r in rows})
    meta_by_dist = {}
    lookup = {}
    for r in rows:
        d = r["distribution"]
        lookup[(d, r["strategy"])] = float(r["total_rank_median_ms"])
        meta_by_dist[d] = (int(r["n"]), int(r["actual_adj_violations"]), float(r["actual_adj_rate"]), r["s4_branch"])
    # Sort logically by size then violation rate
    dists.sort(key=lambda d: (meta_by_dist[d][0], meta_by_dist[d][2], d))
    xlabels = []
    for d in dists:
        n_d, v_d, rate_d, br_d = meta_by_dist[d]
        pct = f"{rate_d * 100:.6f}%" if (0 < rate_d < 0.0001) else f"{rate_d * 100:.2f}%"
        xlabels.append(f"{d}\n(V={v_d:,}, {pct}, br={br_d})")

    fig, ax = plt.subplots(figsize=(11.6, 5.1))
    x = np.arange(len(dists))
    w = 0.19
    for idx, s in enumerate(("s1", "s2", "s3", "s4")):
        vals = [lookup[(d, s)] for d in dists]
        ax.bar(x + (idx - 1.5) * w, vals, w, label=STRAT_LABELS[s], color=STRAT_COLORS[s], edgecolor="#1E293B", linewidth=0.4)
    ax.set_xticks(x)
    ax.set_xticklabels(xlabels, rotation=22, ha="right", fontsize=7.6)
    ax.set_ylabel("Ranking-phase median time (ms)")
    ax.set_title("Real TOPSIS Scores — Ranking Phase Only (Sort + Competition Ranks, Blood 0.0.24)", pad=18)
    ax.legend(loc="upper left", fontsize=8.4)
    ax.grid(axis="x", visible=False)
    ax.text(
        0.5, 1.015,
        "Scope: ranking phase only (not end-to-end TOPSIS)  ·  br = S4 branch (1 = sort_by, 2 = sort_unstable_by)  ·  real_1m_desc_blocks: V = 32 (0.003200%), not fully descending",
        transform=ax.transAxes, ha="center", va="bottom", fontsize=7.6, color="#475569",
    )
    save_fig(fig, out_dir, "04_topsis_ranking_phase")


def fig5_peak_memory(data_dir: Path, out_dir: Path) -> None:
    rows = load_csv(data_dir / "memory_summary.csv")
    dists = ["uniform_random", "near_descending_1pct", "ties_heavy"]
    dist_labels = ["uniform_random\n(S4 -> branch 2)", "near_descending_1pct\n(S4 -> branch 1)", "ties_heavy\n(S4 -> branch 2)"]
    lookup = {(r["compiler_version"], r["distribution"], r["strategy"]): float(r["peak_rss_median_mib"]) for r in rows}
    fig, axes = plt.subplots(1, 2, figsize=(11.6, 4.7), sharey=True)
    x = np.arange(len(dists))
    w = 0.16
    for ax, ver in zip(axes, ("0.0.23", "0.0.24")):
        for idx, s in enumerate(("baseline", "s1", "s2", "s3", "s4")):
            vals = [lookup[(ver, d, s)] for d in dists]
            bars = ax.bar(x + (idx - 2) * w, vals, w, label=STRAT_LABELS[s], color=STRAT_COLORS[s], edgecolor="#1E293B", linewidth=0.4)
            if ver == "0.0.24":
                for b, v in zip(bars, vals):
                    ax.text(b.get_x() + b.get_width() / 2, v + 0.7, f"{v:.1f}", ha="center", va="bottom", fontsize=5.8, color="#0F172A", rotation=90 if v < 22 else 0)
        ax.set_xticks(x)
        ax.set_xticklabels(dist_labels, fontsize=8.0)
        ax.set_ylabel("Process Peak Working Set (MiB)")
        ax.set_ylim(0, 58)
        ax.set_title(f"Blood {ver} (n = 1,000,000)")
        ax.grid(axis="x", visible=False)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, ncol=5, loc="upper center", bbox_to_anchor=(0.5, 0.96), fontsize=8.2)
    fig.suptitle("Isolated-Process Peak Working Set (Symmetric O(1) Check, n = 5 Processes)", y=1.03, fontsize=11.5, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.90))
    fig.text(
        0.5, -0.02,
        "Descriptive process PeakWorkingSetSize medians (GetProcessMemoryInfo); includes OS loader, allocator arenas, and page rounding — not exact auxiliary space.",
        ha="center", fontsize=7.6, color="#475569",
    )
    save_fig(fig, out_dir, "05_peak_memory_working_set")


def d_idx_check(dists: list[str]) -> bool:
    return len(dists) > 0


def fig6_tradeoff(data_dir: Path, out_dir: Path) -> None:
    t_rows = {
        (r["compiler_version"], r["distribution"], r["strategy"]): float(r["time_median_ms"])
        for r in load_csv(data_dir / "t1_summary.csv")
        if int(r["n"]) == 1_000_000 and r["compiler_version"] == "0.0.24"
    }
    m_rows = [
        r for r in load_csv(data_dir / "memory_summary.csv")
        if r["compiler_version"] == "0.0.24" and r["strategy"] != "baseline"
    ]
    fig, ax = plt.subplots(figsize=(8.8, 5.1))
    markers = {"uniform_random": "o", "near_descending_1pct": "s", "ties_heavy": "^"}
    for r in m_rows:
        dist = r["distribution"]
        strat = r["strategy"]
        t_ms = t_rows[(r["compiler_version"], dist, strat)]
        delta_mib = float(r["delta_rss_vs_baseline_mib"])
        ax.scatter(
            t_ms, delta_mib, s=110, color=STRAT_COLORS[strat], marker=markers[dist],
            edgecolors="#0F172A", linewidths=0.7, alpha=0.92, zorder=3,
        )
    # Clean non-overlapping annotations for the uniform_random frontier
    ax.annotate("S3 uniform\n(29.0 ms, +30.6 MiB)", xy=(29.0, 30.57), xytext=(82, 30.0),
                fontsize=7.8, color="#7F1D1D", arrowprops={"arrowstyle": "->", "color": "#991B1B", "lw": 0.9})
    ax.annotate("S1 uniform\n(431.3 ms, +7.7 MiB)", xy=(431.3, 7.66), xytext=(298, 13.8),
                fontsize=7.8, color="#334155", arrowprops={"arrowstyle": "->", "color": "#475569", "lw": 0.9})
    ax.annotate("S2 / S4 uniform\n(166.8–176.8 ms, ≈+0.0 MiB)", xy=(172.0, 0.01), xytext=(215, 3.8),
                fontsize=7.6, color="#0F766E", arrowprops={"arrowstyle": "->", "color": "#0F766E", "lw": 0.9})

    strat_handles = [
        Line2D([0], [0], marker="o", color="w", label=STRAT_LABELS[s], markerfacecolor=STRAT_COLORS[s], markeredgecolor="#0F172A", markersize=8)
        for s in ("s1", "s2", "s3", "s4")
    ]
    dist_handles = [
        Line2D([0], [0], marker=markers[d], color="w", label=d, markerfacecolor="#CBD5E1", markeredgecolor="#0F172A", markersize=8)
        for d in markers
    ]
    leg1 = ax.legend(handles=strat_handles, title="Strategy (color)", loc="upper left", bbox_to_anchor=(1.02, 1.0), fontsize=8.0)
    ax.add_artist(leg1)
    ax.legend(handles=dist_handles, title="Distribution (marker)", loc="upper left", bbox_to_anchor=(1.02, 0.62), fontsize=8.0)
    ax.set_xlabel("Synthetic indirect-sort median time (ms)")
    ax.set_ylabel("Descriptive Peak RSS delta vs baseline (MiB)")
    ax.set_ylim(-2.0, 35.5)
    ax.set_xlim(0, 470)
    ax.set_title("Runtime vs Descriptive Peak RSS Delta (Blood 0.0.24, n = 1,000,000)")
    save_fig(fig, out_dir, "06_runtime_vs_memory_tradeoff")


def fig7_version_comparison(data_dir: Path, out_dir: Path) -> None:
    vr = [r for r in load_csv(data_dir / "t1_version_ratios.csv") if int(r["n"]) == 1_000_000]
    lookup = {(r["distribution"], r["strategy"]): r for r in vr}
    fig, ax = plt.subplots(figsize=(11.4, 4.8))
    x = np.arange(len(DIST_ORDER))
    w = 0.2
    for idx, s in enumerate(("s1", "s2", "s3", "s4")):
        gms, lo, hi = [], [], []
        for d in DIST_ORDER:
            r = lookup[(d, s)]
            g = float(r["paired_geomean_ratio"])
            gms.append(g)
            lo.append(max(0.0, g - float(r["ci95_low"])))
            hi.append(max(0.0, float(r["ci95_high"]) - g))
        ax.bar(
            x + (idx - 1.5) * w, gms, w, label=STRAT_LABELS[s], color=STRAT_COLORS[s],
            edgecolor="#1E293B", linewidth=0.35, yerr=[lo, hi], capsize=2.5,
            error_kw={"ecolor": "#0F172A", "lw": 0.9},
        )
    ax.axhline(1.0, color="#0F172A", linestyle="--", linewidth=1.1, zorder=4)
    ax.set_xticks(x)
    ax.set_xticklabels([DIST_SHORT[d] for d in DIST_ORDER], fontsize=7.9)
    ax.set_ylabel("Paired ratio: T(0.0.23) / T(0.0.24) (>1 faster in 0.0.24)")
    ax.set_ylim(0, 1.48)
    ax.set_title("Blood 0.0.23 vs 0.0.24 Paired Version Comparison (n = 1,000,000, 95% Bootstrap CI)")
    ax.legend(loc="upper right", ncol=2, fontsize=8.2)
    ax.grid(axis="x", visible=False)
    save_fig(fig, out_dir, "07_version_comparison_23_to_24")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate public sorting performance figures.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()

    setup_style()
    fig1_random_1m(args.data_dir, args.out_dir)
    fig2_distribution_heatmap(args.data_dir, args.out_dir)
    fig3_near_descending(args.data_dir, args.out_dir)
    fig4_topsis_ranking_phase(args.data_dir, args.out_dir)
    fig5_peak_memory(args.data_dir, args.out_dir)
    fig6_tradeoff(args.data_dir, args.out_dir)
    fig7_version_comparison(args.data_dir, args.out_dir)
    print(f"SORTING_FIGURES_WRITTEN: {args.out_dir} (7 SVG + 7 PNG)")


if __name__ == "__main__":
    main()
