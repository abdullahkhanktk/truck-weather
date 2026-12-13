# WeatherRoute

A weather-aware truck route planner for the full stack assessment. Compare up to three truck routes, estimate weather exposure at checkpoint ETAs, and see how conditions change across a 48-hour corridor forecast.

## Run locally

Use Python 3.12+, Node 22.12+, and pnpm.

Add your key to the Git-ignored file `backend/.env` as `TOMTOM_API_KEY=your_key_here`. Enable **Geocoding API** and **Routing API** on the key. A Django server environment variable with the same name takes precedence.

In one terminal, start Django.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python backend/manage.py runserver 127.0.0.1:8000
```

In a second terminal, start React.

```sh
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

Open the local URL printed by Vite. Enter U.S. cities or addresses and select **Compare routes**. Chicago, IL to Indianapolis, IN is a verified example that has returned three distinct truck routes. The app requests a primary route and two alternatives and displays the available routes if fewer are returned. Select a route card and choose a checkpoint to see its estimated arrival and weather.

TomTom routes are kept in memory for five minutes for the same origin, destination, departure time, and load. Changing checkpoint spacing reuses those routes and recalculates checkpoint weather and risk.

## Data services

| Service | Behavior |
|---|---|
| TomTom Geocoding and Routing | TomTom Maps resolves U.S. locations and calculates truck routes. |
| Open-Meteo | Live hourly forecast on trip submission. Successful location forecasts are cached for five minutes. If a forecast batch fails, the app keeps other batches and marks missing samples as unknown. A total outage withholds the recommendation. The slider uses the forecast data already returned to the browser. |
| OpenFreeMap | Live vector basemap. If the style cannot load, route overlays can be displayed on a plain background. |

Vite proxies trip requests to the local Django server. Set `VITE_LIVE_BASEMAP=0` to use a plain map background during local map checks.

## Risk and ETA assumptions

- Checkpoints are spaced by route distance, with the origin and destination included. ETAs use TomTom’s cumulative route timing. The app interpolates between provider progress points along the polyline.
- Routing assumes a 35,000 lb empty tractor-trailer, 4.11 m height, 2.6 m width, and 21.64 m length. The payload is added to the empty weight for routing. Weather risk rules use the entered payload. For departures already past, TomTom estimates travel time using its current routing conditions and the app applies that duration to the entered departure.
- Enter a departure in the selected time zone. The app rejects skipped and repeated daylight saving times, calculates in UTC, and displays ETAs in the selected zone. Wind uses the forecast at the start of the hour containing the checkpoint ETA. Liquid rain, including showers, and snowfall use the corresponding hourly totals ending at the next hour. Requests use UTC and imperial weather units.
- The most severe condition determines checkpoint risk after applying the wind and payload overrides. Wind uses continuous cutoffs at 25, 35, 45, and 55 mph. Rain and showers are added as decimal values before classification. Shared precipitation thresholds use the higher severity. The strict No Travel cutoffs apply above 1 in/hr of rain or 3 in/hr of snow.
- Each segment inherits its worse endpoint risk. A segment with missing weather counts toward unknown mileage. A known No Travel warning remains visible even when the other endpoint is missing. Routes with unknown or No Travel miles stay visible and are excluded from recommendation.
- Eligible routes are sorted by Severe miles, High miles, distance-weighted mean risk, and drive time. The forecast slider starts at departure and updates soft-edged risk bands across the corridor independently of the ETA-based ranking. Gray bands indicate missing forecasts.


## Regression checks

```sh
.venv/bin/python backend/manage.py check
.venv/bin/python backend/manage.py test planner
cd frontend
pnpm build
```

The tests cover thresholds, ranking, checkpoint ETAs, forecast failures, cache reuse, provider throttling, and input validation. Provider fixtures are used only by tests. The regression suite runs without credentials or external API requests.

## Production setup

Build the frontend with `pnpm build` and run Django with a production WSGI server. The example below uses Gunicorn and Caddy on one host.

- Install Gunicorn into the Python environment and set `DJANGO_PRODUCTION=1`, `DJANGO_ALLOWED_HOSTS` to the public hostname, and `DJANGO_SECRET_KEY` to a generated secret stored outside Git.
- From `backend/`, run `../.venv/bin/gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 1 --threads 4`.
- Set `WEATHERROUTE_DOMAIN` to the public hostname and `WEATHERROUTE_FRONTEND` to the absolute path to `frontend/dist`. Use `deploy/Caddyfile` for TLS, static files, and same-origin forwarding of `/api/*` to Django.
- Run `manage.py check --deploy` with the production environment set and confirm the public URL can analyze the demo trip over HTTPS.

The example enables HSTS for the app hostname. Enable HSTS for subdomains or preload only if appropriate for the deployed domain.

The route and forecast caches, forecast coalescing lock, and 480-location-per-minute budget are process-local. The example uses one worker so requests share them. A multi-worker or multi-host deployment would need shared caching and quota enforcement. An Open-Meteo HTTP 429 pauses upstream requests for at least one minute. Provide `TOMTOM_API_KEY` through the hosted server environment.
