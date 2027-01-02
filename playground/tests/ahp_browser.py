"""Exercise the AHP judgment editor on a local preview:
python playground/tests/ahp_browser.py URL [--engine chromium|firefox|webkit] [--shots DIR].
"""

import argparse
import csv
import io
import math
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

if sys.flags.safe_path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import ENGINES, PRIVATE, import_matrix, local_preview, numbers, ranks, state

CONSISTENT = (4 / 7, 2 / 7, 1 / 7)
AHP_REV = 'f811b64048c1ef4c9800882c3b00513b4f4d41a2'
AHP_TABLES = ['original', 'judgment', 'normalized', 'weights', 'diagnostics', 'distances', 'ranking']


class Dialogs:
    mode = 'accept'


def handle_dialog(dialog):
    if Dialogs.mode == 'accept':
        dialog.accept()
    else:
        dialog.dismiss()
        Dialogs.mode = 'accept'


def shot(page, path, full=True):
    """Sticky and fixed bars are stitched mid-document unless the page is at the top."""
    page.evaluate('window.scrollTo(0, 0)')
    page.wait_for_timeout(150)
    page.screenshot(path=str(path), full_page=full)


def settle(page):
    """Wait past the edit debounce and until no run is in flight."""
    page.wait_for_timeout(350)
    page.wait_for_function(
        "() => !['COMPUTING', 'INITIALIZING'].includes(document.body.dataset.state)", timeout=20000)


def answer(page, index, text):
    """Answer one comparison with an exact token."""
    page.locator('#ahp-jump').select_option(str(index))
    page.locator('#ahp-exact').fill(text)
    page.locator('#ahp-apply').click()
    settle(page)


def diagnostics(page):
    status = page.locator('#ahp-consistency .ahp-status')
    return {
        'status': status.get_attribute('data-status'),
        'metrics': page.locator('#ahp-consistency .ahp-metric').evaluate_all(
            'nodes => Object.fromEntries(nodes.map(n => [n.dataset.metric, n.dataset.value]))'),
    }


def raw_weights(page):
    return page.locator('#summary [data-ahp-weight]').evaluate_all(
        'nodes => nodes.map(n => Number(n.dataset.ahpWeight))')


def fill_acceptance_matrix(page):
    import_matrix(page, '5\t1\t3\n5\t2\t1\n5\t7\t2')
    for col, value in enumerate(('0', '0', '1')):
        page.locator(f'#direction-{col}').select_option(value)
    page.locator('#method').select_option('ahp_topsis')
    expect(page.locator('#ahp')).to_be_visible()


