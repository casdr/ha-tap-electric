"""Estimates the charging power, which Tap doesn't report."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime

    from .api import Session

# Tap updates the energy in steps, about every 3 minutes. Averaging over several steps
# evens out the difference between the time of a step and the time of our poll.
AVERAGE_OVER = timedelta(minutes=15)
# Without a step for this long, the car has stopped charging.
IDLE_AFTER = timedelta(minutes=10)


class PowerEstimator:
    """Calculates the power from the energy steps of the running session."""

    def __init__(self) -> None:
        """Start without a session."""
        self._session_id: str | None = None
        self._steps: list[tuple[datetime, float]] = []
        self._power: float | None = None

    def update(self, session: Session | None, now: datetime) -> float | None:
        """Add a reading and return the power in kW, or None while it is unknown."""
        if session is None or session.energy_kwh is None:
            self._session_id = None
            self._steps = []
            self._power = None
            return None

        energy = session.energy_kwh
        if session.session_id != self._session_id or energy < self._steps[-1][1]:
            self._session_id = session.session_id
            self._steps = [(now, energy)]
            self._power = None
        elif energy > self._steps[-1][1]:
            self._steps.append((now, energy))
            while len(self._steps) > 2 and now - self._steps[0][0] > AVERAGE_OVER:
                self._steps.pop(0)
            start, start_energy = self._steps[0]
            hours = (now - start).total_seconds() / 3600
            self._power = (energy - start_energy) / hours if hours else None
        elif self._power == 0 or now - self._steps[-1][0] > IDLE_AFTER:
            # Measure from here on, so the pause doesn't lower the power afterwards.
            self._steps = [(now, energy)]
            self._power = 0.0
        return self._power
