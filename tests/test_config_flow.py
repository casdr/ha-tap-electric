"""Tests for logging in with a code by email."""

# pylint: disable=missing-docstring,unused-argument,redefined-outer-name
# pylint: disable=too-many-arguments

from __future__ import annotations

import base64
import json
from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType

from custom_components.tap_electric_driver.api import (
    API_BASE_URL,
    REFRESH_URL,
    SIGN_IN_URL,
)
from custom_components.tap_electric_driver.const import DOMAIN

from .conftest import DECEMBER, INSIGHTS_URL, make_insights

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from pytest_homeassistant_custom_component.test_util.aiohttp import (
        AiohttpClientMocker,
    )

REQUEST_URL = f"{API_BASE_URL}/login/loginLink"
VERIFY_URL = f"{API_BASE_URL}/login/verifyLoginCode"
USER_INPUT = {"email": "driver@example.com", "app_key": " key "}


def _id_token(user_id: str) -> str:
    payload = (
        base64.urlsafe_b64encode(json.dumps({"sub": user_id}).encode())
        .decode()
        .rstrip("=")
    )
    return f"header.{payload}.signature"


def _mock_login(
    mocker: AiohttpClientMocker, user_id: str = "user-1", **replace: Any
) -> None:
    """Let every step succeed, except the ones that are replaced."""
    mocker.clear_requests()
    mocker.post(REQUEST_URL, **replace.get("request", {"text": ""}))
    mocker.post(
        VERIFY_URL, **replace.get("verify", {"json": {"custom_token": "custom"}})
    )
    mocker.post(
        SIGN_IN_URL,
        json={
            "idToken": _id_token(user_id),
            "refreshToken": "refresh-9",
            "expiresIn": "3600",
        },
    )
    mocker.post(
        REFRESH_URL,
        json={"id_token": "id", "refresh_token": "refresh-9", "expires_in": "3600"},
    )
    mocker.get(
        INSIGHTS_URL, **replace.get("insights", {"json": make_insights(DECEMBER)})
    )


async def _start(hass: HomeAssistant) -> str:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    return result["flow_id"]


async def test_login(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    _mock_login(aioclient_mock)
    flow_id = await _start(hass)
    result = await hass.config_entries.flow.async_configure(flow_id, USER_INPUT)
    assert result["step_id"] == "code"
    assert aioclient_mock.mock_calls[-1][2] == {
        "email": "driver@example.com",
        "locale": "en",
    }

    result = await hass.config_entries.flow.async_configure(
        flow_id, {"code": " 123456 "}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "user-1"
    assert result["data"] == {
        "email": "driver@example.com",
        "app_key": "key",
        "refresh_token": "refresh-9",
    }
    verify = next(
        call for call in aioclient_mock.mock_calls if str(call[1]) == VERIFY_URL
    )
    assert verify[2]["code"] == "123456"
    assert verify[2]["kind"] == "EMAIL_LOGIN"


@pytest.mark.parametrize(
    ("response", "errors"),
    [
        ({"status": 401}, {"app_key": "invalid_app_key"}),
        ({"status": 429}, {"base": "cannot_connect"}),
        ({"exc": TimeoutError()}, {"base": "cannot_connect"}),
    ],
)
async def test_requesting_the_code_fails(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    response: dict[str, Any],
    errors: dict[str, str],
) -> None:
    _mock_login(aioclient_mock, request=response)
    flow_id = await _start(hass)
    result = await hass.config_entries.flow.async_configure(flow_id, USER_INPUT)
    assert result["step_id"] == "user"
    assert result["errors"] == errors

    _mock_login(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(flow_id, USER_INPUT)
    assert result["step_id"] == "code"


@pytest.mark.parametrize(
    ("response", "error"),
    [
        ({"status": 400}, "invalid_code"),
        ({"status": 500}, "cannot_connect"),
        ({"json": {"next": "other"}}, "two_factor"),
    ],
)
async def test_code_fails_and_can_be_retried(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    response: dict[str, Any],
    error: str,
) -> None:
    _mock_login(aioclient_mock, verify=response)
    flow_id = await _start(hass)
    await hass.config_entries.flow.async_configure(flow_id, USER_INPUT)
    result = await hass.config_entries.flow.async_configure(flow_id, {"code": "111111"})
    assert result["errors"] == {"base": error}

    _mock_login(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(flow_id, {"code": "123456"})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_code_is_used_once_when_reading_sessions_fails(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    _mock_login(aioclient_mock, insights={"status": 500})
    flow_id = await _start(hass)
    await hass.config_entries.flow.async_configure(flow_id, USER_INPUT)
    result = await hass.config_entries.flow.async_configure(flow_id, {"code": "123456"})
    assert result["errors"] == {"base": "cannot_connect"}

    _mock_login(aioclient_mock, verify={"status": 400})
    result = await hass.config_entries.flow.async_configure(flow_id, {"code": "123456"})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_same_account_twice(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    _mock_login(aioclient_mock)
    flow_id = await _start(hass)
    await hass.config_entries.flow.async_configure(flow_id, USER_INPUT)
    result = await hass.config_entries.flow.async_configure(flow_id, {"code": "123456"})
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize(
    ("user_id", "reason", "token"),
    [
        ("user-1", "reauth_successful", "refresh-9"),
        ("user-2", "wrong_account", "refresh-1"),
    ],
)
async def test_reauth(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    user_id: str,
    reason: str,
    token: str,
) -> None:
    _mock_login(aioclient_mock, user_id)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    # Opening the form must not send an email yet.
    assert aioclient_mock.call_count == 0
    flow_id = result["flow_id"]
    result = await hass.config_entries.flow.async_configure(flow_id, {"app_key": "key"})
    assert result["step_id"] == "code"
    result = await hass.config_entries.flow.async_configure(flow_id, {"code": "123456"})
    await hass.async_block_till_done()
    assert result["reason"] == reason
    assert entry.data["refresh_token"] == token
