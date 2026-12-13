# WeatherRoute

A weather-aware truck route planner for the full stack assessment. Compare three simulated Chicago–Indianapolis truck routes, estimate weather exposure at checkpoint ETAs, and see how conditions change across a 48-hour corridor forecast.

## Run locally

Use Python 3.12+ and Node 22+.

In one terminal, start Django.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python backend/manage.py runserver 127.0.0.1:8000
```

In a second terminal, start React.

```sh
cd frontend
pnpm install
pnpm dev
```

Open the local URL printed by Vite. Select **Compare routes**. The default locations work in either direction. The mock address lookup also recognizes `233 S Wacker Dr, Chicago, IL` and `200 S Capitol Ave, Indianapolis, IN` as demo locations. Select a route card to focus that route and choose a checkpoint on the map or in the dropdown to see its ETA and weather.

## Data services

| Service | Behavior |
|---|---|
| TomTom Geocoding and Routing | Local fixtures for the demo corridor. No TomTom requests or API key. Path geometry and travel speeds are simulated. |
| Open-Meteo | Live hourly forecast on trip submission. A provider failure shows weather as unavailable and suppresses the recommendation. Missing forecast samples are shown as unknown. Simulated weather is available with `LIVE_WEATHER=0`. The slider uses the forecast data already returned to the browser. |
| OpenFreeMap | Live vector basemap. If the style cannot load, route overlays can be displayed on a plain background. |

To run without requests to either external service, start Django with `LIVE_WEATHER=0` and Vite with `VITE_LIVE_BASEMAP=0`. Vite proxies trip requests to the local Django server.

## Risk and ETA assumptions

- Checkpoints are spaced by route distance, with the origin and destination included. ETAs derive from the simulated speed for each leg of the fixture.
- Wind uses the forecast at the start of the hour containing the checkpoint ETA. Liquid rain, including showers, and snowfall use the corresponding hourly totals ending at the next hour. Requests use UTC and imperial weather units.
- The most severe condition determines checkpoint risk, after applying the wind and payload overrides. Shared precipitation thresholds use the higher severity. The strict No Travel cutoffs apply above 1 in/hr of rain or 3 in/hr of snow.
- Each segment inherits its worse endpoint risk. A segment with missing weather counts toward unknown mileage. A known No Travel warning remains visible even when the other endpoint is missing. Routes with unknown or No Travel miles stay visible and are excluded from recommendation.
- Eligible routes are sorted by Severe miles, High miles, distance-weighted mean risk, and drive time. The forecast slider starts at departure and changes the color of each corridor cell based on its forecast risk, independently of the ETA-based ranking.
