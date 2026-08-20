import pytest

from arbiscope.public_market_collector import PublicMarketCollectorSettings


def test_collector_settings_enable_configured_public_refresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: public market refresh is explicitly enabled through the runtime environment.
    monkeypatch.setenv("PUBLIC_MARKET_DATA_ENABLED", "true")
    monkeypatch.setenv("MARKET_REFRESH_INTERVAL_SECONDS", "2.5")

    # When: the collector settings are loaded at API startup.
    settings = PublicMarketCollectorSettings()

    # Then: only the public polling loop is enabled at the requested interval.
    assert settings.enabled is True
    assert settings.refresh_interval_seconds == 2.5
