import pytest
from app.core.redis_client import redis_service


@pytest.fixture(autouse=True)
def _isolate_local_rate_limiter_between_tests():
    """
    Starlette TestClient sends all requests from IP 'testclient'.
    Clear process-local fallback buckets before each test so consecutive tests
    do not exhaust the production 10/300s registration cap, while preserving
    all in-test rate-limiting assertions.
    """
    redis_service.reset_local()
    yield

