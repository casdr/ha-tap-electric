"""Tests for the diagnostics."""

# pylint: disable=missing-docstring,unused-argument,redefined-outer-name
# pylint: disable=too-many-arguments

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from custom_components.tap_electric_driver.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import DECEMBER, INSIGHTS_URL, NOVEMBER, make_insights

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from pytest_homeassistant_custom_component.test_util.aiohttp import (
        AiohttpClientMocker,
    )


@pytest.mark.usefixtures("mock_refresh")
async def test_diagnostics_hold_nothing_personal(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(INSIGHTS_URL, json=make_insights(DECEMBER, NOVEMBER))
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["sessions"] == 3
    assert diagnostics["last_update_success"] is True
    text = json.dumps(diagnostics)
    for personal in (*entry.data.values(), "Example Street 1", "Utrecht", "cs_1"):
        assert personal not in text
