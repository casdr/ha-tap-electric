"""Config flow for the Tap Electric integration."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import probatio
from homeassistant.config_entries import SOURCE_REAUTH, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_CODE, CONF_EMAIL
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    TapClient,
    TapError,
    TapLoginError,
    TapTwoFactorError,
    TapUnauthorizedError,
)
from .const import CONF_APP_KEY, CONF_REFRESH_TOKEN, DOMAIN

if TYPE_CHECKING:
    from collections.abc import Mapping

_LOGGER = logging.getLogger(__name__)

EMAIL = TextSelector(
    TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
)
APP_KEY = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
CODE = TextSelector(TextSelectorConfig(autocomplete="one-time-code"))

USER_SCHEMA = probatio.Schema(
    {probatio.Required(CONF_EMAIL): EMAIL, probatio.Required(CONF_APP_KEY): APP_KEY}
)
REAUTH_SCHEMA = probatio.Schema({probatio.Required(CONF_APP_KEY): APP_KEY})
CODE_SCHEMA = probatio.Schema({probatio.Required(CONF_CODE): CODE})


class TapConfigFlow(ConfigFlow, domain=DOMAIN):
    """Log in to Tap with a code sent by email."""

    VERSION = 1

    _client: TapClient
    _email: str
    _app_key: str
    _user_id: str | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the email address and send the code."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._async_request_code(
                user_input[CONF_EMAIL].strip(), user_input[CONF_APP_KEY].strip()
            )
            if not errors:
                return await self.async_step_code()
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_code(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the code and finish the login."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._async_log_in(user_input[CONF_CODE].strip())
            if not errors:
                return await self._async_finish()
        return self.async_show_form(
            step_id="code",
            data_schema=CODE_SCHEMA,
            errors=errors,
            description_placeholders={"email": self._email},
        )

    async def async_step_reauth(
        self,
        entry_data: Mapping[str, Any],  # noqa: ARG002  # pylint: disable=unused-argument
    ) -> ConfigFlowResult:
        """Start again after Tap rejected the stored login."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Wait for the user before sending a new code."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._async_request_code(
                entry.data[CONF_EMAIL], user_input[CONF_APP_KEY].strip()
            )
            if not errors:
                return await self.async_step_code()
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(
                REAUTH_SCHEMA, user_input or entry.data
            ),
            errors=errors,
            description_placeholders={"email": entry.data[CONF_EMAIL]},
        )

    async def _async_request_code(self, email: str, app_key: str) -> dict[str, str]:
        self._email = email
        self._app_key = app_key
        self._client = TapClient(async_get_clientsession(self.hass), app_key)
        language = "nl" if self.hass.config.language.startswith("nl") else "en"
        try:
            await self._client.request_code(email, language)
        except TapUnauthorizedError:
            return {CONF_APP_KEY: "invalid_app_key"}
        except TapError as err:
            _LOGGER.warning("Could not request a Tap login code: %s", err)
            return {"base": "cannot_connect"}
        return {}

    async def _async_log_in(self, code: str) -> dict[str, str]:
        try:
            # A code works once. If only reading the sessions failed, don't reuse it.
            if self._user_id is None:
                self._user_id = await self._client.log_in(self._email, code)
            await self._client.get_insights()
        except TapLoginError as err:
            _LOGGER.debug("Tap rejected the login code: %s", err)
            return {"base": "invalid_code"}
        except TapTwoFactorError:
            return {"base": "two_factor"}
        except TapError as err:
            _LOGGER.warning("Could not log in to Tap: %s", err)
            return {"base": "cannot_connect"}
        return {}

    async def _async_finish(self) -> ConfigFlowResult:
        data = {
            CONF_EMAIL: self._email,
            CONF_APP_KEY: self._app_key,
            CONF_REFRESH_TOKEN: self._client.refresh_token,
        }
        await self.async_set_unique_id(self._user_id, raise_on_progress=False)
        if self.source == SOURCE_REAUTH:
            self._abort_if_unique_id_mismatch(reason="wrong_account")
            return self.async_update_reload_and_abort(
                self._get_reauth_entry(), data=data
            )
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=self._email, data=data)
