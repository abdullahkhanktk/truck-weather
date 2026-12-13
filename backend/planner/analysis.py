from datetime import timedelta

from .risk import LEVELS, classify, recommend
from .routes import checkpoint_locations, mock_routes, route_interval
from .weather import forecast_reader


def analyze(origin, destination, departure, load, spacing, live_weather):
    routes = mock_routes(origin, destination)
    profiles = [checkpoint_locations(route, spacing) for route in routes]
    heat_points = list(dict.fromkeys(
        (round(lon + offset, 3), round(lat, 3))
        for route in routes
        for lon, lat in route.points
        for offset in (-0.13, 0, 0.13)
    ))
    weather_points = [point for checkpoints, _ in profiles for _, point, _ in checkpoints]
    last_eta = max(checkpoints[-1][2] for checkpoints, _ in profiles)
    forecast, source = forecast_reader(heat_points + weather_points, departure,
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
            risk = None if None in risks else max(risks)
            length = end[0] - start[0]
            if risk is None:
                unknown += length
            else:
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
    return {"routes": summaries, "recommended": recommended, "reason": reason,
            "heatPoints": heat_points, "frames": frames, "weatherSource": source}
