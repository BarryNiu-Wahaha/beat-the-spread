"""Run the four registered checkpoints against the local V5 model and a temporary HTTP port."""
import argparse
from http.server import ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.game_monitor.calibration_forecast import LocalCalibrationService
from scripts.game_monitor.web_api import GameDeskAPI, make_handler


def smoke(root, dist, output):
    if not (dist / "index.html").is_file():
        raise FileNotFoundError("Build the React application first")
    output.mkdir(exist_ok=True, parents=True)
    local = LocalCalibrationService(root)
    try:
        app = GameDeskAPI(None, "local-calibration", send=local.send, receive=local.receive,
                          model_version=local.version, paths_per_side=local.paths,
                          checkpoints=(local.game, local.states))
        with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app, dist)) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}"
                subprocess.run(["node", "tests/calibration-smoke.mjs", url, str(output.resolve())],
                               cwd=ROOT / "web/game-desk", check=True, timeout=180)
            finally:
                server.shutdown()
                worker.join()
    finally:
        local.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT / ".local/calibration-study")
    parser.add_argument("--dist", type=Path, default=ROOT / "web/game-desk/dist")
    parser.add_argument("--output", type=Path, default=ROOT / ".local/calibration-study/ui-check")
    smoke(**vars(parser.parse_args()))
