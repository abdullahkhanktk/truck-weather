import json
import os
from datetime import UTC, datetime, timedelta
from math import isfinite

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .analysis import analyze
from .departure import parse_departure
from .tomtom import TomTomError, cached_tomtom_routes


def routing_provider():
    provider = os.environ.get("ROUTING_PROVIDER", "mock").strip().lower()
    if provider not in ("mock", "tomtom"):
        raise TomTomError("Set ROUTING_PROVIDER to mock or tomtom.", 503)
    return provider


@require_GET
def configuration(request):
    try:
        return JsonResponse({"routingProvider": routing_provider()})
    except TomTomError as error:
        return JsonResponse({"error": str(error)}, status=error.status)


# This stateless endpoint uses no cookies or credentials. Requiring JSON keeps
# cross-origin form posts from using the forecast budget without a CORS preflight.
@csrf_exempt
@require_POST
def trip(request):
    if request.content_type != "application/json":
        return JsonResponse({"error": "Send trip input as JSON."}, status=415)
    try:
        body = request.body
        if len(body) > 4096:
            raise RequestDataTooBig
        data = json.loads(body)
        origin = data["origin"].strip()
        destination = data["destination"].strip()
        if not origin or not destination or max(len(origin), len(destination)) > 250:
            raise ValueError("Enter an origin and destination using up to 250 characters each.")
        departure = parse_departure(data["departure"], data.get("departureZone"))
        load = data["load"]
        spacing = data["spacing"]
        now = datetime.now(UTC)
        if not (now - timedelta(days=1) <= departure <= now + timedelta(days=4)):
            raise ValueError("Choose a departure within four days to allow for the 48-hour outlook.")
        if type(load) not in (int, float) or not isfinite(load) or load <= 0:
            raise ValueError("Enter a positive load weight in pounds.")
        if type(spacing) is not int or spacing not in (10, 25, 50):
            raise ValueError("Choose 10, 25, or 50 mile checkpoint spacing.")
        provider = routing_provider()
        routes = cached_tomtom_routes(origin, destination, departure, load) if provider == "tomtom" else None
        result = analyze(origin, destination, departure, load, spacing,
                         os.environ.get("LIVE_WEATHER", "1") == "1", routes=routes)
        result["routingProvider"] = provider
    except TomTomError as error:
        return JsonResponse({"error": str(error)}, status=error.status)
    except RequestDataTooBig:
        return JsonResponse({"error": "Trip input is too large."}, status=413)
    except (KeyError, TypeError, AttributeError, json.JSONDecodeError, OverflowError):
        return JsonResponse({"error": "Provide a valid origin, destination, departure and load."}, status=400)
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    return JsonResponse(result)
