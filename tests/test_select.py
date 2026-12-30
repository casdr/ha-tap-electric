"""Tests for the period choice and its list of sessions."""

# pylint: disable=missing-docstring,unused-argument,redefined-outer-name
# pylint: disable=too-many-arguments

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.core import HomeAssistant, State
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    mock_restore_cache,
)

from .conftest import (
    DECEMBER,
    INSIGHTS_URL,
    NOVEMBER,
    make_insights,
    make_month,
    make_session,
)

if TYPE_CHECKING:
    from pytest_homeassistant_custom_component.test_util.aiohttp import (
        AiohttpClientMocker,
    )

pytestmark = [
    pytest.mark.freeze_time("2026-12-15T12:00:00+00:00"),
    pytest.mark.usefixtures("mock_refresh"),
]

PERIOD = "select.tap_electric_period"


async def _setup(
    hass: HomeAssistant, entry: MockConfigEntry, mocker: AiohttpClientMocker, body: Any
) -> None:
    hass.config.currency = "EUR"
    await hass.config.async_set_time_zone("Europe/Amsterdam")
    mocker.get(INSIGHTS_URL, json=body)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _choose(hass: HomeAssistant, option: str) -> State:
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": PERIOD, "option": option},
        blocking=True,
    )
    return _period(hass)


def _period(hass: HomeAssistant) -> State:
    state = hass.states.get(PERIOD)
    assert state is not None
    return state


def _ends(state: State) -> list[str]:
    return [session["end"][:10] for session in state.attributes["sessions"]]


async def test_periods(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    await _setup(hass, entry, aioclient_mock, make_insights(DECEMBER, NOVEMBER))

    state = _period(hass)
    assert state.state == "last_30_days"
    assert state.attributes["options"] == [
        "last_7_days",
        "last_30_days",
        "last_90_days",
        "this_month",
        "last_month",
        "2026-12",
        "2026-11",
    ]
    assert _ends(state) == ["2026-12-10", "2026-12-05"]
    assert state.attributes["session_count"] == 2
    assert state.attributes["total_energy"] == 30.0
    assert state.attributes["total_cost"] == 12.5
    assert state.attributes["sessions"][0] == {
        "start": "2026-12-10T08:00:00+00:00",
        "end": "2026-12-10T10:30:00+00:00",
        "energy": 10.0,
        "cost": 4.5,
        "currency": "EUR",
        "location": "Example Street 1, Utrecht",
        "operator": "Example Operator",
    }

    december = ["2026-12-10", "2026-12-05"]
    assert _ends(await _choose(hass, "last_7_days")) == ["2026-12-10"]
    assert _ends(await _choose(hass, "last_90_days")) == [*december, "2026-11-05"]
    assert _ends(await _choose(hass, "this_month")) == december
    assert _ends(await _choose(hass, "last_month")) == ["2026-11-05"]
    assert _ends(await _choose(hass, "2026-12")) == december
    assert _ends(await _choose(hass, "2026-11")) == ["2026-11-05"]


@pytest.mark.freeze_time("2027-01-31T12:00:00+00:00")
async def test_last_month_in_january(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    await _setup(hass, entry, aioclient_mock, make_insights(DECEMBER, NOVEMBER))
    assert _ends(await _choose(hass, "last_month")) == ["2026-12-10", "2026-12-05"]
    assert _ends(await _choose(hass, "this_month")) == []


async def test_running_session_and_other_currency(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    start = "2026-12-01T00:00:00"
    running = make_session("cs_3", None, final_cost_incl_vat_ct=None)
    unpriced = make_session("cs_4", "2026-12-14T10:00:00Z", final_cost_incl_vat_ct=None)
    body = make_insights(make_month(start, [running, unpriced, *DECEMBER["sessions"]]))
    swiss = make_session("cs_9", "2026-12-13T10:00:00Z", currency="CHF", kwh=5.0)
    body["summaries"]["CHF"] = [make_month(start, [swiss])]
    await _setup(hass, entry, aioclient_mock, body)
    for period in ("last_30_days", "2026-12"):
        state = await _choose(hass, period)
        assert _ends(state) == ["2026-12-14", "2026-12-13", "2026-12-10", "2026-12-05"]
        assert state.attributes["total_energy"] == 55.0
        assert state.attributes["total_cost"] == 12.5


@pytest.mark.parametrize(
    ("previous", "expected"), [("2026-11", "2026-11"), ("2025-10", "last_30_days")]
)
async def test_choice_after_restart(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    previous: str,
    expected: str,
) -> None:
    mock_restore_cache(hass, [State(PERIOD, previous)])
    await _setup(hass, entry, aioclient_mock, make_insights(DECEMBER, NOVEMBER))
    assert _period(hass).state == expected


async def test_account_without_sessions(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    await _setup(hass, entry, aioclient_mock, {"summaries": {}})
    state = _period(hass)
    assert state.attributes["sessions"] == []
    assert state.attributes["total_cost"] == 0
