"""Run with python playground/tests/browser.py URL [--engine chromium|firefox|webkit]."""

import argparse
from ipaddress import ip_address
import math
import re
from urllib.parse import urlsplit

from playwright.sync_api import Error, expect, sync_playwright


ENGINES = ('chromium', 'firefox', 'webkit')
RANKS = '#ranking tbody tr[data-row][data-rank][data-score]'
PRIVATE = 'PrivateRow872609'


def state(page, expected):
    expect(page.locator('body')).to_have_attribute('data-state', expected, timeout=15000)


def calculate(page, expected='SUCCESS'):
    page.locator('#calculate').click()
    state(page, expected)
    if expected == 'ERROR':
        expect(page.locator('#error')).to_be_visible()
        expect(page.locator('#error')).to_have_text(re.compile(r'\S'))


def numbers(page, selector, key):
    return page.locator(selector).evaluate_all('(nodes, key) => nodes.map(n => Number(n.dataset[key]))', key)


def ranks(page, expected):
    rows = page.locator(RANKS).evaluate_all('nodes => nodes.map(n => n.dataset)')
    actual = {int(row['row']): int(row['rank']) for row in rows}
    assert len(rows) == len(expected) and actual == dict(enumerate(expected)), actual
    assert all(0 <= float(row['score']) <= 1 for row in rows), rows


def paste(page, text, native=False, target='#cell-0-0'):
    cell = page.locator(target)
    cell.focus()
    if native:
        page.evaluate('(text) => navigator.clipboard.writeText(text)', text)
        cell.press('ControlOrMeta+v')
    else:
        cell.evaluate('''(el, text) => {
            const data = new DataTransfer();
            data.setData('text/plain', text);
            const event = new Event('paste', {bubbles: true, cancelable: true});
            Object.defineProperty(event, 'clipboardData', {value: data});
            el.dispatchEvent(event);
        }''', text)


def import_matrix(page, text, headers=False, names=False, action='replace'):
    el = page.locator
    el('#excel').click()
    expect(el('#import-dialog')).to_be_visible()
    el('#import-text').fill(text)
    el('#headers').set_checked(headers)
    el('#names').set_checked(names)
    el('#' + action).click()
    expect(el('#import-dialog')).not_to_be_visible()
    state(page, 'DIRTY')


def imports_and_guards(page, chromium):
    el = page.locator
    el('#row-0').fill(PRIVATE)
    el('#cell-0-0').fill('123')
    # A dismissed destructive action must leave the editor and example in sync.
    for selector in ('#clear', '#reset', '#new', '#remove-row-0', '#remove-col-0', '#example'):
        page.once('dialog', lambda dialog: dialog.dismiss())
        with page.expect_event('dialog') as event:
            if selector == '#example':
                el(selector).select_option('1')
            else:
                el(selector).click()
        assert event.value.type == 'confirm'
        expect(el('#example')).to_have_value('0')
        expect(el('#row-0')).to_have_value(PRIVATE)
        expect(el('#cell-0-0')).to_have_value('123')
        expect(el('#cell-2-1')).to_have_value('140')

    paste(page, '10\t10\r\n20\t20', native=chromium)
    expect(el('#import-dialog')).to_be_visible()
    expect(el('#cell-0-0')).to_have_value('123')
    el('#dismiss').click()
    expect(el('#cell-0-0')).to_have_value('123')
    page.on('dialog', lambda dialog: dialog.accept())
    el('#new').click()
    expect(el('#cell-2-1')).to_have_value('')
    expect(el('#cell-0-0')).to_have_value('')
    el('#reset').click()
    import_matrix(page, '10\t10\n20\t20')
    expect(el('#cell-2-0')).to_have_count(0)
    expect(el('#cell-1-1')).to_have_value('20')
    expect(el('#direction-1')).to_have_value('0')
    calculate(page)
    ranks(page, [2, 1])
    el('#direction-1').select_option('1')
    calculate(page)
    ranks(page, [1, 1])
    expect(el('#interpretation')).to_contain_text(re.compile(r'tie|joint|shared|并列', re.I))
    import_matrix(page, '\tSpeed\tPrice\nAlpha\t60\t100\nBeta\t75\t130\nGamma\t90\t140', True, True)
    for selector, value in (('#row-0', 'Alpha'), ('#row-2', 'Gamma'), ('#col-0', 'Speed'),
                            ('#col-1', 'Price'), ('#cell-1-1', '130')):
        expect(el(selector)).to_have_value(value)
    calculate(page)
    snapshot = el('#summary').inner_text(), el('#interpretation').inner_text()
    el('#excel').click()
    el('#import-text').fill('1\t2\n3\t=4')
    el('#headers').uncheck()
    el('#names').uncheck()
    expect(el('#replace')).to_be_disabled()
    expect(el('#import-status')).to_contain_text(re.compile('2.*2'))
    expect(el('#import-dialog')).to_be_visible()
    el('#dismiss').click()
    expect(el('#cell-0-0')).to_have_value('60')
    expect(el('#cell-2-1')).to_have_value('140')
    expect(el('#row-1')).to_have_value('Beta')
    state(page, 'SUCCESS')
    assert snapshot == (el('#summary').inner_text(), el('#interpretation').inner_text())
    import_matrix(page, '\t指标甲\t成本\n甲\t-1.5e2\t0\n<b>乙</b>\t2\t3', True, True)
    calculate(page)
    expect(el('#ranking')).to_contain_text('<b>乙</b>')
    expect(el('#heatmap th b')).to_have_count(0)
    expect(el('#col-0')).to_have_value('指标甲')


