"""Prepare the native/Decimal oracle, then compare one ordered Wasm result array."""
from __future__ import annotations

import argparse
import csv
from dataclasses import replace
from decimal import Decimal, localcontext
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'validation'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import m4_suite as suite
import critic_corpus
import ahp_corpus


ERRORS = {
    'MatrixError.TooFewRows': 1, 'MatrixError.NoColumns': 2,
    'MatrixError.ShapeMismatch': 3, 'MatrixError.DirectionMismatch': 4,
    'MatrixError.NonFinite': 5, 'MatrixError.RangeOverflow': 6,
    'MatrixError.NoVariation': 7, 'TopsisError.InvalidShape': 11,
    'TopsisError.InvalidMask': 12, 'TopsisError.InvalidValue': 13,
    'TopsisError.InvalidWeights': 14, 'TopsisError.NumericFailure': 15,
    'CriticError.NoVariation': 16, 'CriticError.NoConflict': 17,
    'AhpError.InvalidSize': 40, 'AhpError.InvalidShape': 41,
    'AhpError.NonFinite': 42, 'AhpError.NonPositive': 43,
    'AhpError.InvalidDiagonal': 44, 'AhpError.NonReciprocal': 45,
    'AhpError.InvalidTolerance': 46, 'AhpError.InvalidIterationLimit': 47,
    'AhpError.InvalidThreshold': 48, 'AhpError.NonConvergence': 49,
    'AhpError.NumericFailure': 50, 'AhpError.CriteriaMismatch': 51,
    'AhpError.Inconsistent': 52,
}


def dump(path, obj):
    path.write_text(json.dumps(obj, default=str, allow_nan=False) + '\n', encoding='utf-8')


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def fixed_case():
    data = suite.HERE
    fixture = json.loads(subprocess.check_output([sys.executable, '-B', str(data / 'reference.py')]))
    if fixture != load(data / 'expected.json'):
        raise ValueError('reference.py disagrees with expected.json')
    with (data / 'case.csv').open(encoding='utf-8-sig') as f:
        _, *rows = csv.reader(f)
    case = suite.Case('fixture', 'fixture', 'entropy_topsis', len(rows), 2,
                      [float(x) for row in rows for x in row[1:]], [0, 1])
    results = fixture['results']
    ref = {k: fixture[k] for k in ('weights', 'entropy')}
    ref['normalized'] = [x for row in results for x in row['normalized']]
    for k, name in [('scores', 'score'), ('d_plus', 'd_plus'), ('d_minus', 'd_minus'), ('ranks', 'rank')]:
        ref[k] = [row[name] for row in results]
    return case, ref


def inputs(case, op):
    # JSON has no NaN/Infinity. The JS runner converts these tokens with Number.
    values = [x if math.isfinite(x) else ('NaN' if math.isnan(x) else str(x).replace('inf', 'Infinity'))
              for x in case.values]
    return dict(op=op, rows=case.rows, cols=case.cols, values=values,
                directions=case.directions or list(map(int, case.constant)), weights=case.weights)


def flatten(result):
    if 'error' not in result:
        return {k: v for k, v in result.items() if k != 'constant'}
    name, *position = result['error'].split()
    return dict(error=ERRORS[name], row=int(position[0]) if len(position) == 2 else -1,
                col=int(position[-1]) if position else -1)


def native_batch(directory, cases):
    # An explicit nested workspace prevents Blood from discovering the parent workspace.
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        work = Path(tmp)
        (work / 'workspace.blood').write_text('Workspace { members: ["mcdm"] }\n', encoding='utf-8')
        package = work / 'mcdm'
        package.mkdir()
        for path in suite.PACKAGE.glob('*.blood'):
            if not path.name.endswith('_tests.blood'):
                shutil.copyfile(path, package / path.name)
        (package / 'runner.blood').write_text(suite.BLOOD_RUNNER_SRC, encoding='utf-8')
        suite.write_batch_input(work / 'batch_in.txt', cases)
        exe = work / ('runner.exe' if sys.platform == 'win32' else 'runner')
        subprocess.run(['blood', 'build', 'mcdm.main', '-o', str(exe), '--release'], cwd=work, check=True)
        subprocess.run([str(exe)], cwd=work, check=True)
        return suite.parse_batch_output(work / 'batch_out.txt', cases)


