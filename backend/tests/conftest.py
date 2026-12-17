"""Test environment: in-memory SQLite, fake rate provider, no network."""
import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["RATE_PROVIDER"] = "demo"
os.environ["ENVIRONMENT"] = "test"
os.environ["SECRET_KEY"] = "test-secret-key-not-for-production-use-32b"
os.environ["AUTH_RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["LLM_PROVIDER"] = "none"
os.environ.pop("REDIS_URL", None)

import itertools  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.cache import get_cache  # noqa: E402
from app.main import app  # noqa: E402
from app.services.forex_service import set_rate_provider  # noqa: E402
from tests.fakes import FakeRateProvider  # noqa: E402

_counter = itertools.count(1)


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def fake_provider():
    get_cache().clear()
    p = FakeRateProvider()
    set_rate_provider(p)
    yield p
    set_rate_provider(None)


@pytest.fixture
def user_headers(client):
    email = f"user{next(_counter)}@example.com"
    r = client.post(
        "/api/v1/auth/register", json={"email": email, "password": "Sup3rSecret99", "full_name": "Test User"}
    )
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def card_ids(client):
    return {c["slug"]: c["id"] for c in client.get("/api/v1/cards").json()}
