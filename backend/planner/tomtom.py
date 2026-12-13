import json
import os
from datetime import UTC, datetime
from hashlib import sha256
from http.client import HTTPException
from math import isfinite
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from django.core.cache import caches

from .routes import Route

BASE_URL = "https://api.tomtom.com"
METERS_PER_MILE = 1609.344
KG_PER_POUND = 0.45359237
DEMO_TRUCK_TARE_LB = 35000
KEY_FILE = Path(__file__).resolve().parents[1] / ".env"


class TomTomError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def api_key():
    if key := os.environ.get("TOMTOM_API_KEY", "").strip():
        return key
    try:
        lines = KEY_FILE.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        lines = ()
    except (OSError, UnicodeError):
        raise TomTomError("Cannot read the local TomTom configuration.", 503) from None
    for line in lines:
        name, _, value = line.partition("=")
        if name.strip() == "TOMTOM_API_KEY":
            return value.strip().strip("'\042")
    return ""


def _request(path, params, key, service):
    url = BASE_URL + path + "?" + urlencode({"key": key, **params}, doseq=True)
    request = Request(url, headers={"Accept": "application/json"})
    try:
        with urlopen(request, timeout=12) as response:
            return json.load(response)
    except HTTPError as error:
        status = error.code
        error.close()
        if status in (401, 403):
            raise TomTomError(f"TomTom denied access to {service}. Check the key and enabled APIs.", 503) from None
        if status == 429:
            raise TomTomError("TomTom request limit reached. Try again later.", 503) from None
        if status == 400 and service == "Routing":
            raise TomTomError("TomTom could not route this truck between the selected locations.", 422) from None
        raise TomTomError(f"TomTom {service} is unavailable. Try again.") from None
    except (OSError, HTTPException, ValueError):
        raise TomTomError(f"TomTom {service} is unavailable. Try again.") from None


def _point(lon, lat):
    if not (type(lon) in (float, int) and type(lat) in (float, int)
            and -180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError("Invalid provider coordinates.")
    return lon, lat


def geocode(query, key):
    data = _request(f"/search/2/geocode/{quote(query, safe='')}.json",
                    {"countrySet": "US", "limit": 1}, key, "Geocoding")
    try:
        results = data["results"]
        if results == []:
            return None
        position = results[0]["position"]
        return _point(position["lon"], position["lat"])
    except (IndexError, KeyError, TypeError, ValueError):
        raise TomTomError("TomTom returned an invalid geocoding response.") from None


def _route_from_payload(data, name):
    # There is one leg because the request contains exactly two locations.
    leg, = data["legs"]
    points = tuple(_point(point["longitude"], point["latitude"]) for point in leg["points"])
    summary = data["summary"]
    meters = summary["lengthInMeters"]
    duration = summary["travelTimeInSeconds"]
    if len(points) < 2 or not all(isfinite(value) and value > 0 for value in (meters, duration)):
        raise ValueError("Missing route distance or duration.")
    last = len(points) - 1
    anchors = [(0, 0.0, 0.0)]
    for item in data.get("progress", ()):
        index = item["pointIndex"]
        if index in (0, last):
            continue
        distance = item["distanceInMeters"]
        seconds = item["travelTimeInSeconds"]
        previous_index, previous_miles, previous_seconds = anchors[-1]
        miles = distance / METERS_PER_MILE
        if not (type(index) is int and previous_index < index < last
                and previous_miles <= miles <= meters / METERS_PER_MILE
                and previous_seconds <= seconds <= duration):
            raise ValueError("Invalid cumulative route progress.")
        anchors.append((index, miles, seconds))
    anchors.append((last, meters / METERS_PER_MILE, duration))
    return Route(name, points, progress=tuple(anchors))


def tomtom_routes(origin, destination, departure, load):
    key = api_key()
    if not key:
        raise TomTomError("Set TOMTOM_API_KEY in the Django environment or backend/.env.", 503)
    if origin.casefold() == destination.casefold():
        raise ValueError("Choose different origin and destination locations.")
    start = geocode(origin, key)
    if start is None:
        raise ValueError("TomTom could not find the origin. Try a U.S. city and state or a street address.")
    end = geocode(destination, key)
    if end is None:
        raise ValueError("TomTom could not find the destination. Try a U.S. city and state or a street address.")
    if start == end:
        raise ValueError("Origin and destination resolve to the same location.")

    coordinates = ":".join(f"{lat},{lon}" for lon, lat in (start, end))
    data = _request(f"/routing/1/calculateRoute/{coordinates}/json", {
        "travelMode": "truck",
        "vehicleCommercial": "true",
        "vehicleWeight": round((DEMO_TRUCK_TARE_LB + load) * KG_PER_POUND),
        "vehicleHeight": 4.11,
        "vehicleWidth": 2.6,
        "vehicleLength": 21.64,
        "maxAlternatives": 2,
        "alternativeType": "anyRoute",
        "routeRepresentation": "polyline",
        "extendedRouteRepresentation": ("distance", "travelTime"),
        "departAt": departure.isoformat(timespec="seconds") if departure > datetime.now(UTC) else "now",
    }, key, "Routing")

    try:
        routes = []
        seen = set()
        for item in data["routes"]:
            route = _route_from_payload(item, f"Route {len(routes) + 1}")
            if route.points not in seen:
                seen.add(route.points)
                routes.append(route)
            if len(routes) == 3:
                break
    except (KeyError, TypeError, ValueError, OverflowError):
        raise TomTomError("TomTom returned an invalid route response.") from None
    if not routes:
        raise TomTomError("TomTom did not return a truck route for this trip.", 422)
    return routes


def cached_tomtom_routes(origin, destination, departure, load):
    # Only inputs that can change TomTom's route or travel time belong here.
    inputs = (origin, destination, departure.isoformat(), float(load))
    digest = sha256(json.dumps(inputs).encode()).hexdigest()
    return caches["routes"].get_or_set(
        f"tomtom:v1:{digest}", lambda: tomtom_routes(origin, destination, departure, load)
    )
