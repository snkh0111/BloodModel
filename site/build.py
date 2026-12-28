#!/usr/bin/env python3
"""Deterministic, zero-dependency static site generator for BloodModel.

Reads audited public research summaries (``docs/research/sorting-data/``),
brand SVG/PNG assets (``docs/assets/brand/``), selected research figures, and
first-party technical articles (``site/content/``), and emits a self-contained
static site into ``site/dist/`` suitable for GitHub Pages deployment under a
subpath (default: ``/BloodModel``).
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import re
import shutil
from pathlib import Path
from typing import Any

from playground_assets import published_files

SITE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = SITE_ROOT.parent
DEFAULT_OUT = SITE_ROOT / "dist"
CANONICAL_ORIGIN = "https://snkh0111.github.io"
REPO_URL = "https://github.com/snkh0111/BloodModel"
AUTHOR_URL = "https://github.com/snkh0111"
BLOOD_URL = "https://github.com/anomalyco/blood"
RELEASE_TAG = "v0.2.0"
BLOOD_PROD_VER = "0.0.23"
PUBLISH_DATE = "2026-12-27"

WHITELISTED_BRAND_ASSETS = [
    "bloodmodel-icon.svg",
    "bloodmodel-logo.svg",
    "bloodmodel-social-preview.png",
]

WHITELISTED_SORTING_FIGURES = [
    "01_random_1m_sorting.svg",
    "02_distribution_speedup_heatmap.svg",
    "03_near_descending_sensitivity.svg",
    "04_topsis_ranking_phase.svg",
    "05_peak_memory_working_set.svg",
    "06_runtime_vs_memory_tradeoff.svg",
    "07_version_comparison_23_to_24.svg",
]

WHITELISTED_ADAPTIVE_FIGURES = [
    "06_adaptive_decision_flow.svg",
    "07_production_before_after.svg",
]

WHITELISTED_SHOWCASE_IMAGES = [
    "playground-en-desktop.png",
    "playground-zh-desktop.png",
    "playground-code-gen.png",
    "playground-results-visual.png",
    "playground-mobile.png",
]

ARTICLES: list[dict[str, Any]] = [
    {
        "slug": "spreadsheet-to-blood",
        "publish_date": "2026-12-28",
        "en_source": "spreadsheet-to-blood-en.md",
        "zh_source": "spreadsheet-to-blood-zh-CN.md",
        "eyebrow_en": "Engineering Article · WebAssembly & Reproducibility",
        "eyebrow_zh": "技术文章 · 决策分析与 WebAssembly",
        "card_meta_en": "2026-12-28 · Author: snkh0111 · Blood 0.0.23 · WebAssembly · ABI v1",
        "card_meta_zh": "2026-12-28 · 作者：snkh0111 · Blood 0.0.23 · WebAssembly · 本地计算",
        "summary_en": (
            "How BloodModel turns a spreadsheet decision matrix into reproducible native Blood code "
            "via a 44,278-byte (43.24 KiB uncompressed) zero-import WebAssembly module running inside "
            "an isolated browser Web Worker, with full numerical validation and explicit limitations."
        ),
        "summary_zh": (
            "从三台设备的选型案例出发，说明为什么换个权重第一名就会易主（且不构成完全逆序），"
            "并介绍如何用 44,278 字节（未压缩 43.24 KiB）零导入 Blood WebAssembly 模块在浏览器本地完成计算与代码生成。"
        ),
        "meta_desc_en": (
            "How a 43 KiB zero-import WebAssembly module compiled from native Blood 0.0.23 powers "
            "reproducible multi-criteria decision analysis inside a browser Web Worker."
        ),
        "meta_desc_zh": (
            "用同一组三设备数据解析熵权 TOPSIS 与主观赋权为何得出不同第一名，并拆解 Blood 0.0.23 "
            "零导入 WebAssembly 模块在浏览器 Web Worker 中的本地计算与原生复算流程。"
        ),
        "tutorial_en": f"{REPO_URL}/blob/main/docs/tutorials/equipment-selection.md",
        "tutorial_zh": f"{REPO_URL}/blob/main/docs/tutorials/equipment-selection.zh-CN.md",
        "show_playground_cta": True,
        "show_research_link": False,
    },
    {
        "slug": "sorting-a-million-scores-in-blood",
        "publish_date": PUBLISH_DATE,
        "en_source": "sorting-a-million-scores-en.md",
        "zh_source": "sorting-a-million-scores-zh-CN.md",
        "eyebrow_en": "Technical Article · Performance Study",
        "eyebrow_zh": "技术文章 · 性能实证",
        "card_meta_en": f"{PUBLISH_DATE} · Author: snkh0111 · Blood 0.0.23 / 0.0.24 · Windows 11 x86-64",
        "card_meta_zh": f"{PUBLISH_DATE} · 作者：snkh0111 · Blood 0.0.23 / 0.0.24 · Windows 11 x86-64",
        "summary_en": (
            "An engineering breakdown of indirect u64 index sorting over 1,000,000 finite f64 TOPSIS "
            "scores in Blood 0.0.24: standard-library source mechanics, paired geometric-mean speedups, "
            "real TOPSIS ranking-phase timings, peak memory trade-offs, and monotone regressions."
        ),
        "summary_zh": (
            "从 TOPSIS 百万方案间接索引排序瓶颈出发，对照 Blood 0.0.24 官方标准库源码拆解 sort_by、"
            "sort_unstable_by 与 sort_by_key 的实现机制，并给出 1,280 条合成计时、560 条真实 TOPSIS "
            "排名阶段计时与 150 条独立进程峰值内存探测的完整得失分析。"
        ),
        "meta_desc_en": (
            "Controlled Windows 11 empirical study of indirect u64 index sorting over 1,000,000 finite "
            "f64 TOPSIS scores in Blood 0.0.24: speedups, memory trade-offs, and regressions."
        ),
        "meta_desc_zh": (
            "面向 Blood 0.0.24 百万有限 f64 分数间接索引排序的受控实证研究："
            "431.35 ms 到 29.00 ms 的加速机制、峰值内存权衡与有序回退。"
        ),
        "tutorial_en": "",
        "tutorial_zh": "",
        "show_playground_cta": False,
        "show_research_link": True,
    },
]

# ---------------------------------------------------------------------------
# Data loading directly from audited public CSVs (single source of truth)
# ---------------------------------------------------------------------------


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def build_benchmark_json() -> dict[str, Any]:
    sdir = REPO_ROOT / "docs" / "research" / "sorting-data"
    meta = json.loads((sdir / "metadata.json").read_text(encoding="utf-8"))

    t1_summary: dict[str, dict[str, Any]] = {}
    for row in _read_csv(sdir / "t1_summary.csv"):
        key = f"{row['compiler_version']}|{row['n']}|{row['distribution']}"
        t1_summary.setdefault(key, {})[row["strategy"]] = {
            "sample_count": int(row["sample_count"]),
            "actual_adj_violations_median": int(row["actual_adj_violations_median"]),
            "actual_adj_rate_median": float(row["actual_adj_rate_median"]),
            "order_category": row["order_category"],
            "s4_branch": int(row["s4_branch"]),
            "time_median_ms": float(row["time_median_ms"]),
            "time_p25_ms": float(row["time_p25_ms"]),
            "time_p75_ms": float(row["time_p75_ms"]),
            "time_iqr_ms": float(row["time_iqr_ms"]),
            "time_min_ms": float(row["time_min_ms"]),
            "time_max_ms": float(row["time_max_ms"]),
        }

    t1_ratios: dict[str, dict[str, Any]] = {}
    for row in _read_csv(sdir / "t1_strategy_ratios.csv"):
        key = f"{row['compiler_version']}|{row['n']}|{row['distribution']}"
        t1_ratios.setdefault(key, {})[row["ratio_name"]] = {
            "paired_rounds": int(row["paired_rounds"]),
            "paired_geomean_ratio": float(row["paired_geomean_ratio"]),
            "ratio_of_medians": float(row["ratio_of_medians"]),
            "ci95_low": float(row["ci95_low"]),
            "ci95_high": float(row["ci95_high"]),
            "abs_diff_median_ms": float(row["abs_diff_median_ms"]),
        }

    t2_summary: dict[str, dict[str, Any]] = {}
    for row in _read_csv(sdir / "t2_ranking_summary.csv"):
        key = f"{row['compiler_version']}|{row['distribution']}"
        t2_summary.setdefault(key, {})[row["strategy"]] = {
            "n": int(row["n"]),
            "sample_count": int(row["sample_count"]),
            "actual_adj_violations": int(row["actual_adj_violations"]),
            "actual_adj_rate": float(row["actual_adj_rate"]),
            "s4_branch": int(row["s4_branch"]),
            "sort_median_ms": float(row["sort_median_ms"]),
            "rank_write_median_ms": float(row["rank_write_median_ms"]),
            "total_rank_median_ms": float(row["total_rank_median_ms"]),
            "total_rank_p25_ms": float(row["total_rank_p25_ms"]),
            "total_rank_p75_ms": float(row["total_rank_p75_ms"]),
        }

    t2_ratios: dict[str, dict[str, Any]] = {}
    for row in _read_csv(sdir / "t2_strategy_ratios.csv"):
        key = f"{row['compiler_version']}|{row['distribution']}"
        t2_ratios.setdefault(key, {})[row["ratio_name"]] = {
            "paired_rounds": int(row["paired_rounds"]),
            "paired_geomean_ratio": float(row["paired_geomean_ratio"]),
            "ratio_of_medians": float(row["ratio_of_medians"]),
            "ci95_low": float(row["ci95_low"]),
            "ci95_high": float(row["ci95_high"]),
        }

    memory: dict[str, dict[str, Any]] = {}
    for row in _read_csv(sdir / "memory_summary.csv"):
        key = f"{row['compiler_version']}|{row['distribution']}"
        memory.setdefault(key, {})[row["strategy"]] = {
            "n": int(row["n"]),
            "sample_count": int(row["sample_count"]),
            "peak_rss_median_mib": float(row["peak_rss_median_mib"]),
            "peak_rss_min_mib": float(row["peak_rss_min_mib"]),
            "peak_rss_max_mib": float(row["peak_rss_max_mib"]),
            "peak_commit_median_mib": float(row["peak_commit_median_mib"]),
            "delta_rss_vs_baseline_mib": float(row["delta_rss_vs_baseline_mib"]),
            "delta_rss_bytes_per_elem": float(row["delta_rss_bytes_per_elem"]),
        }

    return {
        "source_files": [
            "docs/research/sorting-data/t1_summary.csv",
            "docs/research/sorting-data/t1_strategy_ratios.csv",
            "docs/research/sorting-data/t2_ranking_summary.csv",
            "docs/research/sorting-data/t2_strategy_ratios.csv",
            "docs/research/sorting-data/memory_summary.csv",
            "docs/research/sorting-data/metadata.json",
        ],
        "environment": meta["environment_generic"],
        "sample_counts": meta["sample_counts"],
        "t1_summary": t1_summary,
        "t1_ratios": t1_ratios,
        "t2_summary": t2_summary,
        "t2_ratios": t2_ratios,
        "memory": memory,
    }


# ---------------------------------------------------------------------------
# Lightweight Markdown -> Semantic HTML renderer (with math & copy buttons)
# ---------------------------------------------------------------------------

_MATH_SUBS = [
    (r"\\mathbb\{R\}", "ℝ"),
    (r"\\in\b", "∈"),
    (r"\\le\b", "≤"),
    (r"\\ge\b", "≥"),
    (r"\\approx\b", "≈"),
    (r"\\times\b", "×"),
    (r"\\cdot\b", "·"),
    (r"\\lfloor", "⌊"),
    (r"\\rfloor", "⌋"),
    (r"\\dots\b", "…"),
    (r"\\pm\b", "±"),
    (r"\\infty\b", "∞"),
    (r"\\{", "{"),
    (r"\\}", "}"),
    (r"\\text\{([^}]*)\}", r"\1"),
    (r"\\_", "_"),
    (r"\{,\}", ","),
]


def render_inline_math(expr: str) -> str:
    s = html.escape(expr.strip())
    for pat, rep in _MATH_SUBS:
        s = re.sub(pat, rep, s)
    s = re.sub(r"\^\{([^}]+)\}", r"<sup>\1</sup>", s)
    s = re.sub(r"_\{([^}]+)\}", r"<sub>\1</sub>", s)
    s = re.sub(r"\^([A-Za-z0-9+\-]+)", r"<sup>\1</sup>", s)
    s = re.sub(r"_([A-Za-z0-9]+)", r"<sub>\1</sub>", s)
    return f'<span class="math">{s}</span>'


def render_inline(text: str) -> str:
    tokens: list[str] = []

    def stash(html_str: str) -> str:
        idx = len(tokens)
        tokens.append(html_str)
        return f"\x00T{idx}\x00"

    # Inline code first so math/emphasis inside backticks stays untouched
    def _code_sub(m: re.Match[str]) -> str:
        return stash(f"<code>{html.escape(m.group(1))}</code>")

    text = re.sub(r"`([^`]+)`", _code_sub, text)

    # Inline math $...$
    def _math_sub(m: re.Match[str]) -> str:
        return stash(render_inline_math(m.group(1)))

    text = re.sub(r"\$([^$\n]+)\$", _math_sub, text)

    # Links [label](url)
    def _link_sub(m: re.Match[str]) -> str:
        label = render_inline(m.group(1))
        url = html.escape(m.group(2), quote=True)
        extra = ' target="_blank" rel="noopener noreferrer"' if url.startswith("http") else ""
        return stash(f'<a href="{url}"{extra}>{label}</a>')

    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", _link_sub, text)

    # Escape remaining plain text
    text = html.escape(text)

    # Bold & italic
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", text)

    # Restore tokens
    for i, val in enumerate(tokens):
        text = text.replace(f"\x00T{i}\x00", val)
    return text


def render_code_block(code: str, lang: str, block_id: str, ui_lang: str, title: str | None = None) -> str:
    label = title or (lang if lang else "text")
    copy_label = "复制代码" if ui_lang == "zh" else "Copy"
    aria = f"复制 {label} 代码片段" if ui_lang == "zh" else f"Copy {label} code snippet"
    escaped = html.escape(code.rstrip("\n"))
    return (
        f'<div class="code-block">'
        f'<div class="code-header">'
        f'<span>{html.escape(label)}</span>'
        f'<span class="copy-wrap">'
        f'<button type="button" class="copy-button" command="--copy" commandfor="{block_id}" aria-label="{html.escape(aria)}">{copy_label}</button>'
        f'<span class="copy-tip" role="status"></span>'
        f'</span>'
        f'</div>'
        f'<pre tabindex="0"><code id="{block_id}">{escaped}</code></pre>'
        f'</div>'
    )


def slugify(text: str, idx: int) -> str:
    clean = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return clean if clean else f"sec-{idx}"


def render_markdown_article(md_text: str, base: str, ui_lang: str) -> tuple[str, str]:
    """Return (title, body_html) for a structured technical article."""
    lines = md_text.replace("{{BASE}}", base).splitlines()
    title = ""
    out: list[str] = []
    i = 0
    code_counter = 0
    table_counter = 0
    sec_counter = 0

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # H1 -> capture title, omit duplicate H1 inside body
        if line.startswith("# ") and not title:
            title = line[2:].strip()
            i += 1
            continue

        # Horizontal rule
        if stripped == "---":
            out.append("<hr>")
            i += 1
            continue

        # Fenced code block
        if stripped.startswith("```"):
            fence_lang = stripped[3:].strip()
            code_lines: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1  # closing fence
            code_counter += 1
            out.append(
                render_code_block(
                    "\n".join(code_lines),
                    fence_lang,
                    f"art-code-{code_counter}",
                    ui_lang,
                )
            )
            continue

        # Headings H2 / H3
        if line.startswith("## "):
            sec_counter += 1
            heading = line[3:].strip()
            sid = slugify(heading, sec_counter)
            out.append(f'<h2 id="{sid}">{render_inline(heading)}</h2>')
            i += 1
            continue
        if line.startswith("### "):
            sec_counter += 1
            heading = line[4:].strip()
            sid = slugify(heading, sec_counter)
            out.append(f'<h3 id="{sid}">{render_inline(heading)}</h3>')
            i += 1
            continue

        # Standalone image ![alt](src)
        img_m = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", stripped)
        if img_m:
            alt = html.escape(img_m.group(1), quote=True)
            src = html.escape(img_m.group(2), quote=True)
            out.append(
                f'<figure class="article-figure">'
                f'<img src="{src}" alt="{alt}">'
                f'<figcaption>{alt}</figcaption>'
                f'</figure>'
            )
            i += 1
            continue

        # Markdown pipe table
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:\-|]+\|$", lines[i + 1].strip()):
            table_counter += 1
            headers = [c.strip() for c in stripped.strip("|").split("|")]
            align_cells = [c.strip() for c in lines[i + 1].strip().strip("|").split("|")]
            aligns = ["num" if c.endswith(":") and not c.startswith(":") else "" for c in align_cells]
            i += 2
            body_rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                body_rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1

            cap_id = f"art-table-{table_counter}"
            cap_text = f"表 {table_counter}" if ui_lang == "zh" else f"Table {table_counter}"
            th_html = "".join(
                f'<th scope="col" class="{aligns[idx] if idx < len(aligns) else ""}">{render_inline(h)}</th>'
                for idx, h in enumerate(headers)
            )
            tr_html_parts = []
            for r in body_rows:
                tds = []
                for idx, cell in enumerate(r):
                    cls = aligns[idx] if idx < len(aligns) else ""
                    tag = "th" if idx == 0 else "td"
                    scope = ' scope="row"' if idx == 0 else ""
                    cls_attr = f' class="{cls}"' if cls else ""
                    tds.append(f"<{tag}{scope}{cls_attr}>{render_inline(cell)}</{tag}>")
                tr_html_parts.append(f"<tr>{''.join(tds)}</tr>")

            out.append(
                f'<div tabindex="0" role="region" aria-labelledby="{cap_id}" class="table-wrapper">'
                f'<table>'
                f'<caption id="{cap_id}">{cap_text}</caption>'
                f'<thead><tr>{th_html}</tr></thead>'
                f'<tbody>{"".join(tr_html_parts)}</tbody>'
                f'</table></div>'
            )
            continue

        # Unordered list
        if stripped.startswith("- "):
            items: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("- "):
                items.append(f"<li>{render_inline(lines[i].strip()[2:])}</li>")
                i += 1
            out.append(f"<ul>{''.join(items)}</ul>")
            continue

        # Ordered list
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i].strip()):
                item_txt = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                items.append(f"<li>{render_inline(item_txt)}</li>")
                i += 1
            out.append(f"<ol>{''.join(items)}</ol>")
            continue

        # Blockquote (> ...)
        if stripped.startswith(">"):
            q_blocks: list[list[str]] = [[]]
            while i < len(lines) and lines[i].strip().startswith(">"):
                q_line = re.sub(r"^>\s?", "", lines[i].strip())
                if q_line:
                    q_blocks[-1].append(q_line)
                elif q_blocks[-1]:
                    q_blocks.append([])
                i += 1
            q_html = "".join(f"<p>{render_inline(' '.join(blk))}</p>" for blk in q_blocks if blk)
            out.append(f"<blockquote>{q_html}</blockquote>")
            continue

        # Disclosure italic block at bottom
        if stripped.startswith("*") and stripped.endswith("*") and not stripped.startswith("**") and ("Disclosure:" in stripped or "透明说明：" in stripped):
            inner = stripped[1:-1]
            out.append(f'<div class="disclosure-box">{render_inline(inner)}</div>')
            i += 1
            continue

        # Paragraph
        para_lines = [stripped]
        i += 1
        while (
            i < len(lines)
            and lines[i].strip()
            and not lines[i].strip().startswith(("#", "- ", "```", "|", "---", "![", ">"))
            and not re.match(r"^\d+\.\s+", lines[i].strip())
        ):
            para_lines.append(lines[i].strip())
            i += 1
        out.append(f"<p>{render_inline(' '.join(para_lines))}</p>")

    return title, "\n".join(out)


# ---------------------------------------------------------------------------
# Shared UI components
# ---------------------------------------------------------------------------


def nav_items(lang: str, base: str) -> list[tuple[str, str, str]]:
    if lang == "zh":
        return [
            ("home", "首页", f"{base}/zh/"),
            ("getting-started", "快速开始", f"{base}/zh/getting-started/"),
            ("algorithms", "算法规格", f"{base}/zh/algorithms/"),
            ("examples", "应用案例", f"{base}/zh/examples/"),
            ("research", "性能研究", f"{base}/zh/research/"),
            ("articles", "技术文章", f"{base}/zh/articles/"),
            ("about", "关于项目", f"{base}/zh/about/"),
        ]
    return [
        ("home", "Home", f"{base}/"),
        ("getting-started", "Getting Started", f"{base}/getting-started/"),
        ("algorithms", "Algorithms", f"{base}/algorithms/"),
        ("examples", "Examples", f"{base}/examples/"),
        ("research", "Research", f"{base}/research/"),
        ("articles", "Articles", f"{base}/articles/"),
        ("about", "About", f"{base}/about/"),
    ]


def render_perf_explorer(base: str, lang: str, *, allow_t2: bool, heading: str, subcopy: str) -> str:
    is_zh = lang == "zh"
    src = f"{base}/data/sorting-benchmark.json"
    mode_html = ""
    if allow_t2:
        mode_html = f"""
      <div class="control-group">
        <span class="control-label">{"实验类型" if is_zh else "Workload"}</span>
        <div class="segmented" role="group" aria-label="{"选择实验类型" if is_zh else "Select workload"}">
          <button type="button" data-ctrl="mode" data-value="t1" aria-pressed="true">{"合成间接排序 (T1)" if is_zh else "Synthetic Sort (T1)"}</button>
          <button type="button" data-ctrl="mode" data-value="t2" aria-pressed="false">{"TOPSIS 排名阶段 (T2)" if is_zh else "TOPSIS Ranking (T2)"}</button>
        </div>
      </div>"""

    t2_select_html = ""
    if allow_t2:
        t2_opts = [
            ("real_1m_random", "real_1m_random (1M, 50.02% adj.)"),
            ("real_1m_m8c6a_xxl", "real_1m_m8c6a_xxl (1M, 49.99% adj.)"),
            ("real_1m_grouped_ties", "real_1m_grouped_ties (1M, 49.54% adj.)"),
            ("real_1m_near_desc", "real_1m_near_desc (1M, 1.96% adj.)"),
            ("real_1m_desc_blocks", "real_1m_desc_blocks (1M, 0.003200%, V=32)"),
            ("real_100k_random", "real_100k_random (100K, 50.08% adj.)"),
            ("real_100k_near_desc", "real_100k_near_desc (100K, 1.96% adj.)"),
        ]
        opts_str = "".join(f'<option value="{v}">{html.escape(lbl)}</option>' for v, lbl in t2_opts)
        t2_select_html = f"""
      <div class="control-group" data-group="t2" hidden>
        <label class="control-label" for="t2-select-{lang}">{"真实 TOPSIS 得分数据集" if is_zh else "Real TOPSIS Score Dataset"}</label>
        <select id="t2-select-{lang}" class="control-select" data-ctrl="t2">{opts_str}</select>
      </div>"""

    dist_opts = [
        ("uniform_random", "均匀随机 uniform_random (50.0% 相邻逆序)" if is_zh else "Uniform random (50.0% adj. violations)"),
        ("descending", "完全降序 descending (V = 0，回退场景)" if is_zh else "Fully descending (V = 0, regression)"),
        ("ascending", "完全升序 ascending (100% 相邻逆序，回退场景)" if is_zh else "Fully ascending (100% adj., regression)"),
        ("near_descending_1pct", "近降序 1% 扰动 (~1.96% 相邻逆序)" if is_zh else "Near-descending 1% swaps (~1.96% adj.)"),
        ("near_descending_5pct", "近降序 5% 扰动 (~9.07% 相邻逆序)" if is_zh else "Near-descending 5% swaps (~9.07% adj.)"),
        ("near_descending_10pct", "近降序 10% 扰动 (~16.48% 相邻逆序)" if is_zh else "Near-descending 10% swaps (~16.48% adj.)"),
        ("ties_heavy", "大量重复值 ties_heavy (~46.89% 相邻逆序)" if is_zh else "Ties-heavy (100 buckets, ~46.89% adj.)"),
        ("all_equal", "全相等 all_equal (V = 0，回退场景)" if is_zh else "All-equal (V = 0, regression)"),
    ]
    dist_opts_str = "".join(f'<option value="{v}">{html.escape(lbl)}</option>' for v, lbl in dist_opts)

    presets = [
        ("random-1m", "1M 均匀随机 (14.56×)" if is_zh else "1M Uniform Random (14.56×)"),
        ("near-desc-1m", "1M 近降序 1%" if is_zh else "1M Near-Descending 1%"),
        ("descending-1m", "回退：完全降序 (V=0)" if is_zh else "Regression: Descending (V=0)"),
        ("all-equal-1m", "回退：全相等 (V=0)" if is_zh else "Regression: All-Equal (V=0)"),
    ]
    if allow_t2:
        presets.append(("topsis-1m", "真实 TOPSIS 排名阶段 (4.86×)" if is_zh else "Real TOPSIS Ranking (4.86×)"))
    preset_html = "".join(
        f'<button type="button" class="preset-btn" data-preset="{pid}" aria-pressed="{"true" if pid == "random-1m" else "false"}">{html.escape(lbl)}</button>'
        for pid, lbl in presets
    )

    report_url = (
        f"{REPO_URL}/blob/main/docs/research/sorting-performance.zh-CN.md"
        if is_zh
        else f"{REPO_URL}/blob/main/docs/research/sorting-performance.md"
    )
    data_url = f"{REPO_URL}/blob/main/docs/research/sorting-data/README.md"

    return f"""
  <div class="perf-explorer" data-perf-explorer data-source="{src}" data-lang="{lang}" data-allow-t2="{"true" if allow_t2 else "false"}">
    <div class="perf-top-bar">
      <div>
        <h3 style="margin-block-end:0.25rem">{html.escape(heading)}</h3>
        <p style="margin:0;font-size:0.9rem;color:var(--ink-muted)">{html.escape(subcopy)}</p>
      </div>
      <div class="perf-scope-badge" aria-label="{"基准范围标注" if is_zh else "Benchmark scope"}">
        <span>Blood 0.0.23 / 0.0.24</span>
        <span>Windows 11 x86-64</span>
        <span>{"有限 f64 得分" if is_zh else "Finite f64 scores"}</span>
        <span>{"u64 间接索引排序" if is_zh else "Indirect u64 index sorting"}</span>
      </div>
    </div>

    <div class="perf-controls">
      {mode_html}
      <div class="control-group">
        <span class="control-label">{"Blood 编译器版本" if is_zh else "Blood Compiler"}</span>
        <div class="segmented" role="group" aria-label="{"选择 Blood 版本" if is_zh else "Select Blood compiler version"}">
          <button type="button" data-ctrl="version" data-value="0.0.23" aria-pressed="false">0.0.23</button>
          <button type="button" data-ctrl="version" data-value="0.0.24" aria-pressed="true">0.0.24</button>
        </div>
      </div>

      <div class="control-group" data-group="size">
        <span class="control-label">{"元素规模 n" if is_zh else "Input Size (n)"}</span>
        <div class="segmented" role="group" aria-label="{"选择元素规模" if is_zh else "Select input size"}">
          <button type="button" data-ctrl="n" data-value="100000" aria-pressed="false">100K</button>
          <button type="button" data-ctrl="n" data-value="1000000" aria-pressed="true">1M</button>
        </div>
      </div>

      <div class="control-group" data-group="dist">
        <label class="control-label" for="dist-select-{lang}-{"full" if allow_t2 else "home"}">{"输入分布" if is_zh else "Input Distribution"}</label>
        <select id="dist-select-{lang}-{"full" if allow_t2 else "home"}" class="control-select" data-ctrl="dist">{dist_opts_str}</select>
      </div>
      {t2_select_html}
    </div>

    <div class="preset-row" aria-label="{"快捷场景切换" if is_zh else "Quick scenarios"}">
      {preset_html}
    </div>

    <p data-perf-scope style="margin:0 0 0.5rem;font-size:0.84rem;font-weight:600;color:var(--ink-muted)"></p>
    <p data-perf-error hidden style="color:var(--bm-red);font-weight:600"></p>

    <div class="perf-kpis" data-perf-kpis aria-live="polite"></div>
    <div class="perf-callout" data-perf-callout aria-live="polite"></div>

    <div class="chart-host" data-perf-chart></div>

    <div tabindex="0" role="region" aria-labelledby="perf-tbl-cap-{lang}-{"full" if allow_t2 else "home"}" class="table-wrapper">
      <table>
        <caption id="perf-tbl-cap-{lang}-{"full" if allow_t2 else "home"}" data-perf-caption></caption>
        <thead>
          <tr>
            <th scope="col">{"排序策略" if is_zh else "Strategy"}</th>
            <th scope="col" class="num">{"中位数 (ms)" if is_zh else "Median (ms)"}</th>
            <th scope="col" class="num">{"P25–P75 (ms)" if is_zh else "P25–P75 (ms)"}</th>
            <th scope="col" class="num">{"相对 S3 配对几何加速比 [95% CI]" if is_zh else "Paired Geomean vs S3 [95% CI]"}</th>
            <th scope="col" class="num">{"中位数直接比" if is_zh else "Ratio of Medians"}</th>
            <th scope="col" class="num">{"峰值内存（相对 baseline）" if is_zh else "Peak RSS (Δ vs baseline)"}</th>
          </tr>
        </thead>
        <tbody data-perf-tbody></tbody>
      </table>
    </div>

    <div class="perf-footnote">
      <span>{"数据来源：docs/research/sorting-data/*.csv（每单元 10 轮独立进程配对计时；内存仅在 1M 三类分布各 5 进程实测，其余显示“未实测”）。" if is_zh else "Source: docs/research/sorting-data/*.csv (10 paired isolated rounds per timing cell; memory measured at 1M on 3 distributions only, 5 processes each; others marked Not measured)."}</span>
      <span>
        <a href="{report_url}" target="_blank" rel="noopener noreferrer">{"完整研究报告" if is_zh else "Full research report"}</a> ·
        <a href="{data_url}" target="_blank" rel="noopener noreferrer">{"公开聚合 CSV" if is_zh else "Public summary CSVs"}</a>
      </span>
    </div>
  </div>"""


def page_shell(
    *,
    base: str,
    lang: str,
    nav_id: str,
    page_path: str,
    alt_path: str,
    title: str,
    description: str,
    body_html: str,
    playground: bool = False,
    og_type: str = "website",
    extra_scripts: list[str] | None = None,
    json_ld: dict[str, Any] | None = None,
) -> str:
    is_zh = lang == "zh"
    html_lang = "zh-Hans" if is_zh else "en"
    og_locale = "zh_CN" if is_zh else "en_US"
    canonical = f"{CANONICAL_ORIGIN}{base}{page_path}"
    en_url = f"{CANONICAL_ORIGIN}{base}{alt_path if is_zh else page_path}"
    zh_url = f"{CANONICAL_ORIGIN}{base}{page_path if is_zh else alt_path}"
    og_img = f"{CANONICAL_ORIGIN}{base}/assets/brand/bloodmodel-social-preview.png"
    home_href = f"{base}/zh/" if is_zh else f"{base}/"
    lang_href = f"{base}{alt_path}"
    lang_btn_label = "English" if is_zh else "简体中文"
    lang_btn_aria = "Switch to English" if is_zh else "切换为简体中文"

    nav_li = []
    for nid, nlabel, nhref in nav_items(lang, base):
        cur = ' aria-current="page"' if nid == nav_id else ""
        nav_li.append(f'<li><a href="{nhref}"{cur}>{html.escape(nlabel)}</a></li>')

    if playground:
        label = "在线体验" if is_zh else "Playground"
        nav_li.insert(1, f'<li><a href="{playground_url(base, lang)}">{label}</a></li>')

    ld_script = ""
    if json_ld:
        ld_script = f'\n  <script type="application/ld+json">{json.dumps(json_ld, ensure_ascii=False)}</script>'

    scripts_html = f'<script src="{base}/assets/js/site.js" defer></script>'
    if extra_scripts:
        for sc in extra_scripts:
            scripts_html += f'\n  <script src="{base}/assets/js/{sc}" defer></script>'

    return f"""<!DOCTYPE html>
