"""Base entity for the Tap Electric integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TapCoordinator


class TapEntity(CoordinatorEntity[TapCoordinator]):
    """An entity that belongs to a Tap account."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: TapCoordinator, key: str) -> None:
        """Link the entity to the account."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(entry.unique_id))},
            name="Tap Electric",
            manufacturer="Tap Electric",
            entry_type=DeviceEntryType.SERVICE,
        )
