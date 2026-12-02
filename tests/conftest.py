import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.graph.seed import seed

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def seed_file(tmp_path_factory):
    p = tmp_path_factory.mktemp("seed") / "foodgraph.rl"
    seed(str(p))
    return p


def make_client(seed_file, fetch=None):
    return TestClient(create_app(str(seed_file), tempfile.mkdtemp(), fetch=fetch))


@pytest.fixture()
def client(seed_file):
    with make_client(seed_file) as c:
        yield c
