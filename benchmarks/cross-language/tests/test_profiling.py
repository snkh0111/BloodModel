"""Synthetic correctness & regression tests for profiling generators and ranking rules."""
from __future__ import annotations

import hashlib
from pathlib import Path
import struct
import sys
import tempfile
import unittest

BENCH_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BENCH_ROOT / "profiling"))

import gen_scores  # noqa: E402


def _competition_ranks_py(scores: list[float]) -> list[int]:
    order = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
    ranks = [0] * len(scores)
    leader = 0
    for k in range(len(order)):
        if scores[order[leader]] - scores[order[k]] > 1e-12:
            leader = k
        ranks[order[k]] = leader + 1
    return ranks


class ProfilingToolingTests(unittest.TestCase):
    def test_gen_scores_determinism_and_distributions(self) -> None:
        for dist in ("random", "sorted_desc", "sorted_asc", "many_dups", "all_equal", "nearly_sorted"):
            a = gen_scores.generate_scores(200, dist, seed=42)
            b = gen_scores.generate_scores(200, dist, seed=42)
            self.assertEqual(a, b)
            self.assertEqual(len(a), 200)
        asc = gen_scores.generate_scores(100, "sorted_asc")
        self.assertTrue(all(asc[i] <= asc[i + 1] for i in range(99)))
        desc = gen_scores.generate_scores(100, "sorted_desc")
        self.assertTrue(all(desc[i] >= desc[i + 1] for i in range(99)))
        eq = gen_scores.generate_scores(50, "all_equal")
        self.assertEqual(set(eq), {0.5})

    def test_bmscr_roundtrip_and_sha256(self) -> None:
        vals = gen_scores.generate_scores(32, "random", seed=99)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "s.bmscr"
            sha = gen_scores.write_bmscr(p, vals)
            blob = p.read_bytes()
            self.assertEqual(hashlib.sha256(blob).hexdigest(), sha)
            self.assertEqual(blob[:8], b"BMSCR001")
            (n,) = struct.unpack("<Q", blob[8:16])
            self.assertEqual(n, 32)
            unpacked = list(struct.unpack("<32d", blob[16:]))
            self.assertEqual(unpacked, vals)

    def test_extract_scores_from_synthetic_bmout(self) -> None:
        scores = [0.25, 0.75, 0.50]
        rows, cols = 3, 2
        flags = 0x08 | 0x10 | 0x20 | 0x40 | 0x80  # topsis output flags
        hdr = b"BMOUT001" + struct.pack("<IIQQQQQ", 1, flags, rows, cols, 0x1234, 0, 0)
        body = (
            struct.pack("<2d", 0.5, 0.5)
            + struct.pack("<3d", 0.1, 0.2, 0.3)
            + struct.pack("<3d", 0.4, 0.5, 0.6)
            + struct.pack("<3d", *scores)
            + struct.pack("<3Q", 3, 1, 2)
        )
        with tempfile.TemporaryDirectory() as td:
            bm = Path(td) / "t.bmout"
            out = Path(td) / "s.bmscr"
            bm.write_bytes(hdr + body)
            info = gen_scores.extract_scores_from_bmout(bm, out)
            self.assertEqual(info["rows"], 3)
            self.assertEqual(info["source_checksum_u64"], "0000000000001234")
            blob = out.read_bytes()
            self.assertEqual(list(struct.unpack("<3d", blob[16:])), scores)

    def test_non_chaining_tie_boundary(self) -> None:
        # Adjacent gaps of 0.8e-12 chain past 1e-12 relative to leader -> non-chaining!
        scores = [1.0, 1.0 - 0.8e-12, 1.0 - 1.6e-12, 0.5, 0.5]
        self.assertEqual(_competition_ranks_py(scores), [1, 1, 3, 4, 4])
        # All equal
        self.assertEqual(_competition_ranks_py([0.3, 0.3, 0.3]), [1, 1, 1])


if __name__ == "__main__":
    unittest.main()
