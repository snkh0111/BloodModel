"""Shared constants, BMDS0001 binary I/O, SplitMix64 PRNG, and strict schema validation."""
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
RESULTS_SCHEMA_VERSION = "2.2.0"

MAGIC = b"BMDS0001"
FORMAT_VERSION = 1
FLAG_LE_F64_ROW_MAJOR = 1
HEADER_STRUCT = struct.Struct("<8sIIQQQQ")
HEADER_SIZE = HEADER_STRUCT.size  # 48 bytes

OUT_MAGIC = b"BMOUT001"
OUT_VERSION = 1
OUT_HEADER_STRUCT = struct.Struct("<8sIIQQQQQ")
OUT_HEADER_SIZE = OUT_HEADER_STRUCT.size  # 56 bytes
FLAG_NORMALIZED = 0x01
FLAG_CONSTANT_MASK = 0x02
FLAG_ENTROPY = 0x04
FLAG_WEIGHTS = 0x08
FLAG_D_PLUS = 0x10
FLAG_D_MINUS = 0x20
FLAG_SCORES = 0x40
FLAG_RANKS = 0x80
WORKLOAD_FLAGS = {
    "normalize": FLAG_NORMALIZED | FLAG_CONSTANT_MASK,
    "entropy_weights": FLAG_ENTROPY | FLAG_WEIGHTS,
    "topsis": FLAG_WEIGHTS | FLAG_D_PLUS | FLAG_D_MINUS | FLAG_SCORES | FLAG_RANKS,
    "entropy_topsis": 0xFF,
}

FNV1A_OFFSET = 14695981039346656037
FNV1A_PRIME = 1099511628211
TOL_ABS = 1e-12
TOL_REL = 1e-10
WEIGHT_SUM_TOL = 1e-12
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

MATH_SCOPES = frozenset({"pure_compute_kernel", "validated_api_call", "end_to_end"})
NON_ALGORITHMIC_SCOPES = frozenset({"compile", "process_startup", "runtime_init", "dataset_load", "serialization"})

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


class MissingValidationDependencyError(RuntimeError):
    """Raised when required JSON Schema validation dependency is unavailable."""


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


def fnv1a_u64(h: int, x: int) -> int:
    return ((h ^ (x & MASK64)) * FNV1A_PRIME) & MASK64


def fnv1a_f64(h: int, x: float) -> int:
    bits = struct.unpack("<Q", struct.pack("<d", x))[0]
    return fnv1a_u64(h, bits)


def fnv1a_f64_seq(values: Any) -> str:
    """Compute 16-hex FNV-1a 64-bit digest over a sequence of IEEE-754 f64 values."""
    h = FNV1A_OFFSET
    pack_d = struct.Struct("<d").pack
    unpack_q = struct.Struct("<Q").unpack
    for v in values:
        h = ((h ^ unpack_q(pack_d(float(v)))[0]) * FNV1A_PRIME) & MASK64
    return f"{h:016x}"


def compute_bmout_checksum(
    flags: int,
    rows: int,
    cols: int,
    *,
    normalized_values: Any = None,
    constant_mask: Any = None,
    entropy: Any = None,
    weights: Any = None,
    d_plus: Any = None,
    d_minus: Any = None,
    scores: Any = None,
    ranks: Any = None,
) -> int:
    """Canonical FNV-1a 64-bit digest matching protocol/output-spec.md."""
    h = FNV1A_OFFSET
    h = fnv1a_u64(h, flags)
    h = fnv1a_u64(h, rows)
    h = fnv1a_u64(h, cols)
    pack_d = struct.Struct("<d").pack
    unpack_q = struct.Struct("<Q").unpack

    def hash_f64(seq: Any) -> None:
        nonlocal h
        for v in seq:
            h = ((h ^ unpack_q(pack_d(float(v)))[0]) * FNV1A_PRIME) & MASK64

    def hash_u64(seq: Any) -> None:
        nonlocal h
        for v in seq:
            h = ((h ^ (int(v) & MASK64)) * FNV1A_PRIME) & MASK64

    if flags & FLAG_NORMALIZED:
        hash_f64(normalized_values)
    if flags & FLAG_ENTROPY:
        hash_f64(entropy)
    if flags & FLAG_WEIGHTS:
        hash_f64(weights)
    if flags & FLAG_D_PLUS:
        hash_f64(d_plus)
    if flags & FLAG_D_MINUS:
        hash_f64(d_minus)
    if flags & FLAG_SCORES:
        hash_f64(scores)
    if flags & FLAG_RANKS:
        hash_u64(ranks)
    if flags & FLAG_CONSTANT_MASK:
        hash_u64(1 if b else 0 for b in constant_mask)
    return h


