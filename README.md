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
| **Last session** (sensors) | Energy, cost, price per kWh, duration, start, end, location and operator |
| **This month** (sensors) | Energy, cost, number of sessions and average price |
| **Total** (sensors) | Energy and cost of every session the integration has seen |
| **Period** (select) | The period of the session list, see below |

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

- A session shows up when Tap reports it as finished, checked every 15 minutes. In the
  energy dashboard all its energy lands in that hour.
- Whether a running session is visible hasn't been checked yet.
- Costs in a currency other than the main one aren't added up.

## Development

See [CONTRIBUTING.md](.github/CONTRIBUTING.md).

## License

[MIT](LICENSE)