<html lang="{html_lang}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light dark">
  <script>try{{var s=localStorage.getItem("bm-color-scheme");if(s==="light"||s==="dark")document.querySelector('meta[name="color-scheme"]').content=s;}}catch(e){{}}</script>
  <title>{html.escape(title)}</title>
  <meta name="description" content="{html.escape(description, quote=True)}">
  <link rel="canonical" href="{canonical}">
  <link rel="alternate" hreflang="en" href="{en_url}">
  <link rel="alternate" hreflang="zh-Hans" href="{zh_url}">
  <link rel="alternate" hreflang="x-default" href="{en_url}">
  <link rel="icon" type="image/svg+xml" href="{base}/assets/brand/bloodmodel-icon.svg">
  <meta property="og:type" content="{og_type}">
  <meta property="og:site_name" content="BloodModel">
  <meta property="og:title" content="{html.escape(title, quote=True)}">
  <meta property="og:description" content="{html.escape(description, quote=True)}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:image" content="{og_img}">
  <meta property="og:locale" content="{og_locale}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{html.escape(title, quote=True)}">
  <meta name="twitter:description" content="{html.escape(description, quote=True)}">
  <meta name="twitter:image" content="{og_img}">
  <link rel="stylesheet" href="{base}/assets/css/main.css">{ld_script}
