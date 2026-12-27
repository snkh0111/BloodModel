"""Unit and regression tests for controlled sorting study tooling and integrity audits."""
from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

SORT_DIR = Path(__file__).resolve().parent.parent / "profiling" / "sorting"
sys.path.insert(0, str(SORT_DIR))

import analyze_study  # noqa: E402
import audit_study  # noqa: E402
import run_study  # noqa: E402


def _make_inv(
    run_id: str,
    phase: str,
    *,
    src_sha: str = "src1",
    b23_sha: str = "b23",
    b24_sha: str = "b24",
    t2_inputs: list[dict] | None = None,
    t1_rounds: int = 0,
    t2_rounds: int = 0,
    m1_rounds: int = 0,
    status: str = "completed",
) -> dict:
    return {
        "run_id": run_id,
        "timestamp_utc": "2026-12-27T07:00:00Z",
        "phase": phase,
        "status": status,
        "source_sha256": src_sha,
        "binaries": {
            "0.0.23": {"name": "s23", "sha256": b23_sha},
            "0.0.24": {"name": "s24", "sha256": b24_sha},
        },
        "compilers": {},
        "config": {"t1_rounds": t1_rounds, "t2_rounds": t2_rounds, "m1_rounds": m1_rounds},
        "config_sha256": f"cfg_{phase}",
        "t2_inputs": t2_inputs or [],
    }


def _sample_row(
    sid: str,
    *,
    ver: str = "0.0.24",
    n: int = 100,
    dist: str = "uniform_random",
    strat: str = "s1",
    rnd: int = 0,
    ok: bool = True,
    sort_ns: float = 100.0,
    src_sha: str = "src1",
    bin_sha: str = "b24",
    inp_sha: str | None = None,
    cfg_sha: str = "cfg1",
) -> dict:
    rec = {
        "sample_id": sid,
        "version": ver,
        "n": n,
        "dist": dist,
        "strategy": strat,
        "round": rnd,
        "ok": ok,
        "sort_ns_per_iter": sort_ns if ok else None,
        "adj_violations": 10,
        "adj_rate": 10 / max(n - 1, 1),
        "branch": 1,
        "source_sha256": src_sha,
        "binary_sha256": bin_sha,
        "config_sha256": cfg_sha,
    }
    if inp_sha is not None:
        rec["input_sha256"] = inp_sha
    return rec


