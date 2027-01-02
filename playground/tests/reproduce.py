"""Compare isolated native packages with the browser Worker: python -I playground/tests/reproduce.py URL."""

import argparse
import json
import math
from pathlib import Path
import struct
import subprocess
import tempfile
import sys

from playwright.sync_api import Error, sync_playwright


if sys.flags.safe_path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import local_preview


ROOT = Path(__file__).resolve().parents[2]
EQUIPMENT = [[60, 100], [75, 130], [90, 140]]
CASES = {
    'default': ('entropy_topsis', EQUIPMENT, [0, 1], []),
    'manual': ('topsis', EQUIPMENT, [0, 1], [3, 2]),
    'scaled': ('topsis', EQUIPMENT, [0, 1], ['3e150', '2e150']),
    'constant-negative': ('entropy_weights', [[-9, 5], [-2, 5], [4, 5]], [1, 0], []),
    'tie-zero-weight': ('topsis', [[-1, 3], [7, 4], [7, 5]], [0, 1], [1, 0]),
    'boundaries': ('normalize', [['-0', '0', '-1.7976931348623157e308', '1e-17'],
                                 ['5e-324', '1.7976931348623157e308', '-0', '1e-16'],
                                 ['1e-323', '1e+280', '-1e+280', '1e-15']], [0, 1, 0, 1], []),
    'limit': ('entropy_topsis', [[(r * 11 + c * 3) % 37 - 18 for c in range(10)]
                                 for r in range(100)], [0, 1] * 5, []),
    'critic-device': ('critic_topsis', EQUIPMENT, [0, 1], []),
    'critic-constant': ('critic_topsis', [[5, 1, 3], [5, 2, 1], [5, 7, 2]], [0, 0, 1], []),
    'critic-cloud': ('critic_topsis', [[8, 32, 121, 45], [16, 64, 178, 38], [4, 16, 66, 60],
                                        [32, 128, 341, 30], [12, 48, 149, 52]], [0, 0, 1, 1], []),
    'critic-limit': ('critic_topsis', [[(r * 11 + c * 3) % 37 - 18 for c in range(10)]
                                        for r in range(100)], [0, 1] * 5, []),
    'ahp-order1': ('ahp_topsis', [[1], [3]], [0], [], [1]),
    'ahp-order2-3': ('ahp_topsis', EQUIPMENT, [0, 1], [], [1, 3, 1 / 3, 1]),
    'ahp-order2-third': ('ahp_topsis', EQUIPMENT, [0, 1], [], [1, 1 / 3, 3, 1]),
    'ahp-constant': ('ahp_topsis', [[5, 1, 3], [5, 2, 1], [5, 7, 2]], [0, 0, 1], [],
                     [1, 2, 4, 0.5, 1, 2, 0.25, 0.5, 1]),
    'ahp-procurement': ('ahp_topsis', [[87, 36, 99.4, 9], [94, 47, 99.7, 11],
                                       [81, 32, 98.9, 7], [90, 43, 99.9, 10]], [0, 1, 0, 1], [],
                        [1, 2, 0.5, 5, 0.5, 1, 1 / 3, 2, 2, 3, 1, 7, 0.2, 0.5, 1 / 7, 1]),
    'ahp-tie': ('ahp_topsis', [[1, 1], [10, 5], [10, 5]], [0, 0], [], [1, 2, 0.5, 1]),
    'ahp-order15': ('ahp_topsis', [[(r * 13 + c * 7) % 41 + 1 for c in range(15)] for r in range(3)],
                    [0, 1] * 7 + [0], [],
                    [(1.0 if i == j else (1.0 if (i, j) in ((0, 1), (1, 0)) else (i + 1) / (j + 1)))
                     for i in range(15) for j in range(15)]),
    'ahp-limit': ('ahp_topsis', [[(r * 11 + c * 3) % 37 - 18 for c in range(15)] for r in range(66)],
                  [0, 1] * 7 + [0], [],
                  [(i + 1) / (j + 1) for i in range(15) for j in range(15)]),
}
CRITIC_REV = 'e66a9698ff6374c413035d805d7ad0b71e698b60'
AHP_REV = 'f811b64048c1ef4c9800882c3b00513b4f4d41a2'
CRITIC_FIELDS = ['normalized', 'constant', 'sigma', 'conflict', 'information', 'critic_weights',
                 'weights', 'd_plus', 'd_minus', 'scores', 'ranks']
