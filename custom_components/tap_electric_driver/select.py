"""The period choice, with the charging sessions in that period as attributes."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components.select import SelectEntity
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from .entity import TapEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .api import Month, Session
    from .coordinator import TapConfigEntry, TapCoordinator

DAYS = {"last_7_days": 7, "last_30_days": 30, "last_90_days": 90}
THIS_MONTH = "this_month"
LAST_MONTH = "last_month"
DEFAULT_PERIOD = "last_30_days"


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001  # pylint: disable=unused-argument
    entry: TapConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the period choice."""
    async_add_entities([TapPeriodSelect(entry.runtime_data)])


def _month_key(year: int, month: int) -> str:
    return f"{year}-{month:02}"


def period_options(months: list[Month]) -> list[str]:
    """Return the fixed periods, then every month Tap knows, newest first."""
    keys = {_month_key(month.year, month.month) for month in months}
    return [*DAYS, THIS_MONTH, LAST_MONTH, *sorted(keys, reverse=True)]


def sessions_in_period(
    period: str, sessions: list[Session], months: list[Month], now: datetime
) -> list[Session]:
    """Return the finished sessions in a period, newest first."""
    if period in DAYS:
        since = now - timedelta(days=DAYS[period])
        found = [
            session
            for session in sessions
            if session.ended_at and session.ended_at >= since
        ]
    else:
        if period == THIS_MONTH:
            period = _month_key(now.year, now.month)
        elif period == LAST_MONTH:
            last_month = now.replace(day=1) - timedelta(days=1)
            period = _month_key(last_month.year, last_month.month)
        # Tap decides which month a session belongs to, so the list matches the month
        # sensors.
        found = [
            session
            for month in months
            if _month_key(month.year, month.month) == period
            for session in month.sessions
            if session.ended_at
        ]
    return sorted(found, key=lambda session: session.ended_at or now, reverse=True)


class TapPeriodSelect(TapEntity, SelectEntity, RestoreEntity):
    """Chooses which sessions are listed."""

    # The list can be too large for the recorder and the history is already in Tap.
    _unrecorded_attributes = frozenset({"sessions"})

    def __init__(self, coordinator: TapCoordinator) -> None:
        """Start with the default until the previous choice is restored."""
        super().__init__(coordinator, "period")
        self._period = DEFAULT_PERIOD

    async def async_added_to_hass(self) -> None:
        """Restore the previous choice."""
        await super().async_added_to_hass()
        if last_state := await self.async_get_last_state():
            self._period = last_state.state

    @property
    def options(self) -> list[str]:
        """Return the periods to choose from."""
        return period_options(self.coordinator.data.months)

    @property
    def current_option(self) -> str:
        """Return the chosen period, or the default when Tap dropped that month."""
        return self._period if self._period in self.options else DEFAULT_PERIOD

    async def async_select_option(self, option: str) -> None:
        """Choose another period."""
        self._period = option
        self.async_write_ha_state()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the sessions and totals, with costs in the main currency only."""
        data = self.coordinator.data
        sessions = sessions_in_period(
            self.current_option, data.sessions, data.months, dt_util.now()
        )
        return {
            "currency": data.currency,
            "session_count": len(sessions),
            "total_energy": round(
                sum(session.energy_kwh or 0 for session in sessions), 3
            ),
            "total_cost": round(
                sum(
                    session.cost or 0
                    for session in sessions
                    if session.currency == data.currency
                ),
                2,
            ),
            "sessions": [
                {
                    "start": session.started_at.isoformat()
                    if session.started_at
                    else None,
                    "end": session.ended_at.isoformat() if session.ended_at else None,
                    "energy": session.energy_kwh,
                    "cost": session.cost,
                    "currency": session.currency,
                    "location": session.location,
                    "operator": session.operator,
                }
                for session in sessions
            ],
        }
