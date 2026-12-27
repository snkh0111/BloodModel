"""Build the Blood Wasm binding in an isolated workspace using only public sources."""

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


BINDING = Path(__file__).resolve().parent
MCDM = BINDING.parents[1] / "packages" / "mcdm"


def tool(variable, default):
    name = os.environ.get(variable) or default
    executable = shutil.which(name)
    if not executable:
        raise FileNotFoundError(f"Cannot find {name!r}; set {variable} or update PATH")
    # Keep the executable name intact: wasm-ld may be a symlink to lld.
    # Rust's Windows lld-wrapper dispatches case-sensitively, unlike PATHEXT.
    if os.name == "nt" and executable.lower().endswith(".exe"):
        executable = executable[:-4] + ".exe"
    return os.path.abspath(executable)


def stage(source, target):
    # Mixed CRLF/LF checkouts must produce the same build inputs as a fresh clone.
    data = source.read_bytes().replace(b"\r\n", b"\n")
    digest = hashlib.sha256(data).hexdigest()
    target.write_bytes(data)
    if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Staged file differs from source: {source.name}")
    print(f"SHA256 (LF) {target.parent.name}/{target.name}: {digest}", flush=True)


def build(output):
    blood = tool("BLOOD", "blood")
    cc = tool("BLOOD_CC", "clang")
    ld = tool("BLOOD_WASM_LD", "wasm-ld")
    env = dict(os.environ, BLOOD_CC=cc, BLOOD_WASM_LD=ld)
    env["PATH"] = os.pathsep.join([os.path.dirname(cc), os.path.dirname(ld), os.environ.get("PATH", "")])

    with tempfile.TemporaryDirectory(prefix="bloodmodel-wasm-") as tmp:
        workspace = Path(tmp)
        for executable in (blood, cc, ld):
            subprocess.run([executable, "--version"], cwd=workspace, env=env, check=True)

        (workspace / "workspace.blood").write_bytes(b'Workspace { members: ["mcdm", "bmwasm"] }\n')
        (workspace / "mcdm").mkdir()
        (workspace / "bmwasm").mkdir()
        for source in sorted(MCDM.glob("*.blood")):
            if not source.name.endswith("_tests.blood"):
                stage(source, workspace / "mcdm" / source.name)
        for name in ("package.blood", "main.blood"):
            stage(BINDING / name, workspace / "bmwasm" / name)

        for command in ("check", "lint"):
            subprocess.run([blood, command], cwd=workspace, env=env, check=True)
        subprocess.run(
            [blood, "build", "bmwasm.root", "--emit", "cdylib",
             "--target", "wasm32-unknown-unknown", "-o", "module.wasm"],
            cwd=workspace, env=env, check=True,
        )
        module = (workspace / "module.wasm").read_bytes()
        if not module.startswith(b"\x00asm\x01\x00\x00\x00"):
            raise ValueError("Expected a WebAssembly v1 binary")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(module)
        print(f"{output}: {len(module)} bytes, SHA256 {hashlib.sha256(module).hexdigest()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, metavar="OUTPUT.wasm")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".wasm":
        parser.error("output must end in .wasm")
    try:
        build(args.output)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Build failed: {error}\n")


if __name__ == "__main__":
    main()
