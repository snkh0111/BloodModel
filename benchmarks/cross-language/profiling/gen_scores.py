"""Deterministic pure-stdlib generator for raw IEEE-754 LE f64 sorting/ranking inputs.

Format: 16-byte header (magic b"BMSCR001" + u64 n_le) followed by n little-endian f64s.
Zero external dependencies; guarantees identical input bytes across Blood and Rust.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import sys

MAGIC = b"BMSCR001"
MASK64 = (1 << 64) - 1


def splitmix64_next(state: int) -> tuple[int, int]:
    state = (state + 0x9E3779B97F4A7C15) & MASK64
    z = state
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
    z = z ^ (z >> 31)
    return state, z


def u64_to_unit_f64(z: int) -> float:
    return (z >> 11) * (1.0 / (1 << 53))


def generate_scores(n: int, dist: str, seed: int = 2026122606) -> list[float]:
    if n < 1:
        raise ValueError(f"n must be >= 1, got {n}")
    st = seed & MASK64
    if dist == "random":
        out = []
        for _ in range(n):
            st, z = splitmix64_next(st)
            out.append(u64_to_unit_f64(z))
        return out
    if dist == "sorted_desc":
        return [1.0 - (i / max(1, n)) for i in range(n)]
    if dist == "sorted_asc":
        return [i / max(1, n) for i in range(n)]
    if dist == "many_dups":
        out = []
        for _ in range(n):
            st, z = splitmix64_next(st)
            out.append((z % 16) / 16.0)
        return out
    if dist == "all_equal":
        return [0.5] * n
    if dist == "nearly_sorted":
        out = [1.0 - (i / max(1, n)) for i in range(n)]
        swaps = max(1, n // 100)
        for _ in range(swaps):
            st, z1 = splitmix64_next(st)
            st, z2 = splitmix64_next(st)
            i = z1 % n
            j = z2 % n
            out[i], out[j] = out[j], out[i]
        return out
    raise ValueError(f"Unknown distribution: {dist!r}")


def write_bmscr(path: Path, values: list[float]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = MAGIC + struct.pack("<Q", len(values))
    payload = struct.pack(f"<{len(values)}d", *values)
    blob = header + payload
    path.write_bytes(blob)
    return hashlib.sha256(blob).hexdigest()


def extract_scores_from_bmout(bmout_path: Path, out_path: Path) -> dict[str, object]:
    """Extract the ``scores`` vector from a BMOUT001 file produced by topsis/entropy_topsis."""
    data = bmout_path.read_bytes()
    if len(data) < 56 or data[:8] != b"BMOUT001":
        raise ValueError("Invalid BMOUT001 header")
    ver, flags, rows, cols, checksum, _, _ = struct.unpack("<IIQQQQQ", data[8:56])
    if ver != 1 or not (flags & 0x40):
        raise ValueError(f"BMOUT001 missing scores flag (ver={ver}, flags={flags})")
    off = 56
    if flags & 0x01:
        off += rows * cols * 8
    if flags & 0x04:
        off += cols * 8
    if flags & 0x08:
        off += cols * 8
    if flags & 0x10:
        off += rows * 8
    if flags & 0x20:
        off += rows * 8
    scores_bytes = data[off : off + rows * 8]
    if len(scores_bytes) != rows * 8:
        raise ValueError("Truncated BMOUT001 scores section")
    blob = MAGIC + struct.pack("<Q", rows) + scores_bytes
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(blob)
    return {
        "rows": rows,
        "cols": cols,
        "source_checksum_u64": f"{checksum:016x}",
        "output_sha256": hashlib.sha256(blob).hexdigest(),
        "output_bytes": len(blob),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate deterministic BMSCR001 f64 arrays.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--n", type=int, default=1000)
    parser.add_argument("--dist", default="random", choices=["random", "sorted_desc", "sorted_asc", "many_dups", "all_equal", "nearly_sorted"])
    parser.add_argument("--seed", type=int, default=2026122606)
    parser.add_argument("--from-bmout", type=Path, default=None)
    args = parser.parse_args()

    if args.from_bmout is not None:
        info = extract_scores_from_bmout(args.from_bmout, args.out)
        print(json.dumps(info))
        return

    vals = generate_scores(args.n, args.dist, args.seed)
    sha = write_bmscr(args.out, vals)
    print(json.dumps({"n": args.n, "dist": args.dist, "seed": args.seed, "sha256": sha, "bytes": 16 + 8 * args.n}))


if __name__ == "__main__":
    main()
