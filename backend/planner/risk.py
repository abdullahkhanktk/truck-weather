from bisect import bisect_right

LEVELS = ("Low", "Moderate", "High", "Severe", "No Travel")


def classify(wind, rain, snow, load):
    wind_level = bisect_right((25, 35, 45, 55), wind)
    if wind_level == 3 and load > 30_000:
        wind_level = 4
    elif wind_level == 2 and load > 40_000:
        wind_level = 3
    rain_level = 4 if rain > 1.0 else bisect_right((0.10, 0.25, 0.50), rain)
    snow_level = 4 if snow > 3.0 else bisect_right((0.5, 1.0, 2.0), snow)
    return max(wind_level, rain_level, snow_level)


def recommend(routes):
    criteria = (
        ("severe", "fewer Severe miles"),
        ("high", "fewer High miles"),
        ("average", "lower distance-weighted risk"),
        ("seconds", "shorter drive time"),
    )
    eligible = [route for route in routes if route["eligible"]]
    if not eligible:
        return None, "Every route has No Travel miles or missing forecast coverage."
    ranked = sorted(eligible, key=lambda route: tuple(route[key] for key, _ in criteria))
    best = ranked[0]
    if len(ranked) == 1:
        return best["id"], "The only route with complete weather coverage and no No Travel miles."
    runner_up = ranked[1]
    for key, explanation in criteria:
        if best[key] < runner_up[key]:
            return best["id"], f"Ranked first for {explanation}."
    return best["id"], "Tied with the next route across all ranking criteria."
