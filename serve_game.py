"""Serve the prepared build on localhost; block external game connections."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

GAME = Path(__file__).resolve().parent / "environment" / "game"


class GameHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Content-Security-Policy", "connect-src 'self' blob: data:")
        super().end_headers()


if __name__ == "__main__":
    if not (GAME / "index.html").exists():
        raise SystemExit("Prepare assets first: python fetch_game.py")
    handler = partial(GameHandler, directory=str(GAME))
    with ThreadingHTTPServer(("127.0.0.1", 8765), handler) as server:
        print("http://127.0.0.1:8765/index.html?key=y8&value=default", flush=True)
        server.serve_forever()