def acceptance(page, shots):
    el = page.locator
    fill_acceptance_matrix(page)
    settle(page)
    # Unanswered is not equally important: no diagnostics, no ranking, no silent 1.
    assert diagnostics(page)['status'] == 'pending'
    assert '0 / 3' in el('#ahp-progress').inner_text()
    expect(el('#ranking')).to_have_count(0)
    expect(el('#ahp-readout')).to_contain_text(re.compile('Not filled|未填写'))

    # Invalid tokens are reported and never repaired into 1.
    el('#ahp-jump').select_option('0')
    for token, message in (('1/0', 'denominator|分母'), ('1+2', 'expression|表达式'),
                           ('-3', 'greater than zero|大于零'), ('1e400', 'finite|有限')):
        el('#ahp-exact').fill(token)
        el('#ahp-apply').click()
        expect(el('#ahp-error')).to_contain_text(re.compile(message, re.I))
    assert '0 / 3' in el('#ahp-progress').inner_text()

    # A consistent matrix reproduces the contract weights.
    for index, token in enumerate(('2', '4', '2')):
        answer(page, index, token)
    found = diagnostics(page)
    assert found['status'] == 'Passed', found
    assert math.isclose(float(found['metrics']['cr']), 0, abs_tol=1e-12)
    state(page, 'SUCCESS')
    raw = raw_weights(page)
    assert len(raw) == 3, raw
    for actual, expected in zip(raw, CONSISTENT):
        assert math.isclose(actual, expected, rel_tol=1e-12), raw
    # The constant first column keeps a raw AHP weight but no effective weight.
    effective = numbers(page, '[data-weight]', 'weight')
    assert raw[0] > 0 and effective[0] == 0, (raw, effective)
    assert math.isclose(sum(effective), 1, rel_tol=1e-12)
    expect(el('#summary [data-weight]').first).to_have_class(re.compile('constant'))
    ranks(page, [3, 2, 1])
    if shots:
        shot(page, shots / 'ahp-desktop-consistent.png')

    # A decision edit invalidates the ranking but keeps the diagnostics.
    el('#cell-0-1').fill('4')
    state(page, 'DIRTY')
    assert diagnostics(page)['status'] == 'Passed'
    expect(el('#ranking')).to_have_count(0)
    el('#cell-0-1').fill('1')
    el('#calculate').click()
    state(page, 'SUCCESS')
    ranks(page, [3, 2, 1])

    # The inconsistent contract matrix keeps diagnostics and blocks the ranking.
    for index, token in enumerate(('9', '1/9', '9')):
        answer(page, index, token)
    found = diagnostics(page)
    assert found['status'] == 'Failed', found
    assert float(found['metrics']['cr']) > 0.1
    state(page, 'INCONSISTENT')
    expect(el('#ranking')).to_have_count(0)
    expect(el('#summary')).to_contain_text(re.compile('unavailable|一致'))
    # The independent diagnostic keeps the raw AHP weights visible without a ranking.
    expect(el('#ahp-consistency .ahp-rawweights')).to_contain_text('33.33%')
    assert el('#ahp-exact').is_enabled()
    for selector in ('#export-results', '#generate-code'):
        expect(el(selector)).to_be_disabled()
    expect(el('#output')).not_to_be_visible()
    if shots:
        shot(page, shots / 'ahp-desktop-inconsistent.png')

    # Correcting the same judgments restores the ranking on the same data.
    for index, token in enumerate(('2', '4', '2')):
        answer(page, index, token)
    state(page, 'SUCCESS')
    ranks(page, [3, 2, 1])
    if shots:
        shot(page, shots / 'ahp-desktop-recovered.png')


def editor_behaviour(page):
    el = page.locator
    # The rail commits on release and its readout names both criteria.
    el('#ahp-jump').select_option('0')
    # Keyboard drives the rail; one step from 2 to 3 commits on release.
    el('#ahp-rail').focus()
    page.keyboard.press('ArrowLeft')
    settle(page)
    expect(el('#ahp-readout')).to_contain_text(re.compile('3× more important|重要 3 倍', re.I))
    # The check reruns on the edited judgments; CR is no longer exactly zero.
    found = diagnostics(page)
    assert found['status'] == 'Passed', found
    assert math.isclose(float(found['metrics']['cr']), 0.017591064701567315, rel_tol=1e-9), found
    # Reciprocal linkage: the mirrored cell is the unrounded reciprocal.
    el('#ahp-mode-matrix').click()
    expect(el('#ahp-matrix')).to_be_visible()
    expect(el('#ahp-cell-0-1')).to_have_text('3')
    expect(el('#ahp-cell-1-0')).to_have_count(0)
    expect(el('#ahp-matrix tbody tr').nth(1).locator('td').first).to_have_text('1/3')
    el('#ahp-cell-0-1').click()
    expect(el('#ahp-exact')).to_have_value('3')
    # Matrix arrow keys walk the editable upper triangle.
    el('#ahp-cell-0-1').press('ArrowRight')
    expect(el('#ahp-cell-0-2')).to_be_focused()
    el('#ahp-mode-pairs').click()

    # Explicit equal fill only answers the unanswered comparisons.
    el('#ahp-jump').select_option('0')
    el('#ahp-clear-pair').click()
    settle(page)
    expect(el('#ahp-readout')).to_contain_text(re.compile('Not filled|未填写', re.I))
    assert '2 / 3' in el('#ahp-progress').inner_text()
    el('#ahp-fill').click()
    settle(page)
    assert '3 / 3' in el('#ahp-progress').inner_text()
    el('#ahp-jump').select_option('1')
    expect(el('#ahp-exact')).to_have_value('4')
    el('#ahp-jump').select_option('0')
    expect(el('#ahp-exact')).to_have_value('1')
    found = diagnostics(page)
    assert found['status'] == 'Passed', found
    assert math.isclose(float(found['metrics']['cr']), 0.0515592075759378, rel_tol=1e-9), found

    # Clearing every judgment is confirmed and really empties the store.
    Dialogs.mode = 'dismiss'
    el('#ahp-clear').click()
    assert '3 / 3' in el('#ahp-progress').inner_text()
    el('#ahp-clear').click()
    settle(page)
    assert '0 / 3' in el('#ahp-progress').inner_text()
    expect(el('#ranking')).to_have_count(0)