def check_steps(page, *steps):
    actual = page.locator('#steps button[data-step]').evaluate_all('els => els.map(el => el.dataset.step)')
    assert actual == ['standardization', *steps], actual
    expect(page.locator('#step-detail math').first).to_be_visible()
    expect(page.locator('#heatmap button').first).to_be_visible()
    if 'topsis' not in steps:
        expect(page.locator('#distance canvas')).not_to_be_visible()
        expect(page.locator('#ranking')).not_to_be_visible()


def linked(page, row, col):
    el = page.locator
    expect(el('#pick-row')).to_have_value(str(row))
    expect(el('#pick-col')).to_have_value(str(col))
    expect(el('#grid tr.selected[data-row]')).to_have_attribute('data-row', str(row))
    expect(el('#ranking [data-row][aria-pressed=true]')).to_have_attribute('data-row', str(row))
    cell = el('#heatmap button[aria-pressed=true]')
    expect(cell).to_have_attribute('data-row', str(row))
    expect(cell).to_have_attribute('data-col', str(col))


def click_point(page, plus, minus, max_plus, max_minus):
    # Playwright positions are CSS pixels, independent of the canvas backing resolution.
    canvas = page.locator('#distance canvas')
    expect(canvas).to_be_visible()
    width, height = canvas.evaluate('c => [c.clientWidth, c.clientHeight]')
    canvas.click(position={'x': 54 + (width - 78) * plus / (1.08 * max_plus),
                           'y': height - 42 - (height - 66) * minus / (1.08 * max_minus)})


def inspect_results(page, weights):
    el = page.locator
    check_steps(page, 'entropy', 'topsis', 'ranking')
    expect(el('#steps [data-step=standardization]')).to_have_attribute('aria-pressed', 'true')
    leader = el(RANKS + '[data-rank="1"] td').nth(1).inner_text()
    expect(el('#interpretation li').first).to_contain_text(leader)
    expect(el('#interpretation li').first).to_contain_text(re.compile('First place|第一名'))
    expect(el('#heatmap button[data-row][data-col]')).to_have_count(6)
    el('#pick-row').select_option('1')
    for col, value in enumerate((.5, .25)):
        el('#pick-col').select_option(str(col))
        linked(page, 1, col)
        expect(el('#step-detail')).to_contain_text(str(value))
        title = el('#heatmap button[aria-pressed=true]').get_attribute('title')
        assert str(value) in title, title
    for step in ('entropy', 'topsis', 'ranking', 'standardization'):
        button = el(f'#steps [data-step={step}]')
        button.click()
        expect(button).to_have_attribute('aria-pressed', 'true')
        expect(el('#step-detail')).to_contain_text(re.compile(r'\S'))
    el('#heatmap button[data-row="2"][data-col="0"]').click()
    linked(page, 2, 0)
    el('#summary [data-weight]').nth(1).click()
    linked(page, 2, 1)
    el('#summary [data-weight]').first.press('Enter')
    linked(page, 2, 0)
    a, b = weights
    plus, minus = math.hypot(.5 * a, .75 * b), math.hypot(.5 * a, .25 * b)
    click_point(page, plus, minus, max(a, b, plus), max(a, b, minus))
    linked(page, 1, 0)
    el('#tab-distances').click()
    actual = numbers(page, '#details td[data-value]', 'value')
    assert len(actual) == 6 and all(math.isclose(v, ref, rel_tol=1e-14)
                                   for v, ref in zip(actual, (a, b, plus, minus, b, a))), actual
    assert f'{actual[2]:.6f}' in el('#point-info').inner_text()
    el('#precision').click()
    info = el('#point-info').inner_text()
    for value in (*actual[2:4], float(el(RANKS + '[data-row="1"]').get_attribute('data-score'))):
        assert str(value) in info, info
    el('#precision').click()
    el('#tab-normalized').click()
    for action in ('#lang', '#theme', '#lang', '#theme'):
        el(action).click()
        linked(page, 1, 0)
        state(page, 'SUCCESS')


