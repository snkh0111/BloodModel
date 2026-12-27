#!/usr/bin/env python3
"""Recursive privacy, link, SEO, metadata, and data-fidelity auditor for site/dist."""
from __future__ import annotations

import argparse
import csv
import json
import re
import struct
import sys
import zlib
from pathlib import Path
from typing import Any

from build import CANONICAL_ORIGIN
from playground_assets import is_link, published_files, read_tree

SITE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = SITE_ROOT.parent
DEFAULT_DIST = SITE_ROOT / "dist"

sys.path.insert(0, str(REPO_ROOT / "benchmarks" / "cross-language" / "reporting"))
from validate_sorting_data import FORBIDDEN_REGEXES as _BASE_FORBIDDEN_REGEXES  # noqa: E402

FORBIDDEN_NAME_PATTERNS = [
    re.compile(r"(^|/)AGENTS(\.override)?\.md$", re.IGNORECASE),
    re.compile(r"(^|/)HANDOFF\.md$", re.IGNORECASE),
    re.compile(r"(^|/)docs/reports(/|$)", re.IGNORECASE),
    re.compile(r"(^|/)(GOAL|PROMPT)[^/]*\.md$", re.IGNORECASE),
    re.compile(r"(^|/)\.(tools|blood)(/|$)", re.IGNORECASE),
    re.compile(r"\.jsonl$", re.IGNORECASE),
    re.compile(r"\.map$", re.IGNORECASE),
    re.compile(r"outreach-", re.IGNORECASE),
    re.compile(r"\.local\.json$", re.IGNORECASE),
]

FORBIDDEN_CONTENT_PATTERNS = list(_BASE_FORBIDDEN_REGEXES) + [
    ("token", re.compile(r"(?:ghp_|github_pat_)[A-Za-z0-9_]{20,}|BEGIN [A-Z ]*PRIVATE KEY")),
    ("internal_workflow_marker", re.compile(r"(?:REVIEW_" + r"PENDING|WAITING FOR HUMAN" + r" REVIEW|NEXT STAGE" + r" AUTHORIZED|Stage-" + r"Gate)", re.IGNORECASE)),
    ("analytics_tracker", re.compile(r"(?:google-analytics\.com|googletagmanager\.com|plausible\.io|hotjar\.com|doubleclick\.net)", re.IGNORECASE)),
]

TEXT_EXTS = {".html", ".css", ".js", ".mjs", ".svg", ".json", ".xml", ".txt"}


