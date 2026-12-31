"""Check simulated 200% zoom, keyboard focus and mobile bar clearance:
python playground/tests/usability_browser.py URL [--engine chromium|firefox|webkit]."""

import argparse
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

if sys.flags.safe_path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import ENGINES, calculate, local_preview, ranks, state


def reset(page):
    page.once('dialog', lambda dialog: dialog.accept())
    page.locator('#reset').click()
    state(page, 'DIRTY')
    calculate(page)


def zoom_200(page):
    """1440x900 at 200% browser zoom has a 720x450 CSS viewport."""
    page.set_viewport_size({'width': 720, 'height': 450})
    page.evaluate('window.scrollTo(0, 0)')
    state(page, 'SUCCESS')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    for selector in ('#method', '#calculate', '#reset'):
        box = page.locator(selector).bounding_box()
        assert box and box['width'] > 0 and box['height'] > 0, selector
    # The fixed console stays inside the viewport and remains operable.
    screen = page.locator('.console').bounding_box()
    assert screen['y'] >= -1 and screen['y'] + screen['height'] <= 451, screen
    page.locator('#method').select_option('critic_topsis')
    state(page, 'DIRTY')
    calculate(page)
    ranks(page, [1, 3, 2])
    page.locator('#export-results').click()
    expect(page.locator('#output')).to_be_visible()
    bounds = page.locator('#output').bounding_box()
    assert bounds['x'] >= -1 and bounds['x'] + bounds['width'] <= 721, bounds
    assert bounds['y'] >= -1 and bounds['y'] + bounds['height'] <= 451, bounds
    assert page.locator('#output').evaluate('d => d.scrollWidth <= d.clientWidth + 1')
    page.locator('#table-kind').select_option('weights')
    expect(page.locator('#filename')).to_have_text('bloodmodel-critic_topsis-weights.csv')
    page.keyboard.press('Escape')
    expect(page.locator('#output')).not_to_be_visible()
    page.set_viewport_size({'width': 1440, 'height': 900})
    print('Simulated 200% zoom (720x450 CSS viewport): layout, calculation and export OK', flush=True)


def keyboard(page):
    reset(page)
    # Start keyboard navigation at the first focusable element.
    page.locator('#home').focus()
    page.evaluate('window.scrollTo(0, 0)')
    sequence, missing = [], []
    for _ in range(40):
        page.keyboard.press('Tab')
        info = page.evaluate('''() => {
            const e = document.activeElement;
            if (!e || e === document.body) return null;
            const s = getComputedStyle(e);
            return {id: e.id || e.tagName, outline: s.outlineStyle, width: parseFloat(s.outlineWidth) || 0, shadow: s.boxShadow};
        }''')
        if not info:
            break
        sequence.append(info['id'])
        if not ((info['outline'] != 'none' and info['width'] >= 2) or info['shadow'] != 'none'):
            missing.append(info)
        if info['id'] == 'calculate':
            break
    assert 'method' in sequence and 'calculate' in sequence, sequence
    assert not missing, missing
    # Enter on the focused Calculate button runs the current method.
    expect(page.locator('#calculate')).to_be_focused()
    page.keyboard.press('Enter')
    state(page, 'SUCCESS')
    # Shift+Tab returns to the method selector; typing picks CRITIC-TOPSIS.
    page.keyboard.press('Shift+Tab')
    expect(page.locator('#method')).to_be_focused()
    page.keyboard.press('c')
    state(page, 'DIRTY')
    expect(page.locator('#method')).to_have_value('critic_topsis')
    page.keyboard.press('Tab')
    expect(page.locator('#calculate')).to_be_focused()
    page.keyboard.press('Enter')
    state(page, 'SUCCESS')
    ranks(page, [1, 3, 2])
    # The export dialog takes focus on open and returns it on Escape.
    page.locator('#export-results').focus()
    page.keyboard.press('Enter')
    expect(page.locator('#output')).to_be_visible()
    expect(page.locator('#close-output')).to_be_focused()
    page.keyboard.press('Escape')
    expect(page.locator('#output')).not_to_be_visible()
    expect(page.locator('#export-results')).to_be_focused()
    print('Keyboard: tab order, visible focus ring, method change, calculate and dialog focus OK', flush=True)


def mobile(page):
    page.set_viewport_size({'width': 390, 'height': 844})
    page.evaluate('window.scrollTo(0, 0)')
    state(page, 'SUCCESS')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    bar = page.locator('.console').bounding_box()
    assert abs(bar['y'] + bar['height'] - 844) <= 1, bar
    height = page.locator('.console').evaluate('e => e.offsetHeight')
    padding = page.locator('main').evaluate('e => parseFloat(getComputedStyle(e).paddingBottom)')
    assert padding >= height + 20, (padding, height)
    # The headline is repeated in the thumb bar only while it is off screen.
    page.locator('#summary > div').first.evaluate('e => e.scrollIntoView({block: "center"})')
    page.wait_for_timeout(350)
    expect(page.locator('#quick-result')).to_be_hidden()
    page.evaluate('window.scrollTo(0, document.documentElement.scrollHeight)')
    page.wait_for_timeout(350)
    expect(page.locator('#quick-result')).to_be_visible()
    footer = page.locator('footer').bounding_box()
    bar = page.locator('.console').bounding_box()
    assert footer['y'] + footer['height'] <= bar['y'] + 1, (footer, bar)
    # A focused field scrolled into view near the end is not hidden by the bar.
    page.locator('#precision').focus()
    page.locator('#precision').evaluate('e => e.scrollIntoView({block: "nearest"})')
    page.wait_for_timeout(250)
    button = page.locator('#precision').bounding_box()
    bar = page.locator('.console').bounding_box()
    assert button['y'] >= 0 and button['y'] + button['height'] <= bar['y'] + 1, (button, bar)
    for selector in ('#method', '#calculate'):
        touch = page.locator(selector).bounding_box()
        assert touch['height'] >= 42, (selector, touch)
    page.set_viewport_size({'width': 1440, 'height': 900})
    print('Simulated 390x844 mobile: bottom bar clearance, no occlusion, 42px+ controls OK', flush=True)


def run(browser, url):
    context = browser.new_context(viewport={'width': 1440, 'height': 900}, locale='en-US',
                                  color_scheme='light')
    errors = []
    page = context.new_page()
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('console', lambda message: errors.append(message.text) if message.type == 'error' else None)
    page.goto(url)
    state(page, 'SUCCESS')
    zoom_200(page)
    keyboard(page)
    mobile(page)
    assert not errors, errors
    context.close()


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
            browser = driver.launch()
            try:
                print(engine, browser.version, flush=True)
                run(browser, args.url)
                print(engine, 'PASS', flush=True)
            finally:
                browser.close()


if __name__ == '__main__':
    main()
