from .routes import Route, miles_between


def fixture_route(name, points, speeds):
    progress = [(0, 0.0, 0.0)]
    for index, (start, end, speed) in enumerate(zip(points[:-1], points[1:], speeds, strict=True), 1):
        distance = miles_between(start, end)
        _, miles, seconds = progress[-1]
        progress.append((index, miles + distance, seconds + distance / speed * 3600))
    return Route(name, points, tuple(progress))


# Fictional geometry for offline tests only.
CHICAGO = (-87.6298, 41.8781)
INDIANAPOLIS = (-86.1581, 39.7684)
ROUTES = (
    fixture_route("Via I-65", (CHICAGO, (-87.38, 41.59), (-87.30, 41.19),
                       (-87.01, 40.76), (-86.86, 40.42), (-86.46, 40.06),
                       INDIANAPOLIS), (46, 62, 64, 65, 65, 58)),
    fixture_route("Via US-41", (CHICAGO, (-87.58, 41.51), (-87.53, 41.14),
                        (-87.46, 40.75), (-87.45, 40.30), (-87.33, 40.04),
                        (-86.91, 39.89), INDIANAPOLIS), (43, 55, 57, 55, 52, 60, 59)),
    fixture_route("Via US-31", (CHICAGO, (-87.06, 41.60), (-86.25, 41.68),
                        (-86.27, 41.34), (-86.13, 40.76), (-86.12, 40.48),
                        (-86.13, 40.05), INDIANAPOLIS), (45, 62, 55, 57, 60, 57, 48)),
)



def benign_forecast(_points, _departure, _final_time):
    return lambda _point, _when: (12, 0, 0), "Open-Meteo"
