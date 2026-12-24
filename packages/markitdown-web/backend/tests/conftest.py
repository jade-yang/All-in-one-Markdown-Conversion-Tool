import pytest

from app import security
from app.services import auth_limiter, submission_limiter


@pytest.fixture(autouse=True)
def _reset_auth_rate_limit_state():
    auth_limiter.reset_auth_limits()
    submission_limiter.reset_submission_limits()
    security.reset_password_hash_gate()
    yield
    auth_limiter.reset_auth_limits()
    submission_limiter.reset_submission_limits()
    security.reset_password_hash_gate()
