"""Exercise Playground output on a local preview: python playground/tests/exports_browser.py URL [--shots DIR]."""

import argparse
import csv
import io
import math
from pathlib import Path
import sys
from urllib.parse import urlsplit

from playwright.sync_api import Error, expect, sync_playwright

if sys.flags.safe_path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import ENGINES, PRIVATE, RANKS, calculate, click_point, import_matrix, local_preview, numbers, state


SIZES = ((1440, 900), (1366, 768), (1280, 800), (768, 1024), (390, 844), (360, 800))
TABLES = ['original', 'normalized', 'weights', 'distances', 'ranking']
FILES = {'main': 'main.blood', 'package': 'package.blood', 'readme': 'README.md'}


def download(page, button, filename):
    with page.expect_download(timeout=10000) as event:
        page.locator(button).click()
    item = event.value
    assert item.suggested_filename == filename, item.suggested_filename
    data = item.path().read_bytes()
    assert data, filename
    return data


def copy(page, button, expected, fallback):
    page.locator(button).click()
    area = page.locator('#copy-fallback')
    if fallback:
        expect(area).to_be_visible()
        actual = area.input_value()
        assert area.evaluate('e => e.selectionStart === 0 && e.selectionEnd === e.value.length')
    else:
        page.wait_for_function('async text => (await navigator.clipboard.readText()).replaceAll("\\r\\n", "\\n") === text',
                               arg=expected, timeout=5000)
        expect(area).not_to_be_visible()
        return
    assert actual == expected, (button, len(actual), len(expected), actual[:160], expected[:160])


def close(page):
    page.locator('#close-output').click()
    expect(page.locator('#output')).not_to_be_visible()


def entries(page, enabled):
    for selector in ('#export-results', '#generate-code'):
        control = expect(page.locator(selector))
        if enabled:
            control.to_be_enabled()
        else:
            control.to_be_disabled()


def table(page, op, kind, fallback):
    page.locator('#table-kind').select_option(kind)
    raw = download(page, '#download-csv', f'bloodmodel-{op}-{kind}.csv')
    assert raw.startswith(b'\xef\xbb\xbf') and b'\r\n' in raw
    rest = raw.replace(b'\r\n', b'')
    assert b'\n' not in rest and b'\r' not in rest
    rows = list(csv.reader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True))
    assert all(len(row) == len(rows[0]) for row in rows)
    text = '\n'.join('\t'.join(cell.replace('"', '＂') for cell in row) for row in rows)
    copy(page, '#copy-table', text, fallback)
    return rows


def code(page, fallback, main_only=False, critic=False):
    el = page.locator
    el('#generate-code').click()
    expect(el('#output')).to_be_visible()
    for tab, filename in FILES.items():
        el('#show-' + tab).click()
        source = el('#source').text_content()
        assert source.strip() and PRIVATE not in source, filename
        if tab == 'package':
            assert 'packages/mcdm' in source
            if critic:
                assert 'rev: "e66a9698ff6374c413035d805d7ad0b71e698b60"' in source and 'tag:' not in source
            else:
                assert 'v0.2.0' in source and 'rev:' not in source
        elif tab == 'readme':
            assert 'blood run' in source and 'blood check' in source
        data = download(page, '#download-code', filename)
        assert data.decode('utf-8').replace('\r\n', '\n') == source, filename
        copy(page, '#copy-code', source, fallback)
        if tab == 'main':
            main = source
            if main_only:
                break
    close(page)
    return main