def extract_png_text_chunks(data: bytes) -> list[str]:
    """Read PNG tEXt / zTXt / iTXt metadata chunks to ensure zero private metadata."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return []
    pos = 8
    texts: list[str] = []
    while pos + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos : pos + 8])
        chunk = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"tEXt":
            texts.append(chunk.decode("latin-1", errors="replace"))
        elif ctype == b"zTXt" and b"\x00" in chunk:
            key, rest = chunk.split(b"\x00", 1)
            if len(rest) > 1:
                try:
                    raw = zlib.decompress(rest[1:]).decode("latin-1", errors="replace")
                    texts.append(f"{key.decode('latin-1', errors='replace')}:{raw}")
                except Exception:
                    pass
        elif ctype == b"iTXt":
            texts.append(chunk.decode("utf-8", errors="replace"))
    return texts


def _check_csv_parity(dist_dir: Path, issues: list[str]) -> None:
    bench_path = dist_dir / "data" / "sorting-benchmark.json"
    if not bench_path.exists():
        issues.append("Missing data/sorting-benchmark.json")
        return
    data = json.loads(bench_path.read_text(encoding="utf-8"))
    sdir = REPO_ROOT / "docs" / "research" / "sorting-data"

    # Verify T1 summary rows match CSV exactly
    with (sdir / "t1_summary.csv").open("r", encoding="utf-8", newline="") as f:
        t1_rows = list(csv.DictReader(f))
    for row in t1_rows:
        key = f"{row['compiler_version']}|{row['n']}|{row['distribution']}"
        got = data["t1_summary"].get(key, {}).get(row["strategy"])
        if not got:
            issues.append(f"Missing t1_summary entry: {key} {row['strategy']}")
            continue
        if abs(got["time_median_ms"] - float(row["time_median_ms"])) > 1e-9:
            issues.append(f"Mismatch t1_summary time_median_ms for {key} {row['strategy']}")

    # Verify T1 paired geomean ratios match CSV exactly
    with (sdir / "t1_strategy_ratios.csv").open("r", encoding="utf-8", newline="") as f:
        r1_rows = list(csv.DictReader(f))
    for row in r1_rows:
        key = f"{row['compiler_version']}|{row['n']}|{row['distribution']}"
        got = data["t1_ratios"].get(key, {}).get(row["ratio_name"])
        if not got:
            issues.append(f"Missing t1_ratios entry: {key} {row['ratio_name']}")
            continue
        if abs(got["paired_geomean_ratio"] - float(row["paired_geomean_ratio"])) > 1e-9:
            issues.append(f"Mismatch paired_geomean_ratio for {key} {row['ratio_name']}")

    # Verify memory contains ONLY the 3 measured distributions at 1M (6 version*dist keys)
    with (sdir / "memory_summary.csv").open("r", encoding="utf-8", newline="") as f:
        m_rows = list(csv.DictReader(f))
    expected_mem_keys = {f"{r['compiler_version']}|{r['distribution']}" for r in m_rows}
    actual_mem_keys = set(data["memory"].keys())
    if actual_mem_keys != expected_mem_keys:
        issues.append(f"Memory keys mismatch: expected {sorted(expected_mem_keys)}, got {sorted(actual_mem_keys)}")
    for row in m_rows:
        key = f"{row['compiler_version']}|{row['distribution']}"
        got = data["memory"].get(key, {}).get(row["strategy"])
        if not got or abs(got["delta_rss_vs_baseline_mib"] - float(row["delta_rss_vs_baseline_mib"])) > 1e-9:
            issues.append(f"Memory delta mismatch for {key} {row['strategy']}")


def audit_dist(dist_dir: Path, base_path: str, playground_dir: Path | None = None) -> dict[str, Any]:
    issues: list[str] = []
    base = base_path.rstrip("/")
    files_checked = 0
    html_checked = 0

    if not dist_dir.exists():
        return {"status": "FAIL", "files_checked": 0, "issues": [f"Missing dist directory: {dist_dir}"]}

    target_dir = dist_dir / "playground"
    if playground_dir is not None:
        try:
            if read_tree(target_dir) != published_files(playground_dir, base, CANONICAL_ORIGIN):
                issues.append("Playground output differs from the expected build")
        except (OSError, ValueError) as error:
            issues.append(f"Invalid Playground build: {error}")
    elif target_dir.exists():
        issues.append("Playground requires --playground-dir for verification")

    for path in sorted(dist_dir.rglob("*")):
        if is_link(path):
            issues.append(f"Unexpected link in dist: {path.name}")
            continue
        if not path.is_file():
            continue
        files_checked += 1
        rel = path.relative_to(dist_dir).as_posix()

        # 1. Filename audit
        for rx in FORBIDDEN_NAME_PATTERNS:
            if rx.search(rel):
                issues.append(f"Forbidden file in dist: {rel}")

        ext = path.suffix.lower()
        # 2. Text content audit
        if ext in TEXT_EXTS:
            text = path.read_text(encoding="utf-8")
            for label, rx in FORBIDDEN_CONTENT_PATTERNS:
                m = rx.search(text)
                if m:
                    issues.append(f"Forbidden pattern ({label}: {m.group(0)!r}) in {rel}")

            if ext == ".html":
                html_checked += 1
                # SEO / OG checks (skip canonical strictness only on 404 if needed, though 404 has full head too)
                for req in [
                    "<title>",
                    'name="description"',
                    'rel="canonical"',
                    'property="og:title"',
                    'property="og:description"',
                    'property="og:image"',
                    'name="twitter:card"',
                    'hreflang="en"',
                    'hreflang="zh-Hans"',
                ]:
                    if req not in text:
                        issues.append(f"Missing {req} in {rel}")

                # Internal subpath link & asset check
                for attr_m in re.finditer(r'(?:href|src|data-source)="([^"]+)"', text):
                    url = attr_m.group(1)
                    if url.startswith(("http://", "https://", "mailto:", "#")):
                        continue
                    if base and not url.startswith(base + "/") and url != base:
                        issues.append(f"Internal URL missing base_path {base!r}: {url} in {rel}")
                        continue
                    sub = url[len(base):] if base else url
                    sub = sub.split("#", 1)[0].split("?", 1)[0].lstrip("/")
                    if not sub or sub.endswith("/"):
                        target = dist_dir / sub / "index.html"
                    else:
                        target = dist_dir / sub
                        if target.is_dir():
                            target = target / "index.html"
                    if not target.exists():
                        issues.append(f"Broken internal reference {url!r} -> {target.relative_to(dist_dir).as_posix()} in {rel}")

        elif ext == ".wasm":
            binary = path.read_bytes().decode("latin-1")
            for label, rx in FORBIDDEN_CONTENT_PATTERNS:
                if rx.search(binary):
                    issues.append(f"Forbidden WASM content ({label}) in {rel}")

        elif ext == ".png":
            raw = path.read_bytes()
            for chunk_txt in extract_png_text_chunks(raw):
                for label, rx in FORBIDDEN_CONTENT_PATTERNS:
                    m = rx.search(chunk_txt)
                    if m:
                        issues.append(f"Forbidden PNG metadata ({label}) in {rel}")

    # 3. Required root files
    for req_file in ["index.html", "zh/index.html", "404.html", "robots.txt", "sitemap.xml", ".nojekyll"]:
        if not (dist_dir / req_file).exists():
            issues.append(f"Missing required dist file: {req_file}")

    # 4. CSV parity
    _check_csv_parity(dist_dir, issues)

    return {
        "status": "PASS" if not issues else "FAIL",
        "files_checked": files_checked,
        "html_checked": html_checked,
        "issues": issues,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit built BloodModel static site output.")
    parser.add_argument("--dist-dir", type=Path, default=DEFAULT_DIST)
    parser.add_argument("--base-path", default="/BloodModel")
    parser.add_argument("--playground-dir", type=Path, help="Standalone BloodModel/playground build directory")
    args = parser.parse_args()
    result = audit_dist(args.dist_dir, args.base_path, args.playground_dir)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if result["status"] != "PASS":
        sys.exit(1)


if __name__ == "__main__":
    main()
