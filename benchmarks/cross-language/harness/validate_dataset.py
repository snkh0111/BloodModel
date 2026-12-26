"""Validate BMDS0001 dataset files, manifest.json, and synthetic result schema fixture."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import common  # noqa: E402


def validate_all_fixtures() -> None:
    manifest = json.loads(common.MANIFEST_PATH.read_text(encoding="utf-8"))
    if manifest.get("format") != "BMDS0001" or manifest.get("endianness") != "little":
        raise SystemExit("Manifest format/endianness mismatch")
    if manifest.get("layout") != "row_major_contiguous":
        raise SystemExit("Manifest layout mismatch")

    for entry in manifest["committed_fixtures"]:
        path = common.FIXTURES_DIR / entry["file"]
        parsed = common.read_bmds(path, require_valid_dataset=True)
        if parsed["file_sha256"] != entry["file_sha256"]:
            raise SystemExit(f"{path}: file SHA-256 mismatch")
        if parsed["values_sha256"] != entry["values_sha256"]:
            raise SystemExit(f"{path}: values SHA-256 mismatch")
        if parsed["rows"] != entry["rows"] or parsed["cols"] != entry["cols"]:
            raise SystemExit(f"{path}: shape mismatch")
        if parsed["byte_size"] != entry["byte_size"]:
            raise SystemExit(f"{path}: byte_size mismatch")

    for entry in manifest["invalid_boundary_fixtures"]:
        path = common.FIXTURES_DIR / entry["file"]
        parsed = common.read_bmds(path, require_valid_dataset=False)
        if parsed["file_sha256"] != entry["file_sha256"]:
            raise SystemExit(f"{path}: invalid fixture SHA-256 mismatch")

    synth_path = common.FIXTURES_DIR / "synthetic_result.fixture.json"
    synth = json.loads(synth_path.read_text(encoding="utf-8"))
    if synth.get("is_synthetic_fixture") is not True:
        raise SystemExit("Synthetic result fixture must set is_synthetic_fixture=true")
    common.validate_result_record(synth)
    print(
        f"Validated manifest.json, {len(manifest['committed_fixtures'])} valid fixtures, "
        f"{len(manifest['invalid_boundary_fixtures'])} invalid fixtures, and synthetic_result.fixture.json."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate BMDS0001 datasets and benchmark fixtures.")
    parser.add_argument("files", nargs="*", type=Path, help="Optional explicit .bmb files to validate.")
    parser.add_argument("--fixtures-only", action="store_true", help="Validate committed fixtures + manifest.")
    parser.add_argument("--allow-invalid", action="store_true", help="Only verify container header/length.")
    args = parser.parse_args()

    if args.fixtures_only or not args.files:
        validate_all_fixtures()
        return
    for path in args.files:
        parsed = common.read_bmds(path, require_valid_dataset=not args.allow_invalid)
        print(
            f"OK {path.name}: {parsed['rows']}x{parsed['cols']} "
            f"bytes={parsed['byte_size']} sha256={parsed['file_sha256']}"
        )


if __name__ == "__main__":
    main()
