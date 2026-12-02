"""One-port mode: the API serves the built web app, and the web app's /api/... calls reach the API."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api import WEB_DIR, create_app

pytestmark = pytest.mark.skipif(not (WEB_DIR / "index.html").exists(), reason="web app not built (npm run build:web)")


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    with TestClient(create_app(run_dir=str(tmp_path_factory.mktemp("run")))) as c:   # the committed store, as users run it
        yield c


def test_root_serves_the_web_app_and_its_assets(client):
    r = client.get("/")
    assert r.status_code == 200 and '<div id="root">' in r.text
    assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', r.text)
    assert assets, "index.html references no built assets"
    for a in assets:
        assert client.get(a).status_code == 200, a


def test_api_prefix_reaches_the_same_routes(client):
    assert client.get("/api/health").json() == client.get("/health").json()
    assert client.get("/api/v1/stats").status_code == 200
    tok = client.post("/api/v1/demo/session").json()["token"]                 # what the web app does first
    r = client.post("/api/v1/recipes/search", headers={"X-Workspace": tok},
                    json={"pantry": [{"text": "flour"}, {"text": "milk"}, {"text": "bananas"}]})
    assert r.status_code == 200 and r.json()["results"]


def test_api_routes_win_over_static_files(client):
    assert client.get("/docs").status_code == 200
    tok = client.post("/v1/demo/session").json()["token"]
    assert client.get("/v1/recipes", headers={"X-Workspace": tok}).status_code == 200


def test_built_app_is_packaged():
    text = Path(__file__).resolve().parents[1].joinpath("pyproject.toml").read_text()
    assert 'foodgraph = "backend.serve:main"' in text and "web/**/*" in text
