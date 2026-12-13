import json
import logging
from collections import deque
from datetime import timedelta
from decimal import Decimal
from http.client import HTTPException
from math import cos, isfinite, sin
from threading import Lock
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.core.cache import cache

HOUR = timedelta(hours=1)
VARIABLES = ("wind_speed_10m", "rain", "showers", "snowfall")
BATCH_SIZE = 60
FORECAST_TTL = 300
# A batch costs one upstream call per location. Leave headroom under 600/minute.
LOCATIONS_PER_MINUTE = 480
logger = logging.getLogger(__name__)
forecast_lock = Lock()
# Shared by Django threads in this process.
recent_batches = deque()
retry_at = 0.0


def point_key(point):
    return tuple(round(value, 3) for value in point)


def fetch_batch(batch, start_date, end_date):
    params = {
        "longitude": ",".join(str(point[0]) for point in batch),
        "latitude": ",".join(str(point[1]) for point in batch),
        "hourly": ",".join(VARIABLES),
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "GMT",
        "start_date": start_date,
        "end_date": end_date,
    }
    request = Request("https://api.open-meteo.com/v1/forecast?" + urlencode(params),
                      headers={"User-Agent": "WeatherRoute assessment/1.0"})
    with urlopen(request, timeout=4) as response:
        data = json.load(response)
    results = data if isinstance(data, list) else [data]
    if len(results) != len(batch):
        raise ValueError("Unexpected forecast batch size.")
    forecasts = {}
    for point, result in zip(batch, results, strict=True):
        try:
            hourly = result["hourly"]
            history = dict(zip(hourly["time"], zip(*(hourly[v] for v in VARIABLES), strict=True),
                               strict=True))
        except (KeyError, TypeError, ValueError):
            logger.warning("Open-Meteo returned an incomplete location response.")
            continue
        if history:
            forecasts[point] = history
    return forecasts


def reserve_batch(size):
    now = monotonic()
    while recent_batches and now - recent_batches[0][0] >= 60:
        recent_batches.popleft()
    if now < retry_at or sum(count for _, count in recent_batches) + size > LOCATIONS_PER_MINUTE:
        return False
    recent_batches.append((now, size))
    return True


def forecast_table(points, departure, final_time):
    global retry_at
    start_date = departure.date().isoformat()
    end_date = (final_time + HOUR).date().isoformat()
    keys = {point: f"weather:v1:{start_date}:{end_date}:{point[0]}:{point[1]}"
            for point in map(point_key, points)}
    # Hold the lock through cache fill so concurrent submissions reuse the same work.
    with forecast_lock:
        hits = cache.get_many(keys.values())
        forecasts = {point: hits[key] for point, key in keys.items() if key in hits}
        missing = [point for point in keys if point not in forecasts]
        for start in range(0, len(missing), BATCH_SIZE):
            batch = missing[start:start + BATCH_SIZE]
            if not reserve_batch(len(batch)):
                break
            try:
                fetched = fetch_batch(batch, start_date, end_date)
            except HTTPError as error:
                logger.warning("Open-Meteo forecast batch returned HTTP %s.", error.code)
                error.close()
                if error.code == 429:
                    delay = (error.headers or {}).get("Retry-After", "60")
                    retry_at = monotonic() + (max(60, int(delay)) if delay.isdecimal() else 60)
                    break
                continue
            except (HTTPException, OSError, ValueError, TypeError):
                logger.warning("Open-Meteo forecast batch unavailable.")
                continue
            forecasts.update(fetched)
            cache.set_many({keys[point]: hourly for point, hourly in fetched.items()}, FORECAST_TTL)
    return forecasts


def forecast_reader(points, departure, final_time, live):
    if live:
        table = forecast_table(points, departure, final_time)
        if not table:
            return unavailable_weather, "Weather unavailable"

        def lookup(point, when):
            hourly = table.get(point_key(point), {})
            start = when.replace(minute=0, second=0, microsecond=0)
            end = start + HOUR
            wind, *_ = hourly.get(start.strftime("%Y-%m-%dT%H:%M"), (None,) * 4)
            _, rain, showers, snow = hourly.get(end.strftime("%Y-%m-%dT%H:%M"), (None,) * 4)
            if any(type(value) not in (int, float) or not isfinite(value) or value < 0
                   for value in (wind, rain, showers, snow)):
                return None
            liquid = float(Decimal(str(rain)) + Decimal(str(showers)))
            return wind, liquid, snow

        return lookup, "Open-Meteo"

    def mock_weather(point, when):
        lon, lat = point
        phase = (when - departure).total_seconds() / 3600
        front = max(0, 1 - abs(lon + 87.05 - 0.32 * sin(phase / 7)) / 0.48)
        wind = 17 + 32 * front * (0.86 + 0.14 * cos(phase / 6))
        rain = max(0, (lat - 40) * 0.16 + front * 0.52)
        snow = max(0, lat - 41.1) * (0.4 + 0.3 * sin(phase / 5))
        return wind, rain, snow

    return mock_weather, "Simulated weather"


def unavailable_weather(_point, _when):
    return None
