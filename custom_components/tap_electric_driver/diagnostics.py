"""Diagnostics, without the login and the places where the user charged."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .coordinator import TapConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,  # noqa: ARG001  # pylint: disable=unused-argument
    entry: TapConfigEntry,
) -> dict[str, Any]:
    """Return counts only: every field of the entry and the sessions is personal."""
    coordinator = entry.runtime_data
    data = coordinator.data
    return {
        "last_update_success": coordinator.last_update_success,
        "update_interval": str(coordinator.update_interval),
        "currency": data.currency,
        "months": len(data.months),
        "sessions": len(data.sessions),
        "sessions_without_end": sum(s.ended_at is None for s in data.sessions),
        "sessions_without_energy": sum(s.energy_kwh is None for s in data.sessions),
        "sessions_without_cost": sum(s.cost is None for s in data.sessions),
    }