</head>
<body>
  <a class="skip-link" href="#main-content">{"跳至正文内容" if is_zh else "Skip to main content"}</a>

  <header class="site-header">
    <div class="container header-inner">
      <div class="brand-group">
        <a class="site-logo" href="{home_href}">
          <img src="{base}/assets/brand/bloodmodel-icon.svg" alt="" width="28" height="28">
          <span>Blood<span class="brand-accent">Model</span></span>
        </a>
        <a class="version-pill" href="{REPO_URL}/releases/tag/{RELEASE_TAG}" target="_blank" rel="noopener noreferrer">{RELEASE_TAG}</a>
      </div>

      <nav class="site-nav" aria-label="{"主导航" if is_zh else "Primary"}">
        <ul id="site-menu" class="nav-links">
          {"".join(nav_li)}
        </ul>

        <div class="header-actions">
          <a class="lang-switch" href="{lang_href}" hreflang="{"en" if is_zh else "zh-Hans"}" aria-label="{lang_btn_aria}">{lang_btn_label}</a>
          <button type="button" class="icon-btn theme-toggle" data-theme-toggle aria-label="{"切换明暗主题" if is_zh else "Toggle light or dark theme"}">
            <span class="icon-sun" aria-hidden="true">☀</span>
            <span class="icon-moon" aria-hidden="true">☾</span>
          </button>
          <a class="icon-btn" href="{REPO_URL}" target="_blank" rel="noopener noreferrer" aria-label="GitHub repository">
            <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>
            <span class="github-label">GitHub</span>
          </a>
          <button id="mobile-menu-btn" type="button" class="icon-btn menu-button" popovertarget="site-menu" popovertargetaction="toggle" aria-controls="site-menu" aria-expanded="false" aria-label="{"打开导航菜单" if is_zh else "Toggle navigation menu"}">
            <span aria-hidden="true">☰</span>
            <span class="menu-label">{"菜单" if is_zh else "Menu"}</span>
          </button>
        </div>
      </nav>
    </div>
  </header>

  <main id="main-content">
    {body_html}
  </main>

  <footer class="site-footer">
    <div class="container">
      <div class="footer-grid">
        <div>
          <a class="site-logo" href="{home_href}">
            <img src="{base}/assets/brand/bloodmodel-icon.svg" alt="" width="24" height="24">
            <span>Blood<span class="brand-accent">Model</span></span>
          </a>
          <p style="margin:0.65rem 0 0;max-inline-size:24rem">
            {"使用 Blood 原生编写的数学建模与多准则决策算法库。独立数值验证、运行时零外部依赖、面向可复现研究。" if is_zh else "Native mathematical modeling and multi-criteria decision making in Blood. Numerically verified, dependency-free at runtime, built for reproducible research."}
          </p>
        </div>

        <div>
          <h2 class="footer-heading">{"文档与指南" if is_zh else "Documentation"}</h2>
          <ul class="footer-list">
            <li><a href="{base}{"/zh/getting-started/" if is_zh else "/getting-started/"}">{"快速开始" if is_zh else "Getting Started"}</a></li>
            <li><a href="{base}{"/zh/algorithms/" if is_zh else "/algorithms/"}">{"算法规格" if is_zh else "Algorithms"}</a></li>
            <li><a href="{base}{"/zh/examples/" if is_zh else "/examples/"}">{"应用案例" if is_zh else "Examples"}</a></li>
            <li><a href="{REPO_URL}/blob/main/docs/api.md" target="_blank" rel="noopener noreferrer">{"API 参考 (GitHub)" if is_zh else "API Reference (GitHub)"}</a></li>
          </ul>
        </div>

        <div>
          <h2 class="footer-heading">{"研究与文章" if is_zh else "Research"}</h2>
          <ul class="footer-list">
            <li><a href="{base}{"/zh/articles/" if is_zh else "/articles/"}">{"全部技术文章" if is_zh else "Engineering Articles"}</a></li>
            <li><a href="{base}{"/zh/articles/spreadsheet-to-blood/" if is_zh else "/articles/spreadsheet-to-blood/"}">{"从表格到可复算 Blood 代码" if is_zh else "Spreadsheet to Blood"}</a></li>
            <li><a href="{base}{"/zh/research/" if is_zh else "/research/"}">{"性能研究与交互图表" if is_zh else "Performance Studies"}</a></li>
            <li><a href="{base}{"/zh/articles/sorting-a-million-scores-in-blood/" if is_zh else "/articles/sorting-a-million-scores-in-blood/"}">{"百万级排序实证文章" if is_zh else "Sorting a Million Scores"}</a></li>
          </ul>
        </div>

        <div>
          <h2 class="footer-heading">{"项目与开源" if is_zh else "Project"}</h2>
          <ul class="footer-list">
            <li><a href="{base}{"/zh/about/" if is_zh else "/about/"}">{"关于 BloodModel" if is_zh else "About BloodModel"}</a></li>
            <li><a href="{REPO_URL}" target="_blank" rel="noopener noreferrer">GitHub ({RELEASE_TAG})</a></li>
            <li><a href="{REPO_URL}/blob/main/LICENSE" target="_blank" rel="noopener noreferrer">MIT License</a></li>
            <li><a href="{lang_href}" hreflang="{"en" if is_zh else "zh-Hans"}">{lang_btn_label}</a></li>
          </ul>
        </div>
      </div>

      <div class="footer-bottom">
        <span>{"发起与维护：" if is_zh else "Initiated and maintained by "}<a href="{AUTHOR_URL}" target="_blank" rel="noopener noreferrer">snkh0111</a> · BloodModel {RELEASE_TAG} (Blood {BLOOD_PROD_VER}) · MIT License</span>
        <span>{"独立开源项目，非 Blood 官方项目，无第三方追踪或广告。" if is_zh else "Independent open-source project; not affiliated with or endorsed by Blood. Zero analytics or tracking."}</span>
      </div>
    </div>
  </footer>

  {scripts_html}
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Page builders (EN + ZH-CN)
# ---------------------------------------------------------------------------

QUICK_EXAMPLE_CODE = """namespace my_app

pub fn main() fails { std.sys.IoError, mcdm.MatrixError, mcdm.TopsisError } {
    provide { std.sys.Host } {
        let m = mcdm.DecisionMatrix {
            rows: 3,
            cols: 2,
            directions: [.Benefit, .Cost],
            values: [60.0, 100.0, 75.0, 130.0, 90.0, 140.0],
        }
        let auto = mcdm.entropy_topsis(m)?
        let equal = mcdm.topsis(auto.normalized, [1.0, 1.0])?
        assert equal.ranks == [1, 3, 1]
        assert auto.evaluation.ranks == [1, 3, 2]
        std.sys.Stdio.write_out(std.bytes.of_str(
            "entropy ranks: ${auto.evaluation.ranks[0]}, ${auto.evaluation.ranks[1]}, ${auto.evaluation.ranks[2]}\\n"
        ))?
    }
}"""

