"""Preview only the built Playground on IPv4 loopback."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys

# Keep the same manifest when running the script with python -I.
if sys.flags.safe_path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import ASSETS, MODULE, PREFIX


BASE = f'/{PREFIX}/'
MIME = {
    '.html': 'text/html; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.svg': 'image/svg+xml',
    '.mjs': 'text/javascript; charset=utf-8',
    '.wasm': 'application/wasm',
}
CSP = ("default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; "
       "style-src 'self'; img-src 'self'; worker-src 'self'; connect-src 'self'; "
       "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")


def handler_for(out):
    # Snapshot the allowlisted files once. Requests never become filesystem paths.
    directory = out.resolve(strict=True) / PREFIX
    assets = {}
    for name in (*ASSETS, MODULE):
        path = directory / name
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f'Expected a regular build artifact: {path}')
        assets[BASE + name] = MIME[path.suffix], path.read_bytes()
    assets[BASE] = assets[BASE + 'index.html']

    class Handler(BaseHTTPRequestHandler):
        def end_headers(self):
            self.send_header('Content-Security-Policy', CSP)
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            super().end_headers()

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            asset = assets.get(self.path.partition('?')[0])
            if asset is None:
                self.send_error(404)
                return
            mime, data = asset
            self.send_response(200)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            if self.command == 'GET':
                self.wfile.write(data)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path, metavar='OUT')
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error('port must be between 0 and 65535')
    try:
        with ThreadingHTTPServer(('127.0.0.1', args.port), handler_for(args.out)) as server:
            print(f'http://127.0.0.1:{server.server_port}{BASE}', flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError) as error:
        parser.exit(1, f'Preview failed: {error}\n')


if __name__ == '__main__':
    main()
