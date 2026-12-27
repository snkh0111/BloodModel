"""Deterministic public figure generator for BloodModel research reports.

Reads ONLY the whitelisted summary CSV/JSON files under ``docs/research/data/``
and emits 10 publication-grade SVG + 200-DPI PNG figures with zero private paths
or creator metadata.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = REPO_ROOT / "docs" / "research" / "data"
DEFAULT_OUT_DIR = REPO_ROOT / "docs" / "research" / "figures"

# Unified colorblind-safe role palette (paired with markers / line styles / hatches)
ROLE = {
    "blood_base": "#4A4E54",     # dark neutral gray (original stable sort_by)
    "blood_adap": "#B22234",     # blood crimson (primary accent: adaptive 5%)
    "blood_unst": "#6C8EAD",     # muted slate blue (simple unstable candidate)
    "blood_f64": "#2A9D8F",      # muted teal (direct float64 asc builtin)
    "rust": "#D55E00",           # Okabe-Ito orange (Rust B)
    "rust_a": "#E69F00",         # Okabe-Ito amber (Rust A)
    "numpy": "#0072B2",          # Okabe-Ito blue (NumPy A)
    "ref": "#334155",            # reference line slate
    "grid": "#CBD5E1",           # light grid
    "bg_box": "#F8FAFC",         # diagram box fill
    "crimson_soft": "#FDECEF",   # diagram accent fill
    "teal_soft": "#E6F4F1",      # diagram neutral-ok fill
}


def setup_style() -> None:
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 9.2,
        "axes.titlesize": 11.2,
        "axes.titleweight": "bold",
        "axes.labelsize": 9.6,
        "axes.edgecolor": "#475569",
        "axes.linewidth": 0.9,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": ROLE["grid"],
        "grid.alpha": 0.6,
        "grid.linewidth": 0.6,
        "grid.linestyle": "--",
        "legend.frameon": True,
        "legend.facecolor": "white",
        "legend.edgecolor": "#CBD5E1",
        "legend.framealpha": 0.96,
        "svg.fonttype": "path",
        "svg.hashsalt": "bloodmodel-research-v1",
        "figure.facecolor": "white",
        "axes.facecolor": "white",
    })


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def save_fig(fig: plt.Figure, out_dir: Path, stem: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    # Pass empty metadata to keep SVGs/PNGs completely free of timestamps or creator strings
    fig.savefig(out_dir / f"{stem}.png", dpi=200, bbox_inches="tight", metadata={"Software": "", "Author": "", "CreationTime": ""})
    fig.savefig(out_dir / f"{stem}.svg", bbox_inches="tight", metadata={"Creator": "", "Date": ""})
    plt.close(fig)


def fig01_matrix_shapes(rt: list[dict[str, str]], out_dir: Path) -> None:
    shapes = ("XL", "XXL", "ISO3", "W3")
    labels = ("XL\n100k×100", "XXL\n1M×10", "ISO3\n10k×1k", "W3\n1k×10k")
    impls = [
        ("bloodmodel_b", "BloodModel B (stable)", ROLE["blood_base"], ""),
        ("rust_b", "Rust B (ovf=no)", ROLE["rust"], "//"),
        ("rust_a", "Rust A (ovf=no)", ROLE["rust_a"], ".."),
        ("python_numpy_a", "NumPy A (1 thread)", ROLE["numpy"], "xx"),
    ]
    sub = [r for r in rt if r["experiment_family"] == "windows_controlled_replication"]
    fig, axes = plt.subplots(1, 2, figsize=(11.6, 4.7), sharey=False)
    x = np.arange(len(shapes))
    bw = 0.20
    for ax, wl, title in zip(axes, ("topsis", "entropy_topsis"), ("TOPSIS (validated API)", "Entropy-TOPSIS (end-to-end)")):
        for idx, (ik, lbl, col, hatch) in enumerate(impls):
            vals = [float(next(r["median_ms"] for r in sub if r["shape_id"] == s and r["workload"] == wl and r["implementation"] == ik)) for s in shapes]
            ax.bar(x + (idx - 1.5) * bw, vals, bw, color=col, edgecolor="white", linewidth=0.6, hatch=hatch, label=lbl, alpha=0.92)
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=8.4)
        ax.set_ylabel("Median runtime (ms)")
        ax.set_title(title, fontsize=10.3)
        ax.set_ylim(0, ax.get_ylim()[1] * 1.12)
        ax.set_axisbelow(True)
    handles, leg_labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, leg_labels, loc="upper center", bbox_to_anchor=(0.5, 0.96), ncol=4, fontsize=8.4)
    fig.suptitle("Figure 1. 10M-Element Performance Across Matrix Shapes (Windows 11, n = 10 rounds, baseline stable sort)", y=1.03, fontweight="bold")
    fig.text(0.5, -0.02, "Single-threaded controlled replication. Track A (fast formula) and Track B (compensated/stabilized) differ in numerical strategy.", ha="center", fontsize=7.9, color="#475569")
    fig.tight_layout(rect=[0, 0.0, 1, 0.90])
    save_fig(fig, out_dir, "01_topsis_matrix_shapes")


def fig02_phase_breakdown(pb: list[dict[str, str]], out_dir: Path) -> None:
    shapes = ("XL", "XXL", "ISO3", "W3")
    cats = [f"{s}\nBlood B" for s in shapes] + [f"{s}\nRust B" for s in shapes]
    ordered = [(s, "bloodmodel_b") for s in shapes] + [(s, "rust_b") for s in shapes]
    x = np.arange(len(ordered))
    fig, ax = plt.subplots(figsize=(10.6, 4.9))
    b_bounds = np.array([float(next(r["phase_bounds_ms"] for r in pb if r["shape_id"] == s and r["implementation"] == im)) for s, im in ordered])
    b_dist = np.array([float(next(r["phase_dist_scores_ms"] for r in pb if r["shape_id"] == s and r["implementation"] == im)) for s, im in ordered])
    b_other = np.array([
        float(next(r["phase_weights_ms"] for r in pb if r["shape_id"] == s and r["implementation"] == im))
        + float(next(r["phase_index_alloc_ms"] for r in pb if r["shape_id"] == s and r["implementation"] == im))
        + float(next(r["phase_rank_fill_ms"] for r in pb if r["shape_id"] == s and r["implementation"] == im))
        + float(next(r["phase_result_ms"] for r in pb if r["shape_id"] == s and r["implementation"] == im))
        for s, im in ordered
    ])
    b_sort = np.array([float(next(r["phase_sort_ms"] for r in pb if r["shape_id"] == s and r["implementation"] == im)) for s, im in ordered])
    ax.bar(x, b_bounds, 0.62, color="#94A3B8", label="Bounds check (A)")
    ax.bar(x, b_dist, 0.62, bottom=b_bounds, color=ROLE["numpy"], label="Distances + scores (C)")
    ax.bar(x, b_other, 0.62, bottom=b_bounds + b_dist, color="#CBD5E1", label="Weights + index + rank fill (B,D,F,G)")
    ax.bar(x, b_sort, 0.62, bottom=b_bounds + b_dist + b_other, color=ROLE["blood_adap"], hatch="//", edgecolor="white", linewidth=0.5, label="Exact sort_by (E)")
    # Annotate XXL sort shares
    ax.text(1, (b_bounds + b_dist + b_other + b_sort)[1] + 8, "312.4 ms\n(86.2%)", ha="center", va="bottom", fontsize=7.9, fontweight="bold", color=ROLE["blood_adap"])
    ax.text(5, (b_bounds + b_dist + b_other + b_sort)[5] + 8, "30.8 ms\n(37.1%)", ha="center", va="bottom", fontsize=7.9, fontweight="bold", color=ROLE["rust"])
    ax.axvline(3.5, color="#64748B", ls=":", lw=1.0)
    ax.set_xticks(x)
    ax.set_xticklabels(cats, fontsize=8.3)
    ax.set_ylabel("Median phase time (ms, n = 10 rounds)")
    ax.set_ylim(0, max(b_bounds + b_dist + b_other + b_sort) * 1.18)
    ax.set_title("Figure 2. Where Does TOPSIS Spend Its Time? (Instrumented Phase Profiling)", fontweight="bold")
    ax.legend(loc="upper right", ncol=2, fontsize=8.3)
    ax.set_axisbelow(True)
    fig.text(0.5, -0.02, "Instrumented profiling (separate from uninstrumented benchmarks). On XXL (1M×10), sort_by adds +281.6 ms vs. a +280.3 ms difference in sums of phase medians (bounds and rank fill are slightly faster in Blood).", ha="center", fontsize=7.6, color="#475569")
    fig.tight_layout()
    save_fig(fig, out_dir, "02_topsis_phase_breakdown")


def fig03_sorting_vs_size(sc: list[dict[str, str]], out_dir: Path) -> None:
    series = [
        ("bloodmodel_b", "index", "Blood index sort_by (baseline)", ROLE["blood_base"], "o", "-"),
        ("bloodmodel_b", "index_unstable", "Blood index sort_unstable_by", ROLE["blood_adap"], "s", "--"),
        ("rust_b", "index", "Rust index sort_by", ROLE["rust"], "^", "-."),
        ("bloodmodel_b", "direct_asc_builtin", "Blood sort_f64_stable (direct asc)", ROLE["blood_f64"], "D", ":"),
    ]
    fig, ax = plt.subplots(figsize=(9.2, 4.9))
    for impl, var, lbl, col, mk, ls in series:
        pts = sorted(
            [(int(r["n"]), float(r["median_ms"])) for r in sc if r["distribution"] == "random" and r["implementation"] == impl and r["variant"] == var],
            key=lambda t: t[0],
        )
        if not pts:
            continue
        ax.plot([p[0] for p in pts], [p[1] for p in pts], marker=mk, linestyle=ls, color=col, linewidth=2.0, markersize=6, label=lbl)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Input length n (random f64, log scale)")
    ax.set_ylabel("Median isolated sorting time (ms, log scale)")
    ax.set_title("Figure 3. Isolated Sorting Time vs. Input Size (Random Uniform f64, n = 10 rounds)", fontweight="bold")
    ax.legend(loc="upper left", fontsize=8.4)
    fig.text(0.5, -0.02, "Direct float sort (sort_f64_stable) produces ascending values without index permutation; shown as an upper-bound throughput reference.", ha="center", fontsize=7.8, color="#475569")
    fig.tight_layout()
    save_fig(fig, out_dir, "03_sorting_cost_vs_size")


def fig04_normalized_sorting(sc: list[dict[str, str]], out_dir: Path) -> None:
    series = [
        ("bloodmodel_b", "index", "Blood index sort_by (baseline)", ROLE["blood_base"], "o", "-"),
        ("bloodmodel_b", "index_unstable", "Blood index sort_unstable_by", ROLE["blood_adap"], "s", "--"),
        ("rust_b", "index", "Rust index sort_by", ROLE["rust"], "^", "-."),
        ("bloodmodel_b", "direct_asc_builtin", "Blood sort_f64_stable (direct asc)", ROLE["blood_f64"], "D", ":"),
    ]
    fig, ax = plt.subplots(figsize=(9.2, 4.8))
    for impl, var, lbl, col, mk, ls in series:
        pts = sorted(
            [(int(r["n"]), float(r["ns_per_nlog2n"])) for r in sc if r["distribution"] == "random" and r["implementation"] == impl and r["variant"] == var],
            key=lambda t: t[0],
        )
        if not pts:
            continue
        ax.plot([p[0] for p in pts], [p[1] for p in pts], marker=mk, linestyle=ls, color=col, linewidth=2.1, markersize=6, label=lbl)
    ax.axvspan(250_000, 1_150_000, color=ROLE["crimson_soft"], alpha=0.55, label="Observed rise region (n > 250k)")
    ax.set_xscale("log")
    ax.set_xlabel("Input length n (random f64, log scale)")
    ax.set_ylabel("Normalized cost  T(n) / (n log₂ n)  [ns]")
    ax.set_ylim(0, 17.5)
    ax.set_title("Figure 4. Normalized Sorting Cost T(n) / (n log₂ n) on Random Inputs", fontweight="bold")
    ax.legend(loc="upper left", fontsize=8.3)
    fig.text(0.5, -0.02, "Finite-range observation up to n = 1,000,000; does not constitute a proof of asymptotic complexity change.", ha="center", fontsize=7.8, color="#475569")
    fig.tight_layout()
    save_fig(fig, out_dir, "04_normalized_sorting_cost")


def fig05_unstable_tradeoff(sc: list[dict[str, str]], out_dir: Path) -> None:
    dists = ("random", "real_xxl_topsis", "many_dups", "nearly_sorted", "sorted_desc", "sorted_asc")
    labels = ("Random", "Real XXL\nTOPSIS", "Many\nDups", "Nearly\nSorted\n(1% swap)", "Sorted\nDesc", "Sorted\nAsc")
    x = np.arange(len(dists))
    bw = 0.26
    fig, ax = plt.subplots(figsize=(10.4, 4.9))
    bv = [float(next(r["median_ms"] for r in sc if r["n"] == "1000000" and r["distribution"] == d and r["implementation"] == "bloodmodel_b" and r["variant"] == "index")) for d in dists]
    uv = [float(next(r["median_ms"] for r in sc if r["n"] == "1000000" and r["distribution"] == d and r["implementation"] == "bloodmodel_b" and r["variant"] == "index_unstable")) for d in dists]
    rv = [float(next(r["median_ms"] for r in sc if r["n"] == "1000000" and r["distribution"] == d and r["implementation"] == "rust_b" and r["variant"] == "index")) for d in dists]
    ax.bar(x - bw, bv, bw, color=ROLE["blood_base"], label="Blood index sort_by (stable)")
    ax.bar(x, uv, bw, color=ROLE["blood_unst"], hatch="//", edgecolor="white", linewidth=0.5, label="Blood index sort_unstable_by")
    ax.bar(x + bw, rv, bw, color=ROLE["rust"], hatch="..", edgecolor="white", linewidth=0.5, label="Rust index sort_by")
    # Highlight regression on nearly_sorted
    ax.annotate("Regression\n56.6 → 78.7 ms", xy=(3, uv[3]), xytext=(3.15, 165),
                arrowprops=dict(arrowstyle="->", color=ROLE["blood_adap"], lw=1.3),
                fontsize=8.0, fontweight="bold", color=ROLE["blood_adap"], ha="center")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8.4)
    ax.set_ylabel("Median isolated sorting time (ms, n = 1M)")
    ax.set_ylim(0, max(bv) * 1.15)
    ax.set_title("Figure 5. The Trade-off of Unstable Sorting Across 1M-Element Distributions", fontweight="bold")
    ax.legend(loc="upper right", fontsize=8.4)
    ax.set_axisbelow(True)
    fig.text(0.5, -0.02, "Isolated sorting benchmarks (n = 10 rounds). Simple sort_unstable_by accelerates random/duplicate inputs but regresses on nearly descending inputs.", ha="center", fontsize=7.8, color="#475569")
    fig.tight_layout()
    save_fig(fig, out_dir, "05_unstable_sort_tradeoff")


def fig06_decision_flow(out_dir: Path) -> None:
    fig, ax = plt.subplots(figsize=(10.6, 5.2))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 5.0)
    ax.axis("off")

    def box(xc: float, yc: float, w: float, h: float, text: str, fc: str, ec: str, fw: str = "normal", fs: float = 8.6, lw: float = 1.4) -> None:
        patch = mpatches.FancyBboxPatch(
            (xc - w / 2, yc - h / 2), w, h,
            boxstyle="round,pad=0.06,rounding_size=0.14",
            facecolor=fc, edgecolor=ec, linewidth=lw,
        )
        ax.add_patch(patch)
        ax.text(xc, yc, text, ha="center", va="center", fontsize=fs, fontweight=fw, color="#0F172A")

    def arrow(x1: float, y1: float, x2: float, y2: float, label: str = "", lx: float = 0.0, ly: float = 0.0, col: str = "#334155") -> None:
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="-|>", color=col, lw=1.4, mutation_scale=13))
        if label:
            ax.text((x1 + x2) / 2 + lx, (y1 + y2) / 2 + ly, label, ha="center", va="center", fontsize=7.8, color=col, fontweight="bold",
                    bbox=dict(boxstyle="round,pad=0.15", facecolor="white", edgecolor="none", alpha=0.85))

    # Top input
    box(5.0, 4.35, 3.6, 0.62, "Finite TOPSIS scores[0..n-1]\n(exact f64 values, no NaN/Inf)", ROLE["bg_box"], "#475569", fw="bold", fs=8.8)
    arrow(5.0, 4.02, 5.0, 3.60)

    # Scan box
    box(5.0, 3.16, 4.8, 0.78, "O(1)-space Adjacent Violation Scan (early exit)\nV = #{i ∈ [1, n-1] : scores[i-1] < scores[i]},  limit = floor((n-1) / 20)", ROLE["crimson_soft"], ROLE["blood_adap"], fw="bold", fs=8.4, lw=1.7)

    # Three branch arrows
    arrow(3.2, 2.75, 1.75, 2.15, "n < 2 or V = 0", lx=-0.42, ly=0.10, col=ROLE["blood_f64"])
    arrow(5.0, 2.75, 5.0, 2.15, "0 < V ≤ limit", lx=0.0, ly=0.03, col=ROLE["blood_base"])
    arrow(6.8, 2.75, 8.25, 2.15, "V > limit (break)", lx=0.48, ly=0.10, col=ROLE["blood_adap"])

    # Branch boxes
    box(1.75, 1.76, 2.55, 0.70, "Skip Sort (mode 0)\norder = [0, 1, ..., n-1]\n(already non-increasing)", ROLE["teal_soft"], ROLE["blood_f64"], fw="bold", fs=8.0)
    box(5.0, 1.76, 2.55, 0.70, "Stable Sort (mode 1)\norder.sort_by\n(exact f64 descending)", ROLE["bg_box"], ROLE["blood_base"], fw="bold", fs=8.0)
    box(8.25, 1.76, 2.55, 0.70, "Unstable Sort (mode 2)\norder.sort_unstable_by\n(exact f64 descending)", ROLE["crimson_soft"], ROLE["blood_adap"], fw="bold", fs=8.0)

    # Merge arrows to competition rank box
    arrow(1.75, 1.38, 3.65, 0.88, col="#475569")
    arrow(5.0, 1.38, 5.0, 0.96, col="#475569")
    arrow(8.25, 1.38, 6.35, 0.88, col="#475569")

    # Output ranking box
    box(5.0, 0.56, 8.6, 0.72, "Non-Chaining Competition Ranking & Original-Index Writeback\nif scores[order[leader]] - scores[order[k]] > 1e-12 { leader = k };  ranks[order[k]] = leader + 1", ROLE["bg_box"], "#1E293B", fw="bold", fs=8.0, lw=1.6)

    ax.set_title("Figure 6. Adaptive Ranking Decision Flow in mcdm.topsis (Exact-Order Semantics Preserved)", y=0.98, fontweight="bold", fontsize=11.0)
    fig.text(0.5, 0.01, "Detection uses O(1) extra space; full ranking still allocates order (Vec<u64>) and ranks (Vec<u64>), giving O(n) total ranking space. Threshold 1/20 (5%) is an empirical engineering choice.", ha="center", fontsize=7.6, color="#475569")
    fig.tight_layout()
    save_fig(fig, out_dir, "06_adaptive_decision_flow")


def fig07_production_before_after(rt: list[dict[str, str]], pr: list[dict[str, str]], out_dir: Path) -> None:
    shapes = ("M", "L", "XL", "XXL", "ISO3", "W3")
    sub_rt = [r for r in rt if r["experiment_family"] == "windows_adaptive_confirmation"]
    sub_pr = [r for r in pr if r["experiment_family"] == "windows_adaptive_confirmation" and r["comparison"] == "baseline_over_adaptive"]
    x = np.arange(len(shapes))
    bw = 0.36
    fig, axes = plt.subplots(1, 2, figsize=(11.4, 4.7))
    for ax, wl, title in zip(axes, ("topsis", "entropy_topsis"), ("TOPSIS (validated API)", "Entropy-TOPSIS (end-to-end)")):
        gm = [float(next(r["geometric_mean_ratio"] for r in sub_pr if r["shape_id"] == s and r["workload"] == wl)) for s in shapes]
        lo = [gm[i] - float(next(r["ci_lower_95"] for r in sub_pr if r["shape_id"] == s and r["workload"] == wl)) for i, s in enumerate(shapes)]
        hi = [float(next(r["ci_upper_95"] for r in sub_pr if r["shape_id"] == s and r["workload"] == wl)) - gm[i] for i, s in enumerate(shapes)]
        colors = [ROLE["blood_adap"] if s == "XXL" else ROLE["blood_base"] for s in shapes]
        bars = ax.bar(x, gm, 0.56, color=colors, yerr=[lo, hi], capsize=3.5, edgecolor="white", linewidth=0.6, error_kw=dict(ecolor="#1E293B", lw=1.2))
        ax.axhline(1.0, color=ROLE["ref"], ls="--", lw=1.1, label="No change (1.0×)")
        for b, v, h in zip(bars, gm, hi):
            ax.text(b.get_x() + b.get_width() / 2, v + h + 0.05, f"{v:.2f}×", ha="center", va="bottom", fontsize=8.0, fontweight="bold")
        ax.set_xticks(x)
        ax.set_xticklabels(shapes)
        ax.set_ylabel("Paired geom. speedup  (baseline / adaptive)")
        ax.set_ylim(0, max(gm) * 1.24)
        ax.set_title(title, fontsize=10.3)
        ax.legend(loc="upper left", fontsize=8.2)
        ax.set_axisbelow(True)
    fig.suptitle("Figure 7. Production API Speedup: Adaptive Ranking vs. Original Stable Sort (95% Paired t-CI, n = 10 rounds)", y=1.02, fontweight="bold")
    fig.text(0.5, -0.02, "Values > 1.0 indicate adaptive is faster. XXL median runtime drops 295.5 → 113.2 ms (TOPSIS) and 634.3 → 421.0 ms (Entropy-TOPSIS).", ha="center", fontsize=7.8, color="#475569")
    fig.tight_layout()
    save_fig(fig, out_dir, "07_production_before_after")


def fig08_regression_recovery(dr: list[dict[str, str]], out_dir: Path) -> None:
    pick = [
        ("windows_adaptive_historical_repro", "100000", "nearly_sorted_desc", "topsis", "Hist 100k\nnear-desc\ntopsis"),
        ("windows_adaptive_historical_repro", "1000000", "nearly_sorted_desc", "topsis", "Hist 1M\nnear-desc\ntopsis"),
        ("windows_adaptive_historical_repro", "100000", "nearly_sorted_desc", "entropy_topsis", "Hist 100k\nnear-desc\netop"),
        ("windows_adaptive_historical_repro", "1000000", "nearly_sorted_desc", "entropy_topsis", "Hist 1M\nnear-desc\netop"),
        ("windows_adaptive_new_seed", "100000", "nearly_sorted_desc", "topsis", "New 100k\nnear-desc\ntopsis"),
        ("windows_adaptive_new_seed", "1000000", "nearly_sorted_desc", "topsis", "New 1M\nnear-desc\ntopsis"),
        ("windows_adaptive_new_seed", "1000000", "many_desc_blocks_shuffled", "topsis", "New 1M\nblocks\ntopsis"),
        ("windows_adaptive_new_seed", "1000000", "random", "topsis", "New 1M\nrandom\ntopsis"),
    ]
    x = np.arange(len(pick))
    bw = 0.36
    fig, ax = plt.subplots(figsize=(11.4, 5.0))
    u_vals, u_lo, u_hi = [], [], []
    a_vals, a_lo, a_hi = [], [], []
    for fam, rows_s, dist, wl, _ in pick:
        r = next(row for row in dr if row["experiment_family"] == fam and row["rows"] == rows_s and row["distribution"] == dist and row["workload"] == wl)
        ug, ul, uh = float(r["unstable_over_baseline"]), float(r["unstable_ci_lower_95"]), float(r["unstable_ci_upper_95"])
        ag, al, ah = float(r["adaptive_over_baseline"]), float(r["adaptive_ci_lower_95"]), float(r["adaptive_ci_upper_95"])
        u_vals.append(ug); u_lo.append(ug - ul); u_hi.append(uh - ug)
        a_vals.append(ag); a_lo.append(ag - al); a_hi.append(ah - ag)
    ax.bar(x - bw / 2, u_vals, bw, color=ROLE["blood_unst"], hatch="//", edgecolor="white", linewidth=0.5, yerr=[u_lo, u_hi], capsize=3, label="Simple unstable / baseline")
    ax.bar(x + bw / 2, a_vals, bw, color=ROLE["blood_adap"], edgecolor="white", linewidth=0.5, yerr=[a_lo, a_hi], capsize=3, label="Adaptive (5%) / baseline")
    ax.axhline(1.0, color=ROLE["ref"], ls="--", lw=1.1, label="Parity (1.0×)")
    ax.axhline(1.10, color=ROLE["rust"], ls=":", lw=1.3, label="10% regression threshold (1.10×)")
    ax.set_xticks(x)
    ax.set_xticklabels([p[4] for p in pick], fontsize=8.0)
    ax.set_ylabel("Candidate / Baseline ratio  (> 1.0 = slower)")
    ax.set_ylim(0, max(u_vals) * 1.18)
    ax.set_title("Figure 8. Full-API Regression Recovery Across Key Input Distributions (95% Paired t-CI)", fontweight="bold")
    ax.legend(loc="upper right", ncol=2, fontsize=8.2)
    ax.set_axisbelow(True)
    fig.text(0.5, -0.02, "Note: Two 100k nearly_sorted_desc adaptive 95% CIs cross 1.10 (Hist etop [0.976, 1.120], New topsis [0.902, 1.164]) — reported transparently as inconclusive.", ha="center", fontsize=7.8, color="#475569")
    fig.tight_layout()
    save_fig(fig, out_dir, "08_regression_recovery")


def fig09_validation_overview(vs: list[dict[str, str]], out_dir: Path) -> None:
    fields = [r["field"] for r in vs]
    counts = [int(r["checks"]) for r in vs]
    abs_errs = [max(float(r["max_abs_err"]), 1e-18) for r in vs]  # floor for log plot display of exact 0
    x = np.arange(len(fields))
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.4))
    axes[0].bar(x, counts, 0.58, color=ROLE["blood_base"], edgecolor="white", linewidth=0.6)
    for i, c in enumerate(counts):
        axes[0].text(i, c + max(counts) * 0.02, f"{c:,}", ha="center", va="bottom", fontsize=7.8, fontweight="bold")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(fields, rotation=18, ha="right", fontsize=8.3)
    axes[0].set_ylabel("Individual checks (0 failures)")
    axes[0].set_ylim(0, max(counts) * 1.18)
    axes[0].set_title("Check Count by Output Field (Total: 147,964)", fontsize=10.2)
    axes[0].set_axisbelow(True)

    bar_cols = [ROLE["blood_f64"] if r["field"] == "error_contract" else ROLE["blood_adap"] for r in vs]
    axes[1].bar(x, abs_errs, 0.58, color=bar_cols, edgecolor="white", linewidth=0.6)
    axes[1].text(len(fields) - 1, 1.5e-18, "exact\n(0)", ha="center", va="bottom", fontsize=7.6, color=ROLE["blood_f64"], fontweight="bold")
    axes[1].axhline(1e-12, color=ROLE["ref"], ls="--", lw=1.2, label="Absolute tolerance floor (1e-12)")
    axes[1].set_yscale("log")
    axes[1].set_ylim(1e-18, 1e-10)
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(fields, rotation=18, ha="right", fontsize=8.3)
    axes[1].set_ylabel("Max absolute error vs. 80-digit Decimal")
    axes[1].set_title("Observed Max Absolute Error (log scale)", fontsize=10.2)
    axes[1].legend(loc="upper right", fontsize=8.0)
    axes[1].set_axisbelow(True)

    fig.suptitle("Figure 9. Numerical Validation Overview (301 Cases vs. 80-digit Python Decimal, 0 Failures)", y=1.02, fontweight="bold")
    fig.text(0.5, -0.02, "error_contract represents exact enum matching (0 absolute error, plotted at log axis floor 1e-18). 276/276 exact rank matches; 47 property pairs (max drift 7.094e-12).", ha="center", fontsize=7.8, color="#475569")
    fig.tight_layout()
    save_fig(fig, out_dir, "09_numerical_validation_overview")


def fig10_adaptive_vs_rust_b(pr: list[dict[str, str]], out_dir: Path) -> None:
    shapes = ("XL", "XXL", "ISO3", "W3")
    sub = [r for r in pr if r["experiment_family"] == "windows_adaptive_vs_rust_b"]
    x = np.arange(len(shapes))
    bw = 0.25
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.7), sharey=False)
    for ax, wl, title in zip(axes, ("topsis", "entropy_topsis"), ("TOPSIS vs. Rust B", "Entropy-TOPSIS vs. Rust B")):
        for idx, (comp, lbl, col, hatch) in enumerate([
            ("baseline_over_rust_b", "Blood baseline / Rust B", ROLE["blood_base"], ""),
            ("adaptive_over_rust_b", "Blood adaptive / Rust B", ROLE["blood_adap"], "//"),
            ("unstable_over_rust_b", "Blood unstable / Rust B", ROLE["blood_unst"], ".."),
        ]):
            vals = [float(next(r["geometric_mean_ratio"] for r in sub if r["shape_id"] == s and r["workload"] == wl and r["comparison"] == comp)) for s in shapes]
            lo = [vals[i] - float(next(r["ci_lower_95"] for r in sub if r["shape_id"] == s and r["workload"] == wl and r["comparison"] == comp)) for i, s in enumerate(shapes)]
            hi = [float(next(r["ci_upper_95"] for r in sub if r["shape_id"] == s and r["workload"] == wl and r["comparison"] == comp)) - vals[i] for i, s in enumerate(shapes)]
            bars = ax.bar(x + (idx - 1) * bw, vals, bw, color=col, hatch=hatch, edgecolor="white", linewidth=0.5, yerr=[lo, hi], capsize=2.8, label=lbl)
            if idx == 1:
                pad = 0.08 if wl == "topsis" else 0.04
                for b, v, h in zip(bars, vals, hi):
                    ax.text(b.get_x() + b.get_width() / 2, v + h + pad, f"{v:.2f}×", ha="center", va="bottom", fontsize=7.6, fontweight="bold", color=ROLE["blood_adap"])
        ax.axhline(1.0, color=ROLE["ref"], ls="--", lw=1.1, label="Parity with Rust B (1.0×)")
        ax.set_xticks(x)
        ax.set_xticklabels(shapes)
        ax.set_ylabel("Paired geom. ratio  (Blood / Rust B)")
        ax.set_ylim(0, ax.get_ylim()[1] * 1.15)
        ax.set_title(title, fontsize=10.3)
        ax.set_axisbelow(True)
    handles, leg_labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, leg_labels, loc="upper center", bbox_to_anchor=(0.5, 0.96), ncol=4, fontsize=8.3)
    fig.suptitle("Figure 10. Same-Track 10M Comparison vs. Rust B (overflow-checks=false, 10 shared rounds)", y=1.03, fontweight="bold")
    fig.text(0.5, -0.02, "Single Windows 11 host. Blood 0.0.23 keeps integer overflow checks enabled; Rust B is compiled with overflow-checks=false. Lower ratios mean closer to Rust B.", ha="center", fontsize=7.8, color="#475569")
    fig.tight_layout(rect=[0, 0.0, 1, 0.90])
    save_fig(fig, out_dir, "10_adaptive_vs_rust_b")


def generate_all(data_dir: Path, out_dir: Path) -> list[str]:
    setup_style()
    rt = load_csv(data_dir / "runtime_summary.csv")
    pr = load_csv(data_dir / "paired_ratios.csv")
    pb = load_csv(data_dir / "phase_breakdown.csv")
    sc = load_csv(data_dir / "sorting_scaling.csv")
    dr = load_csv(data_dir / "distribution_regression.csv")
    vs = load_csv(data_dir / "validation_summary.csv")

    fig01_matrix_shapes(rt, out_dir)
    fig02_phase_breakdown(pb, out_dir)
    fig03_sorting_vs_size(sc, out_dir)
    fig04_normalized_sorting(sc, out_dir)
    fig05_unstable_tradeoff(sc, out_dir)
    fig06_decision_flow(out_dir)
    fig07_production_before_after(rt, pr, out_dir)
    fig08_regression_recovery(dr, out_dir)
    fig09_validation_overview(vs, out_dir)
    fig10_adaptive_vs_rust_b(pr, out_dir)

    stems = [
        "01_topsis_matrix_shapes",
        "02_topsis_phase_breakdown",
        "03_sorting_cost_vs_size",
        "04_normalized_sorting_cost",
        "05_unstable_sort_tradeoff",
        "06_adaptive_decision_flow",
        "07_production_before_after",
        "08_regression_recovery",
        "09_numerical_validation_overview",
        "10_adaptive_vs_rust_b",
    ]
    return stems


def main() -> int:
    parser = argparse.ArgumentParser(description="Regenerate public research figures from summary CSVs.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()
    stems = generate_all(args.data_dir, args.out_dir)
    print(f"GENERATED {len(stems)} figures (SVG+PNG) into {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
