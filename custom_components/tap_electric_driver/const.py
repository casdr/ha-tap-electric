"""Constants for the Tap Electric integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "tap_electric_driver"

CONF_APP_KEY = "app_key"
CONF_REFRESH_TOKEN = "refresh_token"  # noqa: S105

# /insights only holds finished sessions as far as we know, so polling faster is no use.
UPDATE_INTERVAL = timedelta(minutes=15)

STORAGE_VERSION = 1