def identity(page):
    el = page.locator
    # Duplicate display names stay separate identities.
    import_matrix(page, '\tSame\tSame\tThird\nA\t1\t2\t3\nB\t3\t4\t5\nC\t5\t6\t7', True, True)
    el('#method').select_option('ahp_topsis')
    for index, token in enumerate(('5', '5', '1')):
        answer(page, index, token)
    state(page, 'SUCCESS')
    raw = raw_weights(page)
    assert len(raw) == 3 and math.isclose(sum(raw), 1, rel_tol=1e-12), raw
    el('#ahp-jump').select_option('0')
    expect(el('#ahp-editor')).to_contain_text('Same (1)')
    expect(el('#ahp-editor')).to_contain_text('Same (2)')

    # Renaming keeps the comparisons; adding a column leaves new pairs unfilled.
    el('#col-0').fill('Renamed')
    el('#col-1').fill('Renamed')
    el('#add-col').click()
    settle(page)
    assert '3 / 6' in el('#ahp-progress').inner_text()
    el('#ahp-jump').select_option('0')
    expect(el('#ahp-readout')).to_contain_text('Renamed (1)')
    assert el('#ahp-exact').input_value() == '5'

    # Removing the added column drops only its comparisons.
    el('#remove-col-3').click()
    settle(page)
    assert '3 / 3' in el('#ahp-progress').inner_text()
    state(page, 'SUCCESS')

    # Switching methods keeps the judgments and the manual weights.
    el('#method').select_option('topsis')
    el('#weight-0').fill('7')
    el('#method').select_option('ahp_topsis')
    settle(page)
    assert '3 / 3' in el('#ahp-progress').inner_text()
    el('#method').select_option('topsis')
    expect(el('#weight-0')).to_have_value('7')
    el('#method').select_option('ahp_topsis')
    settle(page)
    state(page, 'SUCCESS')

    # Replacing the whole matrix never reuses the old judgments.
    import_matrix(page, '1\t2\n3\t4\n5\t6')
    settle(page)
    assert '0 / 1' in el('#ahp-progress').inner_text()


def orders(page):
    el = page.locator
    # Two criteria: no consistency ratio exists and it is never shown as zero.
    el('#reset').click()
    el('#method').select_option('ahp_topsis')
    answer(page, 0, '3')
    found = diagnostics(page)
    assert found['status'] == 'NotApplicable', found
    assert 'cr' not in found['metrics'], found
    expect(el('#ahp-consistency')).to_contain_text(re.compile('Not applicable|不适用'))
    state(page, 'SUCCESS')
    expect(el('#ranking')).to_be_visible()

    # One criterion: nothing to compare, still not applicable.
    import_matrix(page, '1\n2\n3')
    el('#method').select_option('ahp_topsis')
    settle(page)
    el('#calculate').click()
    state(page, 'SUCCESS')
    found = diagnostics(page)
    assert found['status'] == 'NotApplicable' and 'cr' not in found['metrics'], found

    # Fifteen criteria: 105 comparisons, answered at once by the explicit fill.
    header = '\t' + '\t'.join(f'C{i}' for i in range(15))
    rows = '\n'.join(f'R{r}\t' + '\t'.join(str((r * 3 + c) % 11 + 1) for c in range(15)) for r in range(3))
    import_matrix(page, header + '\n' + rows, True, True)
    el('#method').select_option('ahp_topsis')
    settle(page)
    assert '0 / 105' in el('#ahp-progress').inner_text()
    el('#ahp-fill').click()
    settle(page)
    found = diagnostics(page)
    assert found['status'] == 'Passed', found
    assert math.isclose(float(found['metrics']['cr']), 0, abs_tol=1e-12)
    state(page, 'SUCCESS')
    assert len(numbers(page, '[data-weight]', 'weight')) == 10
    el('#next-weights').click()
    assert len(numbers(page, '[data-weight]', 'weight')) == 5
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')

    # Sixteen criteria: an explicit notice, no truncation, other methods unaffected.
    header = '\t' + '\t'.join(f'C{i}' for i in range(16))
    rows = '\n'.join(f'R{r}\t' + '\t'.join(str((r * 3 + c) % 11 + 1) for c in range(16)) for r in range(3))
    import_matrix(page, header + '\n' + rows, True, True)
    el('#method').select_option('ahp_topsis')
    settle(page)
    expect(el('#ahp-consistency')).to_contain_text(re.compile('1–15'))
    expect(el('#calculate')).to_be_disabled()
    expect(el('#size')).to_have_text('3 × 16')
    el('#method').select_option('entropy_topsis')
    expect(el('#calculate')).to_be_enabled()
    el('#calculate').click()
    state(page, 'SUCCESS')


