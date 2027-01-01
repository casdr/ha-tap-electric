"""Tests for the power estimate."""

# pylint: disable=missing-docstring

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.tap_electric_driver.api import Session
from custom_components.tap_electric_driver.power import PowerEstimator

START = datetime(2026, 12, 15, 12, tzinfo=UTC)


def _session(energy: float | None, session_id: str = "cs_1") -> Session:
    return Session(
        session_id=session_id,
        started_at=START,
        ended_at=None,
        energy_kwh=energy,
        cost=None,
        running_cost=None,
        currency="EUR",
        operator=None,
        address=None,
        city=None,
    )


def _run(
    estimator: PowerEstimator, readings: list[tuple[int, float]]
) -> list[float | None]:
    """Feed readings of (minute, kWh)."""
    return [
        estimator.update(_session(energy), START + timedelta(minutes=minute))
        for minute, energy in readings
    ]


def test_steady_power() -> None:
    powers = _run(PowerEstimator(), [(3 * i, 1 + 0.5 * i) for i in range(10)])
    assert powers[0] is None
    assert powers[1:] == [pytest.approx(10)] * 9


def test_poll_without_a_step_keeps_the_power() -> None:
    powers = _run(PowerEstimator(), [(0, 1), (3, 1.5), (6, 1.5), (9, 2.5)])
    assert powers == [None, *[pytest.approx(10)] * 3]


def test_power_follows_a_lower_rate() -> None:
    readings = [(3 * i, 0.5 * i) for i in range(6)]
    readings += [(15 + 3 * i, 2.5 + 0.1 * i) for i in range(1, 7)]
    assert _run(PowerEstimator(), readings)[-1] == pytest.approx(2)


def test_pause_and_resume() -> None:
    readings = [(0, 1), (3, 1.5), (6, 1.5), (14, 1.5), (30, 1.5), (33, 2.0)]
    powers = _run(PowerEstimator(), readings)
    assert powers[2:] == [pytest.approx(10), 0, 0, pytest.approx(10)]


def test_new_session_starts_over() -> None:
    estimator = PowerEstimator()
    _run(estimator, [(0, 1), (3, 1.5)])
    assert estimator.update(_session(9, "cs_2"), START + timedelta(minutes=6)) is None


@pytest.mark.parametrize("session", [None, _session(None)])
def test_no_reading(session: Session | None) -> None:
    estimator = PowerEstimator()
    _run(estimator, [(0, 1), (3, 1.5)])
    assert estimator.update(session, START + timedelta(minutes=6)) is None
    assert _run(estimator, [(9, 2)]) == [None]
