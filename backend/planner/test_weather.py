from concurrent.futures import ThreadPoolExecutor
from threading import Event
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.core.cache import cache
from django.test import SimpleTestCase

from . import weather
from .analysis import analyze
from .risk import classify, recommend
from .routes import checkpoint_locations, route_profile
from .test_fixtures import ROUTES, fixture_route

DEPARTURE = datetime(2026, 1, 10, 12, 20, tzinfo=UTC)
POINT = ROUTES[0].points[0]
SAMPLES = {"2026-01-10T12:00": (12, 0, 0, 0), "2026-01-10T13:00": (40, 0.01, 0.09, 0)}


class ForecastTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        weather.recent_batches.clear()
        weather.retry_at = 0
        self.addCleanup(cache.clear)
        self.addCleanup(weather.recent_batches.clear)
        self.addCleanup(setattr, weather, "retry_at", 0)

    def test_combined_rain_and_hour_alignment(self):
        with patch.object(weather, "forecast_table", return_value={weather.point_key(POINT): SAMPLES}):
            forecast, _ = weather.forecast_reader([POINT], DEPARTURE, DEPARTURE)
        sample = forecast(POINT, DEPARTURE)
        self.assertEqual(sample, (12, 0.1, 0))
        self.assertEqual(classify(*sample, 30000), 1)
        self.assertIsNone(forecast(POINT, DEPARTURE + timedelta(hours=1)))

    def test_invalid_forecast_is_unknown(self):
        for value in (None, -1, float("nan"), float("inf"), "0.1", True):
            with self.subTest(value=value):
                samples = SAMPLES | {"2026-01-10T13:00": (40, value, 0, 0)}
                with patch.object(weather, "forecast_table",
                                  return_value={weather.point_key(POINT): samples}):
                    forecast, _ = weather.forecast_reader([POINT], DEPARTURE, DEPARTURE)
                self.assertIsNone(forecast(POINT, DEPARTURE))

    def test_failed_batch_preserves_success_and_only_retries_missing_locations(self):
        other = (-87.1, 40.5)
        first = weather.point_key(POINT)
        with patch.object(weather, "BATCH_SIZE", 1), patch.object(
            weather, "fetch_batch", side_effect=[{first: SAMPLES}, URLError("offline"),
                                                  {other: SAMPLES}],
        ) as fetch:
            result = weather.forecast_table([POINT, other], DEPARTURE, DEPARTURE)
            self.assertEqual(result, {first: SAMPLES})
            result = weather.forecast_table([POINT, other], DEPARTURE, DEPARTURE)
            self.assertEqual(result, {first: SAMPLES, other: SAMPLES})
            weather.forecast_table([POINT, other], DEPARTURE, DEPARTURE)
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual(fetch.call_args.args[0], [other])

    def test_concurrent_submissions_share_one_upstream_fetch(self):
        entered, finish = Event(), Event()
        expected = {weather.point_key(POINT): SAMPLES}

        def provider(*_args):
            entered.set()
            if not finish.wait(timeout=5):
                raise TimeoutError
            return expected

        with patch.object(weather, "fetch_batch", side_effect=provider) as fetch:
            with ThreadPoolExecutor(max_workers=2) as workers:
                first = workers.submit(weather.forecast_table, [POINT], DEPARTURE, DEPARTURE)
                try:
                    self.assertTrue(entered.wait(timeout=5))
                    second = workers.submit(weather.forecast_table, [POINT], DEPARTURE, DEPARTURE)
                finally:
                    finish.set()
                self.assertEqual(first.result(timeout=5), expected)
                self.assertEqual(second.result(timeout=5), expected)
            self.assertEqual(fetch.call_count, 1)

    def test_cache_is_scoped_to_forecast_window(self):
        with patch.object(weather, "fetch_batch",
                          return_value={weather.point_key(POINT): SAMPLES}) as fetch:
            weather.forecast_table([POINT], DEPARTURE, DEPARTURE)
            weather.forecast_table([POINT], DEPARTURE + timedelta(minutes=15), DEPARTURE)
            self.assertEqual(fetch.call_count, 1)
            weather.forecast_table([POINT], DEPARTURE, DEPARTURE + timedelta(days=1))
            self.assertEqual(fetch.call_count, 2)

    def test_429_stops_other_batches_until_retry_window_expires(self):
        other = (-87.1, 40.5)
        error = HTTPError("https://example.test", 429, "limited", {"Retry-After": "90"}, None)
        with patch.object(weather, "BATCH_SIZE", 1), patch.object(weather, "monotonic", return_value=100) as now, patch.object(
            weather, "fetch_batch", side_effect=[error, {weather.point_key(POINT): SAMPLES}],
        ) as fetch:
            self.assertEqual(weather.forecast_table([POINT, other], DEPARTURE, DEPARTURE), {})
            now.return_value = 189
            self.assertEqual(weather.forecast_table([POINT], DEPARTURE, DEPARTURE), {})
            self.assertEqual(fetch.call_count, 1)
            now.return_value = 190
            self.assertTrue(weather.forecast_table([POINT], DEPARTURE, DEPARTURE))
            self.assertEqual(fetch.call_count, 2)

    def test_location_budget_recovers_after_one_minute(self):
        with patch.object(weather, "LOCATIONS_PER_MINUTE", 3), patch.object(
            weather, "monotonic", return_value=100,
        ) as now:
            self.assertTrue(weather.reserve_batch(2))
            self.assertFalse(weather.reserve_batch(2))
            now.return_value = 160
            self.assertTrue(weather.reserve_batch(2))

    def test_total_outage_withholds_recommendation(self):
        with patch.object(weather, "fetch_batch", side_effect=URLError("offline")):
            result = analyze(ROUTES, DEPARTURE, 32000, 25)
        self.assertEqual(result["weatherSource"], "Weather unavailable")
        self.assertIsNone(result["recommended"])

    def test_no_travel_warning_survives_missing_neighbor(self):
        def reader(point, when):
            return (60, 0, 0) if when == DEPARTURE else None

        with patch("planner.analysis.forecast_reader", return_value=(reader, "Open-Meteo")):
            result = analyze(ROUTES, DEPARTURE, 32000, 25)
        self.assertIsNone(result["recommended"])
        for route in result["routes"]:
            self.assertEqual(route["mileage"][4], 25)
            self.assertEqual(route["unknown"], route["miles"])


