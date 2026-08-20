from arbiscope.public_market_collector import (
    PUBLIC_MARKET_ENDPOINTS,
    endpoints_not_streamed,
    rest_fallback_endpoint,
)
from arbiscope.public_market_websocket import PUBLIC_WEBSOCKET_ENDPOINTS

STREAMED = {endpoint.code for endpoint in PUBLIC_WEBSOCKET_ENDPOINTS}

# Markets that exist only over REST. The FX endpoint is the dangerous one: every KRW price is
# converted through USDT/KRW, so losing it makes every Korean venue report MISSING_FX_RATE.
FX_TICKER = "https://api.upbit.com/v1/ticker?markets=KRW-USDT"


def test_streaming_does_not_cover_every_market() -> None:
    """The premise of the defect: the WebSocket path is a subset, not a replacement."""
    assert {endpoint.code for endpoint in PUBLIC_MARKET_ENDPOINTS} > STREAMED


def test_rest_still_covers_the_venues_no_websocket_streams() -> None:
    # Given/When: the WebSocket collectors are running for every venue they support.
    remaining = endpoints_not_streamed(STREAMED)
    codes = {endpoint.code for endpoint in remaining}

    # Then: the three KRW venues are still collected over REST rather than silently dropped.
    assert {"bithumb", "coinone", "korbit"} <= codes


def test_rest_still_covers_the_fx_market_of_a_streamed_venue() -> None:
    """Upbit streams BTC/KRW but not USDT/KRW, so filtering by venue code would lose the rate.

    This is the regression that made every KRW pair report MISSING_FX_RATE.
    """
    # Given/When: Upbit is streamed.
    assert "upbit" in STREAMED
    remaining = endpoints_not_streamed(STREAMED)

    # Then: its BTC market is left to the stream, but its FX market is still fetched.
    upbit = [endpoint for endpoint in remaining if endpoint.code == "upbit"]
    assert len(upbit) == 1
    assert upbit[0].ticker_url == FX_TICKER


def test_no_endpoint_is_collected_twice() -> None:
    # Given/When: both collectors run side by side.
    remaining = endpoints_not_streamed(STREAMED)

    # Then: nothing the WebSocket streams is also polled, so the two never fight over a venue.
    streamed_endpoints = {rest_fallback_endpoint(code) for code in STREAMED}
    assert streamed_endpoints.isdisjoint(remaining)
    assert len(remaining) + len(streamed_endpoints) == len(PUBLIC_MARKET_ENDPOINTS)


def test_without_streaming_rest_covers_everything() -> None:
    # Given/When: the WebSocket path is disabled.
    remaining = endpoints_not_streamed(set())

    # Then: REST collects the full set, exactly as before.
    assert remaining == PUBLIC_MARKET_ENDPOINTS
