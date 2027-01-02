"""Exercise the packaged Playground via its Pages subpath before publication."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import math
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import sync_playwright

from browser import calculate, import_matrix, numbers, ranks, state


def exercise(page, url, assets):
    errors = []
    responses = {}
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('console', lambda msg: errors.append(msg.text) if msg.type == 'error' else None)
    page.context.on('requestfailed', lambda req: errors.append(req.url))

    def record(response):
        request = response.request
        if (response.status != 200 or request.method != 'GET' or request.post_data is not None
                or response.url not in assets):
            errors.append(f'{request.method} {response.url}: {response.status}')
        responses[response.url] = response.headers.get('content-type', '').split(';')[0]

    page.context.on('response', record)
    # Routing disables the HTTP cache and blocks off-site requests before transmission.
    def allow_asset(route):
        if route.request.url in assets and route.request.method == 'GET':
            route.continue_()
        else:
            errors.append(route.request.url)
            route.abort()

    page.context.route('**/*', allow_asset)
    page.goto(url)
    state(page, 'SUCCESS')
    ranks(page, [1, 3, 2])
    page.locator('#method').select_option('topsis')
    calculate(page)
    ranks(page, [3, 2, 1])
    page.reload()
    state(page, 'SUCCESS')
    ranks(page, [1, 3, 2])
    import_matrix(page, '10\t10\n20\t20')
    calculate(page)
    ranks(page, [2, 1])
    page.locator('#direction-1').select_option('1')
    calculate(page)
    ranks(page, [1, 1])
    # CRITIC-TOPSIS runs through the packaged Worker with the expected values.
    page.reload()
    state(page, 'SUCCESS')
    page.locator('#method').select_option('critic_topsis')
    calculate(page)
    ranks(page, [1, 3, 2])
    weights = numbers(page, '[data-weight]', 'weight')
    assert len(weights) == 2 and all(
        math.isclose(a, b, rel_tol=1e-13)
        for a, b in zip(weights, (0.48999599679679645, 0.5100040032032036))), weights
    assert page.locator('#generate-code').is_enabled()
    assert page.locator('#export-results').is_enabled()
    page.locator('#generate-code').click()
    source = page.locator('#source').text_content()
    assert 'mcdm.critic_topsis(matrix)?' in source
    page.locator('#show-package').click()
    assert 'rev: "e66a9698ff6374c413035d805d7ad0b71e698b60"' in page.locator('#source').text_content()
    page.locator('#close-output').click()
    # AHP-TOPSIS runs, exports all seven tables and pins commit f811b64.
    page.locator('#method').select_option('ahp_topsis')
    page.locator('#ahp-exact').fill('3')
    calculate(page)
    ranks(page, [3, 2, 1])
    assert page.locator('#export-results').is_enabled()
    assert page.locator('#generate-code').is_enabled()
    page.locator('#export-results').click()
    kinds = page.locator('#table-kind option').evaluate_all('nodes => nodes.map(n => n.value)')
    assert kinds == ['original', 'judgment', 'normalized', 'weights', 'diagnostics', 'distances', 'ranking'], kinds
    page.locator('#close-output').click()
    page.locator('#generate-code').click()
    assert 'mcdm.ahp_topsis(matrix, judgment)?' in page.locator('#source').text_content()
    page.locator('#show-package').click()
    assert 'rev: "f811b64048c1ef4c9800882c3b00513b4f4d41a2"' in page.locator('#source').text_content()
    page.locator('#close-output').click()
    assert not errors, errors
    for address in assets:
        if address.endswith('.mjs'):
            assert responses.get(address) in ('application/javascript', 'text/javascript'), address
        if address.endswith('.wasm'):
            assert responses.get(address) == 'application/wasm', address
    print('Chromium Worker, module MIME, reload and rankings passed')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dist', type=Path)
    parser.add_argument('--channel', choices=['chrome'])
    args = parser.parse_args()
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        root = copytree(args.dist / 'playground', Path(tmp) / 'BloodModel/playground')
        handler = partial(SimpleHTTPRequestHandler, directory=tmp)
        with ThreadingHTTPServer(('localhost', 0), handler) as server:
            url = f'http://localhost:{server.server_port}/BloodModel/playground/'
            assets = {url} | {url + p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                with pw.chromium.launch(channel=args.channel) as browser:
                    exercise(browser.new_page(), url, assets)
            finally:
                server.shutdown()


if __name__ == '__main__':
    main()