def algorithms(page, fallback):
    el = page.locator
    el('#row-0').fill('中文,"甲"')
    el('#row-1').fill('=1+1')
    el('#row-2').fill(PRIVATE)
    el('#col-0').fill('@指标')
    el('#col-1').fill('价格,"元"')
    el('#cell-0-0').fill('-12.375')
    el('#cell-1-0').fill('7.6543e1')
    for op, count in [('normalize', 2), ('entropy_weights', 3), ('topsis', 5), ('entropy_topsis', 5), ('critic_topsis', 5)]:
        el('#method').select_option(op)
        state(page, 'DIRTY')
        entries(page, False)
        calculate(page)
        entries(page, True)
        el('#export-results').click()
        options = el('#table-kind option:enabled').evaluate_all('opts => opts.map(o => o.value)')
        assert sorted(options) == sorted(TABLES[:count]), (op, options)
        weights_rows = None
        for kind in TABLES[:count]:
            header, *rows = table(page, op, kind, fallback)
            assert [r[0] for r in rows] == (['1', '2'] if kind == 'weights' else ['1', '2', '3'])
            if kind == 'weights':
                if op == 'critic_topsis':
                    assert header == ['CriterionIndex', 'Criterion', 'Direction', 'Constant', 'Sigma', 'Conflict',
                                      'Information', 'CriticWeight', 'EffectiveWeight'], header
                    # Names keep the same quoting and formula guards as every other table.
                    assert [r[1] for r in rows] == ["'@指标", '价格,"元"'], rows
                    assert [r[2] for r in rows] == ['Benefit', 'Cost']
                    assert [r[3] for r in rows] == ['0', '0']
                    weights_rows = rows
                    continue
                middle = 'ManualWeight' if op == 'topsis' else 'Entropy'
                assert header == ['CriterionIndex', 'Criterion', 'Direction', middle, 'EffectiveWeight'], header
                assert [r[2] for r in rows] == ['Benefit', 'Cost']
                assert math.isclose(sum(float(r[-1]) for r in rows), 1, rel_tol=1e-14)
                if op == 'topsis':
                    assert [float(r[3]) for r in rows] == [3, 2]
                continue
            assert [r[1] for r in rows] == ['中文,"甲"', "'=1+1", PRIVATE], rows
            if kind in ('original', 'normalized'):
                assert header == ['OriginalRow', 'Alternative', "'@指标 [Benefit]", '价格,"元" [Cost]'], header
                values = [[float(x) for x in r[2:]] for r in rows]
                if kind == 'original':
                    assert values == [[-12.375, 100], [76.543, 130], [90, 140]], values
                else:
                    assert values[0] == [0, 1] and values[-1] == [1, 0]
            else:
                assert header == ['OriginalRow', 'Alternative', 'DPlus', 'DMinus'] + (
                    ['Score', 'Rank'] if kind == 'ranking' else []), header
                if kind == 'distances':
                    distances = [r[2:4] for r in rows]
                else:
                    assert [r[2:4] for r in rows] == distances
                    for node in el(RANKS).all():
                        r = rows[int(node.get_attribute('data-row'))]
                        assert r[-1] == node.get_attribute('data-rank')
                        assert float(r[-2]) == float(node.get_attribute('data-score'))
        close(page)
        if op == 'critic_topsis':
            # The exported CRITIC columns are the same returned numbers the detail table shows.
            el('#tab-weights').click()
            detail = el('#details tbody tr').evaluate_all(
                'rows => rows.map(r => [...r.cells].slice(2).map(c => c.dataset.value))')
            assert [r[4:] for r in weights_rows] == detail, (weights_rows, detail)
            for column in (7, 8):
                assert math.isclose(sum(float(r[column]) for r in weights_rows), 1, rel_tol=1e-14)
        main = code(page, fallback, main_only=op not in ('entropy_topsis', 'critic_topsis'),
                    critic=op == 'critic_topsis')
        compact = ' '.join(main.split())
        assert f'mcdm.{op}(' in compact and 'rows: 3, cols: 2' in compact
        assert 'directions: [.Benefit, .Cost]' in compact
        assert 'values: [ -12.375, 100.0, 76.543, 130.0, 90.0, 140.0 ]' in compact
        if op == 'topsis':
            assert 'mcdm.topsis(normalized, [3.0, 2.0])' in main
        if op == 'critic_topsis':
            assert 'mcdm.critic_topsis(matrix)?' in main
            assert 'result.critic.weights' in main and 'entropy' not in main
        print(op, count, 'CSV/TSV tables and code OK', flush=True)
    # Leave the default method for the tests that follow.
    el('#method').select_option('entropy_topsis')
    calculate(page)


def large(page, fallback):
    page.on('dialog', lambda d: d.accept())
    # Both dimensions exceed editor and inspector pagination; exercise the full cell budget.
    matrix = [[str(i * 100 + j) for j in range(100)] for i in range(1000)]
    import_matrix(page, '\n'.join('\t'.join(row) for row in matrix))
    calculate(page)
    page.locator('#generate-code').click()
    expect(page.locator('#code-limit')).to_be_visible()
    expect(page.locator('#download-code')).not_to_be_visible()
    close(page)
    page.locator('#export-results').click()
    rows = table(page, 'entropy_topsis', 'original', fallback)
    assert [r[2:] for r in rows[1:]] == matrix
    for kind in TABLES[1:]:
        rows = table(page, 'entropy_topsis', kind, fallback)
        count = 100 if kind == 'weights' else 1000
        assert len(rows) == count + 1 and rows[-1][0] == str(count), kind
    close(page)
    print('1000x100 CSV and TSV including off-page data OK', flush=True)


