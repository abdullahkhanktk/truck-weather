import json
import os
from datetime import UTC, datetime, timedelta
from math import isfinite

from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .analysis import analyze


@require_POST
def trip(request):
    if len(request.body) > 4096:
        return JsonResponse({"error": "Trip input is too large."}, status=413)
    try:
        data = json.loads(request.body)
        origin = data["origin"].strip()
        destination = data["destination"].strip()
        departure = datetime.fromisoformat(data["departure"])
        load = float(data["load"])
        spacing = data["spacing"]
        if departure.utcoffset() is None:
            raise ValueError("Departure must include a time zone.")
        departure = departure.astimezone(UTC)
        if not (datetime.now(UTC) - timedelta(days=1) <= departure <=
                datetime.now(UTC) + timedelta(days=4)):
            raise ValueError("Choose a departure within four days to allow for the 48-hour outlook.")
        if not isfinite(load) or load <= 0:
            raise ValueError("Enter a positive load weight in pounds.")
        if type(spacing) is not int or spacing not in (10, 25, 50):
            raise ValueError("Choose 10, 25, or 50 mile checkpoint spacing.")
        result = analyze(origin, destination, departure, load, spacing,
                         os.environ.get("LIVE_WEATHER", "1") == "1")
    except (KeyError, TypeError, AttributeError, json.JSONDecodeError, OverflowError):
        return JsonResponse({"error": "Provide a valid origin, destination, departure and load."}, status=400)
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    return JsonResponse(result)