def prepare(directory):
    directory.mkdir(parents=True, exist_ok=True)
    cases = suite.build_cases()
    if len(cases) != 301:
        raise ValueError('Unexpected suite size')
    fixture, fixed = fixed_case()
    cases.append(fixture)
    # A dyadic normalization lets the native runner evaluate the manual branch
    # directly on exactly the same normalized f64 inputs.
    raw = suite.Case('dynamic', 'dynamic', 'entropy_topsis', 4, 3,
                     [-4., 8., 9., 0., 6., 9., 4., 4., 9., -2., 0., 9.], [0, 1, 0])
    manual = suite.Case('manual', 'dynamic', 'topsis', 4, 3,
                        [0., 0., 0., .5, .25, 0., 1., .5, 0., .25, 1., 0.],
                        constant=[False, False, True], weights=[2., 3., 4.])
    cases.extend([raw, manual, replace(manual, case_id='mask', kind='entropy_weights',
                                       weights=[], constant=[False, False, False]),
                  replace(manual, case_id='value', values=manual.values[:-1] + [-.5])])
    cases.append(suite.Case('signed_zero', 'dynamic', 'entropy_topsis', 3, 2,
                            [-0., 1., 0., 1., 1., -0.], [0, 1]))
    batch = [inputs(c, c.kind if c.kind == 'entropy_topsis' else c.kind + '_normalized') for c in cases]
    extra = ['normalize', 'entropy_weights', 'topsis']
    batch.extend(inputs(replace(raw, weights=manual.weights if op == 'topsis' else []), op) for op in extra)
    critic_ids, critic_batch, critic_native, critic_decimal = critic_corpus.prepare_critic(directory)
    ahp_ids, ahp_batch, ahp_native, ahp_decimal = ahp_corpus.prepare_ahp(directory)
    batch.extend(critic_batch)
    batch.extend(ahp_batch)
    dump(directory / 'cases.json', batch)
    dump(directory / 'ids.json', [c.case_id for c in cases] + extra + critic_ids + ahp_ids)
    native = native_batch(directory, cases)
    decimal = [suite.compute_reference(c) for c in cases]
    for i, c in enumerate(cases):
        if native[i].get('constant') != decimal[i].get('constant'):
            raise ValueError(f'Native mask mismatch: {c.case_id}')
    decimal[cases.index(fixture)] = fixed
    native = [flatten(r) for r in native]
    decimal = [flatten(r) for r in decimal]
    for name, results in [('native', native), ('decimal', decimal)]:
        by_id = {c.case_id: r for c, r in zip(cases, results, strict=True)}
        norm = {'normalized': by_id['dynamic']['normalized']}
        if norm['normalized'] != manual.values:
            raise ValueError('Inconsistent manual case')
        by_id['normalize'] = norm
        by_id['entropy_weights'] = {**norm, **{k: by_id['dynamic'][k] for k in ('entropy', 'weights')}}
        by_id['topsis'] = {**norm, **by_id['manual']}
        values = list(by_id.values())
        if name == 'native':
            values.extend(r if 'error' not in r else flatten(r) for r in critic_native)
            values.extend(r if 'error' not in r else flatten(r) for r in ahp_native)
        else:
            values.extend(r if 'error' not in r else flatten(r) for r in critic_decimal)
            values.extend(r if 'error' not in r else flatten(r) for r in ahp_decimal)
        dump(directory / (name + '.json'), values)
    print(f'Prepared {len(batch)} cases in {directory}')


def _convert_reference(field, value):
    if field in ('status', 'iterations', 'constant', 'ranks'):
        return value
    if isinstance(value, list):
        return [Decimal(x) for x in value]
    if value is None:
        return None
    return Decimal(value)


