import os

import httpx
import pytest

from app.db import Base, make_session_factory
from app.tms import TmsClient, TmsWriter
from app.tms.limiter import RateLimiter
from fake_tms import FakeTms


@pytest.fixture
def tms():
    return FakeTms(ndr_count=120)


@pytest.fixture
def client(tms):
    return TmsClient(
        "secret-key", "https://tms.test", transport=httpx.MockTransport(tms),
        limiter=RateLimiter(limit=1000, background_limit=1000), sleep=lambda _: None,
    )


@pytest.fixture
def sessions(tmp_path):
    """SQLite by default. Set TEST_DATABASE_URL to an EMPTY Postgres database to use that;
    its tables are deleted after each test."""
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    factory = make_session_factory(url)
    yield factory
    engine = factory.kw["bind"]
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def writer(client, sessions):
    return TmsWriter(client, sessions)
