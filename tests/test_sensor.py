"""Tests for the sensors, the totals and error handling after login."""

# pylint: disable=missing-docstring,unused-argument,redefined-outer-name
# pylint: disable=too-many-arguments

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.config_entries import ConfigEntryState
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.tap_electric_driver.api import REFRESH_URL

from .conftest import (
    DECEMBER,
    INSIGHTS_URL,
    NOVEMBER,
    make_insights,
    make_month,
    make_session,
)

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant_custom_component.test_util.aiohttp import (
        AiohttpClientMocker,
    )

pytestmark = pytest.mark.freeze_time("2026-12-15T12:00:00+00:00")


@pytest.fixture(autouse=True)
async def _amsterdam(hass: HomeAssistant) -> None:
    hass.config.currency = "EUR"
    await hass.config.async_set_time_zone("Europe/Amsterdam")


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _poll(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mocker: AiohttpClientMocker,
    body: Any = None,
    status: int = 200,
    minutes: int = 16,
) -> None:
    """Replace Tap's answer and wait for the next poll."""
    mocker.clear_requests()
    mocker.post(
        REFRESH_URL,
        json={"id_token": "id", "refresh_token": "refresh-1", "expires_in": "3600"},
    )
    mocker.get(INSIGHTS_URL, json=body, status=status)
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


def _state(hass: HomeAssistant, key: str) -> str:
    state = hass.states.get(f"sensor.tap_electric_{key}")
    assert state is not None, key
    return state.state


