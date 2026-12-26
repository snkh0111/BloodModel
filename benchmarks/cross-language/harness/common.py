"""Shared constants, BMDS0001 binary I/O, SplitMix64 PRNG, and schema helpers."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import struct
from typing import Any

BENCH_ROOT = Path(__file__).resolve().parent.parent
PROTOCOL_DIR = BENCH_ROOT / "protocol"
DATASETS_DIR = BENCH_ROOT / "datasets"
FIXTURES_DIR = DATASETS_DIR / "fixtures"
GENERATED_DIR = DATASETS_DIR / "generated"
MANIFEST_PATH = DATASETS_DIR / "manifest.json"
RESULTS_SCHEMA_PATH = PROTOCOL_DIR / "results-schema.json"

MAGIC = b"BMDS0001"
FORMAT_VERSION = 1
FLAG_LE_F64_ROW_MAJOR = 1
HEADER_STRUCT = struct.Struct("<8sIIQQQQ")
HEADER_SIZE = HEADER_STRUCT.size  # 48 bytes
MASK64 = 0xFFFFFFFFFFFFFFFF
BASE_SEED = 20261226
RNG_ID = "splitmix64-v1"

VALID_DISTRIBUTIONS = (
    "uniform",
    "normal",
    "log_normal",
    "near_uniform",
    "sparse_zero",
    "repeated_rows",
    "high_dynamic_range",
    "mixed_benefit_cost",
    "partial_constant_cols",
    "correlated_criteria",
)

SHAPE_SPECS: dict[str, tuple[int, int, str]] = {
    "XS": (10, 5, "overhead_dispatch"),
    "S": (100, 10, "l1_cache"),
    "M": (1000, 20, "l2_cache"),
    "L": (10000, 50, "l3_mid_scale"),
    "XL": (100000, 100, "dram_iso_element_2"),
    "XXL": (1000000, 10, "tall_sort_heavy_iso_element_1"),
    "W1": (100, 1000, "wide_small"),
    "W2": (1000, 1000, "wide_square_mid"),
    "ISO3": (10000, 1000, "balanced_wide_iso_element_3"),
    "W3": (1000, 10000, "ultra_wide_iso_element_4"),
}


class SplitMix64:
    """Portable, exact 64-bit integer SplitMix64 PRNG (zero external deps)."""

    def __init__(self, seed: int) -> None:
        self.state = seed & MASK64

    def next_u64(self) -> int:
        self.state = (self.state + 0x9E3779B97F4A7C15) & MASK64
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
        return (z ^ (z >> 31)) & MASK64

    def uniform01(self) -> float:
        # Exact dyadic rational in [0.0, 1.0)
        return (self.next_u64() >> 11) * (2.0**-53)

    def uniform(self, lo: float, hi: float) -> float:
        return lo + (hi - lo) * self.uniform01()

    def normal(self, mean: float = 0.0, std: float = 1.0) -> float:
        u1 = max(self.uniform01(), 2.0**-53)
        u2 = self.uniform01()
        z = math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
        return mean + std * z


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


def expected_file_size(rows: int, cols: int, weights_len: int, directions_len: int) -> int:
    return HEADER_SIZE + (rows * cols + weights_len) * 8 + directions_len


def write_bmds(
    path: Path,
    rows: int,
    cols: int,
    values: list[float],
    weights: list[float],
    directions: list[int],
    *,
    allow_invalid_lengths: bool = False,
) -> tuple[str, str]:
    """Write a BMDS0001 little-endian binary64 row-major file.

    Returns ``(file_sha256, values_sha256)``.
    """
    if not allow_invalid_lengths:
        if rows < 0 or cols < 0:
            raise ValueError("rows and cols must be non-negative")
        if len(values) != rows * cols:
            raise ValueError(f"values length {len(values)} != rows * cols ({rows * cols})")
        if len(weights) != cols:
            raise ValueError(f"weights length {len(weights)} != cols ({cols})")
        if len(directions) != cols:
            raise ValueError(f"directions length {len(directions)} != cols ({cols})")
    for d in directions:
        if d not in (0, 1):
            raise ValueError(f"direction byte must be 0 or 1, got {d}")

    header = HEADER_STRUCT.pack(
        MAGIC,
        FORMAT_VERSION,
        FLAG_LE_F64_ROW_MAJOR,
        rows,
        cols,
        len(weights),
        len(directions),
    )
    values_bytes = struct.pack(f"<{len(values)}d", *values)
    weights_bytes = struct.pack(f"<{len(weights)}d", *weights)
    dirs_bytes = bytes(directions)

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        f.write(header)
        f.write(values_bytes)
        f.write(weights_bytes)
        f.write(dirs_bytes)

    file_hash = sha256_file(path)
    values_hash = sha256_bytes(values_bytes)
    return file_hash, values_hash


def read_bmds(path: Path, *, require_valid_dataset: bool = True) -> dict[str, Any]:
    """Read and strictly validate a BMDS0001 file."""
    data = path.read_bytes()
    if len(data) < HEADER_SIZE:
        raise ValueError(f"{path}: truncated header ({len(data)} < {HEADER_SIZE})")
    magic, version, flags, rows, cols, weights_len, directions_len = HEADER_STRUCT.unpack_from(data, 0)
    if magic != MAGIC:
        raise ValueError(f"{path}: invalid magic {magic!r} != {MAGIC!r}")
    if version != FORMAT_VERSION:
        raise ValueError(f"{path}: unsupported version {version}")
    if flags != FLAG_LE_F64_ROW_MAJOR:
        raise ValueError(f"{path}: unsupported flags {flags:#x}")

    if rows > (1 << 32) or cols > (1 << 32):
        raise ValueError(f"{path}: implausible dimensions ({rows}, {cols})")
    n_elems = rows * cols
    expected_len = expected_file_size(rows, cols, weights_len, directions_len)
    if len(data) != expected_len:
        raise ValueError(f"{path}: file length mismatch ({len(data)} != {expected_len})")

    off = HEADER_SIZE
    values_bytes = data[off : off + n_elems * 8]
    values = list(struct.unpack(f"<{n_elems}d", values_bytes)) if n_elems else []
    off += n_elems * 8
    weights = list(struct.unpack(f"<{weights_len}d", data[off : off + weights_len * 8])) if weights_len else []
    off += weights_len * 8
    directions = list(data[off : off + directions_len])

    if any(d not in (0, 1) for d in directions):
        raise ValueError(f"{path}: direction byte outside {{0, 1}}")

    if require_valid_dataset:
        if rows < 2:
            raise ValueError(f"{path}: rows must be >= 2, got {rows}")
        if cols < 1:
            raise ValueError(f"{path}: cols must be >= 1, got {cols}")
        if weights_len != cols:
            raise ValueError(f"{path}: weights_len {weights_len} != cols {cols}")
        if directions_len != cols:
            raise ValueError(f"{path}: directions_len {directions_len} != cols {cols}")
        for idx, val in enumerate(values):
            if not math.isfinite(val):
                raise ValueError(f"{path}: non-finite value at index {idx}: {val!r}")
        for idx, w in enumerate(weights):
            if not math.isfinite(w) or w < 0.0:
                raise ValueError(f"{path}: invalid weight at index {idx}: {w!r}")
        if all(w == 0.0 for w in weights):
            raise ValueError(f"{path}: all weights are zero")

    return {
        "magic": magic.decode("ascii"),
        "version": version,
        "flags": flags,
        "rows": rows,
        "cols": cols,
        "weights_len": weights_len,
        "directions_len": directions_len,
        "values": values,
        "weights": weights,
        "directions": directions,
        "file_sha256": sha256_bytes(data),
        "values_sha256": sha256_bytes(values_bytes),
        "byte_size": len(data),
    }


def validate_result_record(record: dict[str, Any], schema_path: Path = RESULTS_SCHEMA_PATH) -> None:
    """Validate a result JSON record against results-schema.json."""
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    try:
        import jsonschema  # type: ignore[import-untyped]
    except ImportError:
        missing = [k for k in schema["required"] if k not in record]
        if missing:
            raise ValueError(f"missing required keys: {missing}")
        extra = [k for k in record if k not in schema["properties"]]
        if extra:
            raise ValueError(f"unexpected keys: {extra}")
        if record["schema_version"] != "1.0.0":
            raise ValueError(f"invalid schema_version: {record['schema_version']!r}")
        if not isinstance(record["raw_timing_ns"], list) or not record["raw_timing_ns"]:
            raise ValueError("raw_timing_ns must be a non-empty list")
        return
    jsonschema.validate(instance=record, schema=schema)
