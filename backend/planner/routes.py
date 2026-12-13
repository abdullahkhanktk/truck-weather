from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from math import asin, ceil, cos, floor, radians, sin, sqrt


@dataclass(frozen=True)
class Route:
    name: str
    points: tuple
    speeds: tuple = ()
    progress: tuple = ()


# Longitude, latitude. Fictional paths and travel speeds for the demo corridor.
CHICAGO = (-87.6298, 41.8781)
INDIANAPOLIS = (-86.1581, 39.7684)
LOCATIONS = {
    "chicago": ("chicago", "chicago, il", "chicago, illinois",
                "233 s wacker dr, chicago, il"),
    "indianapolis": ("indianapolis", "indianapolis, in", "indianapolis, indiana",
                     "200 s capitol ave, indianapolis, in"),
}
ROUTES = (
    Route("Via I-65", (CHICAGO, (-87.38, 41.59), (-87.30, 41.19),
                       (-87.01, 40.76), (-86.86, 40.42), (-86.46, 40.06),
                       INDIANAPOLIS), (46, 62, 64, 65, 65, 58)),
    Route("Via US-41", (CHICAGO, (-87.58, 41.51), (-87.53, 41.14),
                        (-87.46, 40.75), (-87.45, 40.30), (-87.33, 40.04),
                        (-86.91, 39.89), INDIANAPOLIS), (43, 55, 57, 55, 52, 60, 59)),
    Route("Via US-31", (CHICAGO, (-87.06, 41.60), (-86.25, 41.68),
                        (-86.27, 41.34), (-86.13, 40.76), (-86.12, 40.48),
                        (-86.13, 40.05), INDIANAPOLIS), (45, 62, 55, 57, 60, 57, 48)),
)


def normalize_location(value):
    query = ", ".join(" ".join(part.casefold().split()) for part in value.split(","))
    return next((city for city, names in LOCATIONS.items() if query in names), None)


def mock_routes(origin, destination):
    start, end = map(normalize_location, (origin, destination))
    if {start, end} != set(LOCATIONS):
        raise ValueError("Mock routing supports Chicago, IL and Indianapolis, IN in either direction.")
    if start == "chicago":
        return ROUTES
    return tuple(Route(route.name, route.points[::-1], route.speeds[::-1]) for route in ROUTES)


def miles_between(a, b):
    lon_a, lat_a, lon_b, lat_b = map(radians, (*a, *b))
    h = sin((lat_b - lat_a) / 2) ** 2 + cos(lat_a) * cos(lat_b) * sin((lon_b - lon_a) / 2) ** 2
    return 3958.76 * 2 * asin(sqrt(min(1, h)))


def route_profile(route):
    geometry = [0.0]
    for start, end in zip(route.points, route.points[1:]):
        geometry.append(geometry[-1] + miles_between(start, end))

    miles = [0.0]
    seconds = [0.0]
    if not route.progress:
        for start, end, speed in zip(geometry[:-1], geometry[1:], route.speeds, strict=True):
            miles.append(end)
            seconds.append(seconds[-1] + (end - start) / speed * 3600)
        return miles, seconds

    for (start, dm_start, t_start), (end, dm_end, t_end) in zip(route.progress, route.progress[1:]):
        span = geometry[end] - geometry[start]
        for index in range(start + 1, end):
            # TomTom recommends distance-weighted interpolation between progress points.
            share = (geometry[index] - geometry[start]) / span if span else 0
            miles.append(dm_start + (dm_end - dm_start) * share)
            seconds.append(t_start + (t_end - t_start) * share)
        miles.append(dm_end)
        seconds.append(t_end)
    return miles, seconds


def checkpoint_locations(route, spacing):
    miles, seconds = route_profile(route)
    checkpoints = [(0.0, route.points[0], 0.0)]
    for distance in range(spacing, ceil(miles[-1]), spacing):
        end = bisect_right(miles, distance)
        start = end - 1
        fraction = (distance - miles[start]) / (miles[end] - miles[start])
        point = tuple(a + (b - a) * fraction
                      for a, b in zip(route.points[start], route.points[end]))
        elapsed = seconds[start] + (seconds[end] - seconds[start]) * fraction
        checkpoints.append((distance, point, elapsed))
    checkpoints.append((miles[-1], route.points[-1], seconds[-1]))
    return checkpoints, miles


def route_interval(route, vertex_miles, start, end):
    start_miles, start_point, _ = start
    end_miles, end_point, _ = end
    first = bisect_right(vertex_miles, start_miles)
    last = bisect_left(vertex_miles, end_miles)
    return [start_point, *route.points[first:last], end_point]


def forecast_cells(routes):
    cell_size = 0.2
    neighbors = ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1))
    indices = set()
    for route in routes:
        checkpoints, _ = checkpoint_locations(route, 10)
        for _, (lon, lat), _ in checkpoints:
            x, y = floor(lon / cell_size), floor(lat / cell_size)
            indices.update((x + dx, y + dy) for dx, dy in neighbors)
    return [
        tuple(round(value * cell_size, 3) for value in (x, y, x + 1, y + 1))
        for x, y in sorted(indices)
    ]