def responsive(page, shots):
    el = page.locator
    el('#reset').click()
    el('#method').select_option('ahp_topsis')
    answer(page, 0, '3')
    state(page, 'SUCCESS')
    for width, height in ((1440, 900), (768, 1024), (390, 844), (360, 800)):
        page.set_viewport_size({'width': width, 'height': height})
        page.wait_for_timeout(150)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), width
        expect(el('#ahp')).to_be_visible()
        expect(el('#ahp-rail')).to_be_visible()
        assert el('#ahp-rail').bounding_box()['width'] > 100
        if shots and width in (1440, 390):
            shot(page, shots / f'ahp-{width}.png')
    # The fixed mobile bar must not cover the editor.
    page.set_viewport_size({'width': 390, 'height': 844})
    el('#ahp-exact').focus()
    el('#ahp-exact').evaluate('e => e.scrollIntoView({block: "nearest"})')
    page.wait_for_timeout(250)
    field = el('#ahp-exact').bounding_box()
    bar = el('.console').bounding_box()
    assert field['y'] >= 0 and field['y'] + field['height'] <= bar['y'] + 1, (field, bar)
    if shots:
        shot(page, shots / 'ahp-390-pairs.png', full=False)
    page.set_viewport_size({'width': 1440, 'height': 900})

    # Language and theme never run the model and never lose the judgments.
    for action in ('#lang', '#theme', '#lang', '#theme'):
        el(action).click()
        assert el('#ahp-progress').inner_text() != ''
    state(page, 'SUCCESS')
    expect(el('#ahp-exact')).to_have_value('3')


# Capture requests before transfer. Keep the real callback so a reply queued before
# cancellation can be delivered even after the SDK has detached the old Worker.
TRACE = '''
    window.trace = [];
    window.held = [];
    const record = (type, data = {}) => trace.push({type, state: document.body?.dataset.state, ...data});
    new MutationObserver(() => record('state', {error: document.querySelector('#error').textContent}))
        .observe(document, {subtree: true, attributes: true, attributeFilter: ['data-state']});
    window.Worker = class extends Worker {
        constructor(...args) {
            super(...args);
            this.addEventListener('error', e => record('worker-error', {message: e.message}));
            this.addEventListener('message', event => {
                const {type, generation, requestId, error} = event.data;
                record(type, {generation, requestId, kind: error?.kind, code: error?.code});
                if (type !== 'RESULT' || !window.hold || window.hold !== this.op) return;
                window.hold = null;
                event.stopImmediatePropagation();
                const receive = this.onmessage;
                held.push(() => receive.call(this, event));
            }, true);
        }
        postMessage(message, ...args) {
            const {type, generation, requestId, request} = message;
            this.generation = generation;
            this.op = request?.op;
            const values = request?.judgment?.values ?? (this.op === 'ahp_weights' ? request.values : []);
            record(type, {generation, requestId, op: this.op, values: Array.from(values)});
            super.postMessage(message, ...args);
        }
        terminate() {
            record('terminate', {generation: this.generation});
            super.terminate();
        }
    };
'''


