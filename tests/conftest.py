"""Shared fixtures. All sessions here are made up."""

# pylint: disable=unused-argument,redefined-outer-name

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tap_electric_driver.api import API_BASE_URL, REFRESH_URL
from custom_components.tap_electric_driver.const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant_custom_component.test_util.aiohttp import (
        AiohttpClientMocker,
    )

INSIGHTS_URL = f"{API_BASE_URL}/insights"


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from this repository."""


def make_session(session_id: str, end: str | None, **changes: Any) -> dict[str, Any]:
    """Return a session as Tap sends it."""
    return {
        "id": session_id,
        "start_date_time": "2026-12-10T08:00:00Z",
        "end_date_time": end,
        "kwh": 20.0,
        "current_cost_incl_vat_ct": 800,
        "final_cost_incl_vat_ct": 800,
        "currency": "EUR",
        "operator": "Example Operator",
        "address": "Example Street 1",
        "city": "Utrecht",
        "outlet_id": "ou_1",
        "cost_per_kwh": 4000.0,
        "savings_vs_avg_msp": None,
        **changes,
    }


def make_month(start: str, sessions: list[dict[str, Any]]) -> dict[str, Any]:
    """Return a month as Tap sends it, with totals that match the sessions."""
    return {
        "interval_start": start,
        "total_sessions": len(sessions),
        "total_kwh": sum(session["kwh"] or 0 for session in sessions),
        "total_cost_ct": sum(
            session["final_cost_incl_vat_ct"] or 0 for session in sessions
        ),
        "sessions": sessions,
    }


def make_insights(*months: dict[str, Any]) -> dict[str, Any]:
    """Return an /insights response in euros."""
    return {"aggregation_type": "MONTH", "summaries": {"EUR": list(months)}}


DECEMBER = make_month(
    "2026-12-01T00:00:00",
    [
        make_session(
            "cs_2", "2026-12-10T10:30:00Z", kwh=10.0, final_cost_incl_vat_ct=450
        ),
        make_session("cs_1", "2026-12-05T10:00:00Z"),
    ],
)
NOVEMBER = make_month(
    "2026-11-01T00:00:00", [make_session("cs_0", "2026-11-05T10:00:00Z", kwh=30.0)]
)


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return a logged-in account."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="driver@example.com",
        unique_id="user-1",
        data={
            "email": "driver@example.com",
            "app_key": "key",
            "refresh_token": "refresh-1",
        },
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
def mock_refresh(aioclient_mock: AiohttpClientMocker) -> None:
    """Let the token refresh succeed."""
    aioclient_mock.post(
        REFRESH_URL,
        json={"id_token": "id", "refresh_token": "refresh-1", "expires_in": "3600"},
    )