QUICK_EXAMPLE_OUTPUT = """Equal weights   [0.500000, 0.500000]  ->  A 0.500000 (#1), B 0.382782 (#3), C 0.500000 (#1)
Entropy weights [0.435815, 0.564185]  ->  A 0.564185 (#1), B 0.352908 (#3), C 0.435815 (#2)"""


def playground_url(base: str, lang: str) -> str:
    return f"{base}/playground/" + ("?lang=zh" if lang == "zh" else "")


def build_home_body(base: str, lang: str, playground: bool = False) -> str:
    launch = ""
    if playground:
        label = "在线体验" if lang == "zh" else "Launch Playground"
        launch = f'<a class="btn btn-primary" href="{playground_url(base, lang)}">{label}</a>'
    is_zh = lang == "zh"
    prefix = f"{base}/zh" if is_zh else base

    hero_html = f"""
  <section class="hero">
    <div class="container">
      <div class="hero-inner">
        <div>
          <span class="eyebrow">BloodModel {RELEASE_TAG} · Blood {BLOOD_PROD_VER}</span>
          <h1>Blood<span class="brand-accent">Model</span>
            <span class="hero-title-sub">{"原生 Blood 数学建模与多准则决策库" if is_zh else "Mathematical Modeling in Native Blood"}</span>
          </h1>
          <p class="lead">
            {"面向可复现科学计算与多准则决策分析（MCDM）的纯原生 Blood 算法库。零运行时外部依赖，对照 80 位 Python Decimal 独立验证，并提供可审计的性能基准研究。" if is_zh else "Native mathematical modeling and multi-criteria decision making in Blood. Dependency-free at runtime, cross-verified against an 80-digit Python Decimal reference, and backed by reproducible performance studies."}
          </p>
          <div class="cta-row">
            {launch}
            <a class="btn {"btn-secondary" if playground else "btn-primary"}" href="{prefix}/getting-started/">{"快速开始" if is_zh else "Get Started"}</a>
            <a class="btn btn-secondary" href="{prefix}/research/">{"探索性能研究" if is_zh else "Explore Research"}</a>
            <a class="btn btn-ghost" href="{REPO_URL}" target="_blank" rel="noopener noreferrer">{"查看 GitHub 仓库" if is_zh else "View on GitHub"}</a>
          </div>
          <div class="hero-meta">
            <span>{"最新版本：" if is_zh else "Latest release:"} {RELEASE_TAG}</span>
            <span>·</span>
            <span>{"运行时依赖：0" if is_zh else "Runtime deps: 0"}</span>
            <span>·</span>
            <span>MIT License</span>
          </div>
        </div>

        <div class="panel">
          <div style="font-family:var(--font-mono);font-size:0.78rem;color:var(--ink-faint);margin-block-end:0.35rem">
            {"安装（Blood 0.0.23）" if is_zh else "Install (Blood 0.0.23)"}
          </div>
          {render_code_block("blood pkg add github:snkh0111/BloodModel@v0.2.0 --path packages/mcdm\nblood pkg lock", "sh", f"home-install-{lang}", lang, "CLI")}
          <p style="margin:0.75rem 0 0;font-size:0.86rem;color:var(--ink-muted)">
            {"包含完整自适应排名调度（v0.2.0）。所有算法与基准代码均在 Linux 与 Windows CI 上自动验证。" if is_zh else "Ships with O(1)-space adaptive ranking (v0.2.0). Verified automatically on both Linux and Windows CI."}
          </p>
        </div>
      </div>

      <div class="metrics-grid" aria-label="{"可核实项目指标" if is_zh else "Verified project metrics"}">
        <div class="metric-card">
          <div class="metric-value">301</div>
          <div class="metric-label">{"独立数值验证用例" if is_zh else "301 validation cases"}</div>
          <div class="metric-note">{"对照 80 位 Python Decimal" if is_zh else "vs. 80-digit Python Decimal"}</div>
        </div>
        <div class="metric-card">
          <div class="metric-value">147,964</div>
          <div class="metric-label">{"项数值检查（0 失败）" if is_zh else "147,964 numerical checks"}</div>
          <div class="metric-note">{"含 47 组数学性质对照" if is_zh else "0 failures · 47 property pairs"}</div>
        </div>
        <div class="metric-card">
          <div class="metric-value">66</div>
          <div class="metric-label">{"项自动化 Blood 测试" if is_zh else "66 automated Blood tests"}</div>
          <div class="metric-note">{"VM + 原生双引擎通过" if is_zh else "Passing on VM & native engines"}</div>
        </div>
        <div class="metric-card">
          <div class="metric-value">276/276</div>
          <div class="metric-label">{"排名精确一致" if is_zh else "276/276 exact rank matches"}</div>
          <div class="metric-note">{"1e-12 非链式竞赛排名" if is_zh else "1e-12 non-chaining competition ranks"}</div>
        </div>
      </div>
    </div>
  </section>"""

    quick_section = f"""
  <section class="section">
    <div class="container">
      <div class="section-header">
        <span class="eyebrow">{"可运行代码" if is_zh else "Verified Example"}</span>
        <h2>{"三套设备的 Entropy-TOPSIS 快速示例" if is_zh else "Minimal Verified Blood Example"}</h2>
        <p class="lead" style="margin-block-end:0">
          {"直接取自项目固定验证基准（validation/case.csv）：同时对比用户等权 TOPSIS 与客观信息熵权 TOPSIS，无需二次归一化。" if is_zh else "Taken directly from the repository's fixed validation fixture (validation/case.csv): evaluates three devices across benefit and cost criteria with both equal weights and Shannon entropy weights."}
        </p>
      </div>
      <div class="grid-2">
        <div>
          {render_code_block(QUICK_EXAMPLE_CODE, "blood", f"home-example-{lang}", lang, "main.blood (Blood 0.0.23)")}
        </div>
        <div class="panel" style="display:flex;flex-direction:column;justify-content:space-between;gap:1rem">
          <div>
            <h3>{"预期数值输出" if is_zh else "Expected Output"}</h3>
            {render_code_block(QUICK_EXAMPLE_OUTPUT, "text", f"home-output-{lang}", lang, "stdout")}
            <p style="font-size:0.9rem;color:var(--ink-muted);margin-block:0.85rem 0">
              {"等权模式下设备 A 与 C 得分相同（0.500000，并列 #1，B 排 #3）；熵权法根据样本离散度将成本权重调整至 0.564185，使设备 A 以 0.564185 独占第 1 名。" if is_zh else "Under equal weights, devices A and C tie at 0.500000 (#1, with B at #3). Shannon entropy weighting assigns 0.564185 to cost based on sample dispersion, separating A (#1) from C (#2)."}
            </p>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:0.6rem">
            <a class="btn btn-secondary" href="{prefix}/getting-started/">{"完整接入步骤" if is_zh else "Full Setup Guide"}</a>
            <a class="btn btn-ghost" href="{prefix}/examples/">{"查看全部 3 个案例" if is_zh else "Browse All 3 Examples"}</a>
          </div>
        </div>
      </div>
    </div>
  </section>"""

    caps = [
        ("DecisionMatrix", "Decision Matrix", "决策矩阵与校验" if is_zh else "Decision Matrix",
         "行优先密集 f64 矩阵存储，支持 Benefit / Cost 指标方向，提供 0 基类型化错误契约（非有限值、范围溢出、全常数列校验）。" if is_zh else "Dense row-major f64 storage with explicit Benefit/Cost directions and zero-based typed error contracts for non-finite values, range overflow, and zero-variation matrices."),
        ("normalize", "Min-Max Normalization", "极差归一化" if is_zh else "Min-Max Normalization",
         "将效益型与成本型指标统一映射至 [0, 1]，自动标记常数列（constant 掩码）并保持原始列序，避免在下游重复归一化。" if is_zh else "Orients benefit and cost columns into [0, 1] while preserving column indices and tracking constant columns explicitly so downstream steps never double-normalize."),
        ("entropy_weights", "Entropy Weighting", "信息熵权法" if is_zh else "Entropy Weighting",
         "采用 Neumaier 补偿求和、精确 2 的幂次缩放与近均匀熵双路径抗抵消保护，从样本离散度稳健计算客观权重。" if is_zh else "Computes objective weights from sample dispersion using Neumaier compensated summation, exact power-of-two scaling, and dual-path near-uniform cancellation protection."),
        ("topsis", "TOPSIS", "TOPSIS 综合评价" if is_zh else "TOPSIS",
         "直接接收已归一化矩阵与自定义权重（支持 1e308 量级防溢出权重归一化），输出正负理想解距离 D+ / D-、贴近度得分与精确排名。" if is_zh else "Evaluates normalized matrices with overflow-safe weight normalization (safe even at 1e308), computing D+, D-, closeness scores, and exact non-chaining competition ranks."),
        ("entropy_topsis", "Entropy-TOPSIS", "Entropy-TOPSIS 流水线" if is_zh else "Entropy-TOPSIS",
         "单次校验并复用边界扫描，返回归一化矩阵、各列信息熵与 TOPSIS 评价结果，便于审计权重或复用不同偏好权重重算。" if is_zh else "Combines normalization, entropy weighting, and TOPSIS in one validated pass, returning intermediate normalized matrices and entropies for transparent sensitivity checks."),
        ("classify_sort_mode", "Adaptive Ranking", "自适应精确排名" if is_zh else "Adaptive Ranking",
         "v0.2.0 生产调度器：O(1) 额外空间扫描相邻降序违反率（V=0 跳过排序、≤5% 走 sort_by、其余走 sort_unstable_by），保留严格弱序与 1e-12 非链式竞赛排名。" if is_zh else "v0.2.0 O(1)-space adjacent-violation dispatcher (skip when V = 0, sort_by for ≤ 5%, sort_unstable_by otherwise) preserving exact IEEE-754 order and 1e-12 non-chaining ranks."),
    ]
    cap_cards = "".join(
        f'<article class="panel"><span class="cap-tag">{html.escape(sym)}</span>'
        f'<h3>{html.escape(title)}</h3>'
        f'<p style="margin:0;font-size:0.92rem;color:var(--ink-muted)">{html.escape(desc)}</p></article>'
        for sym, _en, title, desc in caps
    )

    cap_section = f"""
  <section class="section">
    <div class="container">
      <div class="section-header">
        <span class="eyebrow">{"核心能力" if is_zh else "Core Capabilities"}</span>
        <h2>{"数值稳健的 MCDM 模块化架构" if is_zh else "Numerically Careful MCDM Primitives"}</h2>
        <p class="lead" style="margin-block-end:0">
          {"所有模块位于 packages/mcdm，无外部运行时依赖，覆盖从输入矩阵校验到百万规模自适应排名的完整链路。" if is_zh else "Built in packages/mcdm with zero external runtime dependencies, covering every step from strict matrix validation to million-row adaptive ranking."}
        </p>
      </div>
      <div class="grid-3">{cap_cards}</div>
    </div>
  </section>"""

    research_section = f"""
  <section class="section">
    <div class="container">
      <div class="section-header">
        <span class="eyebrow">{"研究亮点" if is_zh else "Research Highlight"}</span>
        <h2>{"Sorting a Million Scores in Blood：百万级间接排序性能与内存权衡" if is_zh else "Sorting a Million Scores in Blood"}</h2>
        <p class="lead" style="margin-block-end:0">
          {"在 Blood 0.0.24、Windows 11 x86-64 单线程受控实验中，针对 1M 随机有限 f64 分数的 u64 间接索引排序，sort_by_key 相对 sort_by 取得 14.56× 配对几何平均加速（431.35 → 29.00 ms），但在有序输入上会回退且存在峰值内存开销。本结果严格限定于该排序负载，不代表 Blood 语言整体加速。" if is_zh else "Controlled Windows 11 x86-64 study on Blood 0.0.23 and 0.0.24 measuring indirect u64 index sorting over 1M finite f64 scores. sort_by_key reaches a 14.56× paired geometric-mean speedup over sort_by on uniform random scores (431.35 → 29.00 ms), with explicit memory trade-offs and monotone-input regressions. These results apply strictly to this sorting workload, not to Blood overall."}
        </p>
      </div>

      {render_perf_explorer(
          base,
          lang,
          allow_t2=False,
          heading="交互式排序性能对照（默认：Blood 0.0.24 · 1M 均匀随机）" if is_zh else "Interactive Indirect Sorting Explorer (Default: Blood 0.0.24 · 1M Uniform Random)",
          subcopy="切换编译器版本、规模与输入分布，直接核对公开聚合 CSV 中的实测中位数、配对几何加速比与 95% 置信区间。" if is_zh else "Switch Blood version, size, and score distribution to inspect measured medians, paired geometric-mean speedups, 95% CIs, and peak Working Set deltas directly from public CSVs.",
      )}

      <div style="margin-block-start:1.25rem;display:flex;flex-wrap:wrap;gap:0.75rem">
        <a class="btn btn-primary" href="{prefix}/articles/sorting-a-million-scores-in-blood/">{"阅读完整技术文章" if is_zh else "Read the Technical Article"}</a>
        <a class="btn btn-secondary" href="{prefix}/research/">{"进入完整研究与 TOPSIS 排名阶段数据" if is_zh else "Full Research & TOPSIS Ranking Data"}</a>
      </div>
    </div>
  </section>"""

    latest_pg_btn = ""
    if playground:
        latest_pg_btn = (
            f'<a class="btn btn-secondary" href="{playground_url(base, lang)}">'
            f'{"在线体验" if is_zh else "Try the Playground"}</a>'
        )
    latest_article_section = f"""
  <section class="section section-tight">
    <div class="container">
      <article class="panel" style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:1.25rem">
        <div style="flex:1 1 28rem;min-inline-size:0">
          <span class="eyebrow">{"最新技术文章 · 2026-12-28" if is_zh else "Latest Engineering Article · 2026-12-28"}</span>
          <h2 style="margin-block-end:0.45rem;font-size:clamp(1.25rem,2.2vw,1.6rem)">
            <a href="{prefix}/articles/spreadsheet-to-blood/" style="text-decoration:none;color:var(--ink)">
              {"同一组数据，为什么换个权重第一名就变了？用 Blood 和 WebAssembly 构建在线决策分析工具" if is_zh else "From a Spreadsheet to Reproducible Blood Code in the Browser"}
            </a>
          </h2>
          <p style="margin:0;color:var(--ink-muted);font-size:0.95rem">
            {"以三台设备的合成教学案例拆解熵权 TOPSIS 与主观赋权差异，并介绍 44,278 字节（未压缩 43.24 KiB）零导入 WebAssembly 模块如何在浏览器 Web Worker 中本地运行及生成独立复算代码。" if is_zh else "How a 43 KiB zero-import WebAssembly module compiled from native Blood 0.0.23 runs Entropy-TOPSIS in a browser Web Worker and exports reproducible standalone Blood projects."}
          </p>
        </div>
        <div style="display:flex;flex-wrap:wrap;gap:0.65rem;flex-shrink:0">
          <a class="btn btn-primary" href="{prefix}/articles/spreadsheet-to-blood/">{"阅读文章" if is_zh else "Read Article"}</a>
          {latest_pg_btn}
          <a class="btn btn-ghost" href="{prefix}/articles/">{"全部文章" if is_zh else "All Articles"}</a>
        </div>
      </article>
    </div>
  </section>"""

    return hero_html + latest_article_section + quick_section + cap_section + research_section


