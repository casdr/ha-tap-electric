# Tap Electric: available data

Checked on 2026-12-30 against the official OpenAPI description and Android app
`app.tapelectric.tap` 1.185.0. The app API was tested with a
logged-in driver account.

## Official API (needs a management account)

- Base URL: `https://api.tapelectric.app`, header `X-Api-Key`
- Spec: https://developer.tapelectric.app/reference/openapi.json

| Request | Returns |
| --- | --- |
| `GET /api/v1/sessions?limit=&offset=&updatedSince=` | Driver sessions |
| `GET /api/v1/sessions/{sessionId}/cost` | Cost, once the session has ended and the amount is final |

Session: `id`, `wh`, `startedAt`, `endedAt` (nullable), `updatedAt`, `tokenVisualId`, `fleetName`,
`location` (`name`, `address`, `zip`, `city`, `countryIso3`).

Cost: `currency`, `amountExclVat`, `amountInclVat`, `vatAmount`, `vatPercentage`.

Limits:

- A driver-only account has no API key page: `web.tapelectric.app/account/api` redirects to the
  charger management onboarding (checked with a logged-in driver account on 2026-12-30). A key needs
  a management account. Whether driver sessions show up under such a key is unknown.
- No power, state of charge, coordinates or charger ID in a driver session.
- Webhook events are `TokenAuthorization`, `ChargerSessionStarted` and `ChargerAlert`. None is
  documented as a driver session update, so plan on polling with `updatedSince`.
- How often `wh` updates during a session is unknown.
- `fleetName` and `tokenVisualId` hint that this endpoint may be meant for fleet charge cards.
  Whether it includes personal app sessions is the open question.

## App API (works for driver accounts, undocumented)

Base URL: `https://tap-electric-app-api.azurewebsites.net/api/1.0`

Headers:

- `Authorization: Bearer <Firebase id token>`. Without the app key this returns 401.
- `X-Api-Key`: fixed key of Tap's own app, the same in the Android and web app. Keep it out of git.
- `X-App-Version`: tested with `1.185.0`.
- Leave out `X-Profile-Id`. With the Firebase user ID in it, every request returns 400
  `FLEET_USER_NOT_FOUND`.

### Login with an email code

Captured from the web app on 2026-12-30. The first two requests need the app key, no bearer token.

1. `POST /login/loginLink` with `email` and `locale`. Empty 200 response, and Tap emails a 6-character
   code.
2. `POST /login/verifyLoginCode` with `email`, `code`, `kind: EMAIL_LOGIN`, `device_id` (32
   characters) and `platform: web`. Returns `custom_token`.
3. Firebase `accounts:signInWithCustomToken` with `token` and `returnSecureToken`. Returns `idToken`,
   `refreshToken` and `expiresIn`.
4. After that, `securetoken.googleapis.com/v1/token` turns the refresh token into new ID tokens.

Google only accepts Tap's Firebase web key with `Referer: https://web.tapelectric.app/`. What
`verifyLoginCode` returns for a wrong code wasn't captured.

### Sessions

| Request | Result on 2026-12-30 |
| --- | --- |
| `GET /insights` | 200, 13 months of sessions grouped by month, no parameters needed |
| `GET /userProfiles` | 200, `type`, `profile_id`, `operates_charger` |

`/insights` returns `summaries.<currency>[]`, newest month first:

- Month: `interval_start`, `total_sessions`, `pending_sessions`, `total_kwh`, `total_cost_ct`,
  `cost_per_kwh` (EUR), `total_savings_vs_avg_msp`, `city_summaries`, `operator_summaries`,
  `sessions[]`
- Session: `id`, `start_date_time`, `end_date_time`, `kwh`, `current_cost_incl_vat_ct`,
  `final_cost_incl_vat_ct`, `currency`, `operator`, `address`, `city`, `outlet_id`,
  `savings_vs_avg_msp` (nullable)

On a session, `cost_per_kwh` is in hundredths of a cent (4221.65 is EUR 0.422). Calculate the price
from cost and kWh instead.

A running session, checked on 2027-01-01 during a charge:

- It is in `/insights` without `end_date_time` and `final_cost_incl_vat_ct`. The start, address,
  `kwh` and `current_cost_incl_vat_ct` are filled.
- The month totals `total_sessions`, `total_kwh` and `total_cost_ct` include it.
- `kwh` went up in steps of 0.54 about every 3 minutes, which matches a charging power of
  10.8 kW.

Still unknown:

- Where power and state of charge come from. The app has fields for them.
- `/sessions/history/{id}` returns 405 on GET, so it is for changing something. Don't call it.

## Existing Home Assistant integration

https://github.com/weemaba999/homeassistant-tap-community is made for chargers you own. Its entities
are per charger, so it doesn't cover sessions at public chargers. Its Firebase login code is a
useful reference if the app API is needed.
