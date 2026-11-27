import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ["DB_NAME"] = "recare360_test"          # isolated database; the demo DB is never touched by tests
BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


@pytest.fixture(scope="session", autouse=True)
def _db():
    env = {**os.environ}
    subprocess.run([sys.executable, "-m", "scripts.init_db"], cwd=BACKEND, check=True, env=env)
    subprocess.run([sys.executable, "-m", "scripts.seed", "--reset", "--skip-uci"], cwd=BACKEND, check=True, env=env)


@pytest.fixture(scope="session")
def client(_db):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def pw():
    from app.core.config import settings
    return settings.SEED_USER_PASSWORD


def _login(client, email, pw):
    r = client.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def admin(client, pw):
    return _login(client, "admin@recare360.demo", pw)


@pytest.fixture(scope="session")
def rao(client, pw):
    return _login(client, "dr.rao@recare360.demo", pw)


@pytest.fixture(scope="session")
def iyer(client, pw):
    return _login(client, "dr.iyer@recare360.demo", pw)


@pytest.fixture(scope="session")
def priya(client, pw):
    return _login(client, "priya.coord@recare360.demo", pw)
