"""Run suite.mjs in three local Playwright engines: python browsers.py MODULE.wasm DIR."""

import argparse
import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import Error, sync_playwright


@contextmanager
def serve(module, directory):
    here = Path(__file__).resolve().parent
    assets = {
        "/": ("text/html", b'<!doctype html><meta charset="utf-8"><title>Wasm test</title>'
                           b'<link rel="icon" href="data:,">'),
        "/module.wasm": ("application/wasm", module.read_bytes()),
        "/cases.json": ("application/json", (directory / "cases.json").read_bytes()),
        "/suite.mjs": ("text/javascript", (here / "suite.mjs").read_bytes()),
    }
    adapter = here / "adapter.mjs"
    if adapter.is_file():
        assets["/adapter.mjs"] = ("text/javascript", adapter.read_bytes())

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("Host") != host or self.path not in assets:
                self.send_error(404)
                return
            mime, body = assets[self.path]
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'none'; "
                             "script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; "
                             "img-src data:; base-uri 'none'; form-action 'none'; worker-src 'none'")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        host = f"127.0.0.1:{server.server_port}"
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://{host}", assets.keys()
        finally:
            server.shutdown()
            thread.join()


def run_engine(browser, origin, paths):
    allowed = {origin + path for path in paths}
    requests, blocked = [], []

    def intercept(route):
        req = route.request
        if req.method != "GET" or req.url not in allowed:
            blocked.append(f"{req.method} {req.url}")
            route.abort()
        else:
            requests.append(req.url[len(origin):])
            route.continue_()

    def block_socket(socket):
        blocked.append(socket.url)
        socket.close()

    context = browser.new_context(service_workers="block")
    try:
        context.route("**/*", intercept)
        context.route_web_socket("**/*", block_socket)
        page = context.new_page()
        page.add_init_script("""window.violations = [];
            addEventListener('securitypolicyviolation', e => violations.push(e.blockedURI));""")
        page.goto(origin + "/")
        page.evaluate("""async () => {
            const {run} = await import('./suite.mjs');
            const bytes = new Uint8Array(await (await fetch('./module.wasm')).arrayBuffer());
            const cases = await (await fetch('./cases.json')).json();
            window.runSuite = () => run(bytes, cases);
        }""")
        loaded = len(requests)
        output = page.evaluate("window.runSuite()")
        blocked.extend(page.evaluate("window.violations"))
        if len(requests) != loaded:
            raise RuntimeError(f"Requests during computation: {requests[loaded:]}")
    finally:
        context.close()
    if blocked:
        raise RuntimeError(f"Unexpected network activity: {blocked}")
    if not isinstance(output["results"], list) or not isinstance(output["metrics"], dict):
        raise ValueError("Expected {results: Array, metrics: Object} from suite.mjs")
    return output, {"requests": requests, "duringCompute": requests[loaded:], "blocked": blocked}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    with serve(args.module, args.directory) as (origin, paths), sync_playwright() as pw:
        for engine in (pw.chromium, pw.firefox, pw.webkit):
            name = engine.name
            channel = "playwright"
            try:
                browser = engine.launch()
            except Error:
                if name != "chromium":
                    raise
                channel = "chrome"
                browser = engine.launch(channel=channel)
            try:
                output, network = run_engine(browser, origin, paths)
                metrics = dict(output["metrics"], engine=name, channel=channel,
                               version=browser.version, network=network)
                for suffix, data in [("", output["results"]), ("-metrics", metrics)]:
                    path = args.directory / f"{name}{suffix}.json"
                    path.write_text(json.dumps(data, allow_nan=False) + "\n", encoding="utf-8")
                print(name, channel, browser.version, len(output["results"]), network)
            finally:
                browser.close()


if __name__ == "__main__":
    main()
