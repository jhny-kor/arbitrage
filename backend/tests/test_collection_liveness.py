from datetime import UTC, datetime, timedelta

import pytest

from arbiscope.models import utc_now
from arbiscope.observability import ReadinessStatus, health_payload, readiness_status_code
from arbiscope.store import InMemoryStore


@pytest.fixture
def collecting(monkeypatch: pytest.MonkeyPatch) -> None:
    """A deployment where a collector is configured, so collection age is meaningful."""
    monkeypatch.setenv("PUBLIC_MARKET_DATA_ENABLED", "true")
    monkeypatch.setenv("MIN_HEALTHY_COLLECTORS", "1")


def test_health_reports_how_long_ago_collection_landed() -> None:
    # Given: a store whose last cycle landed two minutes ago.
    store = InMemoryStore(base_time=utc_now() - timedelta(minutes=2))

    # When/Then: the age is reported rather than left to be inferred from venue status.
    payload = health_payload(app_store=store, check_dependencies=False)
    assert payload.collection_age_seconds == pytest.approx(120, abs=5)


@pytest.mark.usefixtures("collecting")
def test_a_stalled_pipeline_is_degraded_even_while_every_venue_reads_healthy() -> None:
    """The 2026-08-12 failure, pinned.

    A driver error killed the collector task while uvicorn kept serving. Venue status is the
    outcome of the last attempt, so it stayed HEALTHY and the API answered 200 for 25 minutes
    with nothing being written. Only the age of the last cycle moves in that situation.
    """
    # Given: venues that last reported success, but no cycle for half an hour.
    store = InMemoryStore(base_time=utc_now() - timedelta(minutes=30))
    active, _, _ = store.health()
    assert active >= 1, "venues still read healthy — that is the whole point"

    # When: readiness is evaluated.
    payload = health_payload(app_store=store, check_dependencies=False)

    # Then: the endpoint refuses to call itself healthy, and says so with a 503.
    assert payload.status == ReadinessStatus.DEGRADED.value
    assert readiness_status_code(payload) == 503


@pytest.mark.usefixtures("collecting")
def test_fresh_collection_is_healthy() -> None:
    # Given/When: a cycle that landed just now.
    payload = health_payload(app_store=InMemoryStore(), check_dependencies=False)

    # Then: nothing is flagged.
    assert payload.status == ReadinessStatus.OK.value
    assert readiness_status_code(payload) == 200


def test_age_is_ignored_when_no_collector_is_configured() -> None:
    """Fixture-only development has no collector, so the seed time never advances."""
    # Given: an old seeded store and no collector enabled.
    store = InMemoryStore(base_time=datetime(2026, 6, 13, 3, 0, tzinfo=UTC))

    # When/Then: staleness is not treated as an outage that cannot happen.
    payload = health_payload(app_store=store, check_dependencies=False)
    assert payload.status == ReadinessStatus.OK.value
