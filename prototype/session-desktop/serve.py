#!/usr/bin/env python3
"""PROTOTYPE - throwaway server for the Session desktop layout (issue #175)."""

from __future__ import annotations

import http.server
import sys
import webbrowser
from pathlib import Path

PORT = 8770
HERE = Path(__file__).resolve().parent


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(HERE), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def main() -> None:
    url = f"http://127.0.0.1:{PORT}/index.html?variant=A&day=busy"
    with http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as httpd:
        print(f"PROTOTYPE session-desktop: {url}  (Ctrl+C to stop)", flush=True)
        if "--no-open" not in sys.argv:
            webbrowser.open(url)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
