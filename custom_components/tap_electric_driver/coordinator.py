"""Fetches the charging history and keeps the running totals."""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, TypedDict

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    Insights,
    Month,
    Session,
    TapClient,
    TapError,
    TapLoginError,
    TapUnauthorizedError,
)
from .const import (
    CHARGING_UPDATE_INTERVAL,
    CONF_APP_KEY,
    CONF_REFRESH_TOKEN,
    DOMAIN,
    STORAGE_VERSION,
    UPDATE_INTERVAL,
)
from .power import PowerEstimator

if TYPE_CHECKING:
    from datetime import datetime

_LOGGER = logging.getLogger(__name__)

type TapConfigEntry = ConfigEntry[TapCoordinator]


class StoredSession(TypedDict):
    """What the totals need to know about a session."""

    kwh: float
    cost: float | None
    currency: str


type SessionStore = Store[dict[str, StoredSession]]


@dataclass(frozen=True, slots=True)
class TapData:
    """The values behind the sensors."""

    currency: str
    last_session: Session | None
    current_session: Session | None
    month_start: datetime
    month_energy: float
    month_cost: float
    month_sessions: int
    total_energy: float
    total_cost: float
    sessions: list[Session]
    months: list[Month]
    current_power: float | None = None


def session_store(hass: HomeAssistant, entry: ConfigEntry) -> SessionStore:
    """Return the storage with every session seen so far."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")


class TapCoordinator(DataUpdateCoordinator[TapData]):
    """Polls Tap."""

    config_entry: TapConfigEntry

    def __init__(self, hass: HomeAssistant, entry: TapConfigEntry) -> None:
        """Set up the client with the stored login."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self._client = TapClient(
            async_get_clientsession(hass),
            entry.data[CONF_APP_KEY],
            entry.data[CONF_REFRESH_TOKEN],
            self._save_refresh_token,
        )
        # Tap only returns about 13 months. Without our own list the totals would drop
        # every month.
        self._store = session_store(hass, entry)
        self._seen: dict[str, StoredSession] = {}
        self._power = PowerEstimator()

    async def _async_setup(self) -> None:
        self._seen = await self._store.async_load() or {}

    async def _async_update_data(self) -> TapData:
        try:
            insights = await self._client.get_insights()
        except (TapLoginError, TapUnauthorizedError) as err:
            raise ConfigEntryAuthFailed("Tap rejected the login") from err
        except TapError as err:
            raise UpdateFailed(str(err)) from err
        await self._async_remember(insights.sessions)
        now = dt_util.now()
        data = build_data(insights, self._seen, self.hass.config.currency, now)
        self.update_interval = (
            CHARGING_UPDATE_INTERVAL if data.current_session else UPDATE_INTERVAL
        )
        return replace(
            data, current_power=self._power.update(data.current_session, now)
        )

    async def _async_remember(self, sessions: list[Session]) -> None:
        seen = dict(self._seen)
        for session in sessions:
            if session.ended_at is not None and session.energy_kwh is not None:
                seen[session.session_id] = StoredSession(
                    kwh=session.energy_kwh, cost=session.cost, currency=session.currency
                )
        if seen != self._seen:
            await self._store.async_save(seen)
            self._seen = seen

    @callback
    def _save_refresh_token(self, refresh_token: str) -> None:
        self.hass.config_entries.async_update_entry(
            self.config_entry,
            data={**self.config_entry.data, CONF_REFRESH_TOKEN: refresh_token},
        )


def find_current_session(sessions: list[Session]) -> Session | None:
    """Return the running session, or the newest one when there are several."""
    return max(
        (
            session
            for session in sessions
            if session.started_at is not None and session.ended_at is None
        ),
        key=lambda session: session.started_at,  # type: ignore[arg-type, return-value]
        default=None,
    )


def build_data(
    insights: Insights,
    seen: dict[str, StoredSession],
    home_currency: str,
    now: datetime,
) -> TapData:
    """Calculate the sensor values.

    Costs in other currencies than the main one are left out.
    """
    last_session = max(
        (session for session in insights.sessions if session.ended_at is not None),
        key=lambda session: session.ended_at,  # type: ignore[arg-type, return-value]
        default=None,
    )
    currencies = {stored["currency"] for stored in seen.values()}
    currency = home_currency
    if home_currency not in currencies and last_session is not None:
        currency = last_session.currency

    # A month without sessions isn't in the response, and then these sums are 0.
    this_month = [
        month
        for month in insights.months
        if (month.year, month.month) == (now.year, now.month)
    ]
    return TapData(
        currency=currency,
        last_session=last_session,
        current_session=find_current_session(insights.sessions),
        month_start=now.replace(day=1, hour=0, minute=0, second=0, microsecond=0),
        month_energy=sum(month.energy_kwh for month in this_month),
        month_cost=sum(
            month.cost for month in this_month if month.currency == currency
        ),
        month_sessions=sum(month.session_count for month in this_month),
        total_energy=sum(stored["kwh"] for stored in seen.values()),
        total_cost=sum(
            stored["cost"]
            for stored in seen.values()
            if stored["cost"] is not None and stored["currency"] == currency
        ),
        sessions=insights.sessions,
        months=insights.months,
    )