def equipment(page, ratio):
    state(page, 'SUCCESS')
    leader, order, weights = ('C', [3, 2, 1], [0.75, 0.25]) if ratio == 3 else ('A', [1, 2, 3], [0.25, 0.75])
    ranks(page, order)
    winner = page.locator('#ranking tr[data-rank="1"]')
    expect(winner.locator('button')).to_have_text(re.compile(f' {leader}$'))
    assert float(winner.get_attribute('data-score')) == 0.75
    expect(page.locator('#quick-result strong')).to_have_text(re.compile(f' {leader}$'))
    assert raw_weights(page) == numbers(page, '[data-weight]', 'weight') == weights
    runs = page.evaluate("trace.filter(e => e.type === 'RUN').slice(-2)")
    assert [r['op'] for r in runs] == ['ahp_weights', 'ahp_topsis'], runs
    assert all(r['values'] == [1, ratio, 1 / ratio, 1] for r in runs), runs


def no_outcome(page):
    el = page.locator
    assert el('body').get_attribute('data-state') == 'DIRTY'
    assert diagnostics(page)['status'] == 'pending'
    assert not el('#ranking, [data-weight], .ahp-rawweights, #grid [data-rank], #grid .wbar, #heatmap button').count()
    assert el('#distance canvas').evaluate('c => c.width') == 0
    assert el('#quick-result').text_content() == ''
    for selector in ('#quick-result', '#research', '#output'):
        expect(el(selector)).to_be_hidden()
    for selector in ('#export-results', '#generate-code'):
        expect(el(selector)).to_be_disabled()


def exact_edits(page, width):
    el = page.locator
    page.set_viewport_size({'width': width, 'height': 844})
    el('#reset').click()
    el('#method').select_option('ahp_topsis')
    exact = el('#ahp-exact')
    exact.fill('3')
    el('#ahp-apply').click()
    equipment(page, 3)
    exact.fill('1/3')
    el('#calculate').click()
    equipment(page, 1 / 3)
    exact.fill('3')
    exact.press('Enter')
    equipment(page, 3)
    invalid_edits(page)


def invalid_edits(page):
    el = page.locator
    exact = el('#ahp-exact')
    count = page.evaluate("trace.filter(e => e.type === 'RUN').length")
    for action in ('#ahp-apply', '#calculate', 'Enter'):
        exact.fill('1/0')
        if action == 'Enter':
            exact.press('Enter')
        else:
            el(action).click()
        no_outcome(page)
        expect(exact).to_have_value('1/0')
        expect(exact).to_be_focused()
        expect(exact).to_have_attribute('aria-invalid', 'true')
        expect(el('#ahp-error')).to_contain_text(re.compile('denominator|分母'))
    exact.fill('')
    for char in '1/3':
        page.keyboard.type(char)
        expect(exact).to_be_focused()
        no_outcome(page)
        assert exact.get_attribute('aria-invalid') is None and not el('#ahp-error').text_content()
    expect(exact).to_have_value('1/3')
    expect(el('#ahp-readout')).to_contain_text(re.compile('not applied|未应用', re.I))
    assert page.evaluate("trace.filter(e => e.type === 'RUN').length") == count
    el('#calculate').click()
    equipment(page, 1 / 3)
    expect(el('#ahp-error')).to_be_empty()
    exact.fill('1/')
    exact.press('Escape')
    expect(exact).to_have_value('1/3')
    equipment(page, 1 / 3)
    el('#ahp-clear-pair').click()
    exact.fill('1')
    exact.press('Escape')
    expect(exact).to_have_value('')
    expect(el('#ahp-rail')).to_have_attribute('data-unfilled', 'true')
    no_outcome(page)
    exact.fill('1')
    el('#calculate').click()
    state(page, 'SUCCESS')
    assert raw_weights(page) == [0.5, 0.5]


def draft_identity(page):
    el = page.locator
    page.set_viewport_size({'width': 1440, 'height': 900})
    el('#example').select_option('4')
    el('#ahp-jump').select_option('2')
    exact = el('#ahp-exact')
    exact.fill('1/3')
    el('#ahp-jump').select_option('0')
    expect(el('#ahp-jump')).to_have_value('2')
    expect(el('#ahp-rail')).to_be_disabled()
    for control in ('#lang', '#theme', '#lang', '#theme', '#ahp-mode-matrix', '#ahp-cell-0-1', '#ahp-mode-pairs'):
        el(control).click()
        expect(exact).to_have_value('1/3')
    el('#method').select_option('entropy_topsis')
    el('#calculate').click()
    state(page, 'SUCCESS')
    el('#add-col').click()
    el('#remove-col-0').click()
    el('#method').select_option('ahp_topsis')
    expect(el('#ahp-jump')).to_have_value('0')
    expect(exact).to_have_value('1/3')
    no_outcome(page)
    el('#calculate').click()
    el('#ahp-mode-matrix').click()
    expect(el('#ahp-cell-0-1')).to_have_text('1/3')
    assert '1 / 3' in el('#ahp-progress').inner_text()
    el('#ahp-mode-pairs').click()


