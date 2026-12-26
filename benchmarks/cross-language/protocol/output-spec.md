# Unified Cross-Language Output Protocol (`BMOUT001`)

All four implementations (`bloodmodel`, `python_pure`, `python_numpy`, `rust`) emit identical lossless outputs so independent verification reads real binary64 arrays and exact integer ranks—never rounded text or checksum-only summaries.

## 1. Binary Container (`BMOUT001`)

- **Byte order:** Little-endian (`<`)
- **Float encoding:** IEEE-754 `binary64` (`f64` / `float64`)
- **Integer ranks:** `u64` LE, 1-based competition ranks, stored in the **original input row order**
- **Alignment:** All `f64` and `u64` sections precede the `u8` constant-column mask so every multi-byte array is strictly 8-byte aligned.

### Header (56 bytes, struct `<8sIIQQQQQ`)

| Offset | Size | Type | Field | Meaning |
|---:|---:|---|---|---|
| 0 | 8 | ASCII bytes | `magic` | Exact literal `BMOUT001` |
| 8 | 4 | `u32` LE | `version` | Format version (`1`) |
| 12 | 4 | `u32` LE | `flags` | Bitmask of present sections |
| 16 | 8 | `u64` LE | `rows` | Matrix row count `m` |
| 24 | 8 | `u64` LE | `cols` | Matrix column count `n` |
| 32 | 8 | `u64` LE | `checksum_u64` | Post-computation FNV-1a 64-bit digest over present sections |
| 40 | 8 | `u64` LE | `reserved0` | Must be `0` |
| 48 | 8 | `u64` LE | `reserved1` | Must be `0` |

### Section Flag Bits & Fixed Payload Order

| Order | Flag Bit | Field | Element Type | Length |
|---:|---:|---|---|---:|
| 1 | `1` (`0x01`) | `normalized_values` | `f64` LE | `rows * cols` (row-major) |
| 2 | `4` (`0x04`) | `entropy` | `f64` LE | `cols` |
| 3 | `8` (`0x08`) | `weights` | `f64` LE | `cols` |
| 4 | `16` (`0x10`) | `d_plus` | `f64` LE | `rows` |
| 5 | `32` (`0x20`) | `d_minus` | `f64` LE | `rows` |
| 6 | `64` (`0x40`) | `scores` | `f64` LE | `rows` |
| 7 | `128` (`0x80`) | `ranks` | `u64` LE | `rows` |
| 8 | `2` (`0x02`) | `constant_mask` | `u8` (`0`/`1`) | `cols` |

*(Note: `constant_mask` is serialized last strictly for 8-byte alignment.)*

### Required Flags Per Workload

| Workload | Required Flags | Bitmask |
|---|---|---:|
| `normalize` | `normalized_values \| constant_mask` | `0x03` (`3`) |
| `entropy_weights` | `entropy \| weights` | `0x0c` (`12`) |
| `topsis` | `weights \| d_plus \| d_minus \| scores \| ranks` | `0xf8` (`248`) |
| `entropy_topsis` | all 8 sections | `0xff` (`255`) |

## 2. Canonical FNV-1a 64-bit Digest

- Offset basis: `14695981039346656037` (`0xcbf29ce484222325`)
- Prime: `1099511628211` (`0x00000100000001b3`)
- Update step per `u64` word `x`: `h = ((h ^ x) * prime) mod 2^64`
- For `f64`: convert via IEEE-754 `to_bits() -> u64`.
- For `u8` (`constant_mask`): widen to `u64` (`0` or `1`).
- Hash `flags` (as `u64`), `rows`, `cols`, then each present section in the exact payload order above.
- **Scope:** Strictly for same-implementation determinism checks and DCE/output-consumption proof (`same_implementation_determinism_only`). Never used to assert cross-language binary float equality.

## 3. Input-Read Proof & JSON Metadata Sidecar

Every runner prints a single-line JSON object to stdout with:
- `format`: `"BMOUT001"`
- `implementation`: `"bloodmodel" | "python_pure" | "python_numpy" | "rust"`
- `track`: `"track_a_math_equiv" | "track_b_numerically_matched"`
- `implementation_version`: exact version/commit string
- `workload`: `"normalize" | "entropy_weights" | "topsis" | "entropy_topsis"`
- `dataset_id`: string
- `rows`, `cols`: integers (`null` on early read/format failure)
- `input_bytes_read`: integer byte count actually read from the `.bmb` file
- `input_values_fnv1a64`: 16-hex FNV-1a digest over `values` `u64` bits (proves exact binary64 matrix read matches the harness)
- `status`: `"ok" | "error"`
- `error_category`: canonical string or `null` (`TooFewRows`, `NoColumns`, `ShapeMismatch`, `DirectionMismatch`, `NonFinite`, `RangeOverflow`, `NoVariation`, `InvalidShape`, `InvalidMask`, `InvalidValue`, `InvalidWeights`, `NumericFailure`, `IoError`, `FormatError`)
- `error_message`: string or `null`
- `checksum_u64`: 16-hex FNV-1a output digest or `null`
- `output_file`: path string or `null`

## 4. Runner CLI Contract

All four runners accept the same uniform CLI flags:
```text
--input <path.bmb>
--workload <normalize|entropy_weights|topsis|entropy_topsis>
--output <path.bmout>
--track <a|b>        (optional; defaults to a)
--dataset-id <id>    (optional; defaults to input file stem)
```
For `entropy_weights` and `topsis`, runners automatically read the raw `.bmb` and execute the prerequisite `normalize` step **inside** the runner (never taking pre-normalized hidden inputs from another language), or accept a pre-validated normalized `.bmb` only when explicitly invoked under a future kernel-only harness during formal kernel-only benchmarking. In parity verification, every runner starts from the identical raw `.bmb` file so no intermediate state is hidden or shared!
