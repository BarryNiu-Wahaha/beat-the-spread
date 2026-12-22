"""Run the Edge UI check against a temporary fictional database, never a participant's copy."""
import argparse
from http.server import ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.game_monitor.blind_replay import make_handler, open_book


def smoke(dist, output):
    if not (dist / "index.html").is_file():
        raise FileNotFoundError("Build the UI before testing")
    output.mkdir(exist_ok=True, parents=True)
    with open_book(None) as book:
        with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(book, dist)) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/blind"
                subprocess.run(["node", "tests/blind-smoke.mjs", url, str(output.resolve())],
                               cwd=ROOT / "web/game-desk", check=True, timeout=115)
                decisions = [row["decision"] for row in book.records(require_closed=True)]
                assert [row["action"] for row in decisions] == ["adjust", "pass", "pass"]
                assert decisions[0]["team"] == "away" and decisions[0]["weights"]["pace"] == 1.2
            finally:
                server.shutdown()
                worker.join()
    assert not book.database.exists()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=ROOT / "web/game-desk/dist")
    parser.add_argument("--output", type=Path, default=ROOT / ".local/calibration-study/ui-check")
    args = parser.parse_args()
    smoke(args.dist, args.output)
