"""Serve the exported demo to local Playwright workers."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class DemoServer(ThreadingHTTPServer):
    # Several browsers can request their scripts and fonts at the same time.
    request_queue_size = 64


if __name__ == "__main__":
    handler = partial(SimpleHTTPRequestHandler, directory=str(Path(__file__).parent / "out"))
    with DemoServer(("127.0.0.1", 8118), handler) as server:
        server.serve_forever()
