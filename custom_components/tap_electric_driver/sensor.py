"""Sensors for the Tap Electric integration."""

# pylint: disable=unexpected-keyword-arg

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfEnergy, UnitOfPower, UnitOfTime

from .entity import TapEntity

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
    from homeassistant.helpers.typing import StateType

    from .api import Session
    from .coordinator import TapConfigEntry, TapCoordinator, TapData

CURRENCY = "{currency}"
CURRENCY_PER_KWH = f"{CURRENCY}/{UnitOfEnergy.KILO_WATT_HOUR}"


@dataclass(frozen=True, kw_only=True)
class TapSensorDescription(SensorEntityDescription):
    """Describes a Tap sensor.

    "{currency}" in the unit is filled in with the real currency.
    """

    value: Callable[[TapData], StateType | datetime]
    resets_monthly: bool = False


def _price(cost: float | None, energy: float | None) -> float | None:
    return cost / energy if cost is not None and energy else None


def _last(
    value: Callable[[Session], StateType | datetime],
) -> Callable[[TapData], StateType | datetime]:
    return lambda data: value(data.last_session) if data.last_session else None


def _current(
    value: Callable[[Session], StateType | datetime],
) -> Callable[[TapData], StateType | datetime]:
    return lambda data: value(data.current_session) if data.current_session else None


def _duration(session: Session) -> float | None:
    if session.started_at is None or session.ended_at is None:
        return None
    return (session.ended_at - session.started_at).total_seconds() / 60


# The energy and cost of one session have no state class: they are one-off values, so
# statistics on them mean nothing.
SENSORS = (
    TapSensorDescription(
        key="current_session_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value=_current(lambda session: session.energy_kwh),
    ),
    TapSensorDescription(
        key="current_session_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
        value=_current(lambda session: session.running_cost),
    ),
    TapSensorDescription(
        key="current_session_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        suggested_display_precision=1,
        value=lambda data: data.current_power,
    ),
    TapSensorDescription(
        key="current_session_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=_current(lambda session: session.started_at),
    ),
    TapSensorDescription(
        key="current_session_location",
        value=_current(lambda session: session.location),
    ),
    TapSensorDescription(
        key="last_session_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value=_last(lambda session: session.energy_kwh),
    ),
    TapSensorDescription(
        key="last_session_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
        value=_last(lambda session: session.cost),
    ),
    TapSensorDescription(
        key="last_session_price",
        native_unit_of_measurement=CURRENCY_PER_KWH,
        suggested_display_precision=3,
        value=_last(lambda session: _price(session.cost, session.energy_kwh)),
    ),
    TapSensorDescription(
        key="last_session_duration",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=1,
        value=_last(_duration),
    ),
    TapSensorDescription(
        key="last_session_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=_last(lambda session: session.started_at),
    ),
    TapSensorDescription(
        key="last_session_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=_last(lambda session: session.ended_at),
    ),
    TapSensorDescription(
        key="last_session_location", value=_last(lambda session: session.location)
    ),
    TapSensorDescription(
        key="last_session_operator", value=_last(lambda session: session.operator)
    ),
    TapSensorDescription(
        key="month_energy",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value=lambda data: data.month_energy,
        resets_monthly=True,
    ),
    TapSensorDescription(
        key="month_cost",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
        value=lambda data: data.month_cost,
        resets_monthly=True,
    ),
    TapSensorDescription(
        key="month_sessions",
        state_class=SensorStateClass.TOTAL,
        value=lambda data: data.month_sessions,
        resets_monthly=True,
    ),
    TapSensorDescription(
        key="month_price",
        native_unit_of_measurement=CURRENCY_PER_KWH,
        suggested_display_precision=3,
        value=lambda data: _price(data.month_cost, data.month_energy),
    ),
    TapSensorDescription(
        key="total_energy",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=0,
        value=lambda data: data.total_energy,
    ),
    TapSensorDescription(
        key="total_cost",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
        value=lambda data: data.total_cost,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001  # pylint: disable=unused-argument
    entry: TapConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors."""
    async_add_entities(
        TapSensor(entry.runtime_data, description) for description in SENSORS
    )


class TapSensor(TapEntity, SensorEntity):
    """One value from the charging history."""

    entity_description: TapSensorDescription

    def __init__(
        self, coordinator: TapCoordinator, description: TapSensorDescription
    ) -> None:
        """Link the sensor to the account."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType | datetime:
        """Return the current value."""
        value = self.entity_description.value(self.coordinator.data)
        # Sums of floats end in noise such as 160.71000000000004.
        return round(value, 4) if isinstance(value, float) else value

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Return the unit, with the currency filled in."""
        unit = self.entity_description.native_unit_of_measurement
        return unit.replace(CURRENCY, self.coordinator.data.currency) if unit else None

    @property
    def last_reset(self) -> datetime | None:
        """Return the start of the month for the monthly sensors."""
        if self.entity_description.resets_monthly:
            return self.coordinator.data.month_start
        return None
