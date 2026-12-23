"""Every test run gets its own empty database and secrets; nothing touches backend/data/assay.db."""
from __future__ import annotations

import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="assay-test-")
os.environ.update(
    DATA_SOURCE="synthetic", LIVE_MODE="auto", ENVIRONMENT="development",
    DATABASE_URL=f"sqlite:///{_tmp}/test.db", REDIS_URL="", RESEND_API_KEY="", SENTRY_DSN="", MLFLOW_TRACKING_URI="",
    JWT_SECRET="test-only-jwt-secret-0123456789abcdef", ADMIN_TOKEN="test-only-admin-token-0123456789abcdef",
)

import pytest

from app import models  # noqa: F401
from app.cache import cache
from app.db import Base, SessionLocal, engine


@pytest.fixture()
def db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    cache.backend._data.clear()
    cache.backend._hits.clear()
    with SessionLocal() as session:
        yield session