def duplicate_names(page):
    el = page.locator
    import_matrix(page, 'Same\t1\t1\nSame\t1\t1\nSame\t0\t0', names=True)
    calculate(page)
    ranks(page, [1, 1, 3])
    el('#pick-col').select_option('1')
    el('#ranking [data-row="0"]').click()
    linked(page, 0, 1)
    for row in (1, 0):
        click_point(page, 0, 1, 1, 1)
        linked(page, row, 1)
    el('#ranking [data-row="2"]').click()
    linked(page, 2, 1)
    el('#cell-2-1').fill('2')
    state(page, 'DIRTY')
    for selector in ('#ranking', '#heatmap button', '#distance canvas', '#step-detail', '#interpretation li'):
        expect(el(selector).first).not_to_be_visible()
    calculate(page)
    expect(el('#distance canvas')).to_be_visible()


def interactions(page, chromium):
    el = page.locator
    state(page, 'SUCCESS')
    expect(el('#method')).to_have_value('entropy_topsis')
    ranks(page, [1, 3, 2])
    imports_and_guards(page, chromium)
    el('#reset').click()
    state(page, 'DIRTY')
    default = el('#method').input_value()
    el('#method').select_option('entropy_topsis')
    calculate(page)
    ranks(page, [1, 3, 2])
    assert numbers(page, '#details td[data-value]', 'value') == [0, 1, .5, .25, 1, 0]
    weights = numbers(page, '[data-weight]', 'weight')
    assert len(weights) == 2
    for actual, expected in zip(weights, (0.43581499591742356, 0.5641850040825763)):
        assert math.isclose(actual, expected, rel_tol=1e-14)
    for i, score in enumerate((0.5641850040825764, 0.3529078684920941, 0.4358149959174236)):
        actual = el(RANKS + f'[data-row="{i}"]').get_attribute('data-score')
        assert math.isclose(float(actual), score, rel_tol=1e-14)
    inspect_results(page, weights)
    duplicate_names(page)
    for example in ('1', '2', '0'):
        el('#example').select_option(example)
        state(page, 'DIRTY')
        calculate(page)

    methods = el('#method option').evaluate_all('opts => opts.map(o => o.value)')
    assert {'normalize', 'entropy_weights', 'topsis', 'entropy_topsis'} <= set(methods)
    for method in ('normalize', 'entropy_weights'):
        if method in methods:
            el('#method').select_option(method)
            state(page, 'DIRTY')
            calculate(page)
            if method == 'normalize':
                check_steps(page)
                assert numbers(page, '#summary td[data-value]', 'value') == [0, 1, .5, .25, 1, 0]
            if method == 'entropy_weights':
                check_steps(page, 'entropy')
                assert math.isclose(sum(numbers(page, '[data-weight]', 'weight')), 1)

    el('#method').select_option('topsis')
    for i, weight in enumerate(('3', '2')):
        el(f'#weight-{i}').fill(weight)
    calculate(page)
    check_steps(page, 'topsis', 'ranking')
    ranks(page, [3, 2, 1])
    weights = numbers(page, '[data-weight]', 'weight')
    assert len(weights) == 2 and all(math.isclose(x, y, rel_tol=1e-14) for x, y in zip(weights, (.6, .4))), weights
    el('#direction-1').select_option('0')
    state(page, 'DIRTY')
    calculate(page)
    ranks(page, [3, 2, 1])
    assert numbers(page, '#details td[data-value]', 'value')[1] == 0
    el('#direction-1').evaluate('''select => {
        select.add(new Option('Invalid', '2'));
        select.value = '2';
        select.dispatchEvent(new Event('change'));
    }''')
    calculate(page, 'ERROR')
    expect(el('#direction-1')).to_have_attribute('aria-invalid', 'true')
    el('#direction-1').select_option('1')
    el('#weight-0').fill('-1')
    calculate(page, 'ERROR')
    el('#weight-0').fill('0')
    el('#weight-1').fill('0')
    calculate(page, 'ERROR')
    el('#reset').click()
    state(page, 'DIRTY')
    expect(el('#method')).to_have_value(default)
    expect(el('#direction-1')).to_have_value('1')
    el('#cell-0-0').fill('')
    calculate(page, 'ERROR')
    el('#cell-0-0').fill('6e1')
    calculate(page)
    el('#add-row').click()
    el('#add-col').click()
    expect(el('#cell-3-2')).to_be_visible()
    el('#remove-row-3').click()
    el('#remove-col-2').click()
    expect(el('#cell-3-0')).to_have_count(0)
    expect(el('#cell-0-2')).to_have_count(0)
    paste(page, '11\t12\r\n21\t22', native=chromium)
    expect(el('#import-dialog')).to_be_visible()
    el('#headers').uncheck()
    el('#names').uncheck()
    el('#partial').click()
    expect(el('#cell-2-1')).to_have_value('140')
    expect(el('#cell-1-1')).to_have_value('22')
    expect(el('#cell-0-0')).to_have_value('11')
    state(page, 'DIRTY')
    paste(page, '0\t-2.5e1\n7\t8\n', native=chromium, target='#cell-1-1')
    expect(el('#cell-2-2')).to_have_value('8')
    expect(el('#cell-1-1')).to_have_value('0')
    paste(page, '1\t=2', native=chromium, target='#cell-1-1')
    state(page, 'ERROR')
    expect(el('#cell-1-1')).to_have_value('0')
    expect(el('#cell-1-2')).to_have_value('-2.5e1')
    el('#row-0').fill(PRIVATE)
    el('#col-0').fill('Criterion A')
    lang = el('html').get_attribute('lang')
    el('#lang').click()
    expect(el('html')).not_to_have_attribute('lang', lang)
    el('#theme').click()
    expect(el('#row-0')).to_have_value(PRIVATE)
    expect(el('#col-0')).to_have_value('Criterion A')
    assert PRIVATE not in page.evaluate('JSON.stringify([localStorage, sessionStorage, document.cookie, location.href])')
    el('#clear').click()
    expect(el('#cell-0-0')).to_have_value('')
    expect(el('#row-0')).to_have_value(PRIVATE)
    expect(el('#col-0')).to_have_value('Criterion A')
    el('#reset').click()
    expect(el('#row-0')).not_to_have_value(PRIVATE)
    expect(el('#col-0')).not_to_have_value('Criterion A')
    state(page, 'DIRTY')
    expect(el('#cell-0-0')).to_have_value('60')


