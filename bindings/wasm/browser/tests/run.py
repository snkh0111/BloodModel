"""Local Playwright SDK regression: python run.py MODULE.wasm PREPARED_DIR."""

import argparse
import ipaddress
import json
import socket
import subprocess
import sys
from collections import Counter
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import Error, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
BASE = '/BloodModel/'


def fixtures():
    # Tiny independent modules. All section lengths and indices fit one LEB byte.
    header = b'\0asm\1\0\0\0'

    def section(number, data):
        return bytes([number, len(data)]) + data

    yield 'bad', b'not wasm'
    yield 'imports', header + section(2, b'\1\1m\1g\3\x7f\0')  # imported immutable i32
    names = ['__wasm_call_ctors', 'bm_abi_version', 'blood_alloc', 'blood_free', 'bm_run']
    exports = b'\6\6memory\2\0' + b''.join(
        bytes([len(name)]) + name.encode() + bytes([0, i]) for i, name in enumerate(names))
    prefix = (header + section(1, b'\1\x60\0\1\x7f') + section(3, b'\5\0\0\0\0\0')
              + section(5, b'\1\0\1') + section(7, exports))
    for name, pointer in [('abi', 16), ('alloc', 0), ('pointer', 3), ('trap', 16)]:
        # Constant-returning stubs; only the trap fixture reaches unreachable.
        version = 2 if name == 'abi' else 1
        bodies = b''.join(bytes([4, 0, 0x41, x, 0x0b]) for x in (0, version, pointer, 0))
        yield name, prefix + section(10, b'\5' + bodies + b'\3\0\0\x0b')


@contextmanager
def serve(module, directory):
    assets = {'': ('text/html', b'<!doctype html><title>SDK test</title><link rel="icon" href="data:,">'),
              'model.wasm': ('application/wasm', module.read_bytes()),
              'cases.json': ('application/json', (directory / 'cases.json').read_bytes())}
    for name in ('adapter', 'suite', 'browser/client', 'browser/protocol', 'browser/worker',
                 'browser/tests/blocking-worker', 'browser/tests/lifecycle', 'browser/tests/parity',
                 'browser/tests/resources'):
        path = name + '.mjs'
        assets[path] = ('text/javascript', (ROOT / path).read_bytes())
    for name, data in fixtures():
        assets[f'fixtures/{name}.wasm'] = ('application/wasm', data)
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.removeprefix(BASE)
            if (self.headers.get('Host') != host or not self.path.startswith(BASE)
                    or self.headers.get('Cookie') or self.headers.get('Content-Length')):
                requests.append('invalid')
                self.send_error(400)
                return
            requests.append(path if path in allowed else 'invalid')
            if path not in assets:
                self.send_error(404)
                return
            mime, body = assets[path]
            self.send_response(200)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; "
                             "connect-src 'self'; worker-src 'self'; img-src data:; base-uri 'none'; form-action 'none'")
            self.end_headers()
            try:
                self.wfile.write(body)
            except ConnectionError:  # A cancelled initialization may close the connection.
                pass

        def log_message(self, *args):
            pass

    allowed = set(assets) | {'fixtures/missing.wasm'}
    address = socket.gethostbyname('localhost')
    if not ipaddress.ip_address(address).is_loopback:
        raise RuntimeError('Expected a loopback address')
    with ThreadingHTTPServer((address, 0), Handler) as server:
        host = f'{address}:{server.server_port}'
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f'http://{host}{BASE}', allowed, requests
        finally:
            server.shutdown()
            thread.join()