AHP_FIELDS = ['normalized', 'constant', 'ahp_weights', 'lambda_max', 'iterations', 'residual',
              'consistency_index', 'consistency_ratio', 'status', 'weights', 'd_plus', 'd_minus',
              'scores', 'ranks']
GENERATE = """
import { readFileSync } from 'node:fs';
import { generate } from './playground/src/generate.mjs';
import { request } from './playground/src/model.mjs';
const { model, op, judgment } = JSON.parse(readFileSync(0, 'utf8'));
const input = request(model, op);
if (judgment) input.judgment = judgment;
process.stdout.write(JSON.stringify(generate({input})));
"""
REFERENCE = """async ({model, op, judgment}) => {
    const {request} = await import('./src/model.mjs');
    const {createBloodModelClient} = await import('./wasm/browser/client.mjs');
    const client = createBloodModelClient({wasmURL: './wasm/model.wasm'});
    try {
        const input = request(model, op);
        if (judgment) input.judgment = judgment;
        return await client.run(input);
    } finally { client.dispose(); }
}"""


def native(data):
    op = data['op']
    # Compile only local generator output, never browser-supplied code.
    generated = subprocess.run(['node', '--input-type=module', '-e', GENERATE], cwd=ROOT,
                               input=json.dumps(data), encoding='utf-8', stdout=subprocess.PIPE, check=True)
    files = json.loads(generated.stdout)
    assert set(files) == {'main.blood', 'package.blood', 'README.md'}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        assert ROOT not in folder.parents
        for name, text in files.items():
            (folder / name).write_bytes(text.encode())
        for command in ('pkg lock', 'check', 'lint', 'build', 'run'):
            run = subprocess.run(['blood', *command.split()], cwd=folder, check=True,
                                 stdout=subprocess.PIPE, encoding='utf-8', timeout=180)
            if command == 'pkg lock':
                lock = (folder / 'package.lock').read_text(encoding='utf-8')
                assert 'path: "packages/mcdm"' in lock
                if op == 'critic_topsis':
                    assert f'commit: "{CRITIC_REV}"' in lock and 'ref:' not in lock, lock
                elif op == 'ahp_topsis':
                    assert f'commit: "{AHP_REV}"' in lock and 'ref:' not in lock, lock
                else:
                    assert 'ref: "refs/tags/v0.2.0"' in lock
                    assert 'commit: "e50eb1d342b4f04104dd5a31c28002d33af5f588"' in lock
    fields = {}
    for line in run.stdout.splitlines():
        field, index, decimal, *bits = line.split()
        values = fields.setdefault(field, [])
        assert int(index) == len(values) + 1, line
        if field in ('ranks', 'constant', 'iterations'):
            assert not bits, line
            value = int(decimal)
            if field == 'constant':
                assert value in (0, 1), line
        elif field == 'status':
            assert not bits and decimal in ('Passed', 'Failed', 'NotApplicable'), line
            value = decimal
        elif field == 'consistency_ratio' and decimal == 'null':
            assert not bits, line
            value = None
        else:
            word, = bits
            value, = struct.unpack('>d', int(word).to_bytes(8, 'big'))
            assert math.isfinite(value) and float(decimal) == value, line
        values.append(value)
    if op == 'critic_topsis':
        assert list(fields) == CRITIC_FIELDS, list(fields)
    if op == 'ahp_topsis':
        assert list(fields) == AHP_FIELDS, list(fields)
        for key in ('lambda_max', 'iterations', 'residual', 'consistency_index', 'consistency_ratio', 'status'):
            assert len(fields[key]) == 1, (key, fields[key])
            fields[key] = fields[key][0]
    return fields


