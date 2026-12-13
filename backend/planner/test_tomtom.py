import io
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from django.core.cache import caches
from django.test import SimpleTestCase

from . import tomtom
from .routes import checkpoint_locations, route_profile


def route_payload(mid_lat):
    return {
        "summary": {"lengthInMeters": 32186.88, "travelTimeInSeconds": 1800},
        "legs": [{"points": [
            {"longitude": -87.6, "latitude": 41.8},
            {"longitude": -87.5, "latitude": mid_lat},
            {"longitude": -87.4, "latitude": 41.7},
        ]}],
        "progress": [
            {"pointIndex": 0, "distanceInMeters": 0, "travelTimeInSeconds": 0},
            {"pointIndex": 1, "distanceInMeters": 16093.44, "travelTimeInSeconds": 1200},
            {"pointIndex": 2, "distanceInMeters": 32186.88, "travelTimeInSeconds": 1800},
        ],
    }


def geocoded(lon):
    return {"results": [{"position": {"lon": lon, "lat": 41.8}}]}


class TomTomTripTests(SimpleTestCase):
    def setUp(self):
        caches["routes"].clear()
        self.addCleanup(caches["routes"].clear)
        self.trip = {"origin": "Chicago, IL", "destination": "Indianapolis, IN", "spacing": 10,
                     "load": 32000, "departure": (datetime.now(UTC) + timedelta(hours=1)).isoformat()}

    def submit(self, routes):
        responses = [geocoded(-87.6), geocoded(-87.4), {"routes": routes}]
        with patch.dict("os.environ", {"ROUTING_PROVIDER": "tomtom", "LIVE_WEATHER": "0"}), \
                patch.object(tomtom, "api_key", return_value="offline-fixture"), \
                patch.object(tomtom, "urlopen", side_effect=[
                    io.StringIO(json.dumps(data)) for data in responses
                ]) as transport:
            response = self.client.post("/api/trip/", self.trip, content_type="application/json")
        return response, transport

    def test_live_trip_requests_truck_alternatives_and_uses_progress(self):
        response, transport = self.submit([route_payload(latitude) for latitude in (41.81, 41.82, 41.83)])
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["routingProvider"], "tomtom")
        self.assertEqual(len(result["routes"]), 3)
        geometries = set()
        for route in result["routes"]:
            self.assertNotIn("points", route)
            segments = route["segments"]
            self.assertEqual(segments[0]["points"][0], route["checkpoints"][0]["point"])
            self.assertEqual(segments[-1]["points"][-1], route["checkpoints"][-1]["point"])
            for left, right in zip(segments, segments[1:]):
                self.assertEqual(left["points"][-1], right["points"][0])
            geometries.add(tuple(tuple(point) for segment in segments for point in segment["points"]))
        self.assertEqual(len(geometries), 3)
        self.assertEqual(transport.call_count, 3)
        origin, destination, routing = [urlsplit(call.args[0].full_url) for call in transport.call_args_list]
        self.assertTrue(origin.path.endswith("/Chicago%2C%20IL.json"))
        self.assertTrue(destination.path.endswith("/Indianapolis%2C%20IN.json"))
        self.assertIn("41.8,-87.6:41.8,-87.4", routing.path)
        options = parse_qs(routing.query)
        self.assertEqual(options["travelMode"], ["truck"])
        self.assertEqual(options["maxAlternatives"], ["2"])
        self.assertEqual(options["extendedRouteRepresentation"], ["distance", "travelTime"])
        route = result["routes"][0]
        self.assertEqual(route["miles"], 20)
        self.assertEqual(len(route["checkpoints"]), 3)
        midpoint = route["checkpoints"][1]
        self.assertEqual(midpoint["miles"], 10)
        self.assertEqual(midpoint["point"], [-87.5, 41.81])
        self.assertEqual(datetime.fromisoformat(midpoint["eta"]) - datetime.fromisoformat(self.trip["departure"]),
                         timedelta(minutes=20))

    def test_spacing_change_reuses_route_but_recalculates_checkpoints(self):
        responses = [geocoded(-87.6), geocoded(-87.4), {"routes": [route_payload(41.81)]}]
        with patch.dict("os.environ", {"ROUTING_PROVIDER": "tomtom", "LIVE_WEATHER": "0"}), \
                patch.object(tomtom, "api_key", return_value="offline-fixture"), \
                patch.object(tomtom, "urlopen", side_effect=[
                    io.StringIO(json.dumps(item)) for item in responses
                ]) as transport:
            first = self.client.post("/api/trip/", self.trip, content_type="application/json")
            second = self.client.post("/api/trip/", self.trip | {"spacing": 50},
                                      content_type="application/json")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(transport.call_count, 3)
        original = first.json()["routes"][0]
        resampled = second.json()["routes"][0]
        self.assertEqual([item["miles"] for item in original["checkpoints"]], [0, 10, 20])
        self.assertEqual([item["miles"] for item in resampled["checkpoints"]], [0, 20])
        self.assertEqual(resampled["miles"], original["miles"])
        self.assertEqual(resampled["seconds"], original["seconds"])
        self.assertEqual(resampled["segments"][0]["points"],
                         [[-87.6, 41.8], [-87.5, 41.81], [-87.4, 41.7]])

    def test_route_input_changes_and_cache_misses_require_a_fresh_route(self):
        departure = datetime.fromisoformat(self.trip["departure"])
        trip = ("Chicago", "Indianapolis", departure, 32000)
        result = [tomtom._route_from_payload(route_payload(41.81), "Route 1")]
        with patch.object(tomtom, "tomtom_routes", return_value=result) as provider:
            for inputs in (
                trip, trip, ("Gary", *trip[1:]), (trip[0], "Carmel", *trip[2:]),
                (*trip[:2], departure + timedelta(hours=1), trip[3]), (*trip[:3], 33000),
            ):
                self.assertEqual(tomtom.cached_tomtom_routes(*inputs), result)
            self.assertEqual(provider.call_count, 5)
            caches["routes"].clear()
            tomtom.cached_tomtom_routes(*trip)
            self.assertEqual(provider.call_count, 6)

    def test_fewer_alternatives_do_not_duplicate_routes(self):
        route = route_payload(41.81)
        response, _ = self.submit([route, route])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["routes"]), 1)

    def test_provider_failure_does_not_expose_request_url_or_key(self):
        error = HTTPError("https://api.tomtom.com/path?key=offline-fixture", 403, "denied", {}, None)
        with patch.dict("os.environ", {"ROUTING_PROVIDER": "tomtom"}), \
                patch.object(tomtom, "api_key", return_value="offline-fixture"), \
                patch.object(tomtom, "urlopen", side_effect=error):
            response = self.client.post("/api/trip/", self.trip, content_type="application/json")
        self.assertEqual(response.status_code, 503)
        self.assertIn("denied access", response.json()["error"])
        self.assertNotIn("offline-fixture", response.content.decode())
        self.assertNotIn("https://", response.content.decode())

    def test_missing_key_does_not_send_requests_or_switch_to_mock(self):
        with patch.dict("os.environ", {"ROUTING_PROVIDER": "tomtom"}), \
                patch.object(tomtom, "api_key", return_value=""), \
                patch.object(tomtom, "urlopen") as transport:
            response = self.client.post("/api/trip/", self.trip, content_type="application/json")
        self.assertEqual(response.status_code, 503)
        self.assertIn("TOMTOM_API_KEY", response.json()["error"])
        transport.assert_not_called()

    def test_mock_and_config_need_no_tomtom_calls(self):
        with patch.dict("os.environ", {"ROUTING_PROVIDER": "mock", "LIVE_WEATHER": "0"}), \
                patch.object(tomtom, "urlopen") as transport:
            self.assertEqual(self.client.get("/api/config/").json(), {"routingProvider": "mock"})
            result = self.client.post("/api/trip/", self.trip, content_type="application/json").json()
        self.assertEqual(result["routingProvider"], "mock")
        self.assertEqual(len(result["routes"]), 3)
        transport.assert_not_called()

    def test_summary_only_progress_fallback_uses_provider_totals(self):
        payload = route_payload(41.8)
        del payload["progress"]
        route = tomtom._route_from_payload(payload, "Route 1")
        miles, seconds = route_profile(route)
        self.assertEqual((miles[-1], seconds[-1]), (20, 1800))
        self.assertEqual(len(checkpoint_locations(route, 10)[0]), 3)
