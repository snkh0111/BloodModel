"""Automated tests for public sorting-performance data, validator, and figures."""
from __future__ import annotations

import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
REPORTING_DIR = REPO_ROOT / "benchmarks" / "cross-language" / "reporting"
DATA_DIR = REPO_ROOT / "docs" / "research" / "sorting-data"
FIG_DIR = REPO_ROOT / "docs" / "research" / "sorting-figures"

sys.path.insert(0, str(REPORTING_DIR))
import validate_sorting_data  # noqa: E402

FORBIDDEN_SVG_PATTERNS = (
    re.compile(r"[A-Za-z]:\\\\", re.IGNORECASE),
    re.compile(r"/(?:home|Users)/[A-Za-z0-9_.-]+"),
    re.compile(r"<dc:date>[^<]+</dc:date>"),
    re.compile(r"\bM8[A-Z]\.\d+[A-Z0-9-]*\b"),
    re.compile(r"results/raw|\bM1-R\b", re.IGNORECASE),
)


class TestSortingPublicReporting(unittest.TestCase):
    def test_public_sorting_data_passes_validator(self) -> None:
        res = validate_sorting_data.validate_sorting_data(DATA_DIR)
        self.assertEqual(res["status"], "PASS", f"Validation issues: {res['issues']}")
        self.assertEqual(res["issues"], [])

    def test_validator_rejects_local_path_leak(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            for p in DATA_DIR.iterdir():
                if p.is_file():
                    tmp.joinpath(p.name).write_bytes(p.read_bytes())
            readme = tmp / "README.md"
            fake_path = "C:" + "\\" + "Us" + "ers" + "\\" + "alice" + "\\" + "leak"
            readme.write_text(readme.read_text(encoding="utf-8") + f"\n{fake_path}\n", encoding="utf-8")
            res = validate_sorting_data.validate_sorting_data(tmp)
            self.assertEqual(res["status"], "FAIL")
            self.assertTrue(any("windows_user_path" in i for i in res["issues"]))

    def test_public_figures_exist_and_are_clean(self) -> None:
        expected_stems = [
            "01_random_1m_sorting",
            "02_distribution_speedup_heatmap",
            "03_near_descending_sensitivity",
            "04_topsis_ranking_phase",
            "05_peak_memory_working_set",
            "06_runtime_vs_memory_tradeoff",
            "07_version_comparison_23_to_24",
        ]
        for stem in expected_stems:
            svg = FIG_DIR / f"{stem}.svg"
            png = FIG_DIR / f"{stem}.png"
            self.assertTrue(svg.exists(), f"Missing {svg.name}")
            self.assertTrue(png.exists(), f"Missing {png.name}")
            txt = svg.read_text(encoding="utf-8")
            for rx in FORBIDDEN_SVG_PATTERNS:
                self.assertIsNone(rx.search(txt), f"Forbidden pattern {rx.pattern!r} in {svg.name}")

    def test_figures_regenerate_deterministically_into_temp_dir(self) -> None:
        try:
            import matplotlib  # noqa: F401
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("matplotlib/numpy not installed")
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            proc = subprocess.run(
                [
                    sys.executable,
                    str(REPORTING_DIR / "generate_sorting_figures.py"),
                    "--data-dir",
                    str(DATA_DIR),
                    "--out-dir",
                    str(out),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("SORTING_FIGURES_WRITTEN", proc.stdout)
            for svg in sorted(FIG_DIR.glob("*.svg")):
                regen = out / svg.name
                self.assertTrue(regen.exists())
                self.assertEqual(svg.read_bytes(), regen.read_bytes(), f"Non-deterministic SVG: {svg.name}")


if __name__ == "__main__":
    unittest.main()
