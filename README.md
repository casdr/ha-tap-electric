# Tap Electric for Home Assistant

A custom integration for Home Assistant that shows your own charging sessions at public
chargers, from the Tap Electric app: energy, costs, price and location.

This integration is not made or supported by Tap Electric.

> [!IMPORTANT]
> It uses the undocumented API of the Tap app, because Tap only gives API keys to
> accounts that manage chargers. A change on Tap's side can break it. See
> [docs/api.md](docs/api.md).

## Features

| Entity | What it shows |
| --- | --- |
| **Current session** (sensors) | Energy, cost, power, start and location while a session is running |
| **Last session** (sensors) | Energy, cost, price per kWh, duration, start, end, location and operator |
| **This month** (sensors) | Energy, cost, number of sessions and average price |
| **Total** (sensors) | Energy and cost of every session the integration has seen |
| **Period** (select) | The period of the session list, see below |

### Current session

These sensors are unknown when no session is running. The integration checks Tap every 15
minutes, and every 3 minutes during a session. A new session can therefore take 15 minutes
to show up.

Tap doesn't report the power. The integration calculates it from the increase in energy,
so it appears after the first increase and is an average over about 15 minutes. It drops to
0 when the energy hasn't increased for 10 minutes.

### Session list

`select.tap_electric_period` chooses a period: the last 7, 30 or 90 days, this or last
month, or one of the months Tap still returns. Its attributes hold the sessions in that
period (`sessions`) and `session_count`, `total_energy` and `total_cost`. A markdown card
can show them as a table.

### History

Tap returns about 13 months of history. The integration stores every finished session
itself, so the totals keep counting after that. Removing the integration also deletes
that list.

## Installation

### HACS

1. Add `https://github.com/casdr/ha-tap-electric` to [HACS](https://hacs.xyz) as a custom
   repository of type _Integration_, then download **Tap Electric**.
2. Restart Home Assistant.

### Manual

Copy `custom_components/tap_electric_driver` into your configuration's `custom_components`
folder and restart Home Assistant.

## Configuration

1. Go to **Settings → Devices & services → Add integration → Tap Electric**.
2. Enter the email address of the Tap app and the app key.
3. Enter the code that Tap emails.

The app key is a fixed value that Tap's own app sends with every request. It isn't in
this repository. Home Assistant stores the app key and a refresh token, not the login
code.

## Known limitations

- The last session, the session list and the totals only include a session once it has
  ended. With the total energy in the energy dashboard, all its energy lands in that hour.
- This month's sensors include the running session, because Tap's own totals do.
- Costs in a currency other than the main one aren't added up.

## Development

See [CONTRIBUTING.md](.github/CONTRIBUTING.md).

## License

[MIT](LICENSE)
