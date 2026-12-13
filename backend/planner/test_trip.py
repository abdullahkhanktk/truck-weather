from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from django.test import SimpleTestCase

from .departure import parse_departure
from .test_fixtures import ROUTES, benign_forecast


class DepartureTests(SimpleTestCase):
    def test_convert_wall_times_to_utc(self):
        self.assertEqual(parse_departure("2026-01-10T09:00", "America/Chicago"),
                         datetime(2026, 1, 10, 15, tzinfo=UTC))
        self.assertEqual(parse_departure("2026-07-10T09:00", "America/Chicago"),
                         datetime(2026, 7, 10, 14, tzinfo=UTC))
        self.assertEqual(parse_departure("2026-01-10T09:00-05:00"),
                         datetime(2026, 1, 10, 14, tzinfo=UTC))

    def test_reject_dst_gap_and_overlap(self):
        for value, message in (("2026-03-08T02:30", "skipped"), ("2026-11-01T01:30", "occurs twice")):
            with self.subTest(value=value), self.assertRaisesMessage(ValueError, message):
                parse_departure(value, "America/Chicago")


class TripInputTests(SimpleTestCase):
    def setUp(self):
        self.trip = {"origin": "Chicago", "destination": "Indianapolis", "spacing": 25,
                     "load": 32000, "departure": datetime.now(UTC).isoformat()}

    def test_invalid_load_and_request_type_never_fetch_weather(self):
        with patch("planner.views.cached_tomtom_routes") as routing:
            for load in (True, False, "32000", 0, -1, None):
                response = self.client.post("/api/trip/", self.trip | {"load": load},
                                            content_type="application/json")
                self.assertEqual(response.status_code, 400)
            response = self.client.post("/api/trip/", "{}", content_type="text/plain")
            self.assertEqual(response.status_code, 415)
            self.assertEqual(self.client.post("/api/trip/", " " * 4100,
                                              content_type="application/json").status_code, 413)
        routing.assert_not_called()

    def test_reject_dst_before_forecast_range_validation(self):
        for date, text in (("2026-03-08T02:30", "skipped"), ("2026-11-01T01:30", "occurs twice")):
            response = self.client.post("/api/trip/", self.trip | {"departure": date,
                                        "departureZone": "America/Chicago"}, content_type="application/json")
            self.assertEqual(response.status_code, 400)
            self.assertIn(text, response.json()["error"])

    def test_trip_accepts_offset_and_named_zone(self):
        for payload in (self.trip, self.trip | {
            "departure": (datetime.now(UTC) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
            "departureZone": "UTC",
        }):
            with patch("planner.views.cached_tomtom_routes", return_value=ROUTES), \
                    patch("planner.analysis.forecast_reader", side_effect=benign_forecast):
                response = self.client.post("/api/trip/", payload, content_type="application/json")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.json()["routes"]), 3)