def stale(page):
    el = page.locator
    downloads = []
    page.on('download', lambda item: downloads.append(item.suggested_filename))
    el('#export-results').click()
    expect(el('#output')).to_be_visible()
    el('#table-kind').select_option('weights')
    # Editing while the export dialog is open invalidates the verified result.
    el('#cell-0-0').evaluate("c => { c.value = '-12'; c.dispatchEvent(new Event('input', {bubbles: true})); }")
    state(page, 'DIRTY')
    expect(el('#output')).not_to_be_visible()
    entries(page, False)
    for button in ('#download-csv', '#copy-table', '#download-code', '#copy-code'):
        el(button).evaluate('b => b.click()')
    page.wait_for_timeout(300)
    assert not downloads, downloads
    # A failed run also leaves nothing downloadable.
    el('#cell-0-0').fill('')
    calculate(page, 'ERROR')
    entries(page, False)
    for button in ('#download-csv', '#copy-code'):
        el(button).evaluate('b => b.click()')
    page.wait_for_timeout(200)
    assert not downloads, downloads
    # Switching method while a generated project is open drops that program.
    el('#reset').click()
    calculate(page)
    el('#generate-code').click()
    expect(el('#code-panel')).to_be_visible()
    el('#method').evaluate("s => { s.value = 'topsis'; s.dispatchEvent(new Event('change', {bubbles: true})); }")
    state(page, 'DIRTY')
    expect(el('#output')).not_to_be_visible()
    entries(page, False)
    for button in ('#download-code', '#copy-code'):
        el(button).evaluate('b => b.click()')
    page.wait_for_timeout(200)
    assert not downloads, downloads
    print('Invalidation, failure and method switch leave no downloadable result', flush=True)


def capture(page, shots, name):
    if shots:
        page.screenshot(path=shots / (name + '.png'), animations='disabled')


def analysis(page, shots):
    el = page.locator
    leader = el(RANKS + '[data-rank="1"] td').nth(1).inner_text()
    expect(el('#interpretation li').first).to_contain_text(leader)
    for phrase in ('综合排名第一名', '权重最高', '不代表主观偏好', '越大越好', '理想解'):
        expect(el('#interpretation')).to_contain_text(phrase)
    el('#reading').evaluate('e => e.scrollIntoView({block:"center"})')
    capture(page, shots, 'reading')
    el('#tab-distances').click()
    values = numbers(page, '#details td[data-value]', 'value')
    xs, ys = values[::2], values[1::2]
    for i in (xs.index(max(xs)), ys.index(max(ys))):
        el('#pick-row').select_option(str((i + 1) % 3))
        click_point(page, xs[i], ys[i], max(xs), max(ys))
        expect(el('#pick-row')).to_have_value(str(i))
        for value in (xs[i], ys[i]):
            expect(el('#point-info')).to_contain_text(f'{value:.6f}')
    el('#distance').evaluate('e => e.scrollIntoView({block:"center"})')
    capture(page, shots, 'scatter')
    el('#precision').click()
    for value in (xs[i], ys[i]):
        expect(el('#point-info')).to_contain_text(str(value))
    el('#precision').click()
    print('Interpretation, edge point selection and precision OK', flush=True)


def layouts(page, shots):
    el = page.locator
    for width, height in SIZES:
        page.set_viewport_size({'width': width, 'height': height})
        page.evaluate('window.scrollTo(0, 0)')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), width
        capture(page, shots, f'{width}-zh')
        for button, label in [('#export-results', 'export'), ('#generate-code', 'code')]:
            el(button).click()
            expect(el('#output')).to_be_visible()
            if label == 'code':
                el('#show-main').click()
            capture(page, shots, f'{width}-{label}')
            bounds = el('#output').bounding_box()
            assert bounds['x'] >= -1 and bounds['x'] + bounds['width'] <= width + 1, bounds
            assert bounds['y'] >= -1 and bounds['y'] + bounds['height'] <= height + 1, bounds
            assert el('#output').evaluate('d => d.scrollWidth <= d.clientWidth + 1'), width
            if width == 1440:
                if label == 'code':
                    for tab in ('package', 'readme'):
                        el('#show-' + tab).click()
                        capture(page, shots, tab)
                else:
                    for kind in TABLES:
                        el('#table-kind').select_option(kind)
                        capture(page, shots, 'csv-' + kind)
            if width <= 390:
                if label == 'code':
                    download(page, '#download-code', 'main.blood')
                else:
                    el('#table-kind').select_option('original')
                    download(page, '#download-csv', 'bloodmodel-entropy_topsis-original.csv')
            close(page)
    page.set_viewport_size({'width': 1440, 'height': 900})
    el('#theme').click()
    expect(el('html')).to_have_attribute('data-theme', 'dark')
    el('#generate-code').click()
    el('#show-main').click()
    capture(page, shots, 'dark-code')
    page.keyboard.press('Escape')
    expect(el('#output')).not_to_be_visible()
    el('#theme').click()
    print('Six responsive sizes, light/dark, mobile downloads OK', flush=True)


