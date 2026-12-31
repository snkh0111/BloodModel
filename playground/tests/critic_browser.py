"""Exercise CRITIC-TOPSIS in the Playground: python playground/tests/critic_browser.py URL [--shots DIR]."""

import argparse
import math
import re
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

if sys.flags.safe_path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import ENGINES, RANKS, calculate, import_matrix, local_preview, numbers, ranks, state


# Expected Worker output for the 3x2 equipment matrix with directions [0, 1].
CRITIC_WEIGHTS = (0.48999599679679645, 0.5100040032032036)
CRITIC_SCORES = (0.5100040032032036, 0.37811993831216273, 0.4899959967967964)
CRITIC_SIGMA = (0.4082482904638631, 0.42491829279939874)
CRITIC_CONFLICT = (1.9607689228305225, 1.9607689228305225)
CRITIC_INFORMATION = (0.8004805607402311, 0.8331665832632617)
CRITIC_DISTANCES = (0.4899959967967964, 0.5100040032032036, 0.45423844626591664,
                    0.27618929093002026, 0.5100040032032036, 0.4899959967967964)


def close_enough(actual, expected):
    return len(actual) == len(expected) and all(
        math.isclose(a, e, rel_tol=1e-13, abs_tol=0) for a, e in zip(actual, expected))


def critic_matrix(page, text, directions):
    """Import replaces the matrix and resets every direction to benefit."""
    import_matrix(page, text)
    for j, direction in enumerate(directions):
        if direction:
            page.locator(f'#direction-{j}').select_option('1')
    state(page, 'DIRTY')


def verified_case(page):
    el = page.locator
    el('#method').select_option('critic_topsis')
    state(page, 'DIRTY')
    expect(el('#ranking')).not_to_be_visible()
    calculate(page)
    ranks(page, [1, 3, 2])
    assert close_enough(numbers(page, '[data-weight]', 'weight'), CRITIC_WEIGHTS)
    # Original rows keep their indices; only the display order follows the rank.
    pairs = el(RANKS).evaluate_all('nodes => nodes.map(n => [Number(n.dataset.row), Number(n.dataset.score)])')
    assert [row for row, _ in pairs] == [0, 2, 1], pairs
    assert close_enough([score for _, score in sorted(pairs)], CRITIC_SCORES), pairs
    detail = el('#summary [data-weight]').first.inner_text()
    for value in (CRITIC_SIGMA[0], CRITIC_CONFLICT[0], CRITIC_INFORMATION[0]):
        assert f'{value:.6f}' in detail, (value, detail)
    assert not re.search('entropy|熵', el('#summary').inner_text(), re.I)
    el('#tab-weights').click()
    header = el('#details thead th').all_inner_texts()
    assert header == ['Criterion', 'Direction', 'Contrast σ', 'Conflict', 'Information',
                      'CRITIC weight', 'Effective weight'], header
    columns = el('#details tbody tr').evaluate_all(
        'rows => rows.map(r => [...r.cells].slice(2).map(c => Number(c.dataset.value)))')
    for index, expected in enumerate((CRITIC_SIGMA, CRITIC_CONFLICT, CRITIC_INFORMATION,
                                      CRITIC_WEIGHTS, CRITIC_WEIGHTS)):
        assert close_enough([row[index] for row in columns], expected), (index, columns)
    assert not re.search('entropy|熵', el('#details').inner_text(), re.I)
    # Steps and interpretation describe contrast and conflict, never entropy.
    assert el('#steps button[data-step]').evaluate_all('els => els.map(e => e.dataset.step)') == [
        'standardization', 'critic', 'topsis', 'ranking']
    el('#steps [data-step=critic]').click()
    expect(el('#step-detail')).to_contain_text(re.compile(r'contrast σ|对比强度', re.I))
    expect(el('#interpretation')).to_contain_text(re.compile(r'not preference|不代表主观偏好'))
    assert not re.search('entropy|熵', el('#steps').inner_text(), re.I)
    # Manual weights are never sent for CRITIC, so the weight row stays hidden.
    expect(el('#weight-0')).to_have_count(0)
    el('#tab-distances').click()
    assert close_enough(numbers(page, '#details td[data-value]', 'value'), CRITIC_DISTANCES)


CRITIC_TABLE = (
    ['CriterionIndex', 'Criterion', 'Direction', 'Constant', 'Sigma', 'Conflict', 'Information',
     'CriticWeight', 'EffectiveWeight'],
    ['1', 'Performance', 'Benefit', '0', '0.4082482904638631', '1.9607689228305225',
     '0.8004805607402311', '0.48999599679679645', '0.4899959967967964'],
    ['2', 'Cost', 'Cost', '0', '0.42491829279939874', '1.9607689228305225',
     '0.8331665832632617', '0.5100040032032036', '0.5100040032032036'],
)


