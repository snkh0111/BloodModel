"""Unit tests for the BloodModel static website generator and privacy auditor."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

SITE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SITE_ROOT))

import audit_dist  # noqa: E402
import build  # noqa: E402
from playground_assets import ASSETS, MODULE  # noqa: E402


class TestBloodModelSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.dist_dir = Path(cls._tmp.name) / "dist"
        cls.routes = build.build_site(cls.dist_dir, "/BloodModel")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_dist_audit_passes_cleanly(self) -> None:
        res = audit_dist.audit_dist(self.dist_dir, "/BloodModel")
        self.assertEqual(res["status"], "PASS", msg=f"Audit issues: {res['issues']}")
        self.assertGreaterEqual(res["html_checked"], 19)

    def test_playground_publication(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src, dist = Path(tmp) / "preview", Path(tmp) / "public"
            for name, source in ASSETS.items():
                asset = src / name
                asset.parent.mkdir(parents=True, exist_ok=True)
                asset.write_bytes(source.read_bytes())
            # Empty WASM module for packaging tests only. Pages runs the compiled module.
            (src / MODULE).write_bytes(b"\0asm\x01\0\0\0")
            build.build_site(dist, "/BloodModel", src)
            audit = audit_dist.audit_dist(dist, "/BloodModel", src)
            self.assertEqual(audit["issues"], [])
            for page, query in [("index.html", ""), ("zh/index.html", "?lang=zh")]:
                doc = (dist / page).read_text(encoding="utf-8")
                self.assertEqual(doc.count(f'href="/BloodModel/playground/{query}"'), 3)

            target = dist / "playground"
            doc = (target / "index.html").read_text(encoding="utf-8")
            version = re.search(r'/playground/([0-9a-f]{64})/src/app\.mjs', doc).group(1)
            for name in (ASSETS.keys() | {MODULE}) - {"index.html"}:
                self.assertEqual((target / version / name).read_bytes(), (src / name).read_bytes())
            (target / version / MODULE).write_bytes(b"changed")
            self.assertEqual(audit_dist.audit_dist(dist, "/BloodModel", src)["status"], "FAIL")
            (src / ".hidden").touch()
            with self.assertRaisesRegex(ValueError, "Unexpected"):
                build.build_site(dist, "/BloodModel", src)

    def test_bilingual_route_parity(self) -> None:
        en_routes = {r for r in self.routes if not r.startswith("/zh/")}
        zh_routes = {r[3:] for r in self.routes if r.startswith("/zh/")}
        self.assertEqual(en_routes, zh_routes)
        for expected in [
            "/",
            "/getting-started/",
            "/algorithms/",
            "/examples/",
            "/research/",
            "/articles/",
            "/articles/spreadsheet-to-blood/",
            "/articles/sorting-a-million-scores-in-blood/",
            "/about/",
        ]:
            self.assertIn(expected, en_routes)

    def test_benchmark_json_exact_defaults_and_no_fabricated_memory(self) -> None:
        data = json.loads((self.dist_dir / "data" / "sorting-benchmark.json").read_text(encoding="utf-8"))
        k = "0.0.24|1000000|uniform_random"
        s = data["t1_summary"][k]
        r = data["t1_ratios"][k]
        self.assertAlmostEqual(s["s1"]["time_median_ms"], 431.3487, places=4)
        self.assertAlmostEqual(s["s2"]["time_median_ms"], 166.8033, places=4)
        self.assertAlmostEqual(s["s3"]["time_median_ms"], 29.0011, places=4)
        self.assertAlmostEqual(s["s4"]["time_median_ms"], 176.8452, places=4)
        self.assertAlmostEqual(r["s1_over_s3"]["paired_geomean_ratio"], 14.557520, places=5)
        self.assertAlmostEqual(r["s2_over_s3"]["paired_geomean_ratio"], 5.155119, places=5)
        self.assertAlmostEqual(r["s4_over_s3"]["paired_geomean_ratio"], 5.427223, places=5)

        # Unmeasured distributions must NOT appear in memory table
        for unmeasured in ("descending", "ascending", "all_equal", "near_descending_5pct", "near_descending_10pct"):
            self.assertNotIn(f"0.0.24|{unmeasured}", data["memory"])
            self.assertNotIn(f"0.0.23|{unmeasured}", data["memory"])

    def test_article_revisions_enforced(self) -> None:
        en_html = (self.dist_dir / "articles/sorting-a-million-scores-in-blood/index.html").read_text(encoding="utf-8")
        zh_html = (self.dist_dir / "zh/articles/sorting-a-million-scores-in-blood/index.html").read_text(encoding="utf-8")

        # Exact expected titles
        self.assertIn("Sorting a Million Scores in Blood: From 431 ms to 29 ms", en_html)
        self.assertIn("我用 Blood 写了一个数学建模库，然后发现百万级间接排序可以快 14 倍", zh_html)

        # No conflation of !NaN with finite
        self.assertNotIn("finite scores (<code>!NaN</code>)", en_html)
        self.assertNotIn("有限值（无 <code>NaN</code>）", zh_html)

        # Honest AI disclosure present, no "only grammar polished" claim
        self.assertIn("AI-assisted development tools were used during implementation", en_html)
        self.assertIn("项目实现、实验分析及本文撰写过程中使用了 AI 辅助开发工具", zh_html)
        self.assertNotIn("初稿润色", zh_html)

        # No m alternatives / n criteria mixup
        self.assertNotRegex(en_html, r"evaluates\s+<code>m</code>\s+alternatives")
        self.assertNotIn("个待评价方案、", zh_html)

    def test_about_page_background_statement(self) -> None:
        about_en = (self.dist_dir / "about/index.html").read_text(encoding="utf-8")
        self.assertIn("BloodModel was initiated by", about_en)
        self.assertIn("multi-criteria decision making, numerical reliability, and reproducible cross-language research.", about_en)

    def test_spreadsheet_article_content_and_assets(self) -> None:
        en_html = (self.dist_dir / "articles/spreadsheet-to-blood/index.html").read_text(encoding="utf-8")
        zh_html = (self.dist_dir / "zh/articles/spreadsheet-to-blood/index.html").read_text(encoding="utf-8")
        self.assertIn("From a Spreadsheet to Reproducible Blood Code in the Browser", en_html)
        self.assertIn("同一组数据，为什么换个权重第一名就变了？", zh_html)
        self.assertIn("/BloodModel/assets/showcase/playground-en-desktop.png", en_html)
        self.assertIn("/BloodModel/assets/showcase/playground-zh-desktop.png", zh_html)
        self.assertIn("https://github.com/snkh0111", en_html)
        self.assertIn("https://github.com/snkh0111", zh_html)
        self.assertNotIn("completely reverses", en_html)
        self.assertNotIn("完全反转", zh_html)
        self.assertIn("AI tools assisted with drafting and editing this article.", en_html)
        self.assertIn("AI 工具辅助了本文的起草与编辑。", zh_html)

    def test_sitemap_and_robots_subpath(self) -> None:
        robots = (self.dist_dir / "robots.txt").read_text(encoding="utf-8")
        sitemap = (self.dist_dir / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://snkh0111.github.io/BloodModel/sitemap.xml", robots)
        self.assertIn("https://snkh0111.github.io/BloodModel/articles/spreadsheet-to-blood/", sitemap)
        self.assertIn("https://snkh0111.github.io/BloodModel/zh/articles/spreadsheet-to-blood/", sitemap)
        self.assertIn("https://snkh0111.github.io/BloodModel/articles/sorting-a-million-scores-in-blood/", sitemap)
        self.assertIn("https://snkh0111.github.io/BloodModel/zh/articles/sorting-a-million-scores-in-blood/", sitemap)
        self.assertEqual(len(re.findall(r"<loc>", sitemap)), 18)


if __name__ == "__main__":
    unittest.main()