def delayed_replies(page):
    el = page.locator
    el('#reset').click()
    el('#method').select_option('ahp_topsis')
    exact = el('#ahp-exact')
    exact.fill('3')
    el('#ahp-apply').click()
    equipment(page, 3)
    # Retire a diagnostic on input, then a ranking on a method switch.
    for index, op in enumerate(('ahp_weights', 'ahp_topsis')):
        page.evaluate('op => window.hold = op', op)
        el('#calculate').click()
        page.wait_for_function('n => held.length === n', arg=index + 1)
        state(page, 'COMPUTING')
        if index == 0:
            exact.fill('1/3')
        else:
            el('#method').select_option('entropy_topsis')
        assert el('body').get_attribute('data-state') == 'DIRTY'
    el('#method').select_option('ahp_topsis')
    expect(exact).to_have_value('1/3')
    exact.fill('3')
    el('#calculate').click()
    equipment(page, 3)
    count = page.evaluate('trace.length')
    page.evaluate('async () => { held.pop()(); held.pop()(); await new Promise(requestAnimationFrame); }')
    assert page.evaluate('trace.length') == count
    equipment(page, 3)
    expect(el('#error')).to_be_hidden()


def rapid_edits(page):
    el = page.locator
    el('#reset').click()
    el('#method').select_option('ahp_topsis')
    # Answer and immediately change again: only the last answer may survive.
    el('#ahp-jump').select_option('0')
    for token in ('9', '2', '7', '4'):
        el('#ahp-exact').fill(token)
        el('#ahp-apply').click()
    state(page, 'SUCCESS')
    expect(el('#ahp-exact')).to_have_value('4')
    raw = raw_weights(page)
    assert len(raw) == 2 and math.isclose(sum(raw), 1, rel_tol=1e-12), raw
    # Hold the diagnostic until after the switch; the call is provably in flight.
    page.evaluate("window.hold = 'ahp_weights'")
    el('#calculate').click()
    page.wait_for_function('() => held.length === 1')
    el('#method').select_option('entropy_topsis')
    state(page, 'DIRTY')
    page.evaluate('async () => { held.pop()(); await new Promise(requestAnimationFrame); }')
    state(page, 'DIRTY')
    expect(el('#ranking')).to_have_count(0)
    # The judgments survive the switch and the ranking returns on the same data.
    el('#method').select_option('ahp_topsis')
    state(page, 'SUCCESS')
    expect(el('#ahp-exact')).to_have_value('4')
    ranks(page, [3, 2, 1])
    assert raw_weights(page) == [0.8, 0.2]


def demo(page, shots):
    """The shipped three-criteria demo: inconsistent preset, edit and recovery."""
    el = page.locator
    el('#example').select_option('4')
    state(page, 'DIRTY')
    el('#method').select_option('ahp_topsis')
    settle(page)
    found = diagnostics(page)
    assert found['status'] == 'Failed', found
    state(page, 'INCONSISTENT')
    expect(el('#ranking')).to_have_count(0)
    expect(el('#ahp-note')).to_contain_text(re.compile('inconsistent|不一致', re.I))
    if shots:
        shot(page, shots / 'ahp-demo-inconsistent.png')
    el('#ahp-mode-matrix').click()
    expect(el('#ahp-matrix')).to_be_visible()
    if shots:
        shot(page, shots / 'ahp-matrix-desktop.png')
    el('#ahp-mode-pairs').click()
    for index, token in enumerate(('2', '4', '2')):
        answer(page, index, token)
    state(page, 'SUCCESS')
    expect(el('#ranking')).to_be_visible()
    if shots:
        shot(page, shots / 'ahp-demo-recovered.png')
    page.set_viewport_size({'width': 390, 'height': 844})
    page.wait_for_timeout(150)
    el('#ahp-mode-matrix').click()
    page.wait_for_timeout(150)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    if shots:
        shot(page, shots / 'ahp-matrix-390.png')
    el('#ahp-mode-pairs').click()
    page.set_viewport_size({'width': 1440, 'height': 900})


