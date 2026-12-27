"""Run with python playground/tests/browser.py URL [--engine chromium|firefox|webkit]."""

import argparse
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


def interactions(page, chromium):
    el = page.locator
    state(page, 'SUCCESS')
    ranks(page, [1, 3, 2])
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
                assert numbers(page, '#summary td[data-value]', 'value') == [0, 1, .5, .25, 1, 0]
            if method == 'entropy_weights':
                assert math.isclose(sum(numbers(page, '[data-weight]', 'weight')), 1)

    el('#method').select_option('topsis')
    for i, weight in enumerate(('3', '2')):
        el(f'#weight-{i}').fill(weight)
    calculate(page)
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
        paste(page, '\n'.join(prefix + str(i) for i in range(rows)))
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
        calculate(page)
        winner = el(RANKS + '[data-rank="1"]')
        expect(winner).to_have_attribute('data-row', str(rows - 1))
        assert math.isclose(float(winner.get_attribute('data-score')), 1)
        if rows == 100:
            second = el(RANKS + '[data-rank="2"]')
            assert math.isclose(float(second.get_attribute('data-score')), 98 / 198)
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
    context.on('page', lambda p: p.on('pageerror', lambda e: errors.append(str(e))))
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
        'src/strings.mjs', 'wasm/model.wasm', 'wasm/adapter.mjs', 'wasm/browser/client.mjs',
        'wasm/browser/protocol.mjs', 'wasm/browser/worker.mjs')}
    for method, address, body in requests:
        resource = urlsplit(address)
        assert (resource.scheme, resource.netloc) == (target.scheme, target.netloc), address
        assert resource.path in assets and not resource.query and not resource.fragment, address
        assert method == 'GET' and body is None and PRIVATE not in address, address
    assert any(urlsplit(address).path.endswith('/wasm/model.wasm') for _, address, _ in requests)
    context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url')
    parser.add_argument('--engine', choices=ENGINES)
    args = parser.parse_args()
    if urlsplit(args.url).hostname not in ('localhost', '127.0.0.1', '::1'):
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
