from datetime import UTC, datetime, timedelta
from decimal import Decimal

from arbiscope.models import CollectionGap, PremiumHistoryPoint
from arbiscope.routes_core import _coverage

BUCKET = datetime(2026, 8, 1, 3, 0, tzinfo=UTC)


def _point(offset_minutes: int) -> PremiumHistoryPoint:
    return PremiumHistoryPoint(
        bucket=BUCKET + timedelta(minutes=offset_minutes),
        premium_pct=Decimal("0.08"),
        buy_exchange="binance",
        sell_exchange="upbit",
    )


def test_coverage_reports_a_partially_observed_window() -> None:
    """A collection outage and a quiet market look identical without this number.

    Real case: 2026-07-28 04:13 to 2026-07-31 02:55 had no collection at all, and every
    statistic computed over that window silently averaged only the minutes that survived.
    """
    # Given: a 24h window in which only 6 hours were actually collected.
    points = [_point(minute) for minute in range(360)]

    # When: coverage is reported alongside the series.
    coverage = _coverage(window_minutes=24 * 60, points=points, gaps=[])

    # Then: the shortfall is explicit rather than invisible.
    assert coverage.window_minutes == 1440
    assert coverage.observed_minutes == 360
    assert coverage.coverage_pct == Decimal("25.00")


def test_coverage_is_full_when_every_minute_is_present() -> None:
    # Given/When: a fully observed one-hour window.
    coverage = _coverage(window_minutes=60, points=[_point(m) for m in range(60)], gaps=[])

    # Then: no shortfall is reported.
    assert coverage.coverage_pct == Decimal("100.00")
    assert coverage.gaps == []


def test_coverage_carries_the_gaps_through() -> None:
    # Given: a known outage inside the window.
    gap = CollectionGap(
        started_at=BUCKET,
        ended_at=BUCKET + timedelta(minutes=90),
        minutes=90,
    )

    # When: coverage is built.
    coverage = _coverage(window_minutes=1440, points=[_point(0)], gaps=[gap])

    # Then: the outage is reported, not just the reduced count.
    assert coverage.gaps == [gap]
    assert coverage.gaps[0].minutes == 90


def test_coverage_of_an_empty_series_is_zero_not_an_error() -> None:
    # Given/When: nothing was collected at all.
    coverage = _coverage(window_minutes=1440, points=[], gaps=[])

    # Then: the endpoint still answers instead of dividing by a missing series.
    assert coverage.observed_minutes == 0
    assert coverage.coverage_pct == Decimal("0.00")
