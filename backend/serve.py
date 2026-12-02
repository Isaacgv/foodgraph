"""Run FoodGraph with one command and Python only: the API and the built web app on one port.

    foodgraph                      # http://localhost:8000
    foodgraph --port 8300 --open   # another port, and open the browser
    python -m backend.serve        # the same without the console script

The Relate store comes from the repository (data/store/foodgraph.rl); nothing is downloaded or built.
"""
from __future__ import annotations

import argparse
import threading
import webbrowser

import uvicorn

from backend.api import WEB_DIR


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--open", action="store_true", help="open the browser when the server is ready")
    a = ap.parse_args()
    url = f"http://localhost:{a.port}"
    if not WEB_DIR.joinpath("index.html").exists():
        print("The built web app is missing (backend/web). Build it once with: cd frontend && npm install && npm run build:web")
    print(f"FoodGraph: open {url}   (API docs at {url}/docs, Ctrl+C to stop)")
    if a.open:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run("backend.api:app", host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
