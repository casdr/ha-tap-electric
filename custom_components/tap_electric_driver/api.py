"""Client for the undocumented API of the Tap Electric app. See docs/api.md."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import aiohttp

if TYPE_CHECKING:
    from collections.abc import Callable

API_BASE_URL = "https://tap-electric-app-api.azurewebsites.net/api/1.0"
SIGN_IN_URL = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken"
REFRESH_URL = "https://securetoken.googleapis.com/v1/token"

# Public identifier of Tap's Firebase project, served to every visitor of
# web.tapelectric.app. Google only accepts it with that site as the referrer.
FIREBASE_WEB_KEY = "AIzaSyA-f3GQFOfuJxNOrLixTxMFqcPSundyNe8"
FIREBASE_HEADERS = {"Referer": "https://web.tapelectric.app/"}

APP_VERSION = "1.185.0"
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)
TOKEN_LEEWAY = timedelta(minutes=5)

REFRESH_REJECTED = {
    "INVALID_REFRESH_TOKEN",
    "MISSING_REFRESH_TOKEN",
    "TOKEN_EXPIRED",
    "USER_DISABLED",
    "USER_NOT_FOUND",
}


class TapError(Exception):
    """Tap could not be reached or gave an unexpected answer."""


class TapLoginError(TapError):
    """The login code or refresh token was rejected."""


class TapTwoFactorError(TapError):
    """The account needs a second factor, which this client doesn't support."""


class TapUnauthorizedError(TapError):
    """Tap's API rejected a fresh login, most likely because of the app key."""


@dataclass(frozen=True, slots=True)
class Session:
    """One charging session."""

    session_id: str
    started_at: datetime | None
    ended_at: datetime | None
    energy_kwh: float | None
    cost: float | None
    running_cost: float | None
    currency: str
    operator: str | None
    address: str | None
    city: str | None

    @property
    def location(self) -> str | None:
        """Return the address and city, as far as Tap knows them."""
        return ", ".join(part for part in (self.address, self.city) if part) or None


@dataclass(frozen=True, slots=True)
class Month:
    """Tap's own totals for one calendar month in one currency."""

    year: int
    month: int
    currency: str
    energy_kwh: float
    cost: float
    session_count: int
    sessions: list[Session]


@dataclass(frozen=True, slots=True)
class Insights:
    """The parsed /insights response."""

    sessions: list[Session]
    months: list[Month]