def cancellation(context, url):
    page = context.new_page()
    held = []
    page.route('**/wasm/model.wasm', lambda route: held.append(route), times=1)
    with page.expect_request('**/wasm/model.wasm'):
        page.goto(url, wait_until='domcontentloaded')
    expect(page.locator('#cancel')).to_be_enabled()
    entries(page, False)
    page.locator('#cancel').click()
    state(page, 'CANCELLED')
    entries(page, False)
    held[0].abort()
    calculate(page)
    entries(page, True)
    page.close()


def run(browser, url, chromium, shots):
    context = browser.new_context(service_workers='block', viewport={'width': 1440, 'height': 900},
                                  locale='en-US', color_scheme='light')
    target = urlsplit(url)
    if chromium:
        context.grant_permissions(['clipboard-read', 'clipboard-write'], origin=f'{target.scheme}://{target.netloc}')
    requests, errors, logs = [], [], []
    context.on('request', lambda r: requests.append((r.method, r.url, r.post_data)))
    context.on('console', lambda msg: logs.append(msg.text))
    context.on('weberror', lambda e: errors.append(str(e.error)))
    context.on('page', lambda p: p.on('websocket', lambda s: errors.append(s.url)))
    cancellation(context, url)
    page = context.new_page()
    page.goto(url)
    state(page, 'SUCCESS')
    el = page.locator
    if el('html').get_attribute('lang') != 'en':
        el('#lang').click()
    capture(page, shots, 'en')
    el('#lang').click()
    expect(el('html')).to_have_attribute('lang', 'zh-CN')
    layouts(page, shots)
    analysis(page, shots)
    el('#lang').click()
    el('#cell-0-0').fill('')
    entries(page, False)
    calculate(page, 'ERROR')
    entries(page, False)
    if not chromium:
        deny_clipboard(page)
    algorithms(page, not chromium)
    large(page, not chromium)
    stale(page)
    if chromium:
        deny_clipboard(page)
        el('#reset').click()
        calculate(page)
        code(page, True)
        el('#export-results').click()
        table(page, 'entropy_topsis', 'ranking', True)
        close(page)
    assert PRIVATE not in page.evaluate('JSON.stringify([localStorage, sessionStorage, document.cookie, location.href])')
    assert PRIVATE not in str(logs) and not errors, errors
    for method, address, body in requests:
        resource = urlsplit(address)
        assert (resource.scheme, resource.netloc) == (target.scheme, target.netloc), address
        assert resource.path.startswith(target.path.rsplit('/', 1)[0] + '/') and not resource.query, address
        assert method == 'GET' and body is None and PRIVATE not in address, address
    print(len(requests), 'local GET requests, no page errors or private marker leakage', flush=True)
    context.close()


def deny_clipboard(page):
    page.evaluate('''Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {
        writeText: async () => { throw new DOMException('Denied', 'NotAllowedError'); }
    }})''')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url')
    parser.add_argument('--engine', choices=ENGINES)
    parser.add_argument('--shots', type=Path)
    args = parser.parse_args()
    if not local_preview(args.url):
        parser.error('use a local preview URL')
    with sync_playwright() as playwright:
        for engine in ([args.engine] if args.engine else ENGINES):
            driver = getattr(playwright, engine)
            try:
                browser = driver.launch()
            except Error:
                if engine != 'chromium':
                    raise
                browser = driver.launch(channel='chrome')
            try:
                print(engine, browser.version, flush=True)
                run(browser, args.url, engine == 'chromium', args.shots / engine if args.shots else None)
                print(engine, 'PASS', flush=True)
            finally:
                browser.close()


if __name__ == '__main__':
    main()