def download_csv(page, kind):
    page.locator('#table-kind').select_option(kind)
    with page.expect_download(timeout=10000) as event:
        page.locator('#download-csv').click()
    item = event.value
    assert item.suggested_filename == f'bloodmodel-ahp_topsis-{kind}.csv', item.suggested_filename
    raw = item.path().read_bytes()
    assert raw.startswith(b'\xef\xbb\xbf') and b'\r\n' in raw
    rows = list(csv.reader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True))
    assert all(len(row) == len(rows[0]) for row in rows), rows
    return rows


def download_code_file(page, tab, filename):
    page.locator('#show-' + tab).click()
    with page.expect_download(timeout=10000) as event:
        page.locator('#download-code').click()
    item = event.value
    assert item.suggested_filename == filename, item.suggested_filename
    return item.path().read_bytes().decode('utf-8')


def no_download(page, selector):
    events = []
    page.on('download', lambda d: events.append(d))
    page.locator(selector).evaluate('b => b.click()')
    page.wait_for_timeout(120)
    assert not events, (selector, events)


def ahp_exports(page):
    """Permanent regression: exports and generated Blood projects follow the latest
    verified AHP judgment matrix, keep raw vs effective weights, and block stale output.
    """
    el = page.locator
    # 1. Default equipment matrix with 3 -> C first (0.75)
    el('#reset').click()
    el('#method').select_option('ahp_topsis')
    el('#ahp-exact').fill('3')
    el('#ahp-apply').click()
    equipment(page, 3)
    expect(el('#output-note')).to_contain_text(AHP_REV)
    el('#export-results').click()
    expect(el('#output')).to_be_visible()
    kinds = el('#table-kind option').evaluate_all('nodes => nodes.map(n => n.value)')
    assert kinds == AHP_TABLES, kinds
    j3 = download_csv(page, 'judgment')
    assert j3[0] == ['RowIndex', 'RowCriterion (row vs column)', 'Performance [Col 1]', 'Cost [Col 2]'] or \
        j3[0][0] == 'RowIndex' and '[Col 1]' in j3[0][2] and '[Col 2]' in j3[0][3], j3[0]
    assert float(j3[1][3]) == 3.0 and float(j3[2][2]) == 1 / 3 and j3[1][2] == '1' and j3[2][3] == '1', j3
    w3 = download_csv(page, 'weights')
    assert w3[0] == ['CriterionIndex', 'Criterion', 'Direction', 'Constant', 'AhpWeight', 'EffectiveWeight']
    assert [float(w3[1][4]), float(w3[2][4])] == [0.75, 0.25], w3
    assert [float(w3[1][5]), float(w3[2][5])] == [0.75, 0.25], w3
    d3 = download_csv(page, 'diagnostics')
    assert d3[0] == ['CriteriaCount', 'LambdaMax', 'Iterations', 'Residual', 'ConsistencyIndex', 'ConsistencyRatio', 'Status']
    assert d3[1][5] == '' and d3[1][6] == 'NotApplicable', d3
    r3 = download_csv(page, 'ranking')
    assert [int(r[5]) for r in r3[1:]] == [3, 2, 1], r3
    assert float(r3[3][4]) == 0.75, r3
    el('#close-output').click()

    # Code generation for 3 pins AHP_REV and omits tag:.
    el('#generate-code').click()
    main3 = download_code_file(page, 'main', 'main.blood')
    pkg3 = download_code_file(page, 'package', 'package.blood')
    readme3 = download_code_file(page, 'readme', 'README.md')
    assert 'mcdm.ahp_topsis(matrix, judgment)?' in main3
    assert f'rev: "{AHP_REV}"' in pkg3 and 'tag:' not in pkg3 and 'branch:' not in pkg3
    assert AHP_REV in readme3
    el('#close-output').click()

    # 2. Change directly to 1/3 and click Calculate (no Apply!) -> A first (0.75)
    el('#ahp-exact').fill('1/3')
    # While uncommitted draft exists, export and generate must be disabled!
    for sel in ('#export-results', '#generate-code'):
        expect(el(sel)).to_be_disabled()
    no_download(page, '#download-csv')
    no_download(page, '#download-code')
    el('#calculate').click()
    equipment(page, 1 / 3)
    el('#export-results').click()
    j_third = download_csv(page, 'judgment')
    assert float(j_third[1][3]) == 1 / 3 and float(j_third[2][2]) == 3.0, j_third
    w_third = download_csv(page, 'weights')
    assert [float(w_third[1][4]), float(w_third[2][4])] == [0.25, 0.75], w_third
    r_third = download_csv(page, 'ranking')
    assert [int(r[5]) for r in r_third[1:]] == [1, 2, 3], r_third
    assert float(r_third[1][4]) == 0.75, r_third
    el('#close-output').click()

    # 3. Code dialog open then switch method -> dialog closes, zero stale downloads.
    el('#generate-code').click()
    expect(el('#output')).to_be_visible()
    el('#method').select_option('entropy_topsis')
    expect(el('#output')).not_to_be_visible()
    for sel in ('#export-results', '#generate-code'):
        expect(el(sel)).to_be_disabled()
    no_download(page, '#download-code')
    no_download(page, '#download-csv')

    # 4. Duplicate labels, unicode, quotes, tabs, newlines and formula guards in browser export.
    el('#method').select_option('ahp_topsis')
    state(page, 'SUCCESS')
    el('#col-0').fill('=1+1')
    el('#col-1').fill('指标,"重复"')
    el('#row-0').fill('=SUM(1,2)')
    el('#row-1').fill('同\t名')
    el('#row-2').fill('同\t名')
    el('#calculate').click()
    state(page, 'SUCCESS')
    el('#export-results').click()
    j_special = download_csv(page, 'judgment')
    assert j_special[0][2].startswith("'=1+1 [Col 1]")
    assert j_special[0][3].startswith('指标,"重复" [Col 2]')
    assert j_special[1][1] == "'=1+1" and j_special[2][1] == '指标,"重复"'
    r_special = download_csv(page, 'ranking')
    assert r_special[1][1] == "'=SUM(1,2)"
    assert r_special[2][1] == '同\t名' and r_special[3][1] == '同\t名'
    el('#close-output').click()

    # 5. Inconsistent matrix keeps diagnostics visible and disables export/generate.
    el('#example').select_option('4')
    el('#method').select_option('ahp_topsis')
    settle(page)
    state(page, 'INCONSISTENT')
    assert diagnostics(page)['status'] == 'Failed'
    for sel in ('#export-results', '#generate-code'):
        expect(el(sel)).to_be_disabled()
    no_download(page, '#download-csv')
    no_download(page, '#download-code')


