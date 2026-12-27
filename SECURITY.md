# Security Policy

## Scope

BloodModel (`mcdm`) is a pure mathematical modeling library operating on in-memory numeric vectors. It does not perform network requests, execute shell commands, or read/write files inside the core package. File parsing exists only in the optional example CLI packages (`examples/`).

## Supported Versions

| Version | Supported |
|---|---|
| `0.2.x` (latest release: `v0.2.0`) | Yes |
| `0.1.x` | Previous release (no long-term maintenance commitment) |

## Reporting a Vulnerability

If you discover a security or soundness issue — such as unexpected panics/traps on untrusted matrix dimensions, memory safety bugs triggered through BloodModel code, integer overflow issues, or path/parsing bugs in the example CLIs — please report it responsibly:

- **Preferred:** Use GitHub Private Vulnerability Reporting on the [BloodModel Security tab](https://github.com/snkh0111/BloodModel/security/advisories).
- Do not open a public issue with exploit details before a fix is available.

Please include:

1. Affected commit or version and Blood toolchain version (`blood --version`)
2. Operating system and architecture
3. Minimal reproduction input and steps
4. Expected vs. actual behavior

We will acknowledge reports and coordinate remediation as promptly as maintainer availability allows. Because Blood itself is pre-alpha (`0.0.x`), compiler or runtime vulnerabilities should also be reported upstream to [anomalyco/blood](https://github.com/anomalyco/blood).
