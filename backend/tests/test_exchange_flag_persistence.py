from arbiscope.models import ExchangeStatus
from arbiscope.store import InMemoryStore

# Venues that ship disabled by design (staged rollout, PROJECT_PRD.md §14).
STAGED = ("bithumb", "coinone", "korbit")


def _flags(store: InMemoryStore, code: str) -> tuple[bool, bool]:
    exchange = next(item for item in store.exchanges() if item.code == code)
    return (exchange.enabled, exchange.market_data_enabled)


def _collecting(store: InMemoryStore) -> set[str]:
    """The venues that actually feed the comparison, same rule as ExchangeStore."""
    return {
        item.code
        for item in store.exchanges()
        if item.enabled and item.market_data_enabled
    }


def test_restart_without_restore_loses_every_venue_the_operator_enabled() -> None:
    """The defect this guards against, stated as the baseline.

    A fresh store always ships the staged venues disabled, so if nothing reapplies the
    operator's decision a restart silently collects from four venues instead of seven.
    """
    # Given/When: a fresh process starts.
    store = InMemoryStore()

    # Then: the staged venues are off and are not in the collection set.
    for code in STAGED:
        assert _flags(store, code) == (False, False)
    assert _collecting(store).isdisjoint(STAGED)


def test_persisted_flags_are_reapplied_on_startup() -> None:
    # Given: an operator had enabled the three KRW venues before the last restart.
    store = InMemoryStore()
    saved: dict[str, tuple[bool, bool]] = dict.fromkeys(STAGED, (True, True))

    # When: the process restarts and rehydrates.
    store.replace_persisted_exchange_flags(saved)

    # Then: they are enabled again and rejoin collection without manual intervention.
    for code in STAGED:
        assert _flags(store, code) == (True, True)
    assert set(STAGED) <= _collecting(store)


def test_a_restored_venue_is_disconnected_until_it_is_actually_collected() -> None:
    """Restoring a flag must not fake health for a venue nothing has fetched from yet."""
    # Given/When: a staged venue is restored as enabled.
    store = InMemoryStore()
    store.replace_persisted_exchange_flags({"bithumb": (True, True)})

    # Then: it reports DISCONNECTED, and the collector promotes it on its first success.
    bithumb = next(item for item in store.exchanges() if item.code == "bithumb")
    assert bithumb.status == ExchangeStatus.DISCONNECTED


def test_a_persisted_disable_survives_the_restart_too() -> None:
    # Given: an operator had turned a default-on venue off.
    store = InMemoryStore()
    assert _flags(store, "upbit") == (True, True)

    # When: that decision is rehydrated.
    store.replace_persisted_exchange_flags({"upbit": (False, False)})

    # Then: it stays off rather than reverting to the shipped default.
    assert _flags(store, "upbit") == (False, False)
    assert "upbit" not in _collecting(store)


def test_venues_absent_from_storage_keep_their_shipped_defaults() -> None:
    # Given/When: storage only knows about one venue.
    store = InMemoryStore()
    store.replace_persisted_exchange_flags({"bithumb": (True, True)})

    # Then: the others are untouched rather than being reset by an incomplete map.
    assert _flags(store, "upbit") == (True, True)
    assert _flags(store, "coinone") == (False, False)