def run(browser, url, shots):
    context = browser.new_context(service_workers='block')
    target = urlsplit(url)
    requests, errors = [], []
    context.on('request', lambda req: requests.append((req.method, req.url, req.post_data)))
    context.on('page', lambda page: page.on('pageerror', lambda e: errors.append(str(e))))
    page = context.new_page()
    page.on('dialog', handle_dialog)
    page.add_init_script(TRACE)
    page.on('requestfailed', lambda req: errors.append((req.url, req.failure)))
    page.goto(url)
    state(page, 'SUCCESS')
    try:
        acceptance(page, shots)
        demo(page, shots)
        editor_behaviour(page)
        identity(page)
        orders(page)
        responsive(page, shots)
        rapid_edits(page)
        for width in (1440, 390):
            exact_edits(page, width)
        draft_identity(page)
        delayed_replies(page)
        ahp_exports(page)
        assert not errors, errors
    except Exception:
        print('Worker trace:', page.evaluate('trace.slice(-50)'), 'errors:', errors, flush=True)
        raise
    for method, address, body in requests:
        resource = urlsplit(address)
        assert (resource.scheme, resource.netloc) == (target.scheme, target.netloc), address
        assert method == 'GET' and body is None and PRIVATE not in address, address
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
                run(browser, args.url, args.shots)
                print(engine, 'PASS', flush=True)
            finally:
                browser.close()


if __name__ == '__main__':
    main()
