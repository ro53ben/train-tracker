"""Tests for learning each train's usual length."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

from custom_components.train_tracker.models import TrainService
from custom_components.train_tracker.train_lengths import get_train_lengths

MONDAY = datetime(2026, 5, 4, 7, 30)


async def _see(hass: Any, day: int, coaches: int) -> TrainService:
    service = TrainService(
        "rid",
        "ASN",
        "Addlestone",
        "WAT",
        "London Waterloo",
        std="08:07",
        coaches=coaches,
        board_crs="ASN",
    )
    await get_train_lengths(hass).async_observe([service], MONDAY + timedelta(days=day))
    return service


async def test_short_means_shorter_than_usual_for_that_train(ha: Any) -> None:
    hass = SimpleNamespace(data={})
    for day in (0, 1, 2):
        first_days = await _see(hass, day, 10)
        assert first_days.usual_coaches is None  # not seen often enough yet
        assert first_days.is_short_formed is False

    assert (await _see(hass, 3, 5)).is_short_formed is True
    assert (await _see(hass, 3, 5)).usual_coaches == 10  # today doesn't count
    assert (await _see(hass, 4, 12)).is_short_formed is False

    # Weekends are learnt separately, and it all survives a restart
    for day in (5, 12, 19):
        assert (await _see(hass, day, 5)).is_short_formed is False
    restarted = SimpleNamespace(data={})
    saturday = await _see(restarted, 26, 5)
    assert (saturday.usual_coaches, saturday.is_short_formed) == (5, False)
    assert (await _see(restarted, 28, 5)).is_short_formed is True  # a Monday again
