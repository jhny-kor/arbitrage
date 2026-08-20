import pytest
from fastapi.testclient import TestClient

from arbiscope.api_guards import (
    AuthSettings,
    RateLimitSettings,
    SlidingWindowRateLimiter,
    request_bucket,
)
from arbiscope.main import create_app
from arbiscope.store import InMemoryStore


def test_mvp_default_leaves_writes_open_behind_network_isolation() -> None:
    # Given: the documented MVP posture, AUTH_MODE=none behind a VPN/tunnel.
    settings = AuthSettings()

    # When/Then: no app token is demanded, so a single operator needs no login.
    assert settings.mode == "none"
    assert settings.requires_token is False
    assert settings.is_supported is True


def test_token_mode_guards_writes_but_leaves_reads_readable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: the API is exposed, so AUTH_MODE=token is configured with a shared token.
    monkeypatch.setenv("AUTH_MODE", "token")
    monkeypatch.setenv("API_TOKEN", "test-token")
    client = TestClient(create_app(InMemoryStore()))

    # When: reads and writes arrive with and without the token.
    read = client.get("/api/v1/markets/latest", params={"symbol": "BTC/USDT"})
    unauthorized_write = client.patch("/api/v1/settings", json={"market_stale_ms": 4000})
    authorized_write = client.patch(
        "/api/v1/settings",
        json={"market_stale_ms": 4000},
        headers={"Authorization": "Bearer test-token"},
    )

    # Then: monitoring stays open while state changes require the token.
    assert read.status_code == 200
    assert unauthorized_write.status_code == 401
    assert unauthorized_write.json()["error"]["code"] == "UNAUTHORIZED"
    assert authorized_write.status_code == 200


def test_wrong_token_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: token mode with a configured secret.
    monkeypatch.setenv("AUTH_MODE", "token")
    monkeypatch.setenv("API_TOKEN", "test-token")
    client = TestClient(create_app(InMemoryStore()))

    # When: a write presents the wrong bearer token.
    response = client.patch(
        "/api/v1/settings",
        json={"market_stale_ms": 4000},
        headers={"Authorization": "Bearer wrong-token"},
    )

    # Then: it is refused.
    assert response.status_code == 401


def test_unimplemented_auth_mode_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: rbac is documented for the trading rollout but not built yet.
    monkeypatch.setenv("AUTH_MODE", "rbac")
    client = TestClient(create_app(InMemoryStore()))

    # When: any request arrives.
    response = client.get("/api/v1/markets/latest", params={"symbol": "BTC/USDT"})

    # Then: the API refuses rather than silently behaving as if unauthenticated.
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "AUTH_MODE_UNSUPPORTED"


def test_high_risk_paths_get_the_strictest_bucket() -> None:
    # Given/When/Then: buckets follow API_SPEC.md §12.
    assert request_bucket(method="GET", path="/api/v1/markets/latest") == "read"
    assert request_bucket(method="PATCH", path="/api/v1/settings") == "write"
    assert request_bucket(method="POST", path="/internal/v1/executions/x/submit") == "high_risk"
    assert request_bucket(method="POST", path="/api/v1/withdrawals/prepare") == "high_risk"


def test_read_budget_exceeds_the_dashboards_own_polling_rate() -> None:
    # Given: the dashboard's WS invalidation (~120/min) plus panel polling (~40/min).
    settings = RateLimitSettings()

    # When/Then: the read budget must clear that, or the dashboard throttles itself.
    assert settings.read_per_minute >= 200


def test_rate_limiter_enforces_each_bucket_then_recovers() -> None:
    # Given: the documented write and high-risk limits.
    limiter = SlidingWindowRateLimiter(RateLimitSettings())

    # When: a client exhausts the high-risk bucket inside one window.
    allowed = [limiter.allow(bucket="high_risk", client="a", now=1.0) for _ in range(5)]
    blocked = limiter.allow(bucket="high_risk", client="a", now=1.0)
    other_bucket = limiter.allow(bucket="read", client="a", now=1.0)
    other_client = limiter.allow(bucket="high_risk", client="b", now=1.0)
    after_window = limiter.allow(bucket="high_risk", client="a", now=62.0)

    # Then: only that bucket and client are throttled, and the window slides.
    assert all(allowed)
    assert blocked is False
    assert other_bucket is True
    assert other_client is True
    assert after_window is True


def test_rate_limit_returns_the_documented_error_envelope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a deliberately tiny write budget.
    monkeypatch.setenv("RATE_LIMIT_WRITE_PER_MINUTE", "1")
    client = TestClient(create_app(InMemoryStore()))

    # When: two writes arrive in the same minute.
    first = client.patch("/api/v1/settings", json={"market_stale_ms": 4000})
    second = client.patch("/api/v1/settings", json={"market_stale_ms": 5000})

    # Then: the second is rejected with the documented code, not a bare 500.
    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "RATE_LIMITED"


def test_health_and_metrics_are_never_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: a budget of one request per minute for reads.
    monkeypatch.setenv("RATE_LIMIT_READ_PER_MINUTE", "1")
    client = TestClient(create_app(InMemoryStore()))

    # When: monitoring endpoints are polled repeatedly.
    statuses = [client.get("/api/v1/health").status_code for _ in range(3)]
    metrics = client.get("/metrics")

    # Then: liveness probes and scraping keep working, or monitoring would break itself.
    assert statuses == [200, 200, 200]
    assert metrics.status_code == 200


def test_rate_limiting_can_be_disabled_for_local_development(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: rate limiting turned off.
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    limiter = SlidingWindowRateLimiter(RateLimitSettings())

    # When/Then: the budget is ignored.
    assert all(limiter.allow(bucket="high_risk", client="a", now=1.0) for _ in range(50))


def test_opportunity_history_endpoint_is_empty_without_storage() -> None:
    # Given: fixture-only development with no database configured.
    client = TestClient(create_app(InMemoryStore()))

    # When: the history endpoint is queried.
    response = client.get(
        "/api/v1/opportunities/history",
        params={"symbol": "BTC/USDT", "hours": 24},
    )

    # Then: it answers with an empty series rather than failing the dashboard.
    assert response.status_code == 200
    assert response.json()["data"] == {"symbol": "BTC/USDT", "items": []}


def test_opportunity_history_rejects_an_out_of_range_window() -> None:
    # Given: the documented bounds of 1 hour to 1 year.
    client = TestClient(create_app(InMemoryStore()))

    # When/Then: anything outside them is a validation error, not a silent clamp.
    assert client.get("/api/v1/opportunities/history", params={"hours": 0}).status_code == 422
    assert (
        client.get("/api/v1/opportunities/history", params={"hours": 9000}).status_code == 422
    )
    assert (
        client.get("/api/v1/opportunities/history", params={"limit": 5000}).status_code == 422
    )
