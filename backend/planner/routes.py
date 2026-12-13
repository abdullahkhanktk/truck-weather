from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from math import asin, ceil, cos, floor, radians, sin, sqrt


@dataclass(frozen=True)
class Route:
    name: str
    points: tuple
    progress: tuple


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


def checkpoint_locations(route, spacing, profile=None):
    miles, seconds = route_profile(route) if profile is None else profile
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


def forecast_cells(corridor_checkpoints):
    cell_size = 0.2
    neighbors = ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1))
    indices = set()
    for checkpoints in corridor_checkpoints:
        for _, (lon, lat), _ in checkpoints:
            x, y = floor(lon / cell_size), floor(lat / cell_size)
            indices.update((x + dx, y + dy) for dx, dy in neighbors)
    return [
        tuple(round(value * cell_size, 3) for value in (x, y, x + 1, y + 1))
        for x, y in sorted(indices)
    ]