def build_getting_started_body(base: str, lang: str) -> str:
    is_zh = lang == "zh"
    pkg_blood = """Package {
    name: "my_app"
    version: "0.1.0"
    entry: "my_app.main"
    deps: [
        Dep {
            name: "mcdm"
            source: .Git {
                url: "https://github.com/snkh0111/BloodModel.git"
                tag: "v0.2.0"
                path: "packages/mcdm"
            }
        }
    ]
}"""
    repo_checks = """git clone https://github.com/snkh0111/BloodModel.git
cd BloodModel
blood check
blood lint
blood test --engine vm
blood test
python3 validation/compare.py"""

    return f"""
  <section class="section">
    <div class="container prose">
      <span class="eyebrow">{"快速开始" if is_zh else "Getting Started"}</span>
      <h1>{"安装与运行 BloodModel" if is_zh else "Getting Started with BloodModel"}</h1>
      <p class="lead">
        {"本指南说明环境要求、在独立 Blood 项目中接入 mcdm 包，以及运行仓库测试与 80 位 Python Decimal 数值校验的标准命令。" if is_zh else "Toolchain requirements, adding mcdm to a standalone Blood project, and running repository tests and 80-digit Python Decimal validation."}
      </p>

      <h2>{"1. 环境要求与版本区分" if is_zh else "1. Requirements & Version Distinction"}</h2>
      <ul>
        <li><strong>Blood</strong> <code>{BLOOD_PROD_VER}</code>{"（当前生产依赖的编译器版本）" if is_zh else " (production compiler version)"}</li>
        <li><strong>Clang</strong> <code>16+</code>{"（本地编译与原生测试所需；Windows 实测使用 LLVM/Clang 20.1.8 + MSVC + Windows SDK）" if is_zh else " (for native builds and tests; Windows verified with LLVM/Clang 20.1.8 + MSVC + Windows SDK)"}</li>
        <li><strong>Python</strong> <code>3.11+</code>{"（可选，仅用于跨语言 Decimal 验证与公开图表生成脚本）" if is_zh else " (optional; only for cross-language Decimal validation and reporting scripts)"}</li>
      </ul>
      <div class="notice">
        {"版本区分：BloodModel v0.2.0 是算法库最新正式发布标签（包含 O(1) 空间自适应排名）；Blood 0.0.23 是当前生产锁定的 Blood 编译器版本。" if is_zh else "Version distinction: BloodModel v0.2.0 is the latest released library tag (including O(1)-space adaptive ranking). Blood 0.0.23 is the compiler version."}
      </div>

      <h2>{"2. 通过 CLI 安装" if is_zh else "2. Install via CLI"}</h2>
      {render_code_block("blood pkg add github:snkh0111/BloodModel@v0.2.0 --path packages/mcdm\nblood pkg lock", "sh", f"gs-cli-{lang}", lang, "Shell")}

      <h2>{"3. 在 package.blood 中显式声明" if is_zh else "3. Declare Explicitly in package.blood"}</h2>
      <p>{"若需要锁定特定发布标签或提交，可直接写入 package.blood（如需固定提交，可将 tag 替换为 40 位 rev 哈希）：" if is_zh else "Blood has no central package registry yet. You can declare the Git dependency directly (or replace tag with a 40-hex commit rev):"}</p>
      {render_code_block(pkg_blood, "blood", f"gs-pkg-{lang}", lang, "package.blood")}
      <p style="font-size:0.9rem;color:var(--ink-muted)">
        {"Blood 0.0.23 限制说明：.Path 依赖仅适用于同一 workspace.blood 内部的成员包；独立项目请使用 https:// 的 .Git 依赖。" if is_zh else "Blood 0.0.23 limitation: .Path only resolves inside the same workspace.blood. Use .Git with an https:// URL for standalone projects."}
      </p>

      <h2>{"4. 最小完整示例" if is_zh else "4. Minimal Complete Example"}</h2>
      {render_code_block(QUICK_EXAMPLE_CODE, "blood", f"gs-ex-{lang}", lang, "main.blood")}
      {render_code_block("blood pkg lock\nblood check\nblood run my_app.main", "sh", f"gs-run-{lang}", lang, "Run")}

      <h2>{"5. 运行仓库完整验证" if is_zh else "5. Running Repository Verification"}</h2>
      {render_code_block(repo_checks, "sh", f"gs-verify-{lang}", lang, "Verification")}
      <p>
        {"更多 API 签名、错误枚举及平台说明，请参阅 GitHub 上的 " if is_zh else "For full type signatures and error enums, see "}
        <a href="{REPO_URL}/blob/main/docs/getting-started.md" target="_blank" rel="noopener noreferrer">docs/getting-started.md</a> ·
        <a href="{REPO_URL}/blob/main/docs/api.md" target="_blank" rel="noopener noreferrer">docs/api.md</a> ·
        <a href="{REPO_URL}/blob/main/docs/validation.md" target="_blank" rel="noopener noreferrer">docs/validation.md</a>.
      </p>
    </div>
  </section>"""


def build_algorithms_body(base: str, lang: str) -> str:
    is_zh = lang == "zh"
    return f"""
  <section class="section">
    <div class="container prose">
      <span class="eyebrow">{"算法与数值契约" if is_zh else "Algorithms & Numerical Contract"}</span>
      <h1>{"MCDM 数学规格与稳定性保障" if is_zh else "Mathematical Specifications & Numerical Stability"}</h1>
      <p class="lead">
        {"以下统一使用 n 表示待评价方案数（行，i ∈ {0, …, n − 1}），m 表示评价指标数（列，j ∈ {0, …, m − 1}），决策矩阵 X ∈ ℝⁿˣᵐ。" if is_zh else "Notation used consistently across BloodModel: n alternatives (rows, i ∈ {0, …, n − 1}) and m criteria (columns, j ∈ {0, …, m − 1}) forming decision matrix X ∈ ℝⁿˣᵐ."}
      </p>

      <h2>{"1. 极差同向归一化（mcdm.normalize）" if is_zh else "1. Min-Max Normalization (mcdm.normalize)"}</h2>
      <p>{"对每个非恒定指标列 j（xⱼᵐᵃˣ > xⱼᵐⁱⁿ），按方向将原始值映射至 [0, 1]：" if is_zh else "For each non-constant criterion j (x_max > x_min), raw values are oriented into [0, 1]:"}</p>
      <div class="math-block">
        Benefit: z<sub>ij</sub> = (x<sub>ij</sub> − x<sub>j</sub><sup>min</sup>) / (x<sub>j</sub><sup>max</sup> − x<sub>j</sub><sup>min</sup>)
        &nbsp;&nbsp;|&nbsp;&nbsp;
        Cost: z<sub>ij</sub> = (x<sub>j</sub><sup>max</sup> − x<sub>ij</sub>) / (x<sub>j</sub><sup>max</sup> − x<sub>j</sub><sup>min</sup>)
      </div>
      <p>{"若列为常数列（xⱼᵐᵃˣ == xⱼᵐⁱⁿ），则置 zᵢⱼ = 0.0 并记录 constant[j] = true；若全部列恒定则返回 MatrixError.NoVariation。" if is_zh else "Constant columns receive z_ij = 0.0 with constant[j] = true; if all columns have zero variation, normalize returns MatrixError.NoVariation."}</p>

      <h2>{"2. 信息熵权法（mcdm.entropy_weights）" if is_zh else "2. Shannon Entropy Weighting (mcdm.entropy_weights)"}</h2>
      <p>{"对每个活动列计算比例 pᵢⱼ = zᵢⱼ / Σᵢ zᵢⱼ，并令归一化信息熵 eⱼ ∈ [0, 1] 与差异系数 dⱼ = 1 − eⱼ：" if is_zh else "For each active column, compute proportions p_ij = z_ij / Σ_i z_ij, normalized Shannon entropy e_j ∈ [0, 1], and divergence d_j = 1 − e_j:"}</p>
      <div class="math-block">
        e<sub>j</sub> = −(1 / ln n) Σ<sub>i=0..n−1</sub> p<sub>ij</sub> ln p<sub>ij</sub>,
        &nbsp;&nbsp;
        w<sub>j</sub> = (1 − e<sub>j</sub>) / Σ<sub>k</sub> (1 − e<sub>k</sub>)
      </div>
      <ul>
        <li><strong>{"双路径抗抵消保护：" if is_zh else "Dual-path cancellation protection:"}</strong> {"近均匀列使用 KL 散度与 std.f64.fma + 12 阶 Horner 多项式 / log1p 计算 1 − eⱼ，避免有效数字抵消；近零熵列（d > 0.5）切换为补偿求和直接计算。" if is_zh else "Near-uniform columns evaluate n·D_KL(p ∥ U) with std.f64.fma and a 12th-order Horner polynomial / log1p; near-zero entropy columns (d > 0.5) use direct compensated Shannon summation."}</li>
        <li><strong>{"客观离散度语义：" if is_zh else "Dispersion, not preference:"}</strong> {"熵权反映样本列离散度，不代表人工偏好权重，工程决策建议与业务权重并列对比。" if is_zh else "Entropy weights measure sample dispersion rather than stakeholder preference and should be compared alongside domain weights."}</li>
      </ul>

      <h2>{"3. TOPSIS 与精确非链式排名（mcdm.topsis）" if is_zh else "3. TOPSIS & Non-Chaining Ranking (mcdm.topsis)"}</h2>
      <p>{"直接使用已归一化矩阵 Z（绝不二次归一化），加权理想解距离与相对贴近度为：" if is_zh else "Operates directly on NormalizedMatrix Z without double normalization:"}</p>
      <div class="math-block">
        d<sub>i</sub><sup>+</sup> = √(Σ<sub>j</sub> w<sub>j</sub> (1 − z<sub>ij</sub>)²),
        &nbsp;&nbsp;
        d<sub>i</sub><sup>−</sup> = √(Σ<sub>j</sub> w<sub>j</sub> z<sub>ij</sub>²),
        &nbsp;&nbsp;
        C<sub>i</sub> = d<sub>i</sub><sup>−</sup> / (d<sub>i</sub><sup>+</sup> + d<sub>i</sub><sup>−</sup>)
      </div>
      <ul>
        <li><strong>{"防溢出权重与精确 2 的幂次缩放：" if is_zh else "Overflow-safe weights & power-of-two scaling:"}</strong> {"权重先除以最大活动权重（即使 [1e308, 1e308] 也能安全归一化为 [0.5, 0.5]）；极小差值行（< 2⁻⁴⁵⁰）按 2⁶⁰⁰ / 2⁻⁶⁰⁰ 精确缩放防止下溢。" if is_zh else "Active weights are divided by the peak active weight before summation ([1e308, 1e308] → [0.5, 0.5]); rows with tiny gaps (< 2^-450) rescale by 2^600 / 2^-600."}</li>
        <li><strong>{"v0.2.0 自适应排序调度：" if is_zh else "v0.2.0 adaptive ranking dispatcher:"}</strong> {"O(1) 额外空间扫描相邻降序违反数 V：V = 0 跳过排序；0 < V ≤ ⌊(n − 1)/20⌋ 走 sort_by；超过 5% 提前退出走 sort_unstable_by。" if is_zh else "O(1)-space scan of adjacent violations V: skip sort when V = 0, sort_by when V ≤ floor((n − 1)/20), early exit to sort_unstable_by otherwise."}</li>
        <li><strong>{"严格弱序与 1e-12 非链式竞赛排名：" if is_zh else "Strict weak ordering & 1e-12 non-chaining ranks:"}</strong> {"排序比较器只做精确 IEEE-754 比较，绝不写入容差；排好序后逐项与名次组领跑者 leader 作差判定并列（1, 1, 3）。" if is_zh else "Sorting uses exact IEEE-754 comparisons with zero tolerance inside comparators, followed by a single pass against each rank group's leader (1, 1, 3)."}</li>
      </ul>

      <h2>{"4. 80 位 Python Decimal 交叉验证实测误差" if is_zh else "4. Observed Error vs. 80-Digit Python Decimal"}</h2>
      <p>{"数据直接来自 docs/research/data/validation_summary.csv（301 用例，147,964 项检查，0 失败）：" if is_zh else "Verified from docs/research/data/validation_summary.csv (301 cases, 147,964 checks, 0 failures):"}</p>
      <div tabindex="0" role="region" aria-labelledby="alg-err-cap" class="table-wrapper">
        <table>
          <caption id="alg-err-cap">{"跨语言数值误差汇总（对照 80 位 Python Decimal）" if is_zh else "Cross-language numerical accuracy summary (vs. 80-digit Python Decimal)"}</caption>
          <thead>
            <tr>
              <th scope="col">{"输出字段" if is_zh else "Field"}</th>
              <th scope="col" class="num">{"检查项数" if is_zh else "Checks"}</th>
              <th scope="col" class="num">{"最大绝对误差" if is_zh else "Max Abs Err"}</th>
              <th scope="col" class="num">{"最大相对误差" if is_zh else "Max Rel Err"}</th>
              <th scope="col" class="num">{"最大 ULP" if is_zh else "Max ULP"}</th>
              <th scope="col" class="num">{"失败数" if is_zh else "Failures"}</th>
            </tr>
          </thead>
          <tbody>
            <tr><th scope="row"><code>normalized</code></th><td class="num">78,401</td><td class="num">2.553e-16</td><td class="num">2.746e-16</td><td class="num">2</td><td class="num">0</td></tr>
            <tr><th scope="row"><code>entropy</code></th><td class="num">2,445</td><td class="num">2.008e-16</td><td class="num">3.460e-16</td><td class="num">3</td><td class="num">0</td></tr>
            <tr><th scope="row"><code>weights</code></th><td class="num">4,643</td><td class="num">1.708e-16</td><td class="num">6.333e-16</td><td class="num">4</td><td class="num">0</td></tr>
            <tr><th scope="row"><code>d_plus</code></th><td class="num">20,821</td><td class="num">1.960e-16</td><td class="num">7.017e-13</td><td class="num">3,491</td><td class="num">0</td></tr>
            <tr><th scope="row"><code>d_minus</code></th><td class="num">20,821</td><td class="num">1.500e-16</td><td class="num">5.823e-16</td><td class="num">4</td><td class="num">0</td></tr>
            <tr><th scope="row"><code>scores</code></th><td class="num">20,821</td><td class="num">2.305e-16</td><td class="num">4.869e-16</td><td class="num">4</td><td class="num">0</td></tr>
            <tr><th scope="row"><code>error_contract</code></th><td class="num">12</td><td class="num">0.000e+00</td><td class="num">0.000e+00</td><td class="num">0</td><td class="num">0</td></tr>
          </tbody>
        </table>
      </div>
      <p style="font-size:0.9rem;color:var(--ink-muted)">
        {"完整算法文档与学术参考文献见 GitHub：" if is_zh else "Full specifications and verified academic citations on GitHub: "}
        <a href="{REPO_URL}/blob/main/docs/algorithms/normalization.md" target="_blank" rel="noopener noreferrer">normalization.md</a> ·
        <a href="{REPO_URL}/blob/main/docs/algorithms/entropy-weighting.md" target="_blank" rel="noopener noreferrer">entropy-weighting.md</a> ·
        <a href="{REPO_URL}/blob/main/docs/algorithms/topsis.md" target="_blank" rel="noopener noreferrer">topsis.md</a> ·
        <a href="{REPO_URL}/blob/main/docs/algorithms/entropy-topsis.md" target="_blank" rel="noopener noreferrer">entropy-topsis.md</a> ·
        <a href="{REPO_URL}/blob/main/docs/algorithms/numerical-stability.md" target="_blank" rel="noopener noreferrer">numerical-stability.md</a>.
      </p>
    </div>
  </section>"""


