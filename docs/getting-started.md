# Getting Started

This guide covers toolchain requirements, installing `mcdm` in a standalone Blood project, and running repository checks.

## Requirements

- [Blood](https://github.com/anomalyco/blood) `0.0.23` (compiler version)
- Clang `16+` (for native builds and tests)
- Python `3.11+` (optional; used only for cross-language `Decimal` validation and reporting scripts)

**Version distinction:** `BloodModel v0.2.0` is the latest released library tag (includes adaptive ranking; `v0.1.0` used baseline `order.sort_by`). `Blood 0.0.23` is the Blood compiler version.

| Platform | Toolchain | Status |
|---|---|---|
| Linux x86_64 | Blood `0.0.23`, Clang `16+` | Verified on GitHub Actions (`ubuntu-24.04`); dedicated host perf reproduction pending |
| Windows x64 | Blood `0.0.23`, LLVM/Clang `20.1.8`, MSVC + Windows SDK | Verified locally and on GitHub Actions (`windows-2022`) |

## Install via CLI

```sh
blood pkg add github:snkh0111/BloodModel@v0.2.0 --path packages/mcdm
blood pkg lock
```

## Declare Explicitly in `package.blood`

Blood has no central package registry yet. You can also declare the dependency directly:

```blood
Package {
    name: "my_app"
    version: "0.1.0"
    entry: "my_app.main"
    deps: [
        Dep {
            name: "mcdm"
            source: .Git {
                url: "https://github.com/snkh0111/BloodModel.git"
                tag: "v0.2.0"
                path: "packages/mcdm"
            }
        }
    ]
}
```

To pin a specific commit instead of a release tag, replace `tag: "v0.2.0"` with `rev: "<40-hex-commit-sha>"`. The Playground uses this form for generated CRITIC-TOPSIS projects (`rev: "e66a9698ff6374c413035d805d7ad0b71e698b60"`) and AHP-TOPSIS projects (`rev: "f811b64048c1ef4c9800882c3b00513b4f4d41a2"`), because the `v0.2.0` tag does not include either method.

> **Blood `0.0.23` limitation:** `.Path { path: "..." }` is only accepted for packages inside the same `workspace.blood`. Pointing `.Path` at an external checkout fails with `does not resolve to a workspace member`. Use `.Git` with an `https://` URL (note: on Windows, `blood pkg lock` may reject `file://` URLs or drive-letter paths) for standalone projects.

## Standalone Consumer Example

```blood
namespace my_app

pub fn main() fails { std.sys.IoError, mcdm.MatrixError, mcdm.TopsisError } {
    provide { std.sys.Host } {
        let m = mcdm.DecisionMatrix {
            rows: 3,
            cols: 2,
            directions: [.Benefit, .Cost],
            values: [60.0, 100.0, 75.0, 130.0, 90.0, 140.0],
        }
        let r = mcdm.entropy_topsis(m)?
        assert r.evaluation.ranks == [1, 3, 2]
        let caught = try {
            let bad = mcdm.DecisionMatrix {
                rows: 2, cols: 1, directions: [.Benefit], values: [5.0, 5.0]
            }
            let _ = mcdm.entropy_topsis(bad)?
            false
        } catch {
            mcdm.MatrixError.NoVariation => true,
            _ => false,
        }
        assert caught
        std.sys.Stdio.write_out(std.bytes.of_str(
            "ranks: ${r.evaluation.ranks[0]}, ${r.evaluation.ranks[1]}, ${r.evaluation.ranks[2]}\n"
        ))?
    }
}
```

Lock and run:

```sh
blood pkg lock
blood check
blood run my_app.main
```

## Running the Repository Checks

```sh
git clone https://github.com/snkh0111/BloodModel.git
cd BloodModel
blood check
blood lint
blood test --engine vm
blood test
```

On Windows PowerShell with a local `.tools` toolchain configured:

```powershell
. .\env.ps1
.\test.cmd
```
