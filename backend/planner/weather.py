import json
from datetime import UTC, datetime, timedelta
from math import cos, sin
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

HOUR = timedelta(hours=1)
VARIABLES = ("wind_speed_10m", "rain", "showers", "snowfall")


def point_key(point):
    return tuple(round(value, 3) for value in point)


def forecast_table(points, departure, final_time):
    coordinates = list(dict.fromkeys(map(point_key, points)))
    forecast = {}
    for start in range(0, len(coordinates), 60):
        batch = coordinates[start:start + 60]
        params = {
            "longitude": ",".join(str(point[0]) for point in batch),
            "latitude": ",".join(str(point[1]) for point in batch),
            "hourly": ",".join(VARIABLES),
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "GMT",
            "start_date": departure.date().isoformat(),
            "end_date": (final_time + HOUR).date().isoformat(),
        }
        request = Request("https://api.open-meteo.com/v1/forecast?" + urlencode(params),
                          headers={"User-Agent": "WeatherRoute assessment/1.0"})
        with urlopen(request, timeout=4) as response:
            data = json.load(response)
        results = data if isinstance(data, list) else [data]
        for point, result in zip(batch, results, strict=True):
            hourly = result["hourly"]
            forecast[point] = dict(zip(hourly["time"], zip(*(hourly[v] for v in VARIABLES)),
                                       strict=True))
    return forecast


def forecast_reader(points, departure, final_time, live):
    if live and departure >= datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0):
        try:
            table = forecast_table(points, departure, final_time)
        except (URLError, TimeoutError, OSError, KeyError, TypeError, ValueError):
            pass
        else:
            def lookup(point, when):
                hourly = table.get(point_key(point), {})
                previous_hour = when.replace(minute=0, second=0, microsecond=0)
                period_end = previous_hour + HOUR
                wind, *_ = hourly.get(previous_hour.strftime("%Y-%m-%dT%H:%M"), (None,) * 4)
                _, rain, showers, snow = hourly.get(period_end.strftime("%Y-%m-%dT%H:%M"),
                                                    (None,) * 4)
                if None in (wind, rain, showers, snow):
                    return None
                return wind, rain + showers, snow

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
