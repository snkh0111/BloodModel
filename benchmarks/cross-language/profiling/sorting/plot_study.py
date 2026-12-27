"""Generate 8 English publication-style figures from sorting study analysis.json."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

STRAT_LABELS = {
    "s1": "S1: sort_by",
    "s2": "S2: sort_unstable_by",
    "s3": "S3: sort_by_key",
    "s4": "S4: adaptive (5%)",
    "baseline": "Baseline (no sort)",
}
STRAT_COLORS = {
    "s1": "#64748B",
    "s2": "#2563EB",
    "s3": "#DC2626",
    "s4": "#0D9488",
    "baseline": "#94A3B8",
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


def _setup_style() -> None:
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 9.5,
        "axes.titlesize": 11,
        "axes.labelsize": 9.5,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "svg.hashsalt": "bloodmodel-sorting-study",
    })


def _save(fig: plt.Figure, out_dir: Path, stem: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_dir / f"{stem}.png", dpi=160, bbox_inches="tight")
    fig.savefig(out_dir / f"{stem}.svg", bbox_inches="tight")
    plt.close(fig)


def fig1_version_api_times(data: dict, out_dir: Path) -> None:
    rows = [r for r in data["t1"]["summary"] if r["n_items"] == 1_000_000]
    lookup = {(r["version"], r["dist"], r["strategy"]): r["median"] / 1e6 for r in rows}
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8), sharey=True)
    x = np.arange(len(DIST_ORDER))
    w = 0.2
    for ax, ver in zip(axes, ("0.0.23", "0.0.24")):
        for idx, s in enumerate(("s1", "s2", "s3", "s4")):
            vals = [lookup.get((ver, d, s), 0.0) for d in DIST_ORDER]
            ax.bar(x + (idx - 1.5) * w, vals, w, label=STRAT_LABELS[s], color=STRAT_COLORS[s])
        ax.set_title(f"Blood {ver} — 1M Indices (Median Sort Time)")
        ax.set_xticks(x)
        ax.set_xticklabels([d.replace("near_descending_", "near_") for d in DIST_ORDER], rotation=28, ha="right")
        ax.set_ylabel("Median time (ms)")
        ax.grid(axis="y", alpha=0.25)
    axes[0].legend(frameon=False, fontsize=8.5)
    fig.suptitle("Dual-Version Indirect f64 Sorting Runtime (n = 1,000,000, Single-Threaded Windows)", y=1.02)
    _save(fig, out_dir, "01_dual_version_api_times_1m")


def fig2_random_1m_ci(data: dict, out_dir: Path) -> None:
    rows = [r for r in data["t1"]["summary"] if r["n_items"] == 1_000_000 and r["dist"] == "uniform_random"]
    lookup = {(r["version"], r["strategy"]): r for r in rows}
    fig, ax = plt.subplots(figsize=(8.2, 4.5))
    labels, meds, lo_err, hi_err, colors = [], [], [], [], []
    for s in ("s1", "s2", "s3", "s4"):
        for ver in ("0.0.23", "0.0.24"):
            r = lookup[(ver, s)]
            med = r["median"] / 1e6
            labels.append(f"{STRAT_LABELS[s]}\n({ver})")
            meds.append(med)
            lo_err.append(max(0.0, med - r["p25"] / 1e6))
            hi_err.append(max(0.0, r["p75"] / 1e6 - med))
            colors.append(STRAT_COLORS[s])
    x = np.arange(len(labels))
    bars = ax.bar(x, meds, color=colors, alpha=0.9)
    ax.errorbar(x, meds, yerr=[lo_err, hi_err], fmt="none", ecolor="#1E293B", capsize=4, lw=1.2)
    for b, m in zip(bars, meds):
        ax.text(b.get_x() + b.get_width() / 2, m + max(meds) * 0.02, f"{m:.1f}", ha="center", va="bottom", fontsize=8)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8)
    ax.set_ylabel("Sort time (ms), median & IQR")
    ax.set_title("1M Uniform Random Index Sort: Median Time and IQR Across Strategies & Compilers")
    ax.grid(axis="y", alpha=0.25)
    _save(fig, out_dir, "02_random_1m_median_iqr")


def fig3_speedup_heatmap(data: dict, out_dir: Path) -> None:
    ratios = [r for r in data["t1"]["strategy_ratios"] if r["version"] == "0.0.24" and r["n_items"] == 1_000_000]
    cols = ["s1_over_s2", "s1_over_s3", "s1_over_s4"]
    col_names = ["S1 / S2\n(unstable)", "S1 / S3\n(sort_by_key)", "S1 / S4\n(adaptive 5%)"]
    mat = np.zeros((len(DIST_ORDER), len(cols)))
    for r in ratios:
        if r["dist"] in DIST_ORDER and r["ratio_name"] in cols and r["geomean_ratio"] is not None:
            mat[DIST_ORDER.index(r["dist"]), cols.index(r["ratio_name"])] = r["geomean_ratio"]
    from matplotlib.colors import TwoSlopeNorm
    fig, ax = plt.subplots(figsize=(7.6, 5.4))
    log_mat = np.log2(np.clip(mat, 1e-3, 1e3))
    norm = TwoSlopeNorm(vmin=-1.5, vcenter=0.0, vmax=4.0)
    im = ax.imshow(log_mat, cmap="RdBu", norm=norm, aspect="auto")
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels(col_names)
    ax.set_yticks(range(len(DIST_ORDER)))
    ax.set_yticklabels(DIST_ORDER)
    for i in range(len(DIST_ORDER)):
        for j in range(len(cols)):
            v = mat[i, j]
            txt = f"{v:.2f}x" if v > 0 else "n/a"
            lv = log_mat[i, j]
            fg = "#FFFFFF" if (lv > 2.2 or lv < -1.0) else "#0F172A"
            ax.text(j, i, txt, ha="center", va="center", color=fg, fontsize=8.5, fontweight="bold")
    cbar = fig.colorbar(im, ax=ax)
    cbar.set_label("log2(Speedup vs S1 sort_by; 0 = 1.0x, >0 faster)")
    ax.set_title("Strategy Speedup Heatmap vs S1 sort_by (Blood 0.0.24, n = 1,000,000)")
    _save(fig, out_dir, "03_speedup_heatmap_024_1m")


def fig4_near_descending(data: dict, out_dir: Path) -> None:
    nd_dists = ["descending", "near_descending_1pct", "near_descending_5pct", "near_descending_10pct"]
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.4))
    for ax, n in zip(axes, (100_000, 1_000_000)):
        rows = [r for r in data["t1"]["summary"] if r["version"] == "0.0.24" and r["n_items"] == n]
        lookup = {(r["dist"], r["strategy"]): r["median"] / 1e6 for r in rows}
        x = np.arange(len(nd_dists))
        for s in ("s1", "s2", "s3", "s4"):
            ax.plot(x, [lookup.get((d, s), 0.0) for d in nd_dists], marker="o", label=STRAT_LABELS[s], color=STRAT_COLORS[s], lw=2)
        ax.set_xticks(x)
        ax.set_xticklabels(["0%", "1% swaps", "5% swaps", "10% swaps"])
        ax.set_ylabel("Median sort time (ms)")
        ax.set_title(f"Near-Descending Sensitivity (n = {n:,}, Blood 0.0.24)")
        ax.grid(alpha=0.25)
    axes[0].legend(frameon=False, fontsize=8.5)
    _save(fig, out_dir, "04_near_descending_sensitivity")


def fig5_real_topsis(data: dict, out_dir: Path) -> None:
    if "t2_total_rank" not in data:
        return
    rows = [r for r in data["t2_total_rank"]["summary"] if r["version"] == "0.0.24"]
    adj_map = data["t2_total_rank"].get("adj_rates", {})
    dists = sorted({r["dist"] for r in rows})
    size_by_dist = {r["dist"]: r["n_items"] for r in rows}
    lookup = {(r["dist"], r["strategy"]): r["median"] / 1e6 for r in rows}
    xlabels = []
    for d in dists:
        n_d = size_by_dist.get(d, 0)
        info = adj_map.get(f"{n_d}|{d}", {})
        v_med = info.get("adj_violations_median")
        if v_med is not None and n_d > 1:
            rate = v_med / (n_d - 1)
            pct = f"{rate * 100:.4f}%" if (0 < rate < 0.0001) else f"{rate * 100:.2f}%"
            xlabels.append(f"{d}\n(V={v_med:,}, {pct})")
        else:
            xlabels.append(d)
    fig, ax = plt.subplots(figsize=(11.2, 5.0))
    x = np.arange(len(dists))
    w = 0.2
    for idx, s in enumerate(("s1", "s2", "s3", "s4")):
        ax.bar(x + (idx - 1.5) * w, [lookup.get((d, s), 0.0) for d in dists], w, label=STRAT_LABELS[s], color=STRAT_COLORS[s])
    ax.set_xticks(x)
    ax.set_xticklabels(xlabels, rotation=20, ha="right", fontsize=8.2)
    ax.set_ylabel("Ranking-phase median time (ms)")
    ax.set_title("Real TOPSIS Scores — Ranking Phase Only (Sort + Competition Ranks, Blood 0.0.24)")
    ax.legend(frameon=False, fontsize=8.5)
    ax.grid(axis="y", alpha=0.25)
    _save(fig, out_dir, "05_real_topsis_ranking_phase")


def fig6_peak_memory(data: dict, out_dir: Path, *, title_suffix: str = "") -> None:
    if "m1" not in data:
        return
    rows = data["m1"]["summary"]
    dists = ["uniform_random", "near_descending_1pct", "ties_heavy"]
    lookup = {(r["version"], r["dist"], r["strategy"]): r["rss_bytes"]["median"] / (1024 * 1024) for r in rows}
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.7), sharey=True)
    x = np.arange(len(dists))
    w = 0.16
    for ax, ver in zip(axes, ("0.0.23", "0.0.24")):
        for idx, s in enumerate(("baseline", "s1", "s2", "s3", "s4")):
            ax.bar(x + (idx - 2) * w, [lookup.get((ver, d, s), 0.0) for d in dists], w, label=STRAT_LABELS[s], color=STRAT_COLORS[s])
        ax.set_xticks(x)
        ax.set_xticklabels(dists)
        ax.set_ylabel("Process Peak Working Set (MiB)")
        ax.set_title(f"Blood {ver} (n = 1,000,000)")
        ax.grid(axis="y", alpha=0.25)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, ncol=5, loc="upper center", bbox_to_anchor=(0.5, 0.96), frameon=False, fontsize=8.5)
    suffix = f" {title_suffix}" if title_suffix else ""
    fig.suptitle(f"Peak Working Set Memory by Strategy (Separate Isolated Processes, n = 5){suffix}", y=1.03)
    fig.tight_layout(rect=(0, 0, 1, 0.91))
    _save(fig, out_dir, "06_peak_memory_working_set")


def fig7_time_memory_tradeoff(data: dict, out_dir: Path, *, title_suffix: str = "") -> None:
    if "m1" not in data:
        return
    from matplotlib.lines import Line2D
    t_rows = {(r["version"], r["dist"], r["strategy"]): r["median"] / 1e6 for r in data["t1"]["summary"] if r["n_items"] == 1_000_000}
    m_rows = {(r["version"], r["dist"], r["strategy"]): r["desc_delta_rss_mib"] for r in data["m1"]["summary"] if r["strategy"] != "baseline"}
    fig, ax = plt.subplots(figsize=(8.6, 5.0))
    markers = {"uniform_random": "o", "near_descending_1pct": "s", "ties_heavy": "^"}
    for (ver, dist, strat), delta_mib in sorted(m_rows.items()):
        if ver != "0.0.24":
            continue
        t_ms = t_rows.get((ver, dist, strat), 0.0)
        ax.scatter(t_ms, delta_mib, s=95, color=STRAT_COLORS[strat], marker=markers[dist], edgecolors="#0F172A", linewidths=0.6, alpha=0.9)
    strat_handles = [Line2D([0], [0], marker="o", color="w", label=STRAT_LABELS[s], markerfacecolor=STRAT_COLORS[s], markeredgecolor="#0F172A", markersize=8) for s in ("s1", "s2", "s3", "s4")]
    dist_handles = [Line2D([0], [0], marker=markers[d], color="w", label=d, markerfacecolor="#CBD5E1", markeredgecolor="#0F172A", markersize=8) for d in markers]
    leg1 = ax.legend(handles=strat_handles, title="Strategy (color)", loc="center right", bbox_to_anchor=(0.98, 0.72), frameon=True, fontsize=8)
    ax.add_artist(leg1)
    ax.legend(handles=dist_handles, title="Distribution (marker)", loc="center right", bbox_to_anchor=(0.98, 0.42), frameon=True, fontsize=8)
    ax.set_xlabel("Median sort time (ms)")
    ax.set_ylabel("Descriptive RSS delta vs baseline (MiB)")
    suffix = f" {title_suffix}" if title_suffix else ""
    ax.set_title(f"Runtime vs Descriptive Peak RSS Delta (Blood 0.0.24, n = 1,000,000){suffix}")
    ax.grid(alpha=0.25)
    _save(fig, out_dir, "07_runtime_vs_memory_tradeoff")


def fig8_version_change(data: dict, out_dir: Path) -> None:
    vr = [r for r in data["t1"]["version_ratios"] if r["n_items"] == 1_000_000 and r["geomean_ratio"] is not None]
    lookup = {(r["dist"], r["strategy"]): r for r in vr}
    fig, ax = plt.subplots(figsize=(11.2, 4.6))
    x = np.arange(len(DIST_ORDER))
    w = 0.2
    for idx, s in enumerate(("s1", "s2", "s3", "s4")):
        gms, lo, hi = [], [], []
        for d in DIST_ORDER:
            r = lookup.get((d, s))
            if r:
                g = r["geomean_ratio"]
                gms.append(g)
                lo.append(max(0.0, g - r["ci_low"]))
                hi.append(max(0.0, r["ci_high"] - g))
            else:
                gms.append(0.0); lo.append(0.0); hi.append(0.0)
        ax.bar(x + (idx - 1.5) * w, gms, w, label=STRAT_LABELS[s], color=STRAT_COLORS[s], yerr=[lo, hi], capsize=2.5)
    ax.axhline(1.0, color="#0F172A", linestyle="--", linewidth=1.0)
    ax.set_xticks(x)
    ax.set_xticklabels([d.replace("near_descending_", "near_") for d in DIST_ORDER], rotation=28, ha="right")
    ax.set_ylabel("Paired ratio: T(0.0.23) / T(0.0.24) (>1 faster in 0.0.24)")
    ax.set_title("Blood 0.0.23 -> 0.0.24 Paired Version Speedup (n = 1,000,000, 95% Bootstrap CI)")
    ax.legend(frameon=False, fontsize=8.5)
    ax.grid(axis="y", alpha=0.25)
    _save(fig, out_dir, "08_version_speedup_23_to_24")


def main() -> None:
    parser = argparse.ArgumentParser(description="Plot sorting study figures.")
    parser.add_argument("--analysis", type=Path, required=True)
    parser.add_argument("--memory-analysis", type=Path, default=None, help="Optional override analysis JSON for m1 figures")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--only", default="all", help="Comma-separated subset: all,fig1..fig8,topsis,memory")
    parser.add_argument("--memory-suffix", default="", help="Optional title suffix for repaired memory figures")
    args = parser.parse_args()

    _setup_style()
    data = json.loads(args.analysis.read_text(encoding="utf-8"))
    if args.memory_analysis is not None:
        mdata = json.loads(args.memory_analysis.read_text(encoding="utf-8"))
        if "m1" in mdata:
            data["m1"] = mdata["m1"]

    tokens = {t.strip().lower() for t in args.only.split(",") if t.strip()}
    want_all = "all" in tokens
    if want_all or "fig1" in tokens:
        fig1_version_api_times(data, args.out_dir)
    if want_all or "fig2" in tokens:
        fig2_random_1m_ci(data, args.out_dir)
    if want_all or "fig3" in tokens:
        fig3_speedup_heatmap(data, args.out_dir)
    if want_all or "fig4" in tokens:
        fig4_near_descending(data, args.out_dir)
    if want_all or "fig5" in tokens or "topsis" in tokens:
        fig5_real_topsis(data, args.out_dir)
    if want_all or "fig6" in tokens or "memory" in tokens:
        fig6_peak_memory(data, args.out_dir, title_suffix=args.memory_suffix)
    if want_all or "fig7" in tokens or "memory" in tokens:
        fig7_time_memory_tradeoff(data, args.out_dir, title_suffix=args.memory_suffix)
    if want_all or "fig8" in tokens:
        fig8_version_change(data, args.out_dir)
    print(f"FIGURES_WRITTEN: {args.out_dir} (selection={sorted(tokens)})")


if __name__ == "__main__":
    main()
