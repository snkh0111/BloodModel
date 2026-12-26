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
RESULTS_SCHEMA_VERSION = "2.0.0"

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

MATH_SCOPES = frozenset({"core_kernel", "end_to_end"})
NON_ALGORITHMIC_SCOPES = frozenset({"compile", "startup", "runtime_init", "dataset_load", "serialization"})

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


def is_eligible_for_ranking(record: dict[str, Any]) -> bool:
    """Return True iff record is a validated, non-synthetic PASS measurement."""
    try:
        validate_result_record(record)
    except (ValueError, MissingValidationDependencyError):
        return False
    except Exception:
        return False
    return (
        record["is_synthetic_fixture"] is False
        and record["execution_status"] == "PASS"
        and record["validation_status"] == "PASS"
        and record["measurement_scope"] in MATH_SCOPES
    )