def build_examples_body(base: str, lang: str) -> str:
    is_zh = lang == "zh"
    return f"""
  <section class="section">
    <div class="container">
      <div class="section-header">
        <span class="eyebrow">{"可复现示例" if is_zh else "Reproducible Examples"}</span>
        <h1>{"三个端到端 MCDM 应用案例" if is_zh else "End-to-End BloodModel Examples"}</h1>
        <p class="lead" style="margin-block-end:0">
          {"每个示例均包含原生 Blood 源码、自动化单元测试以及独立 Python Decimal 校验脚本。其中 supplier 与 sustainability 使用合成教学数据，不代表真实企业或城市。" if is_zh else "Every example ships with native Blood source code, automated tests, and independent Python Decimal verification. Both supplier and sustainability use synthetic teaching datasets."}
        </p>
      </div>

      <div class="grid-3">
        <article class="panel">
          <span class="cap-tag">validation/case.csv</span>
          <h2>equipment</h2>
          <p style="font-size:0.92rem;color:var(--ink-muted)">
            {"3 设备 × 2 指标（性能 + / 成本 −）的固定验证基准，演示单次归一化后对比等权 TOPSIS（A 与 C 并列 #1）与 Entropy-TOPSIS（A #1, C #2, B #3）。" if is_zh else "Fixed validation fixture (3 devices × 2 criteria: performance + and cost −). Compares equal weights (A & C tied #1) against Shannon entropy weights (A #1, C #2, B #3)."}
          </p>
          {render_code_block("blood run equipment.main\nblood run equipment.main -- validation/case.csv +-", "sh", f"ex-eq-{lang}", lang, "CLI")}
          <p style="margin-block:0.75rem 0"><a href="{REPO_URL}/blob/main/examples/equipment/equipment.blood" target="_blank" rel="noopener noreferrer">{"查看源码" if is_zh else "View source"} →</a></p>
        </article>

        <article class="panel">
          <span class="cap-tag">{"合成教学数据" if is_zh else "Synthetic Data"}</span>
          <h2>supplier</h2>
          <p style="font-size:0.92rem;color:var(--ink-muted)">
            {"6 供应商 × 5 指标（单价 −、交期 −、准时率 +、质检 +、售后 +）。对比等权、采购偏好权重 [0.30, 0.20, 0.20, 0.20, 0.10] 与熵权，展示高单价供应商 Vanguard 由 #2 降至 #4 的灵敏度变化。" if is_zh else "6 hypothetical suppliers × 5 criteria (price −, lead time −, on-time +, quality +, after-sales +). Compares equal, procurement preference [0.30, 0.20, 0.20, 0.20, 0.10], and entropy weights, showing Vanguard move from #2 to #4 under price priority."}
          </p>
          {render_code_block("blood run supplier.main\npython3 examples/supplier/verify.py --check-blood", "sh", f"ex-sup-{lang}", lang, "CLI")}
          <p style="margin-block:0.75rem 0"><a href="{REPO_URL}/blob/main/examples/supplier/README.md" target="_blank" rel="noopener noreferrer">{"查看说明与数据" if is_zh else "View guide & data"} →</a></p>
        </article>

        <article class="panel">
          <span class="cap-tag">{"合成教学数据" if is_zh else "Synthetic Data"}</span>
          <h2>sustainability</h2>
          <p style="font-size:0.92rem;color:var(--ink-muted)">
            {"6 虚拟城市 × 6 指标（人均 GDP +、PM2.5 −、可再生能源 +、用水量 −、绿地率 +、公共交通 +）。演示熵权法给离散度最高的指标（可再生能源 0.200065、绿地率 0.184792）赋予更高权重。" if is_zh else "6 hypothetical cities × 6 sustainability indicators (GDP +, PM2.5 −, renewables +, water use −, green space +, transit +). Shows entropy weighting emphasizing renewable share (0.200065) and green space (0.184792)."}
          </p>
          {render_code_block("blood run sustainability.main\npython3 examples/sustainability/verify.py --check-blood", "sh", f"ex-sus-{lang}", lang, "CLI")}
          <p style="margin-block:0.75rem 0"><a href="{REPO_URL}/blob/main/examples/sustainability/README.md" target="_blank" rel="noopener noreferrer">{"查看说明与数据" if is_zh else "View guide & data"} →</a></p>
        </article>
      </div>
    </div>
  </section>"""


def build_research_body(base: str, lang: str) -> str:
    is_zh = lang == "zh"
    prefix = f"{base}/zh" if is_zh else base
    sort_rep = f"{REPO_URL}/blob/main/docs/research/sorting-performance.zh-CN.md" if is_zh else f"{REPO_URL}/blob/main/docs/research/sorting-performance.md"
    adap_rep = f"{REPO_URL}/blob/main/docs/research/adaptive-ranking.zh-CN.md" if is_zh else f"{REPO_URL}/blob/main/docs/research/adaptive-ranking.md"

    return f"""
  <section class="section">
    <div class="container">
      <div class="section-header">
        <span class="eyebrow">{"可复现性能研究" if is_zh else "Reproducible Performance Research"}</span>
        <h1>{"百万规模排序与自适应排名实证研究" if is_zh else "Empirical Studies in Native Blood"}</h1>
        <p class="lead" style="margin-block-end:0">
          {"BloodModel 发布了两项面向单线程 Windows 11（AMD Ryzen 9 8945HX）的可复现性能研究，配套脱敏聚合 CSV/JSON 数据集、Schema 校验器、确定性图表生成器与零依赖 Blood 最小复现程序。独立 Linux 物理机复现尚待开展。" if is_zh else "BloodModel publishes two reproducible single-threaded Windows 11 (AMD Ryzen 9 8945HX) empirical studies with whitelisted summary CSV/JSON datasets, strict schema validators, deterministic figure generators, and standalone Blood reproductions. Dedicated bare-metal Linux performance reproduction remains pending."}
        </p>
      </div>

      {render_perf_explorer(
          base,
          lang,
          allow_t2=True,
          heading="交互式排序与 TOPSIS 排名阶段数据浏览器（T1 + T2 + 峰值内存）" if is_zh else "Interactive Sorting & TOPSIS Ranking-Phase Explorer (T1 + T2 + Peak Memory)",
          subcopy="支持在合成间接排序（T1）与真实 TOPSIS 排名阶段（T2）间切换；所有数字直接读取自 docs/research/sorting-data/ 公开 CSV，未实测内存的场景严格标为“未实测”。" if is_zh else "Switch between Synthetic Indirect Sorting (T1) and Real TOPSIS Ranking Phase (T2). Every value is generated directly from docs/research/sorting-data/*.csv; unmeasured memory cells strictly display Not measured.",
      )}
    </div>
  </section>

  <section class="section">
    <div class="container">
      <div class="grid-2">
        <article class="panel">
          <span class="cap-tag">{"研究 2 · 0.0.23 vs 0.0.24" if is_zh else "Study 2 · 0.0.23 vs 0.0.24"}</span>
          <h2>{"Blood 百万级分数排序：性能与内存权衡" if is_zh else "Sorting a Million Scores in Blood"}</h2>
          <p style="font-size:0.93rem;color:var(--ink-muted)">
            {"采集 1,280 条合成排序计时、560 条真实 TOPSIS 排名阶段计时与 150 条独立进程峰值内存探测。验证 sort_by_key 在百万随机有限 f64 间接排序上相对 sort_by 的 14.56× 加速与 +30.57 MiB 内存权衡，以及在单调/常值分布上的明确回退。" if is_zh else "1,280 synthetic indirect-sort timings, 560 real TOPSIS ranking-phase timings, and 150 isolated-process peak-memory probes quantifying sort_by_key's 14.56× speedup on 1M random scores, +30.57 MiB descriptive Peak RSS delta, and monotone-input regressions."}
          </p>
          <p style="margin-block:0.75rem 0;display:flex;flex-wrap:wrap;gap:0.65rem">
            <a href="{prefix}/articles/sorting-a-million-scores-in-blood/">{"阅读技术文章" if is_zh else "Read article"}</a> ·
            <a href="{sort_rep}" target="_blank" rel="noopener noreferrer">{"完整研究报告 (GitHub)" if is_zh else "Full report (GitHub)"}</a> ·
            <a href="{REPO_URL}/blob/main/benchmarks/cross-language/profiling/sorting/minimal/README.md" target="_blank" rel="noopener noreferrer">{"最小 Blood 复现" if is_zh else "Minimal repro"}</a>
          </p>
        </article>

        <article class="panel">
          <span class="cap-tag">{"研究 1 · 已合入 v0.2.0" if is_zh else "Study 1 · Shipped in v0.2.0"}</span>
          <h2>{"Blood 中的自适应排名（Adaptive Ranking）" if is_zh else "Adaptive Ranking in Blood"}</h2>
          <p style="font-size:0.93rem;color:var(--ink-muted)">
            {"在千万元素矩阵剖析中定位 1M × 10 TOPSIS 排序瓶颈，设计并验证了 O(1) 空间相邻违反率调度器（5% 经验阈值 + V=0 跳过排序快路径），使 1M × 10 端到端 TOPSIS 相对 BloodModel 自身旧版稳定排序提速 2.671×（295.50 → 113.23 ms）。" if is_zh else "Profiled 10M-element TOPSIS matrices, diagnosed indirect sort_by overhead and sort_unstable_by regressions on nearly sorted scores, and shipped v0.2.0's O(1)-space 5% adaptive dispatcher (2.671× end-to-end speedup over BloodModel's own prior stable sort)."}
          </p>
          <p style="margin-block:0.75rem 0;display:flex;flex-wrap:wrap;gap:0.65rem">
            <a href="{adap_rep}" target="_blank" rel="noopener noreferrer">{"完整研究报告 (GitHub)" if is_zh else "Full report (GitHub)"}</a> ·
            <a href="{REPO_URL}/blob/main/docs/research/data/README.md" target="_blank" rel="noopener noreferrer">{"公开汇总数据" if is_zh else "Public summary data"}</a> ·
            <a href="{REPO_URL}/blob/main/docs/research/reproduction.md" target="_blank" rel="noopener noreferrer">{"复现指南" if is_zh else "Reproduction guide"}</a>
          </p>
        </article>
      </div>

      <div class="section-header" style="margin-block-start:2.5rem">
        <h2>{"精选公开研究图表" if is_zh else "Selected Reproducible Figures"}</h2>
        <p style="margin:0;color:var(--ink-muted)">{"以下矢量图均由仓库公开聚合 CSV 确定性生成。" if is_zh else "All vector figures below are deterministically generated from public summary CSVs in the repository."}</p>
      </div>

      <div class="figure-gallery">
        <figure class="article-figure" style="margin:0">
          <img src="{base}/assets/research/sorting-figures/01_random_1m_sorting.svg" alt="{"1M 随机有限 f64 间接索引排序对比" if is_zh else "1M uniform random indirect f64 index sort comparing Blood 0.0.23 and 0.0.24"}">
          <figcaption>{"图 1：Blood 0.0.23 与 0.0.24 在 1M 均匀随机分布下的间接排序耗时对比。" if is_zh else "Figure 1: 1M uniform random indirect f64 index sorting on Blood 0.0.23 vs. 0.0.24."}</figcaption>
        </figure>
        <figure class="article-figure" style="margin:0">
          <img src="{base}/assets/research/sorting-figures/02_distribution_speedup_heatmap.svg" alt="{"8 种分布加速与回退热力图" if is_zh else "Speedup and regression heatmap across all 8 distributions on Blood 0.0.24"}">
          <figcaption>{"图 2：Blood 0.0.24 下 8 种输入分布的加速比与单调输入回退热力图。" if is_zh else "Figure 2: Speedup and regression heatmap across all 8 distributions on Blood 0.0.24."}</figcaption>
        </figure>
        <figure class="article-figure" style="margin:0">
          <img src="{base}/assets/research/sorting-figures/06_runtime_vs_memory_tradeoff.svg" alt="{"排序耗时与峰值内存权衡" if is_zh else "Runtime vs descriptive Peak RSS delta trade-off at n=1,000,000"}">
          <figcaption>{"图 3：n = 1,000,000 下的耗时与描述性峰值工作集增量权衡（仅已测三类分布）。" if is_zh else "Figure 3: Runtime vs. descriptive Peak RSS delta at n = 1,000,000 (measured on 3 distributions)."}</figcaption>
        </figure>
        <figure class="article-figure" style="margin:0">
          <img src="{base}/assets/research/figures/07_production_before_after.svg" alt="{"v0.2.0 自适应排名合入前后生产 API 加速比" if is_zh else "Production API speedup comparing v0.2.0 adaptive ranking against original stable sort"}">
          <figcaption>{"图 4：BloodModel v0.2.0 自适应排名相对自身原稳定排序的生产 API 对比。" if is_zh else "Figure 4: BloodModel v0.2.0 adaptive ranking vs. BloodModel's own prior stable sort."}</figcaption>
        </figure>
      </div>
    </div>
  </section>"""