def gating(page):
    el = page.locator
    expect(el('#export-results')).to_be_enabled()
    expect(el('#generate-code')).to_be_enabled()
    expect(el('#output-note')).to_be_visible()
    expect(el('#output-note')).to_contain_text('e66a9698ff6374c413035d805d7ad0b71e698b60')
    el('#export-results').click()
    expect(el('#output')).to_be_visible()
    assert el('#table-kind option').evaluate_all('o => o.map(x => x.value)') == [
        'original', 'normalized', 'weights', 'distances', 'ranking']
    assert el('#table-kind option:checked').inner_text() == 'Distances, scores and ranks'
    expect(el('#critic-note')).to_have_count(0)
    el('#table-kind').select_option('weights')
    assert el('#table-kind option:checked').inner_text() == 'CRITIC weights detail'
    expect(el('#filename')).to_have_text('bloodmodel-critic_topsis-weights.csv')
    with page.expect_download() as event:
        el('#download-csv').click()
    item = event.value
    assert item.suggested_filename == 'bloodmodel-critic_topsis-weights.csv'
    raw = Path(item.path()).read_bytes()
    assert raw.startswith(b'\xef\xbb\xbf')
    assert raw.decode('utf-8-sig').split('\r\n') == [','.join(CRITIC_TABLE[0]), *[','.join(r) for r in CRITIC_TABLE[1:]]]
    el('#copy-table').click()
    page.wait_for_timeout(300)
    area = el('#copy-fallback')
    if area.is_visible():
        copied = area.input_value()
    else:
        expect(el('#copy-status')).to_have_text('Copied to clipboard.')
        copied = None
    if copied is not None:
        assert copied == '\n'.join('\t'.join(r) for r in CRITIC_TABLE), copied
    el('#close-output').click()
    expect(el('#output')).not_to_be_visible()
    el('#generate-code').click()
    expect(el('#output')).to_be_visible()
    expect(el('#code-panel')).to_be_visible()
    expect(el('#table-panel')).not_to_be_visible()
    main = el('#source').text_content()
    assert 'mcdm.critic_topsis(matrix)?' in main and 'entropy' not in main
    assert 'rows: 3, cols: 2' in ' '.join(main.split())
    el('#show-package').click()
    package = el('#source').text_content()
    assert 'rev: "e66a9698ff6374c413035d805d7ad0b71e698b60"' in package
    assert 'tag:' not in package and 'packages/mcdm' in package
    with page.expect_download() as event:
        el('#download-code').click()
    assert event.value.suggested_filename == 'package.blood'
    assert event.value.path().read_bytes().decode('utf-8').replace('\r\n', '\n') == package
    el('#show-readme').click()
    readme = el('#source').text_content()
    assert 'blood pkg lock' in readme and 'blood build' in readme and 'rev' in readme
    assert 'v0.2.0 tag does not' in ' '.join(readme.split())
    el('#close-output').click()
    expect(el('#output')).not_to_be_visible()


def stale_download(page):
    el = page.locator
    downloads = []
    page.on('download', lambda item: downloads.append(item.suggested_filename))
    el('#export-results').click()
    expect(el('#output')).to_be_visible()
    el('#table-kind').select_option('weights')
    # Editing while the export dialog is open invalidates the verified result.
    el('#cell-0-0').evaluate("c => { c.value = '61'; c.dispatchEvent(new Event('input', {bubbles: true})); }")
    state(page, 'DIRTY')
    expect(el('#output')).not_to_be_visible()
    expect(el('#export-results')).to_be_disabled()
    expect(el('#generate-code')).to_be_disabled()
    for button in ('#download-csv', '#copy-table', '#download-code', '#copy-code'):
        el(button).evaluate('b => b.click()')
    page.wait_for_timeout(300)
    assert not downloads, downloads
    el('#cell-0-0').fill('60')
    calculate(page)
    ranks(page, [1, 3, 2])


def errors_and_recovery(page):
    el = page.locator
    # All columns constant: NoVariation (7) is reported before CRITIC runs.
    critic_matrix(page, '4\t7\n4\t7\n4\t7', [0, 1])
    calculate(page, 'ERROR')
    expect(el('#error')).to_contain_text(re.compile(r'constant|常量'))
    expect(el('#ranking')).not_to_be_visible()
    expect(el('#export-results')).to_be_disabled()
    # Criteria that become parallel after the cost reversal: NoConflict (17).
    critic_matrix(page, '1\t3\n2\t2\n3\t1', [0, 1])
    calculate(page, 'ERROR')
    expect(el('#error')).to_contain_text(re.compile(r'positively correlated|完全正相关'))
    expect(el('#ranking')).not_to_be_visible()
    # A constant column is legal: it keeps its position with weight zero.
    critic_matrix(page, '5\t1\t3\n5\t2\t1\n5\t7\t2', [0, 0, 1])
    calculate(page)
    ranks(page, [3, 2, 1])
    weights = numbers(page, '[data-weight]', 'weight')
    assert weights[0] == 0 and close_enough(weights[1:], (0.5172619292552838, 0.4827380707447162)), weights
    expect(el('#summary [data-weight]').first).to_have_class(re.compile('constant'))
    # Back to the verified input, then back to entropy weighting without data loss.
    critic_matrix(page, '60\t100\n75\t130\n90\t140', [0, 1])
    calculate(page)
    ranks(page, [1, 3, 2])
    el('#method').select_option('entropy_topsis')
    state(page, 'DIRTY')
    expect(el('#cell-2-1')).to_have_value('140')
    calculate(page)
    ranks(page, [1, 3, 2])
    expect(el('#generate-code')).to_be_enabled()
    assert close_enough(numbers(page, '[data-weight]', 'weight'),
                        (0.43581499591742356, 0.5641850040825763))


