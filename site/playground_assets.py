"""Assemble and verify the exact Pages file set from a standalone Playground build."""
from hashlib import sha256
from pathlib import Path
import runpy
import stat

manifest = runpy.run_path(str(Path(__file__).resolve().parents[1] / "playground/build.py"))
ASSETS = manifest["ASSETS"]
MODULE = manifest["MODULE"]


def is_link(path: Path) -> bool:
    return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def read_tree(root: Path) -> dict[str, bytes]:
    if not root.is_dir() or is_link(root):
        raise ValueError("Expected regular Playground directory")
    files = {}
    for path in root.rglob("*"):
        if is_link(path):
            raise ValueError(f"Unexpected link: {path.name}")
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError(f"Unexpected entry: {path.name}")
        files[path.relative_to(root).as_posix()] = path.read_bytes()
    return files


def published_files(source: Path, base: str, origin: str) -> dict[str, bytes]:
    files = read_tree(source)
    if files.keys() != ASSETS.keys() | {MODULE}:
        raise ValueError("Unexpected or missing Playground assets")
    for name, path in ASSETS.items():
        if files[name] != path.read_bytes():
            raise ValueError(f"Playground asset differs from source: {name}")
    if not files[MODULE].startswith(b"\0asm\x01\0\0\0"):
        raise ValueError("Invalid Playground WASM header")

    # Keep relative module imports, Worker and WASM URLs together across upgrades.
    digest = sha256()
    for name, data in sorted(files.items()):
        digest.update(name.encode() + b"\0" + sha256(data).digest())
    version = digest.hexdigest()
    page = files.pop("index.html").decode()
    for name in ("icon.svg", "styles.css", "analysis.css", "src/app.mjs"):
        page = page.replace(f'"{name}"', f'"{base}/playground/{version}/{name}"')
    url = f"{origin}{base}/playground/"
    description = "Rank alternatives with entropy weighting and TOPSIS using Blood WebAssembly in your browser."
    metadata = f"""  <meta name="description" content="{description}">
  <link rel="canonical" href="{url}">
  <link rel="alternate" hreflang="en" href="{url}">
  <link rel="alternate" hreflang="zh-Hans" href="{url}?lang=zh">
  <meta property="og:title" content="BloodModel Playground">
  <meta property="og:description" content="{description}">
  <meta property="og:image" content="{origin}{base}/assets/brand/bloodmodel-social-preview.png">
  <meta name="twitter:card" content="summary_large_image">
"""
    result = {f"{version}/{name}": data for name, data in files.items()}
    result["index.html"] = page.replace("</head>", metadata + "</head>").encode()
    return result