class ScoringTests(SimpleTestCase):
    def test_direct_thresholds_and_load_escalation(self):
        for condition, samples in enumerate((
            [(24.99, 0), (25, 1), (34.99, 1), (35, 2), (44.99, 2), (45, 3), (54.99, 3), (55, 4)],
            [(.099, 0), (.10, 1), (.249, 1), (.25, 2), (.499, 2), (.50, 3), (1, 3), (1.001, 4)],
            [(.499, 0), (.50, 1), (.999, 1), (1, 2), (1.999, 2), (2, 3), (3, 3), (3.001, 4)],
        )):
            for value, severity in samples:
                with self.subTest(condition=condition, value=value):
                    readings = [0, 0, 0]
                    readings[condition] = value
                    self.assertEqual(classify(*readings, 30000), severity)

        for wind, load, severity in ((45, 30000, 3), (45, 30001, 4), (35, 40000, 2),
                                     (35, 40001, 3), (55, 1, 4)):
            self.assertEqual(classify(wind, 0, 0, load), severity)
        self.assertEqual(classify(35, 1.2, 0, 40001), 4)

    def test_ranking_criteria_are_lexicographic(self):
        keys = ("severe", "high", "average", "seconds")
        for index in range(len(keys)):
            best = dict(zip(keys, [1] * (index + 1) + [99] * (3 - index)), id=1, eligible=True)
            worst = dict.fromkeys(keys, 1) | {keys[index]: 2, "id": 2, "eligible": True}
            self.assertEqual(recommend([worst, best])[0], 1)
            self.assertEqual(recommend([worst, best | {"eligible": False}])[0], 2)

    def test_checkpoints_and_final_mileage_use_cumulative_geometry(self):
        short = fixture_route("Short", ((-87.6, 41.8), (-87.59, 41.8)), (30,))
        for route in (*ROUTES, short):
            for spacing in (10, 25, 50):
                rows, _ = checkpoint_locations(route, spacing)
                self.assertEqual(rows[0][0], 0)
                self.assertTrue(all(b[0] - a[0] == spacing for a, b in zip(rows[:-2], rows[1:-1])))
                self.assertLessEqual(rows[-1][0] - rows[-2][0], spacing)
                self.assertGreater(rows[-1][2], rows[-2][2])

        def reader(_point, when):
            return (35 if when >= DEPARTURE + timedelta(minutes=90) else 12, 0, 0)

        with patch("planner.analysis.forecast_reader", return_value=(reader, "Open-Meteo")), \
                patch("planner.analysis.route_profile", wraps=route_profile) as profile:
            result = analyze(ROUTES, DEPARTURE, 32000, 25)
        self.assertEqual(profile.call_count, len(ROUTES))
        for fixture, route in zip(ROUTES, result["routes"], strict=True):
            rows, _ = checkpoint_locations(fixture, 25)
            expected = sum(b[0] - a[0] for a, b in zip(rows, rows[1:]) if round(b[2]) >= 5400)
            self.assertAlmostEqual(route["high"], expected, delta=.0051)
            self.assertAlmostEqual(route["average"], 2 * expected / rows[-1][0], delta=.000051)
        self.assertEqual(len(result["frames"]), 49)
