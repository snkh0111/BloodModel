"""Read-only integrity and provenance auditor for sorting study directories."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyze_study  # noqa: E402
import run_study  # noqa: E402


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_bmscr_with_python(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    if len(raw) < 16 or raw[:8] != b"BMSCR001":
        raise ValueError(f"Invalid BMSCR001 header: {path.name}")
    n = struct.unpack_from("<Q", raw, 8)[0]
    if len(raw) != 16 + n * 8:
        raise ValueError(f"Invalid BMSCR001 length: {path.name}")
    scores = list(struct.unpack_from(f"<{n}d", raw, 16))
    adj_v = sum(1 for i in range(1, n) if scores[i - 1] < scores[i])
    py_ranks = run_study.python_non_chaining_ranks(scores)
    return {
        "name": path.name,
        "size_bytes": path.stat().st_size,
        "sha256": file_sha256(path),
        "n": n,
        "adj_violations": adj_v,
        "adj_rate_display": analyze_study.format_adj_rate(adj_v, n),
        "order_category": analyze_study.classify_order_category(path.stem, adj_v, n),
        "py_rank_fnv": run_study.fnv_u64_list(py_ranks),
    }


def audit_study_dir(data_dir: Path, *, t2_files: list[tuple[str, Path]] | None = None) -> dict[str, Any]:
    issues: list[str] = []
    manifest_path = data_dir / "manifest.json"
    manifest: dict[str, Any] = {}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        issues.append("manifest_missing")

    runs_dir = data_dir / "runs"
    inv_files = sorted(runs_dir.glob("*.json")) if runs_dir.exists() else []
    invocations = [json.loads(p.read_text(encoding="utf-8")) for p in inv_files]

    jsonl_audits: dict[str, Any] = {}
    for key, fname in (("t1", "t1_samples.jsonl"), ("t2", "t2_samples.jsonl"), ("m1", "m1_samples.jsonl")):
        p = data_dir / fname
        if p.exists():
            _, aud = analyze_study.audit_jsonl_records(p)
            jsonl_audits[key] = aud
            if aud["status"] != "PASS":
                issues.append(f"{key}:{','.join(aud['issues'])}")

    # Check manifest t2_inputs completeness vs observed t2_samples.jsonl
    if "t2" in jsonl_audits and jsonl_audits["t2"]["valid_unique_records"] > 0:
        recorded_labels = {item.get("label") for item in manifest.get("t2_inputs", [])}
        if not recorded_labels:
            issues.append("manifest_missing_t2_inputs")

    t2_py_checks: list[dict[str, Any]] = []
    if t2_files:
        t2_recs, _ = analyze_study.audit_jsonl_records(data_dir / "t2_samples.jsonl")
        obs_by_label: dict[str, dict[str, Any]] = {}
        for rec in t2_recs:
            d = obs_by_label.setdefault(str(rec["dist"]), {"rank_fnvs": set(), "adj_vs": set(), "ns": set()})
            d["rank_fnvs"].add(str(rec.get("rank_fnv")))
            d["adj_vs"].add(int(rec.get("adj_violations")))
            d["ns"].add(int(rec.get("n")))
        for label, path in t2_files:
            info = verify_bmscr_with_python(path)
            obs = obs_by_label.get(label, {})
            match_fnv = obs.get("rank_fnvs") == {info["py_rank_fnv"]}
            match_adj = obs.get("adj_vs") == {info["adj_violations"]}
            match_n = obs.get("ns") == {info["n"]}
            info.update({
                "label": label,
                "match_rank_fnv": match_fnv,
                "match_adj_violations": match_adj,
                "match_n": match_n,
            })
            if not (match_fnv and match_adj and match_n):
                issues.append(f"t2_python_mismatch:{label}")
            t2_py_checks.append(info)

    status = "PASS" if not issues else ("PARTIAL" if manifest else "FAIL")
    return {
        "data_dir": data_dir.name,
        "status": status,
        "manifest_schema_version": manifest.get("schema_version", 1),
        "invocation_count": len(invocations),
        "manifest_t2_input_count": len(manifest.get("t2_inputs", [])),
        "jsonl_audits": jsonl_audits,
        "t2_python_checks": t2_py_checks,
        "issues": issues,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only integrity audit for sorting study directory.")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--t2-input", action="append", default=[], help="LABEL=PATH to BMSCR001 file")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    t2_files: list[tuple[str, Path]] = []
    for spec in args.t2_input:
        label, pstr = spec.split("=", 1)
        t2_files.append((label, Path(pstr)))

    report = audit_study_dir(args.data_dir, t2_files=t2_files or None)
    text = json.dumps(report, indent=2) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
    if report["status"] == "FAIL":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