@pytest.mark.usefixtures("mock_refresh")
async def test_values(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(INSIGHTS_URL, json=make_insights(DECEMBER, NOVEMBER))
    await _setup(hass, entry)

    assert {
        key: _state(hass, key)
        for key in (
            "last_session_energy",
            "last_session_cost",
            "last_session_price",
            "last_session_duration",
            "last_session_end",
            "last_session_location",
            "last_session_operator",
            "energy_this_month",
            "cost_this_month",
            "sessions_this_month",
            "average_price_this_month",
            "total_energy",
            "total_cost",
        )
    } == {
        "last_session_energy": "10.0",
        "last_session_cost": "4.5",
        "last_session_price": "0.45",
        "last_session_duration": "2.5",
        "last_session_end": "2026-12-10T10:30:00+00:00",
        "last_session_location": "Example Street 1, Utrecht",
        "last_session_operator": "Example Operator",
        "energy_this_month": "30.0",
        "cost_this_month": "12.5",
        "sessions_this_month": "2",
        "average_price_this_month": "0.4167",
        "total_energy": "60.0",
        "total_cost": "20.5",
    }
    month = hass.states.get("sensor.tap_electric_energy_this_month")
    assert month is not None
    assert month.attributes["last_reset"] == "2026-12-01T00:00:00+01:00"
    price = hass.states.get("sensor.tap_electric_last_session_price")
    assert price is not None
    assert price.attributes["unit_of_measurement"] == "EUR/kWh"

    headers = aioclient_mock.mock_calls[-1][3]
    assert headers["Authorization"] == "Bearer id"
    assert headers["X-Api-Key"] == "key"
    assert "X-Profile-Id" not in headers


@pytest.mark.usefixtures("mock_refresh")
async def test_totals_keep_sessions_that_tap_drops(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    aioclient_mock.get(INSIGHTS_URL, json=make_insights(DECEMBER, NOVEMBER))
    await _setup(hass, entry)

    await _poll(hass, freezer, aioclient_mock, make_insights(DECEMBER))
    assert _state(hass, "total_energy") == "60.0"

    # Also after a restart, when only the storage still knows the November session.
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _state(hass, "total_energy") == "60.0"
    assert _state(hass, "total_cost") == "20.5"


@pytest.mark.usefixtures("mock_refresh")
async def test_unfinished_session_counts_once_it_ends(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    done = make_session("cs_1", "2026-12-05T10:00:00Z")
    running = make_session("cs_2", None, kwh=4.0, final_cost_incl_vat_ct=None)
    start = "2026-12-01T00:00:00"
    aioclient_mock.get(
        INSIGHTS_URL, json=make_insights(make_month(start, [running, done]))
    )
    await _setup(hass, entry)
    assert _state(hass, "total_energy") == "20.0"
    assert _state(hass, "last_session_energy") == "20.0"

    # Ended, but the price isn't final yet.
    ended = make_session(
        "cs_2", "2026-12-15T12:05:00Z", kwh=7.0, final_cost_incl_vat_ct=None
    )
    await _poll(
        hass, freezer, aioclient_mock, make_insights(make_month(start, [ended, done]))
    )
    assert _state(hass, "total_energy") == "27.0"
    assert _state(hass, "total_cost") == "8.0"
    assert _state(hass, "last_session_cost") == "unknown"

    ended["final_cost_incl_vat_ct"] = 300
    await _poll(
        hass, freezer, aioclient_mock, make_insights(make_month(start, [ended, done]))
    )
    assert _state(hass, "total_energy") == "27.0"
    assert _state(hass, "total_cost") == "11.0"


def _running(kwh: float, end: str | None = None) -> dict[str, Any]:
    """Return an answer with a running session next to a finished one."""
    session = make_session(
        "cs_2",
        end,
        start_date_time="2026-12-15T11:30:00Z",
        kwh=kwh,
        current_cost_incl_vat_ct=round(kwh * 40),
        final_cost_incl_vat_ct=None,
    )
    done = make_session("cs_1", "2026-12-05T10:00:00Z")
    return make_insights(make_month("2026-12-01T00:00:00", [session, done]))


@pytest.mark.usefixtures("mock_refresh")
async def test_current_session(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    keys = ("energy", "cost", "power", "start", "location")
    aioclient_mock.get(INSIGHTS_URL, json=_running(4.0))
    await _setup(hass, entry)
    assert [_state(hass, f"current_session_{key}") for key in keys] == [
        "4.0",
        "1.6",
        "unknown",
        "2026-12-15T11:30:00+00:00",
        "Example Street 1, Utrecht",
    ]

    # The next poll comes sooner than without a running session.
    await _poll(hass, freezer, aioclient_mock, _running(4.5), minutes=4)
    assert _state(hass, "current_session_energy") == "4.5"
    assert _state(hass, "current_session_cost") == "1.8"
    assert float(_state(hass, "current_session_power")) == pytest.approx(7.5, rel=0.01)

    ended = _running(5.0, end="2026-12-15T12:07:00Z")
    await _poll(hass, freezer, aioclient_mock, ended, minutes=4)
    assert {_state(hass, f"current_session_{key}") for key in keys} == {"unknown"}
    assert _state(hass, "last_session_energy") == "5.0"

    # Back to the normal pace.
    await _poll(hass, freezer, aioclient_mock, _running(1.0), minutes=4)
    assert _state(hass, "current_session_energy") == "unknown"
    await _poll(hass, freezer, aioclient_mock, _running(1.0), minutes=12)
    assert _state(hass, "current_session_energy") == "1.0"


@pytest.mark.usefixtures("mock_refresh")
async def test_other_currency_is_not_added_to_the_cost(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    body = make_insights(DECEMBER)
    swiss = make_session("cs_9", "2026-12-01T10:00:00Z", currency="CHF", kwh=5.0)
    body["summaries"]["CHF"] = [make_month("2026-12-01T00:00:00", [swiss])]
    aioclient_mock.get(INSIGHTS_URL, json=body)
    await _setup(hass, entry)
    assert _state(hass, "total_energy") == "35.0"
    assert _state(hass, "total_cost") == "12.5"


@pytest.mark.usefixtures("mock_refresh")
async def test_no_sessions_this_month(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(INSIGHTS_URL, json=make_insights(NOVEMBER))
    await _setup(hass, entry)
    assert float(_state(hass, "energy_this_month")) == 0
    assert _state(hass, "average_price_this_month") == "unknown"


@pytest.mark.usefixtures("mock_refresh")
async def test_new_account_without_sessions(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(INSIGHTS_URL, json={"summaries": {}})
    await _setup(hass, entry)
    assert _state(hass, "last_session_energy") == "unknown"
    assert float(_state(hass, "total_energy")) == 0


@pytest.mark.usefixtures("mock_refresh")
@pytest.mark.parametrize(
    ("status", "body"), [(500, None), (200, {"unexpected": True}), (200, [])]
)
async def test_tap_failure_recovers(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    status: int,
    body: Any,
) -> None:
    aioclient_mock.get(INSIGHTS_URL, json=make_insights(DECEMBER))
    await _setup(hass, entry)
    await _poll(hass, freezer, aioclient_mock, body, status)
    assert _state(hass, "total_energy") == "unavailable"
    await _poll(hass, freezer, aioclient_mock, make_insights(DECEMBER))
    assert _state(hass, "total_energy") == "30.0"


@pytest.mark.usefixtures("mock_refresh")
async def test_rejected_request_asks_for_login(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(INSIGHTS_URL, status=401)
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert [
        flow["context"]["source"] for flow in hass.config_entries.flow.async_progress()
    ] == ["reauth"]


async def test_revoked_refresh_token_asks_for_login(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(
        REFRESH_URL, status=400, json={"error": {"message": "TOKEN_EXPIRED"}}
    )
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert len(hass.config_entries.flow.async_progress()) == 1


async def test_new_refresh_token_is_stored(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(
        REFRESH_URL,
        json={"id_token": "id", "refresh_token": "refresh-2", "expires_in": "3600"},
    )
    aioclient_mock.get(INSIGHTS_URL, json=make_insights(DECEMBER))
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.data["refresh_token"] == "refresh-2"


@pytest.mark.usefixtures("mock_refresh")
async def test_removing_the_account_deletes_the_sessions(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    hass_storage: dict[str, Any],
) -> None:
    aioclient_mock.get(INSIGHTS_URL, json=make_insights(DECEMBER))
    await _setup(hass, entry)
    key = f"tap_electric_driver.{entry.entry_id}"
    assert set(hass_storage[key]["data"]) == {"cs_1", "cs_2"}
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert key not in hass_storage