def check_pair(cases, observed, expected):
    # Guard all dimensions before analyze_results (which uses zip). Invalid
    # records become explicit errors so the rest of the batch is still checked.
    refs = {}
    actuals = []
    failures = []
    error_checks = 0
    for index, case in enumerate(cases):
        ref = expected[index]
        got = observed[index] if index < len(observed) else None
        if 'error' in ref:
            error_checks += 1
            # The suite compares the 'error' key, so include both coordinates.
            refs[case.case_id] = {'error': ref}
        else:
            refs[case.case_id] = {k: _convert_reference(k, v) for k, v in ref.items()}
        problem = None
        if not isinstance(got, dict) or got.keys() != ref.keys():
            problem = 'unexpected fields or missing result'
        elif 'error' in ref:
            if any(type(v) is not int for v in got.values()):
                problem = 'non-integer error or position'
        else:
            for field, rv in ref.items():
                gv = got.get(field)
                if field == 'status':
                    if not isinstance(gv, str):
                        problem = 'invalid status'
                        break
                elif field == 'iterations':
                    if type(gv) is not int or gv < 1:
                        problem = 'invalid iterations'
                        break
                elif rv is None:
                    if gv is not None:
                        problem = f'invalid {field}'
                        break
                elif isinstance(rv, list):
                    if not isinstance(gv, list) or len(gv) != len(rv):
                        problem = f'invalid {field} length'
                        break
                    if any(type(x) not in (int, float) or not math.isfinite(x)
                           or (field == 'ranks' and type(x) is not int)
                           or (field == 'constant' and
                               (type(x) is not int or x not in (0, 1))) for x in gv):
                        problem = f'invalid {field} number'
                        break
                elif type(gv) not in (int, float) or not math.isfinite(gv):
                    problem = f'invalid {field} number'
                    break
        if problem:
            failures.append(dict(case_id=case.case_id, index=index, reason=problem,
                                 got=repr(got), expected=ref))
            actuals.append({'error': problem})
        else:
            actuals.append({'error': got} if 'error' in got else got)
    if len(observed) != len(cases):
        failures.append(dict(reason='result count', got=len(observed), expected=len(cases)))
    summary, mismatches = suite.analyze_results(cases, refs, actuals)
    failures.extend(mismatches)

    # The original suite checks a fixed field list; verify additional critic and
    # AHP diagnostics (numeric vectors, scalars, status and optional CR) with the
    # same decimal conversion, tolerance and ULP statistics.
    checked = {'normalized', 'entropy', 'weights', 'd_plus', 'd_minus',
               'scores', 'constant', 'ranks'}

    def touch(fname, category):
        fs = summary['field_stats'].setdefault(fname, {
            'count': 0, 'max_abs': 0.0, 'max_abs_case': '', 'max_rel': 0.0,
            'max_rel_case': '', 'max_ulp': 0, 'max_ulp_case': '', 'failures': 0})
        cs = summary['category_stats'].setdefault(category, {
            'count': 0, 'max_abs': 0.0, 'max_abs_case': '', 'max_rel': 0.0,
            'max_rel_case': '', 'max_ulp': 0, 'max_ulp_case': '', 'failures': 0})
        return fs, cs

    def compare_numeric(case, fname, idx, g, want):
        fs, cs = touch(fname, case.category)
        with localcontext() as ctx:
            ctx.prec = suite.DEC_PREC
            for st in (fs, cs):
                st['count'] += 1
            abs_d = abs(suite.dec_from_f64(g) - want)
            abs_err = float(abs_d)
            rel_err = float(abs_d / abs(want)) if abs(want) > Decimal('1e-15') else 0.0
            ulp = suite.ulp_distance(g, float(want))
            for st in (fs, cs):
                if abs_err > st['max_abs']:
                    st['max_abs'], st['max_abs_case'] = abs_err, f'{case.case_id}[{idx}]'
                if rel_err > st['max_rel']:
                    st['max_rel'], st['max_rel_case'] = rel_err, f'{case.case_id}[{idx}]'
                if ulp > st['max_ulp']:
                    st['max_ulp'], st['max_ulp_case'] = ulp, f'{case.case_id}[{idx}]'
            limit = suite.TOL_ABS + suite.TOL_REL * abs(want)
            if abs_d > limit:
                fs['failures'] += 1
                cs['failures'] += 1
                failures.append(dict(
                    case_id=case.case_id, category=case.category, field=fname,
                    index=idx, got=repr(g), expected=str(want), abs_err=abs_err,
                    rel_err=rel_err, ulp=ulp, limit=float(limit)))

    for index, case in enumerate(cases):
        ref = expected[index]
        got = observed[index] if index < len(observed) else None
        if 'error' in ref or not isinstance(got, dict) or 'error' in got:
            continue
        converted = refs[case.case_id]
        for fname, rv in ref.items():
            if fname in checked or fname not in got:
                continue
            gv = got[fname]
            if fname == 'iterations':
                fs, cs = touch(fname, case.category)
                for st in (fs, cs):
                    st['count'] += 1
                if type(gv) is not int or gv < 1 or (rv is not None and gv != rv):
                    for st in (fs, cs):
                        st['failures'] += 1
                    failures.append(dict(case_id=case.case_id, category=case.category,
                                         field=fname, got=repr(gv), expected=repr(rv)))
            elif fname == 'status':
                fs, cs = touch(fname, case.category)
                for st in (fs, cs):
                    st['count'] += 1
                if gv != rv:
                    for st in (fs, cs):
                        st['failures'] += 1
                    failures.append(dict(case_id=case.case_id, category=case.category,
                                         field=fname, got=repr(gv), expected=repr(rv)))
            elif fname == 'consistency_ratio' and rv is None:
                fs, cs = touch(fname, case.category)
                for st in (fs, cs):
                    st['count'] += 1
                if gv is not None:
                    for st in (fs, cs):
                        st['failures'] += 1
                    failures.append(dict(case_id=case.case_id, category=case.category,
                                         field=fname, got=repr(gv), expected='None'))
            elif isinstance(rv, list):
                for idx, (g, want) in enumerate(zip(gv, converted[fname])):
                    compare_numeric(case, fname, idx, g, want)
            else:
                compare_numeric(case, fname, 0, gv, converted[fname])
    summary.update(error_checks=error_checks, failure_count=len(failures), failures=failures)
    return summary


