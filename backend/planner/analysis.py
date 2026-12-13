from datetime import timedelta

from .risk import LEVELS, classify, recommend
from .routes import checkpoint_locations, forecast_cells, mock_routes, route_interval
from .weather import forecast_reader


def analyze(origin, destination, departure, load, spacing, live_weather, routes=None):
    if routes is None:
        routes = mock_routes(origin, destination)
    profiles = [checkpoint_locations(route, spacing) for route in routes]
    heat_cells = forecast_cells(routes)
    heat_points = [((west + east) / 2, (south + north) / 2)
                   for west, south, east, north in heat_cells]
    weather_points = [point for checkpoints, _ in profiles for _, point, _ in checkpoints]
    last_eta = max(checkpoints[-1][2] for checkpoints, _ in profiles)
    forecast, source = forecast_reader(weather_points + heat_points, departure,
                                       departure + timedelta(seconds=max(last_eta, 48 * 3600)),
                                       live_weather)
    summaries = []
    for index, (route, (positions, vertex_miles)) in enumerate(zip(routes, profiles)):
        checkpoints = []
        for miles, point, elapsed in positions:
            eta = departure + timedelta(seconds=round(elapsed))
            weather = forecast(point, eta)
            checkpoints.append({
                "miles": round(miles, 2), "point": point, "eta": eta.isoformat(),
                "risk": classify(*weather, load) if weather else None,
                "weather": [round(value, 3) for value in weather] if weather else None,
            })

        segments = []
        mileage = [0.0] * len(LEVELS)
        unknown = 0.0
        for index_at_start, (start, end) in enumerate(zip(positions, positions[1:])):
            risks = [checkpoint["risk"] for checkpoint in checkpoints[index_at_start:index_at_start + 2]]
            incomplete = None in risks
            risk = 4 if 4 in risks else None if incomplete else max(risks)
            length = end[0] - start[0]
            if incomplete:
                unknown += length
            if risk is not None:
                mileage[risk] += length
            segments.append({"risk": risk, "points": route_interval(route, vertex_miles, start, end)})

        total, _, seconds = positions[-1]
        summaries.append({
            "id": index + 1, "name": route.name, "points": route.points, "seconds": round(seconds),
            "miles": round(total, 2), "checkpoints": checkpoints, "segments": segments,
            "mileage": [round(value, 2) for value in mileage], "unknown": round(unknown, 2),
            "eligible": unknown == 0 and mileage[4] == 0,
            "severe": round(mileage[3], 2), "high": round(mileage[2], 2),
            "average": round(sum(level * miles for level, miles in enumerate(mileage)) / total, 4)
                       if unknown == 0 else None,
        })

    frames = []
    for hour in range(49):
        when = departure + timedelta(hours=hour)
        risks = []
        for point in heat_points:
            weather = forecast(point, when)
            risks.append(classify(*weather, load) if weather else None)
        frames.append({"time": when.isoformat(), "risks": risks})

    recommended, reason = recommend(summaries)
    if source == "Weather unavailable":
        reason = "Live weather is unavailable. Try again to get a route recommendation."
    return {"routes": summaries, "recommended": recommended, "reason": reason,
            "heatCells": heat_cells, "frames": frames, "weatherSource": source}
