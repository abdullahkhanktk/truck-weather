from datetime import timedelta

from .risk import LEVELS, classify, recommend
from .routes import checkpoint_locations, forecast_cells, route_interval, route_profile
from .weather import forecast_reader


def analyze(routes, departure, load, spacing):
    profiles = [route_profile(route) for route in routes]
    positions_by_route = [
        checkpoint_locations(route, spacing, profile)[0]
        for route, profile in zip(routes, profiles, strict=True)
    ]
    corridor = positions_by_route if spacing == 10 else [
        checkpoint_locations(route, 10, profile)[0]
        for route, profile in zip(routes, profiles, strict=True)
    ]
    heat_cells = forecast_cells(corridor)
    heat_points = [((west + east) / 2, (south + north) / 2)
                   for west, south, east, north in heat_cells]
    weather_points = [point for checkpoints in positions_by_route for _, point, _ in checkpoints]
    last_eta = max(checkpoints[-1][2] for checkpoints in positions_by_route)
    forecast, source = forecast_reader(weather_points + heat_points, departure,
                                       departure + timedelta(seconds=max(last_eta, 48 * 3600)))
    summaries = []
    for index, (route, positions, (vertex_miles, _)) in enumerate(
        zip(routes, positions_by_route, profiles, strict=True)
    ):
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
            "id": index + 1, "name": route.name, "seconds": round(seconds),
            "miles": round(total, 2), "checkpoints": checkpoints, "segments": segments,
            "mileage": [round(value, 2) for value in mileage], "unknown": round(unknown, 2),
            "eligible": unknown == 0 and mileage[4] == 0,
            "severe": mileage[3], "high": mileage[2],
            "average": sum(level * miles for level, miles in enumerate(mileage)) / total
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