class TestSortingStudy(unittest.TestCase):
    def test_python_non_chaining_ranks_matches_expected(self) -> None:
        scores = [0.5 - k * 6e-13 for k in range(5)]
        self.assertEqual(run_study.python_non_chaining_ranks(scores), [1, 1, 3, 3, 5])

    def test_signed_zero_ranks_equal(self) -> None:
        scores = [0.0, -0.0, 1.0]
        self.assertEqual(run_study.python_non_chaining_ranks(scores), [2, 2, 1])

    def test_paired_ratio_bootstrap_direction_and_determinism(self) -> None:
        a = {r: 200.0 + r for r in range(10)}
        b = {r: 100.0 + 0.5 * r for r in range(10)}
        r1 = analyze_study.paired_ratio_bootstrap(a, b, resamples=2000, seed=42)
        r2 = analyze_study.paired_ratio_bootstrap(a, b, resamples=2000, seed=42)
        self.assertEqual(r1, r2)
        self.assertAlmostEqual(r1["geomean_ratio"], 2.0, places=6)
        self.assertAlmostEqual(r1["ratio_of_medians"], 2.0, places=6)
        self.assertAlmostEqual(r1["ci_low"], 2.0, places=6)
        self.assertAlmostEqual(r1["ci_high"], 2.0, places=6)

    def test_jsonl_dedup_and_failed_exclusion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "samples.jsonl"
            rows = [
                _sample_row("s1", ok=False),
                _sample_row("s1", ok=True, sort_ns=100.0),
                _sample_row("s1", ok=True, sort_ns=50.0),
                _sample_row("s2", ok=True, sort_ns=200.0, strat="s2"),
            ]
            p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
            recs, failed = analyze_study.load_jsonl(p)
            self.assertEqual(failed, 1)
            self.assertEqual(len(recs), 2)
            by_id = {r["sample_id"]: r["sort_ns_per_iter"] for r in recs}
            self.assertEqual(by_id, {"s1": 100.0, "s2": 200.0})

    def test_phased_manifest_preserves_t2_and_history_across_m1_and_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            t2_inp = [{"label": "real_100k_random", "name": "a.bmscr", "n": 100_000, "size": 800_016, "sha256": "abc123"}]
            inv1 = _make_inv("r1_t1", "t1", t1_rounds=10)
            inv2 = _make_inv("r2_t2", "t2", t2_rounds=10, t2_inputs=t2_inp)
            inv3 = _make_inv("r3_m1", "m1", m1_rounds=5)
            inv4 = _make_inv("r4_verify", "verify")
            for inv in (inv1, inv2, inv3, inv4):
                run_study.write_invocation_manifest(td, inv)
                agg = run_study.update_aggregate_manifest(td, inv)
            self.assertEqual(agg["t1_rounds"], 10)
            self.assertEqual(agg["t2_rounds"], 10)
            self.assertEqual(agg["m1_rounds"], 5)
            self.assertEqual(agg["t2_inputs"], t2_inp)
            self.assertEqual(len(agg["invocations"]), 4)
            self.assertEqual(len(list((td / "runs").glob("*.json"))), 4)

    def test_manifest_refuses_binary_or_input_hash_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            inv1 = _make_inv("r1", "t2", t2_rounds=1, t2_inputs=[{"label": "d1", "name": "d1.bmscr", "n": 10, "size": 96, "sha256": "h1"}])
            run_study.update_aggregate_manifest(td, inv1)
            with self.assertRaises(ValueError):
                run_study.update_aggregate_manifest(td, _make_inv("r2", "m1", b24_sha="b24_CHANGED"))
            with self.assertRaises(ValueError):
                run_study.update_aggregate_manifest(
                    td,
                    _make_inv("r3", "t2", t2_inputs=[{"label": "d1", "name": "d1.bmscr", "n": 10, "size": 96, "sha256": "h2_CHANGED"}]),
                )

    def test_same_config_resume_and_failed_retry_attempt_count(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "t1.jsonl"
            rows = [
                _sample_row("sid_ok", ok=True, src_sha="src1", bin_sha="b24", cfg_sha="cfg1"),
                _sample_row("sid_retry", ok=False, src_sha="src1", bin_sha="b24", cfg_sha="cfg1"),
            ]
            p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
            done, attempts = run_study.load_resume_state(
                p,
                expected_source_sha256="src1",
                expected_binary_sha256s={"0.0.24": "b24"},
                expected_config_sha256="cfg1",
                strict_config=True,
            )
            self.assertEqual(done, {"sid_ok"})
            self.assertEqual(attempts, {"sid_ok": 1, "sid_retry": 1})

    def test_resume_refuses_mismatched_config_binary_and_input_hashes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "t2.jsonl"
            p.write_text(json.dumps(_sample_row("sid1", src_sha="src1", bin_sha="b24", inp_sha="in1", cfg_sha="cfg1")) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                run_study.load_resume_state(p, expected_source_sha256="src_DIFF")
            with self.assertRaises(ValueError):
                run_study.load_resume_state(p, expected_binary_sha256s={"0.0.24": "b24_DIFF"})
            with self.assertRaises(ValueError):
                run_study.load_resume_state(p, expected_input_sha256s={"uniform_random": "in_DIFF"})
            with self.assertRaises(ValueError):
                run_study.load_resume_state(p, expected_config_sha256="cfg_DIFF", strict_config=True)

    def test_strict_audit_detects_duplicates_missing_rounds_and_failures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "s.jsonl"
            rows = [
                _sample_row("a0", strat="s1", rnd=0, ok=True),
                _sample_row("a0", strat="s1", rnd=0, ok=True),  # duplicate ok ID
                _sample_row("a1", strat="s1", rnd=1, ok=False),  # failed
                _sample_row("b0", strat="s2", rnd=0, ok=True),
                _sample_row("b1", strat="s2", rnd=1, ok=True),
            ]
            p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
            _, aud = analyze_study.audit_jsonl_records(p)
            self.assertEqual(aud["status"], "FAIL")
            self.assertEqual(aud["duplicate_ok_ids"], ["a0"])
            self.assertEqual(aud["failed_records"], 1)
            self.assertTrue(len(aud["missing_rounds"]) > 0)
            self.assertTrue(len(aud["unmatched_pairs"]) > 0)
            with self.assertRaises(ValueError):
                analyze_study.analyze_timing_file(p, strict=True)

    def test_raw_audit_flags_missing_t2_inputs_in_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            # Write manifest with empty t2_inputs
            (td / "manifest.json").write_text(json.dumps({"schema_version": 1, "t2_inputs": []}), encoding="utf-8")
            # Write a BMSCR001 file and matching t2_samples.jsonl
            bp = td / "tiny.bmscr"
            vals = [0.9, 0.5, 0.7]
            bp.write_bytes(b"BMSCR001" + struct.pack("<Q", len(vals)) + struct.pack(f"<{len(vals)}d", *vals))
            rf = run_study.fnv_u64_list(run_study.python_non_chaining_ranks(vals))
            row = _sample_row("t2_0", n=3, dist="tiny", rnd=0)
            row["adj_violations"] = 1
            row["rank_fnv"] = rf
            (td / "t2_samples.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
            rep = audit_study.audit_study_dir(td, t2_files=[("tiny", bp)])
            self.assertIn("manifest_missing_t2_inputs", rep["issues"])
            self.assertTrue(rep["t2_python_checks"][0]["match_rank_fnv"])
            self.assertTrue(rep["t2_python_checks"][0]["match_adj_violations"])

    def test_tiny_nonzero_adj_rate_and_32_of_999999_boundary(self) -> None:
        txt = analyze_study.format_adj_rate(32, 1_000_000)
        self.assertIn("32 / 999999", txt)
        self.assertIn("0.003200%", txt)
        self.assertNotIn("(0.00%)", txt)
        self.assertIn("3.20e-05", txt)
        self.assertEqual(analyze_study.classify_order_category("real_1m_desc_blocks", 32, 1_000_000), "block_descending")
        self.assertEqual(analyze_study.classify_order_category("descending", 0, 1_000_000), "monotone_nonincreasing")
        self.assertEqual(analyze_study.format_adj_rate(0, 1_000_000), "0 / 999999 (0.000000%)")
        # Single violation boundary
        tiny = analyze_study.format_adj_rate(1, 1_000_000)
        self.assertIn("0.000100%", tiny)

    def test_mem_mode_has_no_seen_alloc_and_symmetric_baseline(self) -> None:
        src = (SORT_DIR / "sorting_study.blood").read_text(encoding="utf-8")
        idx = src.index('if mode == "mem"')
        end_idx = src.index("// Bench mode", idx)
        mem_code = "\n".join(
            ln for ln in src[idx:end_idx].splitlines()
            if not ln.lstrip().startswith("//")
        )
        self.assertNotIn("verify_order(", mem_code)
        self.assertNotIn("Vec.filled<bool>", mem_code)
        self.assertNotIn('if strategy == "baseline"', mem_code)
        self.assertIn("symmetric_o1_bounds_xor", mem_code)


if __name__ == "__main__":
    unittest.main()