class TapClient:
    """Logs in to Tap and reads the charging history."""

    def __init__(
        self,
        http: aiohttp.ClientSession,
        app_key: str,
        refresh_token: str | None = None,
        on_new_refresh_token: Callable[[str], None] | None = None,
    ) -> None:
        """Create the client. Call log_in first when there is no refresh token yet."""
        self._http = http
        self._app_key = app_key
        self.refresh_token = refresh_token
        self._on_new_refresh_token = on_new_refresh_token
        self._id_token: str | None = None
        self._refresh_after: datetime | None = None

    async def request_code(self, email: str, language: str) -> None:
        """Let Tap send a login code to the email address."""
        status, _ = await self._api_request(
            "POST", "/login/loginLink", {"email": email, "locale": language}
        )
        if status == 401:
            raise TapUnauthorizedError("Tap rejected the request")
        if status != 200:
            raise TapError(f"Tap returned HTTP {status} for the login code")

    async def log_in(self, email: str, code: str) -> str:
        """Log in with the code from the email and return the Firebase user ID."""
        status, body = await self._api_request(
            "POST",
            "/login/verifyLoginCode",
            {
                "email": email,
                "code": code,
                "kind": "EMAIL_LOGIN",
                "device_id": uuid4().hex,
                "platform": "web",
            },
        )
        # request_code already proved the app key, so a refusal here is about the code.
        if 400 <= status < 500 and status != 429:
            raise TapLoginError(f"Tap returned HTTP {status} for the login code")
        if status != 200 or not isinstance(body, dict):
            raise TapError(f"Tap returned HTTP {status} for the login code")
        if "custom_token" not in body:
            raise TapTwoFactorError("Tap wants another login step")
        tokens = await self._firebase_post(
            SIGN_IN_URL,
            set(),
            json={"token": body["custom_token"], "returnSecureToken": True},
        )
        try:
            user_id = _user_id(tokens["idToken"])
            self._set_tokens(
                tokens["idToken"], tokens["refreshToken"], tokens["expiresIn"]
            )
        except (IndexError, KeyError, TypeError, ValueError) as err:
            raise TapError("Unexpected login response") from err
        return user_id

    async def get_insights(self) -> Insights:
        """Fetch about 13 months of charging sessions."""
        if self._refresh_after is None or datetime.now(UTC) >= self._refresh_after:
            await self._refresh()
        status, body = await self._api_request("GET", "/insights")
        if status == 401:
            # The token may have been revoked before its expiry, so try a new one once.
            await self._refresh()
            status, body = await self._api_request("GET", "/insights")
        if status == 401:
            raise TapUnauthorizedError("Tap rejected the request")
        if status != 200:
            raise TapError(f"Tap returned HTTP {status}")
        return parse_insights(body)

    async def _refresh(self) -> None:
        if self.refresh_token is None:
            raise TapLoginError("Not logged in")
        body = await self._firebase_post(
            REFRESH_URL,
            REFRESH_REJECTED,
            data={"grant_type": "refresh_token", "refresh_token": self.refresh_token},
        )
        try:
            self._set_tokens(
                body["id_token"], body["refresh_token"], body["expires_in"]
            )
        except (KeyError, TypeError, ValueError) as err:
            raise TapError("Unexpected token response") from err

    def _set_tokens(self, id_token: str, refresh_token: str, expires_in: str) -> None:
        self._refresh_after = (
            datetime.now(UTC) + timedelta(seconds=int(expires_in)) - TOKEN_LEEWAY
        )
        self._id_token = id_token
        if refresh_token != self.refresh_token:
            self.refresh_token = refresh_token
            if self._on_new_refresh_token:
                self._on_new_refresh_token(refresh_token)

    async def _firebase_post(
        self, url: str, rejected: set[str], **kwargs: Any
    ) -> dict[str, Any]:
        try:
            async with self._http.post(
                url,
                params={"key": FIREBASE_WEB_KEY},
                headers=FIREBASE_HEADERS,
                timeout=REQUEST_TIMEOUT,
                **kwargs,
            ) as response:
                body = await response.json(content_type=None)
                status = response.status
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            # The error text can hold the request, so only its type is passed on.
            raise TapError(f"Login service failed: {type(err).__name__}") from err
        if not isinstance(body, dict):
            raise TapError("Unexpected login response")
        if status == 200:
            return body
        error = body.get("error")
        message = str(error.get("message", "")) if isinstance(error, dict) else ""
        # Firebase can add an explanation: "USER_DISABLED : The account has been ...".
        code = message.split(" ", maxsplit=1)[0]
        if code in rejected:
            raise TapLoginError(code)
        raise TapError(f"Login service returned HTTP {status} {code}")

    async def _api_request(
        self, method: str, path: str, payload: dict[str, str] | None = None
    ) -> tuple[int, Any]:
        headers = {"X-Api-Key": self._app_key, "X-App-Version": APP_VERSION}
        if self._id_token:
            headers["Authorization"] = f"Bearer {self._id_token}"
        try:
            async with self._http.request(
                method,
                f"{API_BASE_URL}{path}",
                json=payload,
                headers=headers,
                timeout=REQUEST_TIMEOUT,
            ) as response:
                text = await response.text()
                # Errors can have a plain text body and loginLink answers without one.
                body = json.loads(text) if response.status == 200 and text else None
                return response.status, body
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise TapError(f"Tap request failed: {type(err).__name__}") from err


def _user_id(id_token: str) -> str:
    """Read the user ID from a token.

    It came straight from Google, so it isn't verified.
    """
    payload = id_token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    return str(claims["sub"])


def parse_insights(body: Any) -> Insights:
    """Turn the /insights response into sessions and months."""
    sessions: dict[str, Session] = {}
    months: list[Month] = []
    try:
        for currency, summaries in body["summaries"].items():
            for summary in summaries:
                start = datetime.fromisoformat(summary["interval_start"])
                month_sessions = [
                    _parse_session(raw, currency) for raw in summary["sessions"]
                ]
                months.append(
                    Month(
                        year=start.year,
                        month=start.month,
                        currency=currency,
                        energy_kwh=float(summary["total_kwh"]),
                        cost=summary["total_cost_ct"] / 100,
                        session_count=int(summary["total_sessions"]),
                        sessions=month_sessions,
                    )
                )
                sessions.update(
                    (session.session_id, session) for session in month_sessions
                )
    except (AttributeError, KeyError, TypeError, ValueError) as err:
        raise TapError("Unexpected insights response") from err
    return Insights(sessions=list(sessions.values()), months=months)


def _parse_session(raw: dict[str, Any], currency: str) -> Session:
    cost_ct = raw.get("final_cost_incl_vat_ct")
    running_cost_ct = raw.get("current_cost_incl_vat_ct")
    energy = raw.get("kwh")
    return Session(
        session_id=raw["id"],
        started_at=_parse_datetime(raw.get("start_date_time")),
        ended_at=_parse_datetime(raw.get("end_date_time")),
        energy_kwh=None if energy is None else float(energy),
        cost=None if cost_ct is None else cost_ct / 100,
        running_cost=None if running_cost_ct is None else running_cost_ct / 100,
        currency=raw.get("currency") or currency,
        operator=raw.get("operator"),
        address=raw.get("address"),
        city=raw.get("city"),
    )


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