def exercise(context, base, allowed, requests, output):
    blocked, routed, workers = [], [], []
    urls = {base + path for path in allowed}

    def intercept(route):
        req = route.request
        if req.method != 'GET' or req.url not in urls or req.post_data_buffer is not None:
            blocked.append('request')
            route.abort()
        else:
            routed.append(req.url[len(base):])
            route.continue_()

    def block_socket(socket):
        blocked.append('socket')
        socket.close()

    context.route('**/*', intercept)
    context.route_web_socket('**/*', block_socket)
    page = context.new_page()
    page.on('worker', lambda worker: workers.append(worker.url))
    page.on('pageerror', lambda error: blocked.append('page error'))
    page.add_init_script("window.violations = 0; addEventListener('securitypolicyviolation', () => violations++);")
    requests.clear()
    page.goto(base)
    page.evaluate('''async () => {
        const {createBloodModelClient} = await import('./browser/client.mjs');
        window.url = './model.wasm';
        window.client = createBloodModelClient({wasmURL: url});
        window.input = {op:'entropy_topsis', rows:3, cols:2, directions:[0,1], values:[60,100,75,130,90,140]};
        await client.warmup();
    }''')
    initial = requests.copy()
    if 'model.wasm' not in initial or 'browser/worker.mjs' not in initial:
        raise AssertionError('Expected a cold worker and module load')
    network = {'initial': initial}
    for phase in ('warm', 'recovered'):
        start = len(requests), len(routed)
        page.evaluate('''async () => {
            for (let i = 0; i < 20; i++) {
                if ((await client.run(input)).ranks.join() !== '1,3,2') throw Error('audit result');
            }
        }''')
        if start != (len(requests), len(routed)):
            raise AssertionError('Network during calculation')
        network[phase] = len(requests) - start[0]
        if phase == 'warm':
            page.evaluate('''async () => {
                const task = client.run(input);
                client.cancel();
                if (await task.then(() => '', e => e.kind) !== 'CANCELLED') throw Error('audit cancel');
                await client.warmup();
            }''')
            network['rebuild'] = requests[start[0]:]
            if 'model.wasm' not in network['rebuild']:
                raise AssertionError('Missing rebuild')
    page.evaluate('client.dispose()')
    metrics = {'network': network}
    for name in ('parity', 'lifecycle', 'resources'):
        page.evaluate('''async name => {
            const test = (await import(`./browser/tests/${name}.mjs`))[name];
            const cases = name === 'parity' ? await (await fetch('./cases.json')).json() : undefined;
            window.task = test(url, cases).catch(e => {window.failed = true; throw e;});
            task.catch(() => {});
        }''', name)
        if name == 'resources':
            page.evaluate('''() => new Promise(resolve => {
                function check() {
                    if (window.measuring || window.failed) resolve();
                    else requestAnimationFrame(check);
                }
                check();
            })''')
            page.mouse.click(30, 30)
        metrics[name] = page.evaluate('window.task')
        if name == 'parity':
            data = page.evaluate('JSON.stringify(window.workerResults)')
            page.evaluate('delete window.workerResults')
            output.write_text(data, encoding='utf-8')
            subprocess.run([sys.executable, '-I', ROOT / 'parity.py', 'compare', output.parent, output], check=True)
    if blocked or 'invalid' in requests or page.evaluate('window.violations') or context.cookies():
        raise AssertionError(f'Unexpected activity: {blocked}, CSP or cookie violation')
    network.update(gets=Counter(requests), blocked=len(blocked))
    metrics.update(workerEvents=len(workers), remainingWorkerEvents=len(page.workers))
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('module', type=Path)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    with serve(args.module, args.directory) as server, sync_playwright() as pw:
        for engine in (pw.chromium, pw.firefox, pw.webkit):
            channel = 'playwright'
            try:
                browser = engine.launch()
            except Error:
                if engine.name != 'chromium':
                    raise
                channel = 'chrome'
                browser = engine.launch(channel=channel)
            try:
                print(engine.name, channel, browser.version, flush=True)
                with browser.new_context(service_workers='block') as context:
                    stem = args.directory / ('sdk-' + engine.name)
                    metrics = exercise(context, *server, stem.with_suffix('.json'))
                    metrics.update(engine=engine.name, channel=channel, version=browser.version)
                    stem.with_suffix('.metrics.json').write_text(json.dumps(metrics, allow_nan=False), encoding='utf-8')
                    print(metrics['lifecycle']['assertions'], 'assertions;', metrics['resources']['responsiveness'])
            finally:
                browser.close()


if __name__ == '__main__':
    main()
