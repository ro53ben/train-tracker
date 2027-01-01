"""Stand-in for Home Assistant, which isn't installed here, so the coordinator can be tested."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest


class FakeHomeAssistant:
    """The clock and saved files that the stand-in modules use."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.now = datetime(2026, 5, 4, 8, 0, tzinfo=UTC)
        self.saved: dict[str, str] = {}

    def time(self, hhmm: str) -> datetime:
        """Return HH:MM on the current day."""
        hour, minute = hhmm.split(":")
        return self.now.replace(hour=int(hour), minute=int(minute))


_FAKE = FakeHomeAssistant()


class _Store:
    def __init__(self, hass: Any, version: int, key: str) -> None:
        self._key = key

    async def async_load(self) -> Any:
        return json.loads(_FAKE.saved.get(self._key, "null"))

    async def async_save(self, data: Any) -> None:
        _FAKE.saved[self._key] = json.dumps(data)


class _DataUpdateCoordinator:
    def __class_getitem__(cls, _: Any) -> type:
        return cls

    def __init__(self, hass: Any, logger: Any, **_: Any) -> None:
        self.hass = hass

    def async_set_updated_data(self, data: Any) -> None:
        self.data = data


sys.modules.update(
    {
        "homeassistant": MagicMock(),
        "homeassistant.config_entries": MagicMock(),
        "homeassistant.core": MagicMock(callback=lambda func: func),
        "homeassistant.helpers": MagicMock(),
        "homeassistant.helpers.aiohttp_client": MagicMock(),
        "homeassistant.helpers.event": MagicMock(),
        "homeassistant.helpers.storage": MagicMock(Store=_Store),
        "homeassistant.helpers.update_coordinator": MagicMock(
            DataUpdateCoordinator=_DataUpdateCoordinator, UpdateFailed=RuntimeError
        ),
        "homeassistant.util": MagicMock(dt=MagicMock(now=lambda: _FAKE.now)),
    }
)


@pytest.fixture
def ha(monkeypatch: pytest.MonkeyPatch) -> FakeHomeAssistant:
    _FAKE.reset()
    monkeypatch.setattr("custom_components.train_tracker.rail_api._now_uk", lambda: _FAKE.now)
    return _FAKE