def write_bmout(
    path: Path,
    rows: int,
    cols: int,
    flags: int,
    *,
    normalized_values: Any = None,
    constant_mask: Any = None,
    entropy: Any = None,
    weights: Any = None,
    d_plus: Any = None,
    d_minus: Any = None,
    scores: Any = None,
    ranks: Any = None,
) -> int:
    """Write a BMOUT001 little-endian binary output file and return its checksum_u64."""
    checksum = compute_bmout_checksum(
        flags,
        rows,
        cols,
        normalized_values=normalized_values,
        constant_mask=constant_mask,
        entropy=entropy,
        weights=weights,
        d_plus=d_plus,
        d_minus=d_minus,
        scores=scores,
        ranks=ranks,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        f.write(OUT_HEADER_STRUCT.pack(OUT_MAGIC, OUT_VERSION, flags, rows, cols, checksum, 0, 0))
        if flags & FLAG_NORMALIZED:
            f.write(struct.pack(f"<{rows * cols}d", *normalized_values))
        if flags & FLAG_ENTROPY:
            f.write(struct.pack(f"<{cols}d", *entropy))
        if flags & FLAG_WEIGHTS:
            f.write(struct.pack(f"<{cols}d", *weights))
        if flags & FLAG_D_PLUS:
            f.write(struct.pack(f"<{rows}d", *d_plus))
        if flags & FLAG_D_MINUS:
            f.write(struct.pack(f"<{rows}d", *d_minus))
        if flags & FLAG_SCORES:
            f.write(struct.pack(f"<{rows}d", *scores))
        if flags & FLAG_RANKS:
            f.write(struct.pack(f"<{rows}Q", *ranks))
        if flags & FLAG_CONSTANT_MASK:
            f.write(bytes(1 if b else 0 for b in constant_mask))
    return checksum


def read_bmout(path: Path) -> dict[str, Any]:
    """Read and validate a BMOUT001 file, verifying length and FNV-1a checksum."""
    data = path.read_bytes()
    if len(data) < OUT_HEADER_SIZE:
        raise ValueError(f"{path}: truncated BMOUT001 header")
    magic, version, flags, rows, cols, checksum, r0, r1 = OUT_HEADER_STRUCT.unpack_from(data, 0)
    if magic != OUT_MAGIC:
        raise ValueError(f"{path}: invalid magic {magic!r}")
    if version != OUT_VERSION:
        raise ValueError(f"{path}: unsupported version {version}")
    if r0 != 0 or r1 != 0:
        raise ValueError(f"{path}: non-zero reserved header fields")

    expected = OUT_HEADER_SIZE
    if flags & FLAG_NORMALIZED:
        expected += rows * cols * 8
    if flags & FLAG_ENTROPY:
        expected += cols * 8
    if flags & FLAG_WEIGHTS:
        expected += cols * 8
    if flags & FLAG_D_PLUS:
        expected += rows * 8
    if flags & FLAG_D_MINUS:
        expected += rows * 8
    if flags & FLAG_SCORES:
        expected += rows * 8
    if flags & FLAG_RANKS:
        expected += rows * 8
    if flags & FLAG_CONSTANT_MASK:
        expected += cols
    if len(data) != expected:
        raise ValueError(f"{path}: byte length {len(data)} != expected {expected}")

    off = OUT_HEADER_SIZE
    out: dict[str, Any] = {
        "rows": rows,
        "cols": cols,
        "flags": flags,
        "checksum_u64": checksum,
        "checksum_hex": f"{checksum:016x}",
    }

    def take_f64(count: int) -> list[float]:
        nonlocal off
        vals = list(struct.unpack_from(f"<{count}d", data, off)) if count else []
        off += count * 8
        return vals

    def take_u64(count: int) -> list[int]:
        nonlocal off
        vals = list(struct.unpack_from(f"<{count}Q", data, off)) if count else []
        off += count * 8
        return vals

    if flags & FLAG_NORMALIZED:
        out["normalized_values"] = take_f64(rows * cols)
    if flags & FLAG_ENTROPY:
        out["entropy"] = take_f64(cols)
    if flags & FLAG_WEIGHTS:
        out["weights"] = take_f64(cols)
    if flags & FLAG_D_PLUS:
        out["d_plus"] = take_f64(rows)
    if flags & FLAG_D_MINUS:
        out["d_minus"] = take_f64(rows)
    if flags & FLAG_SCORES:
        out["scores"] = take_f64(rows)
    if flags & FLAG_RANKS:
        out["ranks"] = take_u64(rows)
    if flags & FLAG_CONSTANT_MASK:
        mask = list(data[off : off + cols])
        if any(b not in (0, 1) for b in mask):
            raise ValueError(f"{path}: constant_mask byte outside {{0, 1}}")
        out["constant_mask"] = [bool(b) for b in mask]
        off += cols

    recomputed = compute_bmout_checksum(
        flags,
        rows,
        cols,
        normalized_values=out.get("normalized_values"),
        constant_mask=out.get("constant_mask"),
        entropy=out.get("entropy"),
        weights=out.get("weights"),
        d_plus=out.get("d_plus"),
        d_minus=out.get("d_minus"),
        scores=out.get("scores"),
        ranks=out.get("ranks"),
    )
    if recomputed != checksum:
        raise ValueError(f"{path}: BMOUT001 checksum mismatch ({recomputed:016x} != {checksum:016x})")
    return out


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


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant rejected: {token!r}")


def _assert_no_non_finite_floats(obj: Any, path: str = "$") -> None:
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise ValueError(f"Non-finite float at {path}: {obj!r}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _assert_no_non_finite_floats(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _assert_no_non_finite_floats(v, f"{path}[{i}]")


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def load_json_strict(path: Path) -> Any:
    """Parse JSON while strictly rejecting NaN, Infinity, and -Infinity."""
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_json_constant)


def _require_draft202012_validator() -> Any:
    try:
        from jsonschema import Draft202012Validator  # type: ignore[import-untyped]
    except ImportError as exc:
        raise MissingValidationDependencyError(
            "Missing required dependency 'jsonschema' (Draft 2020-12 validator). "
            "Install benchmarks/cross-language/requirements-validation.txt before "
            "validating benchmark result records; silent fallback is prohibited."
        ) from exc
    return Draft202012Validator


def _expected_object_total(target: str, rows: int | None, cols: int | None) -> int | None:
    if rows is None or cols is None:
        return None
    if target == "matrix_elements":
        return rows * cols
    if target in ("criteria_columns", "weights"):
        return cols
    if target in ("alternative_rows", "scores", "ranks"):
        return rows
    return None


def _validate_coverage_semantics(
    accuracy: dict[str, Any],
    rows: int | None,
    cols: int | None,
    is_synthetic: bool,
) -> None:
    cov = accuracy["coverage"]
    checked_count = cov["checked_count"]
    total_count = cov["total_count"]
    target = cov["target"]
    if not _is_strict_int(checked_count) or not _is_strict_int(total_count):
        raise ValueError("coverage counts must be strict integers (not bool)")
    if checked_count > total_count:
        raise ValueError(f"coverage.checked_count ({checked_count}) > total_count ({total_count})")

    expected_total = _expected_object_total(target, rows, cols)
    if expected_total is not None and total_count != expected_total:
        raise ValueError(
            f"coverage.total_count ({total_count}) != expected {expected_total} for target={target!r}"
        )

    for key in ("checked_indices", "checked_rows", "checked_columns"):
        items = cov[key]
        if any(not _is_strict_int(x) or x < 0 for x in items):
            raise ValueError(f"coverage.{key} entries must be non-negative strict integers")
        if len(set(items)) != len(items):
            raise ValueError(f"coverage.{key} contains duplicate indices")

    if expected_total is not None:
        for idx in cov["checked_indices"]:
            if idx >= expected_total:
                raise ValueError(f"coverage.checked_indices entry {idx} out of bounds [0, {expected_total})")
    if rows is not None:
        for r in cov["checked_rows"]:
            if r >= rows:
                raise ValueError(f"coverage.checked_rows entry {r} out of bounds [0, {rows})")
    if cols is not None:
        for c in cov["checked_columns"]:
            if c >= cols:
                raise ValueError(f"coverage.checked_columns entry {c} out of bounds [0, {cols})")

    scope = accuracy["verification_scope"]
    if not is_synthetic and scope == "synthetic_only":
        raise ValueError("Non-synthetic record must not use verification_scope='synthetic_only'")

    if scope == "stratified_spot_check":
        if not (cov["checked_indices"] or cov["checked_rows"] or cov["checked_columns"]):
            raise ValueError(
                "stratified_spot_check requires non-empty checked_indices, checked_rows, or checked_columns"
            )
        if target != "multiple" and cov["checked_indices"] and checked_count != len(cov["checked_indices"]):
            raise ValueError(
                f"coverage.checked_count ({checked_count}) != len(checked_indices) ({len(cov['checked_indices'])})"
            )
        if target == "alternative_rows" and cov["checked_rows"] and not cov["checked_indices"]:
            if checked_count != len(cov["checked_rows"]):
                raise ValueError(
                    f"coverage.checked_count ({checked_count}) != len(checked_rows) ({len(cov['checked_rows'])})"
                )
        if target == "criteria_columns" and cov["checked_columns"] and not cov["checked_indices"]:
            if checked_count != len(cov["checked_columns"]):
                raise ValueError(
                    f"coverage.checked_count ({checked_count}) != len(checked_columns) ({len(cov['checked_columns'])})"
                )

    by_obj = cov["by_object"]
    if by_obj is not None:
        for obj_name, obj_cov in by_obj.items():
            cc = obj_cov["checked_count"]
            tc = obj_cov["total_count"]
            if cc > tc:
                raise ValueError(f"coverage.by_object.{obj_name}: checked_count ({cc}) > total_count ({tc})")
            exp = _expected_object_total(obj_name, rows, cols)
            if exp is not None and tc != exp:
                raise ValueError(f"coverage.by_object.{obj_name}: total_count ({tc}) != expected {exp}")


def _validate_cross_field_semantics(record: dict[str, Any]) -> None:
    exec_status = record["execution_status"]
    val_status = record["validation_status"]
    scope = record["measurement_scope"]
    workload = record["workload"]
    is_synthetic = record["is_synthetic_fixture"]
    raw_timing = record["raw_timing_ns"]
    repetitions = record["repetitions"]
    accuracy = record["accuracy_metrics"]

    # Strict bool-as-int guard on numeric counters
    for key in ("thread_count", "warmup_iterations", "repetitions", "batch_iterations_per_sample"):
        if not _is_strict_int(record[key]):
            raise ValueError(f"{key} must be a strict integer (not bool)")

    if exec_status == "PASS":
        if raw_timing is None or len(raw_timing) != repetitions:
            actual_len = None if raw_timing is None else len(raw_timing)
            raise ValueError(
                f"PASS record requires len(raw_timing_ns) ({actual_len}) == repetitions ({repetitions})"
            )

    if exec_status == "TIMEOUT":
        if record["timeout_limit_ns"] is None or record["elapsed_ns"] is None:
            raise ValueError("TIMEOUT record requires non-null timeout_limit_ns and elapsed_ns")

    # Workload-specific metric applicability
    if accuracy is not None:
        _validate_coverage_semantics(accuracy, record["rows"], record["cols"], is_synthetic)
        if not is_synthetic and scope in MATH_SCOPES:
            if workload == "normalize":
                if accuracy["rank_exact_match"] is not None:
                    raise ValueError("normalize workload must set rank_exact_match=null")
                if accuracy["weight_sum_abs_error"] is not None:
                    raise ValueError("normalize workload must set weight_sum_abs_error=null")
            elif workload == "entropy_weights":
                if accuracy["rank_exact_match"] is not None:
                    raise ValueError("entropy_weights workload must set rank_exact_match=null")
            elif workload in ("topsis", "entropy_topsis") and val_status == "PASS":
                if accuracy["rank_exact_match"] is not True:
                    raise ValueError(f"{workload} with validation_status=PASS requires rank_exact_match=true")

    # Non-algorithmic scopes should not claim mathematical accuracy validation unless synthetic
    if not is_synthetic and scope in NON_ALGORITHMIC_SCOPES and scope != "serialization":
        if accuracy is not None:
            raise ValueError(f"Non-algorithmic measurement_scope={scope!r} must set accuracy_metrics=null")
        if val_status not in ("NOT_APPLICABLE", "SKIPPED"):
            raise ValueError(
                f"Non-algorithmic measurement_scope={scope!r} requires validation_status='NOT_APPLICABLE' or 'SKIPPED'"
            )

    # Validation failure must never claim execution PASS on mathematical scopes
    if val_status == "FAIL" and scope in MATH_SCOPES and exec_status == "PASS":
        raise ValueError("Mathematical scope cannot report execution_status='PASS' when validation_status='FAIL'")


def validate_result_record(record: dict[str, Any], schema_path: Path = RESULTS_SCHEMA_PATH) -> None:
    """Strictly validate a result record against Draft 2020-12 schema and semantic rules.

    Never falls back silently when ``jsonschema`` is missing.
    """
    validator_cls = _require_draft202012_validator()
    _assert_no_non_finite_floats(record)
    schema = load_json_strict(schema_path)
    validator_cls.check_schema(schema)
    validator = validator_cls(schema)
    validator.validate(record)
    _validate_cross_field_semantics(record)


def load_and_validate_result_file(path: Path, schema_path: Path = RESULTS_SCHEMA_PATH) -> dict[str, Any]:
    """Load a result JSON file strictly (rejecting NaN/Infinity) and validate it."""
    record = load_json_strict(path)
    if not isinstance(record, dict):
        raise ValueError(f"{path}: result record must be a JSON object")
    validate_result_record(record, schema_path=schema_path)
    return record


def is_numerically_eligible(record: dict[str, Any]) -> bool:
    """Return True iff record satisfies schema AND numerical parity gates (timing-independent)."""
    try:
        validate_result_record(record)
    except Exception:
        return False

    if (
        record["is_synthetic_fixture"] is not False
        or record["validation_status"] != "PASS"
    ):
        return False

    acc = record["accuracy_metrics"]
    if acc is None or acc["verification_scope"] == "synthetic_only":
        return False

    if not _is_strict_int(acc["non_finite_count"]) or acc["non_finite_count"] != 0:
        return False

    tvc = acc["tolerance_violation_count"]
    mtr = acc["max_tolerance_ratio"]
    if not _is_strict_int(tvc) or tvc != 0:
        return False
    if mtr is None or isinstance(mtr, bool) or not math.isfinite(mtr) or mtr > 1.0:
        return False
    if acc["max_abs_error"] is None or isinstance(acc["max_abs_error"], bool) or not math.isfinite(acc["max_abs_error"]):
        return False

    workload = record["workload"]
    if workload in ("normalize", "entropy_weights", "entropy_topsis"):
        if acc["constant_column_match"] is not True:
            return False
    if workload in ("entropy_weights", "topsis", "entropy_topsis"):
        w_err = acc["weight_sum_abs_error"]
        if w_err is None or isinstance(w_err, bool) or not math.isfinite(w_err) or w_err > WEIGHT_SUM_TOL:
            return False
    if workload in ("topsis", "entropy_topsis"):
        if acc["rank_exact_match"] is not True:
            return False

    cov = acc["coverage"]
    vscope = acc["verification_scope"]
    if vscope in ("full_decimal", "full_cross_language"):
        if cov["checked_count"] != cov["total_count"]:
            return False
        if cov["by_object"] is not None:
            for obj_cov in cov["by_object"].values():
                if obj_cov["checked_count"] != obj_cov["total_count"]:
                    return False
    elif vscope == "stratified_spot_check":
        if not (cov["checked_indices"] or cov["checked_rows"] or cov["checked_columns"]):
            return False
        if cov["checked_count"] <= 0:
            return False
    else:
        return False

    return True


def is_eligible_for_ranking(record: dict[str, Any]) -> bool:
    """Return True iff record passes numerical eligibility AND is a FORMAL timed run."""
    if not is_numerically_eligible(record):
        return False
    return (
        record["run_phase"] == "FORMAL"
        and record["execution_status"] == "PASS"
        and record["measurement_scope"] in MATH_SCOPES
        and record["raw_timing_ns"] is not None
        and len(record["raw_timing_ns"]) == record["repetitions"]
        and record["repetitions"] >= 1
        and record["result_checksum"] is not None
    )
