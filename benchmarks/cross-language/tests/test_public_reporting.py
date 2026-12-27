"""Unit and reproducibility tests for public research reporting assets."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest

BENCH_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BENCH_ROOT.parents[1]
DATA_DIR = REPO_ROOT / "docs" / "research" / "data"
FIG_DIR = REPO_ROOT / "docs" / "research" / "figures"
RESEARCH_DIR = REPO_ROOT / "docs" / "research"
REPORTING_DIR = BENCH_ROOT / "reporting"

if str(REPORTING_DIR) not in sys.path:
    sys.path.insert(0, str(REPORTING_DIR))

import validate_public_data as vpd  # noqa: E402

LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
FORBIDDEN_REGEXES = (
    ("windows_user_path", re.compile(r"[A-Za-z]:\\\\?Users\\\\?[^\s\"'<>]+", re.IGNORECASE)),
    ("posix_home_path", re.compile(r"/(?:home|Users)/[A-Za-z0-9_.-]+")),
    ("internal_doc_ref", re.compile(r"(?:HANDOFF\.md|AGENTS\.override|docs/reports/|results/raw/)")),
    ("internal_stage_tag", re.compile(r"\bM8[A-Z]\.\d+[A-Z0-9-]*\b")),
    ("internal_status", re.compile(r"\b" + "REVIEW" + "_" + "PENDING" + r"\b")),
    ("file_uri", re.compile(r"file:///")),
)


class TestPublicReporting(unittest.TestCase):
    def test_public_data_validates_strictly(self) -> None:
        res = vpd.validate_data_dir(DATA_DIR)
        self.assertEqual(res["status"], "PASS", msg=json.dumps(res, indent=2))
        self.assertEqual(res["issues"], [])
        self.assertEqual(res["counts"]["validation_checks_sum"], 147964)

    def test_validator_rejects_bad_ci_and_private_paths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            shutil.copytree(DATA_DIR, tmp / "data")
            # Corrupt a CI bound in paired_ratios.csv
            pr_path = tmp / "data" / "paired_ratios.csv"
            lines = pr_path.read_text(encoding="utf-8").splitlines()
            cols = list(csv.reader([lines[0]]))[0]
            row = list(csv.reader([lines[1]]))[0]
            lo_idx = cols.index("ci_lower_95")
            row[lo_idx] = "999.0"
            lines[1] = ",".join(row)
            pr_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            res = vpd.validate_data_dir(tmp / "data")
            self.assertEqual(res["status"], "FAIL")
            self.assertTrue(any("CI violation" in msg for msg in res["issues"]))

            # Inject a valid JSON-escaped synthetic local path
            meta_p = tmp / "data" / "metadata.json"
            meta_p.write_text(meta_p.read_text(encoding="utf-8").replace("BloodModel", "C:\\\\Users\\\\example_user", 1), encoding="utf-8")
            res2 = vpd.validate_data_dir(tmp / "data")
            self.assertEqual(res2["status"], "FAIL")
            self.assertTrue(any("Forbidden pattern" in msg for msg in res2["issues"]))

    def test_all_10_figures_exist_and_regenerate_isolated(self) -> None:
        try:
            import matplotlib  # noqa: F401
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("matplotlib/numpy not installed")
        import generate_figures as gf  # noqa: E402

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "figs"
            stems = gf.generate_all(DATA_DIR, out)
            self.assertEqual(len(stems), 10)
            for s in stems:
                self.assertTrue((FIG_DIR / f"{s}.svg").exists(), f"Missing committed {s}.svg")
                self.assertTrue((FIG_DIR / f"{s}.png").exists(), f"Missing committed {s}.png")
                svg_txt = (out / f"{s}.svg").read_text(encoding="utf-8")
                self.assertNotIn("file:///", svg_txt)
                self.assertIsNone(re.search(r"[A-Za-z]:\\\\?Users\\\\?", svg_txt, re.I))
                self.assertIsNone(re.search(r"/(?:home|Users)/[A-Za-z0-9_.-]+", svg_txt))
                # Ensure dc:title creator field is empty (no creator/software leak)
                self.assertIn("<dc:title/>", svg_txt)
                self.assertIn("<dc:date/>", svg_txt)

    def test_markdown_links_and_images_resolve(self) -> None:
        md_files = [
            REPO_ROOT / "README.md",
            REPO_ROOT / "README.zh-CN.md",
            REPO_ROOT / "ROADMAP.md",
            REPO_ROOT / "docs" / "getting-started.md",
            REPO_ROOT / "docs" / "api.md",
            REPO_ROOT / "docs" / "validation.md",
            RESEARCH_DIR / "README.md",
            RESEARCH_DIR / "adaptive-ranking.md",
            RESEARCH_DIR / "adaptive-ranking.zh-CN.md",
            RESEARCH_DIR / "reproduction.md",
            DATA_DIR / "README.md",
            REPORTING_DIR / "README.md",
        ]
        srcset_re = re.compile(r'srcset="([^"]+)"|src="([^"]+)"')
        for md in md_files:
            txt = md.read_text(encoding="utf-8")
            for target in LINK_RE.findall(txt):
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                rel = target.split("#", 1)[0]
                if not rel:
                    continue
                resolved = (md.parent / rel).resolve()
                self.assertTrue(resolved.exists(), f"Broken link in {md.name}: {target} -> {resolved}")
            for m1, m2 in srcset_re.findall(txt):
                target = m1 or m2
                if target.startswith(("http://", "https://")):
                    continue
                resolved = (md.parent / target).resolve()
                self.assertTrue(resolved.exists(), f"Broken HTML image in {md.name}: {target} -> {resolved}")

    def test_brand_svgs_are_safe_and_self_contained(self) -> None:
        brand_dir = REPO_ROOT / "docs" / "assets" / "brand"
        expected = [
            "bloodmodel-icon.svg",
            "bloodmodel-logo.svg",
            "bloodmodel-banner-light.svg",
            "bloodmodel-banner-dark.svg",
            "bloodmodel-social-preview.svg",
        ]
        for name in expected:
            p = brand_dir / name
            self.assertTrue(p.exists(), f"Missing brand asset {name}")
            txt = p.read_text(encoding="utf-8")
            self.assertNotIn("<script", txt.lower())
            self.assertNotIn("@import", txt.lower())
            self.assertNotIn("http://fonts", txt.lower())
            self.assertNotIn("https://fonts", txt.lower())
            self.assertNotIn("file:///", txt.lower())
            for label, rx in FORBIDDEN_REGEXES:
                self.assertIsNone(rx.search(txt), f"Forbidden token ({label}) in {name}")

    def test_no_private_or_internal_tokens_in_public_research_assets(self) -> None:
        targets = (
            list(RESEARCH_DIR.glob("*.md"))
            + list(DATA_DIR.glob("*"))
            + list(FIG_DIR.glob("*.svg"))
            + list(REPORTING_DIR.glob("*"))
        )
        for p in targets:
            if not p.is_file():
                continue
            txt = p.read_text(encoding="utf-8")
            for label, rx in FORBIDDEN_REGEXES:
                if p.name == "validate_public_data.py" and label == "internal_doc_ref":
                    continue
                self.assertIsNone(rx.search(txt), f"Forbidden token ({label}) found in {p}")


if __name__ == "__main__":
    unittest.main()
