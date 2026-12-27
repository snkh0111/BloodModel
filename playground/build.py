"""Build the standalone Playground under a new OUT/BloodModel/playground/ tree."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WASM = ROOT / 'bindings/wasm'
PREFIX = 'BloodModel/playground'
MODULE = 'wasm/model.wasm'
ASSETS = {
    'analysis.css': HERE / 'analysis.css',
    'src/import.mjs': HERE / 'src/import.mjs',
    'src/analysis.mjs': HERE / 'src/analysis.mjs',
    'src/charts.mjs': HERE / 'src/charts.mjs',
    'index.html': HERE / 'index.html',
    'styles.css': HERE / 'styles.css',
    'icon.svg': ROOT / 'docs/assets/brand/bloodmodel-icon.svg',
    'src/export.mjs': HERE / 'src/export.mjs',
    'src/generate.mjs': HERE / 'src/generate.mjs',
    'src/output.mjs': HERE / 'src/output.mjs',
    'src/app.mjs': HERE / 'src/app.mjs',
    'src/model.mjs': HERE / 'src/model.mjs',
    'src/strings.mjs': HERE / 'src/strings.mjs',
    'wasm/adapter.mjs': WASM / 'adapter.mjs',
    'wasm/browser/client.mjs': WASM / 'browser/client.mjs',
    'wasm/browser/protocol.mjs': WASM / 'browser/protocol.mjs',
    'wasm/browser/worker.mjs': WASM / 'browser/worker.mjs',
}


def build(out):
    out.mkdir(parents=True, exist_ok=False)
    target = out / PREFIX
    try:
        for name, source in ASSETS.items():
            if not source.is_file() or source.resolve() != source:
                raise ValueError(f'Expected a regular source file: {source}')
            dest = target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
        subprocess.run([sys.executable, '-I', str(WASM / 'build.py'), str(target / MODULE)],
                       check=True)
    except (OSError, ValueError, subprocess.CalledProcessError):
        shutil.rmtree(out)
        raise
    print(f'Built {target}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path, metavar='OUT')
    args = parser.parse_args()
    try:
        build(args.out)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Build failed: {error}\n')


if __name__ == '__main__':
    main()
