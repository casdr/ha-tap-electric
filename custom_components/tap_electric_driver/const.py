"""Constants for the Tap Electric integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "tap_electric_driver"

CONF_APP_KEY = "app_key"
CONF_REFRESH_TOKEN = "refresh_token"  # noqa: S105

UPDATE_INTERVAL = timedelta(minutes=15)
# Tap updates a running session about every 3 minutes.
CHARGING_UPDATE_INTERVAL = timedelta(minutes=3)

STORAGE_VERSION = 1