def boundaries(page):
    el = page.locator
    el('#reset').click()
    el('#method').select_option('topsis')
    el('#remove-row-2').click()
    el('#remove-col-1').click()
    for selector in ('#remove-row-0', '#remove-col-0'):
        if el(selector).is_enabled():
            el(selector).click()
        expect(el('#cell-1-0')).to_be_visible()
    el('#weight-0').fill('1')
    el('#direction-0').select_option('0')
    paste(page, '0\n1')
    calculate(page)
    ranks(page, [2, 1])
    # One benefit criterion makes the TOPSIS score the min-max value itself.
    paste(page, '1\n1\n0.9999999999993\n0.9999999999986\n0')
    calculate(page)
    ranks(page, [1, 1, 1, 4, 5])
    for invalid in ('2\t3\n4', '2\t', '2\t"3"', '2\tNaN', '2\t1e999',
                    '2\n' * 10001, '2\t' * 512 + '2', ('2\t' * 10 + '2\n') * 10000):
        paste(page, invalid)
        if el('#import-dialog').is_visible():
            expect(el('#replace')).to_be_disabled()
            el('#partial').click()
        state(page, 'ERROR')
        expect(el('#error')).to_be_visible()
        expect(el('#cell-0-0')).to_have_value('1')
        expect(el('#cell-0-1')).to_have_count(0)


