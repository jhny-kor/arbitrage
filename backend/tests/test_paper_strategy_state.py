from dataclasses import replace
from decimal import Decimal

import pytest

from arbiscope.funding import FundingSettingsPatchInput
from arbiscope.inventory import InventoryMode, InventorySettingsPatchInput
from arbiscope.store import InMemoryStore


def test_paper_strategy_state_restores_safe_settings_and_balances() -> None:
    # Given: a PAPER strategy has conservative persisted settings and virtual balances.
    source = InMemoryStore()
    funding = source.patch_funding_settings(
        FundingSettingsPatchInput(enabled=False, max_leverage=Decimal(3)),
    )
    inventory = source.patch_inventory_settings(
        InventorySettingsPatchInput(max_order_amount=Decimal(750)),
    )
    state = source.paper_strategy_state()
    restored = InMemoryStore()

    # When: the state is restored after an API restart.
    restored.replace_persisted_paper_strategy_state(state)

    # Then: PAPER-only settings and virtual balances survive without live authority.
    assert restored.funding(symbol="BTC/USDT").settings == funding
    assert restored.inventory_settings() == inventory
    assert restored.inventory().mode == InventoryMode.PAPER
    assert restored.inventory().trading_enabled is False


def test_paper_strategy_state_rejects_live_mode_during_restore() -> None:
    # Given: persisted state is maliciously altered to request LIVE inventory mode.
    store = InMemoryStore()
    state = store.paper_strategy_state()
    live_state = replace(
        state,
        inventory_settings=state.inventory_settings.model_copy(
            update={"mode": InventoryMode.LIVE},
        ),
    )

    # When: startup attempts to restore the altered state.
    with pytest.raises(ValueError, match="PAPER-only"):
        store.replace_persisted_paper_strategy_state(live_state)

    # Then: the in-memory strategy remains at the original PAPER default.
    assert store.inventory_settings().mode == InventoryMode.PAPER