def compare(directory, result):
    ids = load(directory / 'ids.json')
    inputs_json = load(directory / 'cases.json')
    native = load(directory / 'native.json')
    decimal = load(directory / 'decimal.json')
    wasm = load(result)
    # Require exact ranks even for the original tie-boundary diagnostic.
    cases = [replace(c, allow_tie_boundary_flip=False) for c in suite.build_cases()]
    if ids[:len(cases)] != [c.case_id for c in cases] or len(set(ids)) != len(ids):
        raise ValueError('Unexpected case ids; rerun prepare')
    if not len(ids) == len(inputs_json) == len(native) == len(decimal):
        raise ValueError('Incomplete oracle; rerun prepare')
    for index in range(len(cases), len(ids)):
        case = inputs_json[index]
        size = case.get('size', case.get('rows', 0))
        rows = case.get('rows', size)
        cols = case.get('cols', size)
        cases.append(suite.Case(ids[index], 'extra', case['op'], rows, cols,
                                case.get('values', [])))
    if not isinstance(wasm, list):
        raise ValueError('Expected an ordered array of Wasm results')
    report = {
        'native_decimal': check_pair(cases, native, decimal),
        'wasm_decimal': check_pair(cases, wasm, decimal),
        'wasm_native': check_pair(cases, wasm, native),
    }
    path = directory / (result.name + '.parity.json')
    dump(path, report)
    print(path)
    for pair, summary in report.items():
        checks = sum(s['count'] for s in summary['field_stats'].values())
        print(f"{pair}: {checks} numeric, {summary['rank_exact']}/{summary['rank_total']} ranks, "
              f"{summary['property_checks']} properties, {summary['error_checks']} errors checked, "
              f"{summary['failure_count']} failures")
    if any(s['failure_count'] for s in report.values()):
        raise SystemExit(1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest='action')
    commands.add_parser('prepare').add_argument('directory', type=Path)
    compare_parser = commands.add_parser('compare')
    compare_parser.add_argument('directory', type=Path)
    compare_parser.add_argument('result', type=Path)
    args = parser.parse_args()
    if args.action == 'prepare':
        prepare(args.directory.resolve())
    else:
        compare(args.directory, args.result)
