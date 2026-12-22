"""Serve only the current blinded prompt and the built Trader Console on loopback."""
import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from scripts.game_monitor.blind_decisions import DecisionBook


def practice_cards():
    """Handwritten examples for the decision workflow. No game keys, labels or model outputs."""
    def window(n, pace, points, three, two, ft, turnover):
        return dict(n=n, pace=pace, points=points, three=three, two=two, ft=ft, turnover=turnover)

    def team(half, previous, recent):
        return dict(half=window(50, *half), previous=window(10, *previous), recent=window(10, *recent))

    def example(case, offense, home, away, win, margin, total):
        def interval(mean, low, high):
            return dict(mean=mean, low=low, high=high)
        return dict(case=case, offense=offense, home_score=home["half"]["points"],
                    away_score=away["half"]["points"], home=home, away=away,
                    forecast=dict(n=500, home_win=win, margin=interval(*margin), total=interval(*total)))

    cards = [
        example("F01", "home",
                team((14.1, 51, 16, 25, 8, 6), (16, 8, 2, 6, 2, 2), (11, 14, 4, 4, 1, 1)),
                team((14.7, 46, 12, 28, 7, 8), (16.2, 9, 2, 6, 1, 2), (12.5, 12, 4, 5, 2, 1)),
                .634, (4.9, -10, 20), (201.3, 182, 222)),
        example("F02", "away",
                team((14.8, 44, 13, 26, 7, 9), (13, 12, 4, 5, 1, 1), (18, 6, 1, 5, 1, 4)),
                team((14, 48, 18, 23, 7, 6), (14, 11, 3, 6, 1, 1), (14.5, 10, 4, 5, 1, 1)),
                .394, (-3.6, -19, 12), (193.1, 176, 211)),
        example("F03", "home",
                team((14.2, 49, 15, 25, 8, 6), (13, 8, 3, 4, 2, 2), (14, 10, 3, 6, 1, 1)),
                team((14.6, 49, 13, 25, 9, 6), (15, 10, 2, 6, 2, 1), (14, 9, 3, 5, 2, 1)),
                .524, (0.8, -14, 16), (198.6, 180, 217)),
    ]
    return dict(cohort="practice", version="fictional", lock="practice", cards=cards)


@contextmanager
def open_book(folder):
    if folder is not None:
        yield DecisionBook(folder)
        return
    with TemporaryDirectory(prefix="trader-practice-") as temp:
        path = Path(temp)
        (path / "cards.json").write_text(json.dumps(practice_cards()), encoding="utf-8")
        yield DecisionBook(path)


def make_handler(book, dist):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, body, content_type="application/json"):
            if content_type == "application/json":
                body = json.dumps(body, allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                             "style-src 'self' 'unsafe-inline'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def local_host(self):
            return f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            if self.headers.get("Host") != self.local_host():
                return self.reply(403, {"error": "Use the local address"})
            path = urlsplit(self.path).path
            if path == "/api/blind":
                return self.reply(200, book.snapshot())
            if path == "/":
                self.send_response(302)
                self.send_header("Location", "/blind")
                self.end_headers()
                return
            if path == "/blind":
                return self.reply(200, (dist / "index.html").read_bytes(), "text/html; charset=utf-8")
            if path.startswith("/assets/"):
                asset = (dist / path[1:]).resolve()
                if asset.is_relative_to((dist / "assets").resolve()) and asset.is_file():
                    mime = "text/javascript" if asset.suffix == ".js" else mimetypes.guess_type(asset)[0]
                    return self.reply(200, asset.read_bytes(), mime or "application/octet-stream")
            self.reply(404, {"error": "Unavailable in blind replay"})

        def do_POST(self):
            host = self.local_host()
            if self.headers.get("Host") != host or self.headers.get("Origin") != "http://" + host:
                return self.reply(403, {"error": "Local submissions only"})
            if self.path != "/api/blind":
                return self.reply(404, {"error": "Unknown route"})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if self.headers.get_content_type() != "application/json" or not 0 < size <= 8192:
                    raise ValueError("Expected a short JSON decision")
                state = book.submit(json.loads(self.rfile.read(size)))
            except (TypeError, ValueError) as exc:
                return self.reply(400, {"error": str(exc)})
            self.reply(200, state)
    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--folder", type=Path, help="Record real decisions in an issued local cohort")
    source.add_argument("--practice", action="store_true", help="Try fictional cases in a temporary folder (default)")
    parser.add_argument("--port", type=int, default=8615)
    parser.add_argument("--dist", type=Path, default=Path("web/game-desk/dist"))
    args = parser.parse_args()
    if not (args.dist / "index.html").is_file():
        raise FileNotFoundError("Run npm --prefix web/game-desk run build")
    with open_book(args.folder) as book:
        with ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(book, args.dist)) as server:
            print(f"Trader Console {book.deck['cohort']} http://127.0.0.1:{server.server_port}/blind", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