def switching_keeps_data(page):
    el = page.locator
    el('#row-0').fill('Alpha')
    el('#cell-0-0').fill('61')
    for method in ('critic_topsis', 'topsis', 'entropy_topsis', 'critic_topsis'):
        el('#method').select_option(method)
        state(page, 'DIRTY')
    expect(el('#row-0')).to_have_value('Alpha')
    expect(el('#cell-0-0')).to_have_value('61')
    expect(el('#direction-1')).to_have_value('1')
    expect(el('#ranking')).not_to_be_visible()
    el('#cell-0-0').fill('60')
    el('#row-0').fill('')
    state(page, 'DIRTY')
    calculate(page)
    ranks(page, [1, 3, 2])
    assert close_enough(numbers(page, '[data-weight]', 'weight'), CRITIC_WEIGHTS)
    expect(el('#generate-code')).to_be_enabled()
    # Switching the method while a run is in flight must leave no stale result.
    el('#calculate').click()
    el('#method').select_option('entropy_topsis')
    state(page, 'DIRTY')
    page.wait_for_timeout(400)
    state(page, 'DIRTY')
    expect(el('#ranking')).not_to_be_visible()
    el('#method').select_option('critic_topsis')
    calculate(page)
    ranks(page, [1, 3, 2])


def large_critic(page):
    el = page.locator
    # 10,000 cells: above the 1,000-cell generation limit, within the 100,000 limit.
    rows = ['\t'.join(str((r * 7 + c * 3) % 23) for c in range(10)) for r in range(1000)]
    import_matrix(page, '\n'.join(rows))
    el('#method').select_option('critic_topsis')
    state(page, 'DIRTY')
    calculate(page)
    el('#export-results').click()
    expect(el('#output')).to_be_visible()
    assert el('#table-kind option').evaluate_all('o => o.map(x => x.value)') == [
        'original', 'normalized', 'weights', 'distances', 'ranking']
    el('#table-kind').select_option('weights')
    expect(el('#filename')).to_have_text('bloodmodel-critic_topsis-weights.csv')
    with page.expect_download() as event:
        el('#download-csv').click()
    lines = Path(event.value.path()).read_bytes().decode('utf-8-sig').split('\r\n')
    assert lines[0] == ','.join(CRITIC_TABLE[0]) and len(lines) == 11, (lines[0], len(lines))
    el('#close-output').click()
    el('#generate-code').click()
    expect(el('#output')).to_be_visible()
    expect(el('#code-limit')).to_be_visible()
    expect(el('#code-panel')).not_to_be_visible()
    expect(el('#download-code')).not_to_be_visible()
    el('#close-output').click()
    expect(el('#output')).not_to_be_visible()


def capture(page, shots, name):
    if shots:
        page.screenshot(path=shots / (name + '.png'), full_page=True, animations='disabled')


def run(browser, url, shots):
    context = browser.new_context(viewport={'width': 1440, 'height': 900}, locale='en-US',
                                  color_scheme='light')
    errors = []
    page = context.new_page()
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
    page.goto(url)
    state(page, 'SUCCESS')
    verified_case(page)
    gating(page)
    if shots:
        capture(page, shots, 'critic-desktop-light')
        page.locator('#theme').click()
        capture(page, shots, 'critic-desktop-dark')
        page.locator('#theme').click()
        page.set_viewport_size({'width': 390, 'height': 844})
        page.evaluate('window.scrollTo(0, 0)')
        page.wait_for_timeout(200)
        page.screenshot(path=shots / 'critic-mobile-light.png', animations='disabled')
        page.locator('#theme').click()
        page.screenshot(path=shots / 'critic-mobile-dark.png', animations='disabled')
        page.locator('#theme').click()
        page.set_viewport_size({'width': 1440, 'height': 900})
    errors_and_recovery(page)
    switching_keeps_data(page)
    stale_download(page)
    large_critic(page)
    assert not errors, errors
    print('CRITIC verified case, gating, exports, code, errors, recovery, switching, stale downloads and large tables OK', flush=True)
    context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url')
    parser.add_argument('--engine', choices=ENGINES)
    parser.add_argument('--shots', type=Path)
    args = parser.parse_args()
    if not local_preview(args.url):
        parser.error('use a local preview URL')
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        for engine in ([args.engine] if args.engine else ENGINES):
            driver = getattr(playwright, engine)
            browser = driver.launch()
            try:
                print(engine, browser.version, flush=True)
                run(browser, args.url, args.shots / engine if args.shots else None)
                print(engine, 'PASS', flush=True)
            finally:
                browser.close()


if __name__ == '__main__':
    main()
