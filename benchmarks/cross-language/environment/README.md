# Environment Inspection (Privacy-Safe)

`inspect_env.py` collects only the hardware and toolchain fields required to interpret cross-language benchmark measurements:

- **Allowed:** CPU model string (from OS APIs), physical/logical core counts, total RAM in bytes, OS family/release/architecture, versions of `blood`, `clang`, `python`, `numpy`, `jsonschema`, `rustc`, `cargo`, and active BLAS/OpenMP/Rayon thread-limit environment variables.
- **Explicitly excluded:** usernames, home directories, hostnames, IP/MAC addresses, device serial numbers, hardware UUIDs, SSH configs, tokens, secrets, private paths, and unrelated environment variables.

Any accidental absolute paths in compiler version banners are scrubbed. Local snapshots saved under `environment/*.local.json` are excluded by `.gitignore`.

```sh
python3 benchmarks/cross-language/environment/inspect_env.py
python3 benchmarks/cross-language/environment/inspect_env.py --output benchmarks/cross-language/environment/host.local.json
```
