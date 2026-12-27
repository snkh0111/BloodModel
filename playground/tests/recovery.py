"""Run with python playground/tests/recovery.py URL against the local preview."""

import argparse
import re
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


WASM = '**/wasm/model.wasm'
WORKER = '**/wasm/browser/worker.mjs'
APP = '**/src/app.mjs'


def state(page, expected):
    expect(page.locator('body')).to_have_attribute('data-state', expected, timeout=10000)
    for selector in ('#export-results', '#generate-code'):
        if expected == 'SUCCESS':
            expect(page.locator(selector)).to_be_enabled()
        else:
            expect(page.locator(selector)).to_be_disabled()


def failure(page, expected, message):
    state(page, expected)
    alert = page.locator('#error')
    expect(alert).to_be_visible()
    expect(alert).to_contain_text(re.compile(message, re.I))


def calculate(page):
    button = page.locator('#calculate')
    expect(button).to_be_enabled()
    button.click()
    state(page, 'SUCCESS')
    expect(page.locator('#error')).to_be_hidden()


def broken_resource(page, url, worker):
    def break_once(route):
        if worker:
            route.fulfill(content_type='text/javascript', body="throw new Error('test worker fault');")
        else:
            route.fulfill(status=404, body='missing module')

    path = WORKER if worker else WASM
    page.context.route(path, break_once, times=1)
    page.goto(url)
    failure(page, 'ERROR', 'worker|线程' if worker else 'load|加载')
    calculate(page)


def unavailable(page, url):
    page.add_init_script('''
        const originalWorker = window.Worker;
        window.Worker = undefined;
        window.restoreWorker = () => { window.Worker = originalWorker; };
    ''')
    page.goto(url)
    failure(page, 'UNAVAILABLE', 'Web Worker')
    page.evaluate('restoreWorker()')
    calculate(page)


def timeout(page, url):
    def shorten(route):
        response = route.fetch()
        source = response.text()
        assert 'timeoutMs: 30000' in source, 'app timeout setting not found'
        route.fulfill(response=response, body=source.replace('timeoutMs: 30000', 'timeoutMs: 1500'))

    # Hold only the first WASM response until the SDK deadline has expired.
    pending = []
    page.context.route(APP, shorten, times=1)
    page.context.route(WASM, lambda route: pending.append(route), times=1)
    page.goto(url)
    state(page, 'INITIALIZING')
    failure(page, 'TIMEOUT', 'time limit|超时')
    assert len(pending) == 1, 'the WASM request was not intercepted'
    pending.pop().continue_()
    calculate(page)


# Hold a real Worker reply at the event boundary. Replay the queued callback even
# if cancellation has already detached the original Worker's onmessage handler.
HOLD_REPLY = '''
    window.Worker = class extends Worker {
        constructor(...args) {
            super(...args);
            this.addEventListener('message', event => {
                if (!window.holdNext || event.data.type !== 'RESULT') return;
                window.holdNext = false;
                event.stopImmediatePropagation();
                const receive = this.onmessage;
                window.releaseReply = () => receive.call(this, event);
                document.body.dataset.replyHeld = 'true';
            }, true);
        }
    };
'''


def edit_during_run(page, url):
    page.add_init_script(HOLD_REPLY)
    page.goto(url)
    state(page, 'SUCCESS')
    page.locator('#method').select_option('entropy_topsis')
    cell = page.locator('#cell-0-0')
    cell.fill('50')
    state(page, 'DIRTY')
    page.evaluate('window.holdNext = true')
    page.locator('#calculate').click()
    expect(page.locator('body')).to_have_attribute('data-reply-held', 'true')
    state(page, 'COMPUTING')
    cell.fill('120')
    state(page, 'DIRTY')
    calculate(page)
    # For the default matrix, 120 is the new maximum in the benefit column;
    # the delayed computation for 50 would normalize that same cell to zero.
    first = page.locator('#details td[data-value]').first
    expect(first).to_have_attribute('data-value', '1')
    snapshot = {key: page.locator(key).inner_text() for key in (
        '#summary', '#interpretation', '#steps', '#heatmap', '#point-info')}
    page.evaluate('''async () => {
        window.releaseReply();
        await new Promise(requestAnimationFrame);
    }''')
    state(page, 'SUCCESS')
    expect(cell).to_have_value('120')
    expect(first).to_have_attribute('data-value', '1')
    for key, text in snapshot.items():
        expect(page.locator(key)).to_have_text(text, use_inner_text=True)
    expect(page.locator('#error')).to_be_hidden()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url')
    args = parser.parse_args()
    target = urlsplit(args.url)
    if target.scheme not in ('http', 'https') or target.hostname not in ('localhost', '127.0.0.1', '::1'):
        parser.error('use a local preview URL')
    cases = [
        ('missing WASM', lambda p, u: broken_resource(p, u, False)),
        ('worker error', lambda p, u: broken_resource(p, u, True)),
        ('unsupported browser', unavailable),
        ('timeout', timeout),
        ('edit, recalculate and discard stale result', edit_during_run),
    ]
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel='chrome')
        for name, check in cases:
            with browser.new_context() as context:
                page = context.new_page()
                page.set_default_timeout(10000)
                check(page, args.url)
                print('PASS:', name)
        browser.close()


if __name__ == '__main__':
    main()
