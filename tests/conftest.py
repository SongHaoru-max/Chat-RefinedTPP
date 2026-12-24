"""Isolate ephemeral authentication counters between independent acceptance cases."""
import pytest

@pytest.fixture(autouse=True)
def isolate_auth_attempts():
    from backend import app
    app.LOGIN_ATTEMPTS.clear()
    yield
    app.LOGIN_ATTEMPTS.clear()