def build_articles_index_body(base: str, lang: str, article_titles: dict[str, dict[str, str]], playground: bool = False) -> str:
    is_zh = lang == "zh"
    cards: list[str] = []
    for art in ARTICLES:
        slug = art["slug"]
        en_href = f"{base}/articles/{slug}/"
        zh_href = f"{base}/zh/articles/{slug}/"
        primary_href = zh_href if is_zh else en_href
        secondary_href = en_href if is_zh else zh_href
        title = article_titles[slug][lang]
        meta = art["card_meta_zh"] if is_zh else art["card_meta_en"]
        summary = art["summary_zh"] if is_zh else art["summary_en"]
        pg_btn = ""
        if playground and art.get("show_playground_cta"):
            pg_btn = (
                f'<a class="btn btn-secondary" href="{playground_url(base, lang)}">'
                f'{"在线体验" if is_zh else "Try the Playground"}</a>'
            )
        cards.append(f"""
      <article class="panel" style="margin-block:1.5rem">
        <div style="font-family:var(--font-mono);font-size:0.78rem;color:var(--ink-faint);margin-block-end:0.45rem">
          {html.escape(meta)}
        </div>
        <h2 style="margin-block-start:0;border:0;padding:0">
          <a href="{primary_href}" style="text-decoration:none;color:var(--ink)">
            {html.escape(title)}
          </a>
        </h2>
        <p style="color:var(--ink-muted)">
          {html.escape(summary)}
        </p>
        <div style="display:flex;flex-wrap:wrap;gap:0.75rem;align-items:center">
          <a class="btn btn-primary" href="{primary_href}">{"阅读正文" if is_zh else "Read Article"}</a>
          {pg_btn}
          <a class="btn btn-ghost" href="{secondary_href}">{"English Version" if is_zh else "阅读简体中文版"}</a>
        </div>
      </article>""")

    return f"""
  <section class="section">
    <div class="container prose">
      <span class="eyebrow">{"技术文章" if is_zh else "Technical Articles"}</span>
      <h1>{"工程实证与性能剖析文章" if is_zh else "First-Party Engineering Articles"}</h1>
      <p class="lead">
        {"所有文章均以 BloodModel 公开源码、验证基准与脱敏聚合数据为依据，提供中英文独立版本并可从仓库完全复现。" if is_zh else "Technical articles grounded directly in BloodModel's public source code, numerical validation suite, and whitelisted benchmark datasets."}
      </p>
      {"".join(cards)}
    </div>
  </section>"""


def build_article_page_body(
    base: str,
    lang: str,
    article: dict[str, Any],
    title: str,
    article_html: str,
    playground: bool = False,
) -> str:
    is_zh = lang == "zh"
    slug = article["slug"]
    prefix = f"{base}/zh" if is_zh else base
    alt_href = (
        f"{base}/articles/{slug}/"
        if is_zh
        else f"{base}/zh/articles/{slug}/"
    )
    articles_href = f"{prefix}/articles/"
    home_href = f"{prefix}/"
    about_href = f"{prefix}/about/"
    research_href = f"{prefix}/research/"
    eyebrow = article["eyebrow_zh"] if is_zh else article["eyebrow_en"]
    pub_date = article["publish_date"]
    tutorial_url = article["tutorial_zh"] if is_zh else article["tutorial_en"]

    extra_meta = []
    if article.get("show_research_link"):
        extra_meta.append(f'<span><a href="{research_href}">{"交互式数据图表" if is_zh else "Interactive Charts"}</a></span>')
    if tutorial_url:
        extra_meta.append(f'<span><a href="{tutorial_url}" target="_blank" rel="noopener noreferrer">{"完整实战教程" if is_zh else "Full Tutorial"}</a></span>')
    if playground and article.get("show_playground_cta"):
        extra_meta.append(f'<span><a href="{playground_url(base, lang)}">{"在线体验" if is_zh else "Try the Playground"}</a></span>')

    bottom_links = [
        f'<a class="btn btn-secondary" href="{articles_href}">{"← 返回文章列表" if is_zh else "← All Articles"}</a>',
        f'<a class="btn btn-ghost" href="{home_href}">{"返回官网首页" if is_zh else "Back to Home"}</a>',
    ]
    if playground and article.get("show_playground_cta"):
        bottom_links.insert(0, f'<a class="btn btn-primary" href="{playground_url(base, lang)}">{"在线体验 Playground" if is_zh else "Try the Playground"}</a>')
    if tutorial_url:
        bottom_links.append(f'<a class="btn btn-ghost" href="{tutorial_url}" target="_blank" rel="noopener noreferrer">{"配套教程 (GitHub)" if is_zh else "Companion Tutorial (GitHub)"}</a>')
    if article.get("show_research_link"):
        bottom_links.append(f'<a class="btn btn-ghost" href="{research_href}">{"交互式数据图表" if is_zh else "Interactive Charts"}</a>')

    return f"""
  <article class="section">
    <div class="container prose">
      <span class="eyebrow">{html.escape(eyebrow)}</span>
      <h1>{html.escape(title)}</h1>

      <div class="article-meta">
        <span>{"作者：" if is_zh else "Author: "}<a href="{AUTHOR_URL}" target="_blank" rel="noopener noreferrer">snkh0111</a> (<a href="{about_href}">{"关于项目" if is_zh else "About"}</a>)</span>
        <span>{"发布日期：" if is_zh else "Published: "}{pub_date}</span>
        <span>{"项目版本：" if is_zh else "Release: "}BloodModel {RELEASE_TAG}</span>
        <span><a href="{alt_href}">{"English Version" if is_zh else "简体中文版"}</a></span>
        <span><a href="{articles_href}">{"文章列表" if is_zh else "All Articles"}</a></span>
        {"".join(extra_meta)}
      </div>

      {article_html}

      <nav class="article-nav" aria-label="{"文章导航" if is_zh else "Article navigation"}">
        {"".join(bottom_links)}
      </nav>
    </div>
  </article>"""


def build_about_body(base: str, lang: str) -> str:
    is_zh = lang == "zh"
    en_bg = (
        'BloodModel was initiated by '
        f'<a href="{AUTHOR_URL}" target="_blank" rel="noopener noreferrer">snkh0111</a> '
        'to explore mathematical modeling and scientific computing in Blood. '
        'The project focuses on multi-criteria decision making, numerical reliability, '
        'and reproducible cross-language research.'
    )
    zh_bg = (
        f'BloodModel 由 <a href="{AUTHOR_URL}" target="_blank" rel="noopener noreferrer">snkh0111</a> '
        '发起并主导，确定项目的研究目标与路线决策，致力于探索使用 Blood 进行数学建模与科学计算，'
        '重点聚焦多准则决策、数值可靠性以及可复现的跨语言研究。'
    )
    return f"""
  <section class="section">
    <div class="container prose">
      <span class="eyebrow">{"关于项目" if is_zh else "About"}</span>
      <h1>{"关于 BloodModel" if is_zh else "About BloodModel"}</h1>
      <p class="lead">{zh_bg if is_zh else en_bg}</p>
      {f'<p style="color:var(--ink-muted)"><em>{en_bg}</em></p>' if is_zh else ""}

      <h2>{"维护者与项目原则" if is_zh else "Maintainer & Engineering Principles"}</h2>
      <ul>
        <li><strong>{"项目发起人与维护者：" if is_zh else "Project Lead & Maintainer:"}</strong> <a href="{AUTHOR_URL}" target="_blank" rel="noopener noreferrer">snkh0111</a></li>
        <li><strong>{"当前正式版本：" if is_zh else "Current Release:"}</strong> <a href="{REPO_URL}/releases/tag/{RELEASE_TAG}" target="_blank" rel="noopener noreferrer">BloodModel {RELEASE_TAG}</a>{"（生产编译器版本：Blood 0.0.23）" if is_zh else " (production compiler: Blood 0.0.23)"}</li>
        <li><strong>{"开源协议：" if is_zh else "License:"}</strong> <a href="{REPO_URL}/blob/main/LICENSE" target="_blank" rel="noopener noreferrer">MIT License</a></li>
        <li><strong>{"独立性声明：" if is_zh else "Independence:"}</strong> {"BloodModel 是独立维护的开源项目，并非 Blood 官方项目，也不代表任何机构赞助或官方背书。" if is_zh else "BloodModel is an independent open-source project and is not affiliated with, sponsored by, or officially endorsed by the Blood language project."}</li>
      </ul>

      <h2>{"开发透明度" if is_zh else "Development Transparency"}</h2>
      <p>
        {"BloodModel 由 snkh0111 发起并主导项目方向、研究目标与阶段决策。项目实现、实验分析与文档撰写过程中使用了 AI 辅助开发工具；所有算法源码、80 位 Python Decimal 参考验证、测试套件与脱敏聚合实验数据均已公开，供读者独立复核。" if is_zh else "BloodModel is initiated and led by snkh0111, who sets the project direction, research goals, and milestone decisions. AI-assisted development tools are used during implementation, experimental analysis, and documentation. All source code, 80-digit Python Decimal validation suites, tests, and public summary datasets are published for independent verification."}
      </p>

      <h2>{"相关链接" if is_zh else "Links"}</h2>
      <ul>
        <li><a href="{REPO_URL}" target="_blank" rel="noopener noreferrer">GitHub Repository — snkh0111/BloodModel</a></li>
        <li><a href="{REPO_URL}/blob/main/ROADMAP.md" target="_blank" rel="noopener noreferrer">ROADMAP.md</a> · <a href="{REPO_URL}/blob/main/CHANGELOG.md" target="_blank" rel="noopener noreferrer">CHANGELOG.md</a></li>
        <li><a href="{REPO_URL}/blob/main/CONTRIBUTING.md" target="_blank" rel="noopener noreferrer">CONTRIBUTING.md</a> · <a href="{REPO_URL}/blob/main/SECURITY.md" target="_blank" rel="noopener noreferrer">SECURITY.md</a></li>
        <li><a href="{BLOOD_URL}" target="_blank" rel="noopener noreferrer">Blood Language — anomalyco/blood</a></li>
      </ul>
    </div>
  </section>"""


def build_404_body(base: str) -> str:
    return f"""
  <section class="section">
    <div class="container prose" style="padding-block:2rem">
      <span class="eyebrow">HTTP 404</span>
      <h1>Page Not Found / 页面未找到</h1>
      <p class="lead">The requested path does not exist on the BloodModel documentation site. 请求的页面不存在。</p>
      <div class="cta-row">
        <a class="btn btn-primary" href="{base}/">Return to Home (English)</a>
        <a class="btn btn-secondary" href="{base}/zh/">返回首页（简体中文）</a>
        <a class="btn btn-ghost" href="{REPO_URL}" target="_blank" rel="noopener noreferrer">GitHub Repository</a>
      </div>
    </div>
  </section>"""