def pagination(page):
    el = page.locator
    for rows, cols in ((10, 5), (100, 10), (1000, 10), (10000, 10), (195, 512)):
        el('#reset').click()
        el('#method').select_option('entropy_topsis')
        # A visible subset cannot identify this winner: only the final column varies.
        prefix = '1\t' * (cols - 1)
        text = '\n'.join(prefix + str(i) for i in range(rows))
        paste(page, text)
        expect(el('#import-dialog')).to_be_visible()
        expect(el('#import-preview td')).to_have_count(16)
        el('#replace').click()
        state(page, 'DIRTY')
        expect(el('#cell-9-4')).to_be_visible()
        expect(el('#cell-10-0')).to_have_count(0)
        expect(el('#cell-0-5')).to_have_count(0)
        if rows == 100:
            el('#next-cols').click()
            for _ in range(9):
                el('#next-rows').click()
            expect(el('#cell-99-9')).to_have_value('99')
            el('#cell-99-9').fill('198')
            el('#prev-rows').click()
            el('#prev-cols').click()
            expect(el('#cell-80-0')).to_have_value('1')
        started = page.evaluate('performance.now()')
        calculate(page)
        elapsed = page.evaluate('performance.now()') - started
        count = el('#heatmap button[data-row][data-col]').count()
        assert 0 < count <= 50 and el(RANKS).count() == 10, (rows, cols, count)
        print(f'{rows}x{cols}: calculate + render {elapsed:.0f} ms; {count} heat cells', flush=True)
        winner = el(RANKS + '[data-rank="1"]')
        expect(winner).to_have_attribute('data-row', str(rows - 1))
        assert math.isclose(float(winner.get_attribute('data-score')), 1)
        if rows == 100:
            second = el(RANKS + '[data-rank="2"]')
            assert math.isclose(float(second.get_attribute('data-score')), 98 / 198)
        winner.click()
        el('#pick-col').select_option(str(cols - 1))
        linked(page, rows - 1, cols - 1)
        expect(el('#heatmap button[aria-pressed=true]')).to_have_attribute('title', '1')
        if rows == 100:
            el('#pick-row').select_option('98')
            linked(page, 98, 9)
            title = el('#heatmap button[aria-pressed=true]').get_attribute('title')
            assert math.isclose(float(title), 98 / 198, rel_tol=1e-14), title
    for width, height in ((1440, 900), (1366, 768), (1280, 800), (1024, 768),
                          (768, 1024), (390, 844), (360, 800)):
        page.set_viewport_size({'width': width, 'height': height})
        expect(el('#calculate')).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), width


def cancellation(context, url):
    page = context.new_page()
    held = []
    # Leave the first cold fetch pending until its Worker is terminated.
    page.route('**/wasm/model.wasm', lambda route: held.append(route), times=1)
    page.goto(url, wait_until='domcontentloaded')
    if page.locator('body').get_attribute('data-state') == 'DIRTY':
        page.locator('#calculate').click()
    for _ in range(100):
        if held:
            break
        page.wait_for_timeout(50)  # Pump route callbacks before cancelling the Worker.
    assert held, 'Expected a cold module request'
    expect(page.locator('#cancel')).to_be_enabled()
    page.locator('#cancel').click()
    state(page, 'CANCELLED')
    held[0].abort()
    calculate(page)
    page.close()


def run(browser, url, chromium):
    context = browser.new_context(service_workers='block')
    target = urlsplit(url)
    if chromium:
        context.grant_permissions(['clipboard-read', 'clipboard-write'], origin=f'{target.scheme}://{target.netloc}')
    requests, errors, logs = [], [], []
    context.on('request', lambda req: requests.append((req.method, req.url, req.post_data)))
    def monitor(page):
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.on('websocket', lambda socket: errors.append(f'Unexpected WebSocket: {socket.url}'))

    context.on('page', monitor)
    context.on('console', lambda msg: logs.append(msg.text))
    page = context.new_page()
    page.goto(url)
    interactions(page, chromium)
    boundaries(page)
    pagination(page)
    storage = page.evaluate('JSON.stringify([localStorage, sessionStorage, document.cookie, location.href])')
    assert PRIVATE not in storage and PRIVATE not in str(logs)
    cancellation(context, url)
    assert not errors, errors
    prefix = target.path.rsplit('/', 1)[0] + '/'
    assets = {prefix + name for name in (
        '', 'index.html', 'styles.css', 'icon.svg', 'src/app.mjs', 'src/model.mjs',
        'analysis.css', 'src/analysis.mjs', 'src/charts.mjs', 'src/import.mjs',
        'src/export.mjs', 'src/output.mjs', 'src/generate.mjs', 'src/strings.mjs',
        'wasm/model.wasm', 'wasm/adapter.mjs', 'wasm/browser/client.mjs',
        'wasm/browser/protocol.mjs', 'wasm/browser/worker.mjs')}
    for method, address, body in requests:
        resource = urlsplit(address)
        assert (resource.scheme, resource.netloc) == (target.scheme, target.netloc), address
        assert resource.path in assets and not resource.query and not resource.fragment, address
        assert method == 'GET' and body is None and PRIVATE not in address, address
    assert any(urlsplit(address).path.endswith('/wasm/model.wasm') for _, address, _ in requests)
    context.close()


def local_preview(url):
    target = urlsplit(url)
    if target.scheme != 'http' or not target.path.endswith('/'):
        return False
    try:
        return target.hostname == 'localhost' or ip_address(target.hostname).is_loopback
    except ValueError:
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url')
    parser.add_argument('--engine', choices=ENGINES)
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
                run(browser, args.url, engine == 'chromium')
                print(engine, 'PASS', flush=True)
            finally:
                browser.close()


if __name__ == '__main__':
    main()
