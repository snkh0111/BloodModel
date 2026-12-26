"""Deterministic single-source generator for BloodModel cross-language benchmark datasets.

Usage:
    python3 datasets/generate.py --list
    python3 datasets/generate.py --write-fixtures
    python3 datasets/generate.py --verify-fixtures
    python3 datasets/generate.py --shape L --distribution uniform --out-dir datasets/generated
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "harness"))

import common  # noqa: E402


def derive_seed(shape_id: str, distribution: str, base_seed: int = common.BASE_SEED) -> int:
    digest = common.sha256_bytes(f"{common.RNG_ID}:{base_seed}:{shape_id}:{distribution}".encode("utf-8"))
    return int(digest[:16], 16)


def generate_directions(cols: int, distribution: str) -> list[int]:
    if distribution == "mixed_benefit_cost":
        return [1 if j % 2 == 1 else 0 for j in range(cols)]
    return [1 if j % 3 == 2 else 0 for j in range(cols)]


def generate_values(rows: int, cols: int, distribution: str, rng: common.SplitMix64) -> list[float]:
    n = rows * cols
    if distribution == "uniform":
        return [rng.uniform(10.0, 1000.0) for _ in range(n)]
    if distribution == "normal":
        return [rng.normal(500.0, 120.0) for _ in range(n)]
    if distribution == "log_normal":
        return [math.exp(rng.normal(4.0, 1.0)) for _ in range(n)]
    if distribution == "near_uniform":
        return [100.0 + rng.uniform(-1e-6, 1e-6) for _ in range(n)]
    if distribution == "sparse_zero":
        return [0.0 if rng.uniform01() < 0.7 else rng.uniform(1.0, 100.0) for _ in range(n)]
    if distribution == "repeated_rows":
        k = max(2, min(8, rows // 2))
        protos = [[rng.uniform(10.0, 1000.0) for _ in range(cols)] for _ in range(k)]
        out: list[float] = []
        for i in range(rows):
            out.extend(protos[i % k])
        return out
    if distribution == "high_dynamic_range":
        scales = (1e-110, 1e-4, 1.0, 1e4, 1e110)
        out = [0.0] * n
        for i in range(rows):
            base = i * cols
            for j in range(cols):
                out[base + j] = rng.uniform(1.0, 10.0) * scales[j % len(scales)]
        return out
    if distribution == "mixed_benefit_cost":
        return [rng.uniform(1.0, 1000.0) for _ in range(n)]
    if distribution == "partial_constant_cols":
        const_cols = {j for j in range(cols) if j % 3 == 2} if cols >= 2 else set()
        out = [0.0] * n
        for i in range(rows):
            base = i * cols
            for j in range(cols):
                out[base + j] = 42.0 if j in const_cols else rng.uniform(10.0, 100.0)
        return out
    if distribution == "correlated_criteria":
        rhos = (0.9, -0.85, 0.7, -0.5, 0.3)
        scales = [math.sqrt(1.0 - r * r) for r in rhos]
        out = [0.0] * n
        for i in range(rows):
            z = rng.normal(0.0, 1.0)
            base = i * cols
            for j in range(cols):
                idx = j % len(rhos)
                eps = rng.normal(0.0, 1.0)
                out[base + j] = 500.0 + 100.0 * (rhos[idx] * z + scales[idx] * eps)
        return out
    raise ValueError(f"Unknown distribution: {distribution}")


def generate_dataset(
    shape_id: str,
    distribution: str,
    out_dir: Path,
    *,
    write_csv: bool = False,
    seed: int | None = None,
) -> dict[str, Any]:
    if shape_id not in common.SHAPE_SPECS:
        raise ValueError(f"Unknown shape_id: {shape_id}. Choices: {list(common.SHAPE_SPECS)}")
    if distribution not in common.VALID_DISTRIBUTIONS:
        raise ValueError(f"Unknown distribution: {distribution}")
    rows, cols, role = common.SHAPE_SPECS[shape_id]
    actual_seed = derive_seed(shape_id, distribution) if seed is None else seed
    rng = common.SplitMix64(actual_seed)

    values = generate_values(rows, cols, distribution, rng)
    directions = generate_directions(cols, distribution)
    weights = [rng.uniform(0.1, 1.0) for _ in range(cols)]

    dataset_id = f"{shape_id.lower()}_{rows}x{cols}_{distribution}"
    bin_path = out_dir / f"{dataset_id}.bmb"
    file_sha, values_sha = common.write_bmds(bin_path, rows, cols, values, weights, directions)

    csv_path_rel: str | None = None
    if write_csv:
        if rows * cols > 5000:
            raise ValueError(f"Refusing to write CSV preview for large shape {rows}x{cols}")
        csv_path = out_dir / f"{dataset_id}.csv"
        with csv_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            header = ["alt_id"] + [f"c{j}({'-' if directions[j] else '+'})" for j in range(cols)]
            writer.writerow(header)
            for i in range(rows):
                row_vals = [repr(values[i * cols + j]) for j in range(cols)]
                writer.writerow([f"r{i}"] + row_vals)
        csv_path_rel = csv_path.name

    return {
        "dataset_id": dataset_id,
        "dataset_class": (
            "numerical_stress"
            if distribution
            in ("near_uniform", "sparse_zero", "repeated_rows", "high_dynamic_range", "partial_constant_cols")
            else "performance"
        ),
        "shape_id": shape_id,
        "role": role,
        "rows": rows,
        "cols": cols,
        "distribution": distribution,
        "rng": common.RNG_ID,
        "seed": actual_seed,
        "file": bin_path.name,
        "csv_preview": csv_path_rel,
        "byte_size": bin_path.stat().st_size,
        "file_sha256": file_sha,
        "values_sha256": values_sha,
        "raw_values_bytes": rows * cols * 8,
    }


def write_invalid_fixtures(out_dir: Path) -> list[dict[str, Any]]:
    cases = [
        {
            "case_id": "invalid_nan_value",
            "expected_error": "NonFinite",
            "rows": 2,
            "cols": 2,
            "values": [1.0, math.nan, 2.0, 3.0],
            "weights": [0.5, 0.5],
            "directions": [0, 1],
        },
        {
            "case_id": "invalid_inf_value",
            "expected_error": "NonFinite",
            "rows": 2,
            "cols": 2,
            "values": [1.0, math.inf, 2.0, 3.0],
            "weights": [0.5, 0.5],
            "directions": [0, 1],
        },
        {
            "case_id": "invalid_all_constant",
            "expected_error": "NoVariation",
            "rows": 3,
            "cols": 2,
            "values": [5.0, 10.0, 5.0, 10.0, 5.0, 10.0],
            "weights": [0.5, 0.5],
            "directions": [0, 1],
        },
        {
            "case_id": "invalid_zero_weights",
            "expected_error": "InvalidWeights",
            "rows": 3,
            "cols": 2,
            "values": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            "weights": [0.0, 0.0],
            "directions": [0, 1],
        },
        {
            "case_id": "invalid_too_few_rows",
            "expected_error": "TooFewRows",
            "rows": 1,
            "cols": 2,
            "values": [1.0, 2.0],
            "weights": [0.5, 0.5],
            "directions": [0, 1],
        },
    ]
    out: list[dict[str, Any]] = []
    for c in cases:
        path = out_dir / f"{c['case_id']}.bmb"
        file_sha, values_sha = common.write_bmds(
            path, c["rows"], c["cols"], c["values"], c["weights"], c["directions"]
        )
        out.append(
            {
                "dataset_id": c["case_id"],
                "dataset_class": "invalid_boundary",
                "expected_error": c["expected_error"],
                "rows": c["rows"],
                "cols": c["cols"],
                "file": path.name,
                "byte_size": path.stat().st_size,
                "file_sha256": file_sha,
                "values_sha256": values_sha,
            }
        )
    return out


def build_manifest(fixtures: list[dict[str, Any]], invalid_fixtures: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schema_version": "1.0.0",
        "format": "BMDS0001",
        "endianness": "little",
        "dtype": "ieee754_binary64",
        "layout": "row_major_contiguous",
        "rng": common.RNG_ID,
        "base_seed": common.BASE_SEED,
        "generator": "benchmarks/cross-language/datasets/generate.py",
        "shapes": {
            sid: {
                "rows": r,
                "cols": c,
                "elements": r * c,
                "raw_values_bytes": r * c * 8,
                "role": role,
                "committed": sid == "XS",
            }
            for sid, (r, c, role) in common.SHAPE_SPECS.items()
        },
        "iso_element_10m_group": ["XXL", "XL", "ISO3", "W3"],
        "committed_fixtures": fixtures,
        "invalid_boundary_fixtures": invalid_fixtures,
        "planned_core_performance_matrix": [
            {"shape_id": sid, "distribution": "uniform", "seed": derive_seed(sid, "uniform")}
            for sid in ("XS", "S", "M", "L", "XL", "XXL", "W1", "W2", "ISO3", "W3")
        ],
        "planned_extended_matrix": [
            {"shape_id": sid, "distribution": dist, "seed": derive_seed(sid, dist)}
            for sid in ("S", "M", "L")
            for dist in (
                "normal",
                "log_normal",
                "mixed_benefit_cost",
                "correlated_criteria",
                "near_uniform",
                "sparse_zero",
                "repeated_rows",
                "high_dynamic_range",
                "partial_constant_cols",
            )
        ],
    }


def write_committed_fixtures() -> None:
    fixtures_dir = common.FIXTURES_DIR
    fixtures_dir.mkdir(parents=True, exist_ok=True)
    fixtures = [
        generate_dataset("XS", "uniform", fixtures_dir, write_csv=True),
        generate_dataset("XS", "near_uniform", fixtures_dir, write_csv=False),
        generate_dataset("XS", "partial_constant_cols", fixtures_dir, write_csv=False),
        generate_dataset("XS", "repeated_rows", fixtures_dir, write_csv=False),
    ]
    invalid = write_invalid_fixtures(fixtures_dir)
    manifest = build_manifest(fixtures, invalid)
    common.MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(fixtures)} valid fixtures, {len(invalid)} invalid fixtures, and manifest.json.")


def verify_committed_fixtures() -> None:
    import tempfile

    manifest = json.loads(common.MANIFEST_PATH.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="bmds-verify-") as tmp:
        tmp_dir = Path(tmp)
        for entry in manifest["committed_fixtures"]:
            regen = generate_dataset(entry["shape_id"], entry["distribution"], tmp_dir, seed=entry["seed"])
            if regen["file_sha256"] != entry["file_sha256"]:
                raise SystemExit(
                    f"Determinism mismatch for {entry['dataset_id']}: "
                    f"{regen['file_sha256']} != {entry['file_sha256']}"
                )
            disk_path = common.FIXTURES_DIR / entry["file"]
            disk_sha = common.sha256_file(disk_path)
            if disk_sha != entry["file_sha256"]:
                raise SystemExit(
                    f"On-disk fixture SHA mismatch for {entry['dataset_id']}: {disk_sha} != {entry['file_sha256']}"
                )
        for entry in manifest["invalid_boundary_fixtures"]:
            disk_path = common.FIXTURES_DIR / entry["file"]
            disk_sha = common.sha256_file(disk_path)
            if disk_sha != entry["file_sha256"]:
                raise SystemExit(
                    f"Invalid fixture SHA mismatch for {entry['dataset_id']}: {disk_sha} != {entry['file_sha256']}"
                )
    print(
        f"Verified {len(manifest['committed_fixtures'])} valid + "
        f"{len(manifest['invalid_boundary_fixtures'])} invalid fixtures (exact SHA-256 match)."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="BloodModel BMDS0001 deterministic dataset generator.")
    parser.add_argument("--list", action="store_true", help="List available shapes and distributions.")
    parser.add_argument("--write-fixtures", action="store_true", help="Generate committed XS fixtures + manifest.json.")
    parser.add_argument("--verify-fixtures", action="store_true", help="Regenerate fixtures in tmp and check SHA-256.")
    parser.add_argument("--shape", choices=sorted(common.SHAPE_SPECS), help="Shape ID to generate.")
    parser.add_argument("--distribution", choices=common.VALID_DISTRIBUTIONS, default="uniform")
    parser.add_argument("--out-dir", type=Path, default=common.GENERATED_DIR)
    parser.add_argument("--write-csv", action="store_true", help="Also emit CSV preview (<= 5,000 elements only).")
    args = parser.parse_args()

    if args.list:
        print("Shapes:")
        for sid, (r, c, role) in common.SHAPE_SPECS.items():
            print(f"  {sid:5s} {r:>8d} x {c:<6d} ({r*c*8:>10d} B raw)  {role}")
        print("Distributions:", ", ".join(common.VALID_DISTRIBUTIONS))
        return
    if args.write_fixtures:
        write_committed_fixtures()
        return
    if args.verify_fixtures:
        verify_committed_fixtures()
        return
    if args.shape:
        entry = generate_dataset(args.shape, args.distribution, args.out_dir, write_csv=args.write_csv)
        print(json.dumps(entry, indent=2))
        return
    parser.print_help()


if __name__ == "__main__":
    main()