# ---------------------------------------------------------------------------
# Build orchestration
# ---------------------------------------------------------------------------


def write_page(out_dir: Path, rel_path: str, content: str) -> None:
    target = out_dir / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")


def build_site(out_dir: Path, base_path: str, playground_dir: Path | None = None) -> list[str]:
    base = base_path.rstrip("/")
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    playground = playground_dir is not None
    if playground_dir is not None:
        for name, data in published_files(playground_dir, base, CANONICAL_ORIGIN).items():
            dest = out_dir / "playground" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)

    # 1. Copy static CSS/JS
    shutil.copytree(SITE_ROOT / "static" / "css", out_dir / "assets" / "css")
    shutil.copytree(SITE_ROOT / "static" / "js", out_dir / "assets" / "js")

    # 2. Copy explicitly whitelisted brand & research assets only
    brand_dst = out_dir / "assets" / "brand"
    brand_dst.mkdir(parents=True, exist_ok=True)
    for fname in WHITELISTED_BRAND_ASSETS:
        shutil.copy2(REPO_ROOT / "docs" / "assets" / "brand" / fname, brand_dst / fname)

    sfig_dst = out_dir / "assets" / "research" / "sorting-figures"
    sfig_dst.mkdir(parents=True, exist_ok=True)
    for fname in WHITELISTED_SORTING_FIGURES:
        shutil.copy2(REPO_ROOT / "docs" / "research" / "sorting-figures" / fname, sfig_dst / fname)

    afig_dst = out_dir / "assets" / "research" / "figures"
    afig_dst.mkdir(parents=True, exist_ok=True)
    for fname in WHITELISTED_ADAPTIVE_FIGURES:
        shutil.copy2(REPO_ROOT / "docs" / "research" / "figures" / fname, afig_dst / fname)

    showcase_dst = out_dir / "assets" / "showcase"
    showcase_dst.mkdir(parents=True, exist_ok=True)
    for fname in WHITELISTED_SHOWCASE_IMAGES:
        shutil.copy2(REPO_ROOT / "docs" / "assets" / "showcase" / fname, showcase_dst / fname)

    # 3. Export audited CSV data to JSON
    bench_data = build_benchmark_json()
    data_dst = out_dir / "data" / "sorting-benchmark.json"
    data_dst.parent.mkdir(parents=True, exist_ok=True)
    data_dst.write_text(json.dumps(bench_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")

    # 4. Render technical articles
    rendered_articles: dict[str, dict[str, tuple[str, str]]] = {}
    article_titles: dict[str, dict[str, str]] = {}
    for art in ARTICLES:
        slug = art["slug"]
        en_md = (SITE_ROOT / "content" / art["en_source"]).read_text(encoding="utf-8")
        zh_md = (SITE_ROOT / "content" / art["zh_source"]).read_text(encoding="utf-8")
        en_title, en_html = render_markdown_article(en_md, base, "en")
        zh_title, zh_html = render_markdown_article(zh_md, base, "zh")
        rendered_articles[slug] = {"en": (en_title, en_html), "zh": (zh_title, zh_html)}
        article_titles[slug] = {"en": en_title, "zh": zh_title}

    software_ld = {
        "@context": "https://schema.org",
        "@type": "SoftwareSourceCode",
        "name": "BloodModel",
        "version": RELEASE_TAG,
        "description": "Native mathematical modeling and multi-criteria decision making library in Blood.",
        "codeRepository": REPO_URL,
        "programmingLanguage": "Blood",
        "license": "https://opensource.org/licenses/MIT",
        "author": {"@type": "Person", "name": "snkh0111", "url": AUTHOR_URL},
    }

    # 5. Define and emit all bilingual pages
    pages: list[tuple[Any, ...]] = [
        # English
        ("index.html", "en", "home", "/", "/zh/",
         "BloodModel — Mathematical Modeling in Native Blood",
         "Native mathematical modeling and multi-criteria decision making (MCDM) library in Blood. Numerically verified against 80-digit Python Decimal with reproducible performance research.",
         build_home_body(base, "en", playground), "website", ["perf-explorer.js"], software_ld),
        ("getting-started/index.html", "en", "getting-started", "/getting-started/", "/zh/getting-started/",
         "Getting Started — BloodModel",
         "Install BloodModel v0.2.0 in Blood 0.0.23, configure package.blood, and run automated tests and Decimal validation.",
         build_getting_started_body(base, "en"), "website", None, None),
        ("algorithms/index.html", "en", "algorithms", "/algorithms/", "/zh/algorithms/",
         "Algorithms & Numerical Stability — BloodModel",
         "Mathematical specifications for Min-Max normalization, Shannon entropy weighting, TOPSIS, adaptive ranking, and 80-digit Decimal error bounds.",
         build_algorithms_body(base, "en"), "website", None, None),
        ("examples/index.html", "en", "examples", "/examples/", "/zh/examples/",
         "Examples — BloodModel",
         "Runnable MCDM examples in Blood: equipment validation fixture, synthetic supplier evaluation, and synthetic urban sustainability ranking.",
         build_examples_body(base, "en"), "website", None, None),
        ("research/index.html", "en", "research", "/research/", "/zh/research/",
         "Research & Interactive Benchmarks — BloodModel",
         "Interactive sorting performance explorer and reproducible empirical studies on Blood 0.0.23 and 0.0.24.",
         build_research_body(base, "en"), "website", ["perf-explorer.js"], None),
        ("articles/index.html", "en", "articles", "/articles/", "/zh/articles/",
         "Technical Articles — BloodModel",
         "First-party technical articles grounded in BloodModel source code and reproducible benchmark datasets.",
         build_articles_index_body(base, "en", article_titles, playground), "website", None, None),
        ("about/index.html", "en", "about", "/about/", "/zh/about/",
         "About — BloodModel",
         "Background, maintainer attribution, engineering principles, and license for BloodModel.",
         build_about_body(base, "en"), "website", None, software_ld),

        # Simplified Chinese
        ("zh/index.html", "zh", "home", "/zh/", "/",
         "BloodModel — 原生 Blood 数学建模与多准则决策库",
         "使用 Blood 原生编写的数学建模与多准则决策（MCDM）算法库，经 80 位 Python Decimal 独立校验并附可复现性能研究。",
         build_home_body(base, "zh", playground), "website", ["perf-explorer.js"], software_ld),
        ("zh/getting-started/index.html", "zh", "getting-started", "/zh/getting-started/", "/getting-started/",
         "快速开始 — BloodModel",
         "在 Blood 0.0.23 中安装 BloodModel v0.2.0、配置 package.blood 并运行测试与 Decimal 数值验证。",
         build_getting_started_body(base, "zh"), "website", None, None),
        ("zh/algorithms/index.html", "zh", "algorithms", "/zh/algorithms/", "/algorithms/",
         "算法规格与数值稳定性 — BloodModel",
         "极差归一化、信息熵权法、TOPSIS、自适应精确排名及 80 位 Python Decimal 验证误差汇总。",
         build_algorithms_body(base, "zh"), "website", None, None),
        ("zh/examples/index.html", "zh", "examples", "/zh/examples/", "/examples/",
         "应用案例 — BloodModel",
         "三个可运行原生 Blood 多准则决策示例：equipment 基准校验、supplier 合成案例与 sustainability 合成案例。",
         build_examples_body(base, "zh"), "website", None, None),
        ("zh/research/index.html", "zh", "research", "/zh/research/", "/research/",
         "性能研究与交互式基准 — BloodModel",
         "交互式排序性能数据浏览器，覆盖 Blood 0.0.23/0.0.24 合成排序、真实 TOPSIS 排名阶段与独立进程峰值内存。",
         build_research_body(base, "zh"), "website", ["perf-explorer.js"], None),
        ("zh/articles/index.html", "zh", "articles", "/zh/articles/", "/articles/",
         "技术文章 — BloodModel",
         "基于 BloodModel 公开源码与可复现基准数据的原创技术文章。",
         build_articles_index_body(base, "zh", article_titles, playground), "website", None, None),
        ("zh/about/index.html", "zh", "about", "/zh/about/", "/about/",
         "关于 BloodModel",
         "BloodModel 项目背景、维护者署名、透明声明与 MIT 开源协议。",
         build_about_body(base, "zh"), "website", None, software_ld),
    ]

    for art in ARTICLES:
        slug = art["slug"]
        en_art_title, en_art_html = rendered_articles[slug]["en"]
        zh_art_title, zh_art_html = rendered_articles[slug]["zh"]
        en_ld = {
            "@context": "https://schema.org",
            "@type": "TechArticle",
            "headline": en_art_title,
            "inLanguage": "en",
            "datePublished": art["publish_date"],
            "author": {"@type": "Person", "name": "snkh0111", "url": AUTHOR_URL},
            "mainEntityOfPage": f"{CANONICAL_ORIGIN}{base}/articles/{slug}/",
            "image": f"{CANONICAL_ORIGIN}{base}/assets/brand/bloodmodel-social-preview.png",
        }
        zh_ld = {
            "@context": "https://schema.org",
            "@type": "TechArticle",
            "headline": zh_art_title,
            "inLanguage": "zh-Hans",
            "datePublished": art["publish_date"],
            "author": {"@type": "Person", "name": "snkh0111", "url": AUTHOR_URL},
            "mainEntityOfPage": f"{CANONICAL_ORIGIN}{base}/zh/articles/{slug}/",
            "image": f"{CANONICAL_ORIGIN}{base}/assets/brand/bloodmodel-social-preview.png",
        }
        pages.append((
            f"articles/{slug}/index.html", "en", "articles",
            f"/articles/{slug}/", f"/zh/articles/{slug}/",
            f"{en_art_title} — BloodModel",
            art["meta_desc_en"],
            build_article_page_body(base, "en", art, en_art_title, en_art_html, playground),
            "article", None, en_ld,
        ))
        pages.append((
            f"zh/articles/{slug}/index.html", "zh", "articles",
            f"/zh/articles/{slug}/", f"/articles/{slug}/",
            f"{zh_art_title} — BloodModel",
            art["meta_desc_zh"],
            build_article_page_body(base, "zh", art, zh_art_title, zh_art_html, playground),
            "article", None, zh_ld,
        ))

    emitted_routes: list[str] = []
    for rel, lang, nid, path, alt, ttl, desc, body, ogt, scripts, ld in pages:
        html_doc = page_shell(
            base=base,
            lang=lang,
            nav_id=nid,
            playground=playground,
            page_path=path,
            alt_path=alt,
            title=ttl,
            description=desc,
            body_html=body,
            og_type=ogt,
            extra_scripts=scripts,
            json_ld=ld,
        )
        write_page(out_dir, rel, html_doc)
        emitted_routes.append(path)

    # Custom 404.html
    html_404 = page_shell(
        base=base,
        lang="en",
        nav_id="",
        page_path="/404.html",
        alt_path="/zh/",
        title="404 Not Found — BloodModel",
        description="Requested page was not found on BloodModel.",
        body_html=build_404_body(base),
    )
    write_page(out_dir, "404.html", html_404)

    # robots.txt
    robots = (
        "User-agent: *\n"
        "Allow: /\n\n"
        f"Sitemap: {CANONICAL_ORIGIN}{base}/sitemap.xml\n"
    )
    write_page(out_dir, "robots.txt", robots)

    # sitemap.xml with hreflang alternates
    url_pairs: list[tuple[str, str, str]] = [
        ("/", "/zh/", PUBLISH_DATE),
        ("/getting-started/", "/zh/getting-started/", PUBLISH_DATE),
        ("/algorithms/", "/zh/algorithms/", PUBLISH_DATE),
        ("/examples/", "/zh/examples/", PUBLISH_DATE),
        ("/research/", "/zh/research/", PUBLISH_DATE),
        ("/articles/", "/zh/articles/", ARTICLES[0]["publish_date"]),
        ("/about/", "/zh/about/", PUBLISH_DATE),
    ]
    for art in ARTICLES:
        slug = art["slug"]
        url_pairs.append((f"/articles/{slug}/", f"/zh/articles/{slug}/", art["publish_date"]))
    sm_entries: list[str] = []
    for en_p, zh_p, lastmod in url_pairs:
        en_loc = f"{CANONICAL_ORIGIN}{base}{en_p}"
        zh_loc = f"{CANONICAL_ORIGIN}{base}{zh_p}"
        for loc in (en_loc, zh_loc):
            sm_entries.append(
                "  <url>\n"
                f"    <loc>{loc}</loc>\n"
                f"    <lastmod>{lastmod}</lastmod>\n"
                f'    <xhtml:link rel="alternate" hreflang="en" href="{en_loc}"/>\n'
                f'    <xhtml:link rel="alternate" hreflang="zh-Hans" href="{zh_loc}"/>\n'
                f'    <xhtml:link rel="alternate" hreflang="x-default" href="{en_loc}"/>\n'
                "  </url>"
            )
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
        + "\n".join(sm_entries)
        + "\n</urlset>\n"
    )
    write_page(out_dir, "sitemap.xml", sitemap)

    # .nojekyll so GitHub Pages serves static assets verbatim
    write_page(out_dir, ".nojekyll", "")

    return emitted_routes


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the BloodModel static website.")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT, help="Output directory")
    parser.add_argument("--base-path", default="/BloodModel", help="Subpath prefix for GitHub Pages (default: /BloodModel)")
    parser.add_argument("--playground-dir", type=Path, help="Standalone BloodModel/playground build directory")
    args = parser.parse_args()
    routes = build_site(args.out_dir, args.base_path, args.playground_dir)
    print(f"Built {len(routes)} routes into {args.out_dir} (base_path={args.base_path!r})")


if __name__ == "__main__":
    main()