def compare(actual, reference):
    assert actual.keys() == reference.keys() and 'normalized' in actual
    maxima = {}
    for key, expected in reference.items():
        if key in ('status', 'iterations', 'consistency_ratio'):
            value = actual[key]
            if key in ('status', 'iterations'):
                assert value == expected, (key, value, expected)
                maxima[key] = 0
            elif expected is None:
                assert value is None, (key, value, expected)
                maxima[key] = 0
            else:
                error = abs(value - expected)
                limit = 1e-12 + 1e-10 * abs(expected)
                assert value is not None and math.isfinite(expected) and error <= limit, (key, value, expected, limit)
                maxima[key] = error
            continue
        if key in ('lambda_max', 'residual', 'consistency_index'):
            value = actual[key]
            error = abs(value - expected)
            limit = 1e-12 + 1e-10 * abs(expected)
            assert math.isfinite(expected) and error <= limit, (key, value, expected, limit)
            maxima[key] = error
            continue
        assert len(actual[key]) == len(expected) > 0, key
        maxima[key] = 0
        for i, (value, ref) in enumerate(zip(actual[key], expected)):
            error = abs(value - ref)
            limit = 0 if key in ('ranks', 'constant') else 1e-12 + 1e-10 * abs(ref)
            assert math.isfinite(ref) and error <= limit, (key, i, value, ref, limit)
            maxima[key] = max(maxima[key], error)
    return maxima


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url', help='Trusted local Playground URL ending in /')
    args = parser.parse_args()
    if not local_preview(args.url):
        parser.error('Use a local HTTP Playground URL ending in /')
    if not __debug__:
        parser.error('Assertions are required')
    version = subprocess.check_output(['blood', '--version'], encoding='utf-8').strip()
    assert version.startswith('blood 0.0.23 '), version
    print(version, f'v0.2.0 e50eb1d342b4 | CRITIC rev {CRITIC_REV[:12]} | AHP rev {AHP_REV[:12]} | pkg lock, check, lint, build, run', flush=True)
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Error:
            browser = pw.chromium.launch(channel='chrome')
        print('Browser:', browser.version, flush=True)
        page = browser.new_page()
        page.goto(args.url)
        for name, spec in CASES.items():
            op, values, directions, weights = spec[:4]
            judgment = {'size': len(directions), 'values': spec[4]} if len(spec) > 4 else None
            model = dict(rows=[''] * len(values), cols=[''] * len(directions), directions=directions,
                         values=[list(map(str, row)) for row in values], weights=list(map(str, weights)))
            data = dict(model=model, op=op)
            if judgment:
                data['judgment'] = judgment
            reference = page.evaluate(REFERENCE, data)
            result = native(data)
            maxima = compare(result, reference)
            if name == 'default':
                assert result['ranks'] == [1, 3, 2]
            if name == 'critic-device':
                assert result['ranks'] == [1, 3, 2]
                assert [round(x, 12) for x in result['critic_weights']] == [0.489995996797, 0.510004003203]
            if name == 'critic-constant':
                assert result['constant'] == [1, 0, 0] and result['ranks'] == [3, 2, 1]
            if name == 'ahp-order1':
                assert result['status'] == 'NotApplicable' and result['consistency_ratio'] is None
            if name == 'ahp-order2-3':
                assert result['status'] == 'NotApplicable' and result['consistency_ratio'] is None
                assert result['ranks'] == [3, 2, 1] and result['scores'][2] == 0.75
            if name == 'ahp-order2-third':
                assert result['status'] == 'NotApplicable' and result['consistency_ratio'] is None
                assert result['ranks'] == [1, 2, 3] and result['scores'][0] == 0.75
            if name == 'ahp-constant':
                assert result['status'] == 'Passed' and result['constant'] == [1, 0, 0] and result['ranks'] == [3, 2, 1]
            if name == 'ahp-procurement':
                assert result['status'] == 'Passed' and result['ranks'] == [3, 2, 4, 1]
            if name == 'ahp-tie':
                assert result['ranks'] == [3, 1, 1]
            if name == 'ahp-order15':
                assert result['status'] == 'Passed' and result['consistency_ratio'] is not None
            if name == 'ahp-limit':
                assert result['status'] == 'Passed' and len(result['ranks']) == 66
            if name == 'manual':
                manual = result
            if name == 'scaled':
                compare(result, manual)
            if name == 'tie-zero-weight':
                assert result['ranks'] == [3, 1, 1]
            checks = sum(len(v) if isinstance(v, list) else 1 for v in result.values())
            print(name, op, checks, 'checks; max abs:', maxima, flush=True)
        browser.close()


if __name__ == '__main__':
    main()
