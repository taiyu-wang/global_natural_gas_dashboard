import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from europe_gas_pipeline.entsog_flows import (
    EU27_COUNTRY_CODES,
    build_external_pipeline_flow_rows,
    pull_entsog_external_pipeline_flows,
)
from europe_gas_pipeline.io import read_csv, write_csv
from europe_gas_pipeline.weather_forecast import (
    EU_WEATHER_LOCATIONS,
    build_weighted_weather_rows,
    pull_eu_weather_forecast,
)


class EntsogFlowTests(unittest.TestCase):
    def test_eu27_country_codes_are_current_members(self):
        self.assertEqual(len(EU27_COUNTRY_CODES), 27)
        self.assertIn("DE", EU27_COUNTRY_CODES)
        self.assertNotIn("GB", EU27_COUNTRY_CODES)
        self.assertNotIn("NO", EU27_COUNTRY_CODES)

    def test_build_external_pipeline_flow_rows_filters_deduplicates_and_aggregates(self):
        directions = [
            _direction("DE-TSO-1", "IMPORT-1", "entry", "DE", "NO"),
            _direction("DE-TSO-2", "IMPORT-2", "entry", "DE", "NO"),
            _direction("IT-TSO-1", "EXPORT-1", "exit", "IT", "CH"),
            _direction("FR-TSO-1", "INTERNAL", "entry", "FR", "DE"),
            _direction("NO-TSO-1", "NON-EU-SIDE", "exit", "NO", "DE"),
            _direction("DE-TSO-3", "DOUBLE", "entry", "DE", "NO", isDoubleReporting=True),
        ]
        operational = [
            _flow("duplicate-id", "DE-TSO-1", "IMPORT-1", "entry", "2026-06-01", "2000000000"),
            _flow("duplicate-id", "DE-TSO-1", "IMPORT-1", "entry", "2026-06-01", "2000000000"),
            _flow("", "IT-TSO-1", "EXPORT-1", "exit", "2026-06-01", "250000000"),
            _flow("", "IT-TSO-1", "EXPORT-1", "exit", "2026-06-01", "250000000"),
            _flow("internal", "FR-TSO-1", "INTERNAL", "entry", "2026-06-01", "9000000000"),
            _flow("double", "DE-TSO-3", "DOUBLE", "entry", "2026-06-01", "9000000000"),
        ]

        rows = build_external_pipeline_flow_rows(operational, directions)

        self.assertEqual(
            rows,
            [
                {
                    "period": "2026-06-01",
                    "flow_group": "import",
                    "value_twh_d": 2.0,
                    "point_count": 1,
                    "coverage_status": "partial",
                    "source": "ENTSOG Transparency Platform",
                },
                {
                    "period": "2026-06-01",
                    "flow_group": "export",
                    "value_twh_d": 0.5,
                    "point_count": 1,
                    "coverage_status": "complete",
                    "source": "ENTSOG Transparency Platform",
                },
            ],
        )

    def test_build_external_pipeline_flow_rows_skips_non_kwh_and_missing_values(self):
        directions = [_direction("DE-TSO-1", "IMPORT-1", "entry", "DE", "NO")]
        operational = [
            _flow("wrong-unit", "DE-TSO-1", "IMPORT-1", "entry", "2026-06-01", "1000", unit="MWh/d"),
            _flow("missing", "DE-TSO-1", "IMPORT-1", "entry", "2026-06-02", ""),
        ]

        self.assertEqual(build_external_pipeline_flow_rows(operational, directions), [])

    def test_pull_entsog_external_pipeline_flows_fetches_and_writes_daily_csv(self):
        operational_payload = {
            "operationaldatas": [
                _flow("flow-1", "DE-TSO-1", "IMPORT-1", "entry", "2026-06-01", "1000000000")
            ]
        }
        direction_payload = {
            "operatorpointdirections": [_direction("DE-TSO-1", "IMPORT-1", "entry", "DE", "NO")]
        }

        with tempfile.TemporaryDirectory() as tmp:
            raw_dir = Path(tmp)
            with patch(
                "europe_gas_pipeline.entsog_flows.urlopen",
                side_effect=[_json_response(operational_payload), _json_response(direction_payload)],
            ) as mocked:
                rows = pull_entsog_external_pipeline_flows(raw_dir, "2026-06-01", "2026-06-02", timeout_seconds=12)

            written = read_csv(raw_dir / "eu_pipeline_flow_daily.csv")

        self.assertEqual(rows[0]["value_twh_d"], 1.0)
        self.assertEqual(written[0]["flow_group"], "import")
        self.assertIn("indicator=Physical+Flow", mocked.call_args_list[0].args[0])
        self.assertIn("hasData=1", mocked.call_args_list[1].args[0])
        self.assertEqual(mocked.call_args_list[0].kwargs["timeout"], 12)

    def test_pull_entsog_external_pipeline_flows_preserves_older_history(self):
        operational_payload = {
            "operationaldatas": [
                _flow("flow-2", "DE-TSO-1", "IMPORT-1", "entry", "2026-06-02", "1000000000")
            ]
        }
        direction_payload = {
            "operatorpointdirections": [_direction("DE-TSO-1", "IMPORT-1", "entry", "DE", "NO")]
        }

        with tempfile.TemporaryDirectory() as tmp:
            raw_dir = Path(tmp)
            write_csv(
                raw_dir / "eu_pipeline_flow_daily.csv",
                [
                    {
                        "period": "2026-05-01",
                        "flow_group": "import",
                        "value_twh_d": "0.5",
                        "point_count": "1",
                        "coverage_status": "partial",
                        "source": "ENTSOG Transparency Platform",
                    }
                ],
                ["period", "flow_group", "value_twh_d", "point_count", "coverage_status", "source"],
            )
            with patch(
                "europe_gas_pipeline.entsog_flows.urlopen",
                side_effect=[_json_response(operational_payload), _json_response(direction_payload)],
            ):
                rows = pull_entsog_external_pipeline_flows(raw_dir, "2026-06-02", "2026-06-02")

        self.assertEqual([row["period"] for row in rows], ["2026-05-01", "2026-06-02"])

    def test_pull_entsog_external_pipeline_flows_reports_source_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("europe_gas_pipeline.entsog_flows.urlopen", side_effect=URLError("offline")):
                with self.assertRaisesRegex(RuntimeError, "ENTSOG operational data request failed"):
                    pull_entsog_external_pipeline_flows(tmp, "2026-06-01", "2026-06-02")

    def test_pull_entsog_external_pipeline_flows_preserves_last_good_file_on_empty_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw_dir = Path(tmp)
            path = raw_dir / "eu_pipeline_flow_daily.csv"
            path.write_text("period,flow_group,value_twh_d\n2026-05-01,import,1.0\n", encoding="utf-8")
            with patch(
                "europe_gas_pipeline.entsog_flows.urlopen",
                side_effect=[_json_response({"operationaldatas": []}), _json_response({"operatorpointdirections": []})],
            ):
                with self.assertRaisesRegex(RuntimeError, "no usable"):
                    pull_entsog_external_pipeline_flows(raw_dir, "2026-06-01", "2026-06-02")

            self.assertIn("2026-05-01,import,1.0", path.read_text(encoding="utf-8"))


class WeatherForecastTests(unittest.TestCase):
    def test_representative_location_weights_sum_to_one(self):
        self.assertAlmostEqual(sum(location["weight"] for location in EU_WEATHER_LOCATIONS), 1.0)
        self.assertTrue(all(location.get("name") for location in EU_WEATHER_LOCATIONS))

    def test_build_weighted_weather_rows_renormalizes_missing_locations(self):
        locations = [
            {"name": "North", "latitude": 52.0, "longitude": 13.0, "weight": 0.75},
            {"name": "South", "latitude": 42.0, "longitude": 12.0, "weight": 0.25},
        ]
        payloads = [
            {
                "daily": {
                    "time": ["2026-06-05", "2026-06-06", "2026-06-07"],
                    "temperature_2m_mean": [10.0, None, 24.0],
                }
            },
            {
                "location_id": 1,
                "daily": {
                    "time": ["2026-06-05", "2026-06-06", "2026-06-07"],
                    "temperature_2m_mean": [14.0, 20.0, None],
                },
            },
        ]

        rows = build_weighted_weather_rows(payloads, locations, as_of=date(2026, 6, 5))

        self.assertEqual(
            rows,
            [
                {
                    "period": "2026-06-05",
                    "weighted_temperature_c": 11.0,
                    "hdd18": 7.0,
                    "cdd22": 0.0,
                    "location_coverage_pct": 100.0,
                    "forecast_flag": "false",
                    "model": "ecmwf_ifs025",
                    "source": "Open-Meteo ECMWF API",
                },
                {
                    "period": "2026-06-06",
                    "weighted_temperature_c": 20.0,
                    "hdd18": 0.0,
                    "cdd22": 0.0,
                    "location_coverage_pct": 25.0,
                    "forecast_flag": "true",
                    "model": "ecmwf_ifs025",
                    "source": "Open-Meteo ECMWF API",
                },
                {
                    "period": "2026-06-07",
                    "weighted_temperature_c": 24.0,
                    "hdd18": 0.0,
                    "cdd22": 2.0,
                    "location_coverage_pct": 75.0,
                    "forecast_flag": "true",
                    "model": "ecmwf_ifs025",
                    "source": "Open-Meteo ECMWF API",
                },
            ],
        )

    def test_build_weighted_weather_rows_accepts_single_location_payload(self):
        payload = {"daily": {"time": ["2026-06-05"], "temperature_2m_mean": ["17.5"]}}
        locations = [{"name": "Only", "latitude": 50.0, "longitude": 10.0, "weight": 1.0}]

        rows = build_weighted_weather_rows(payload, locations, as_of="2026-06-05")

        self.assertEqual(rows[0]["weighted_temperature_c"], 17.5)
        self.assertEqual(rows[0]["hdd18"], 0.5)
        self.assertEqual(rows[0]["location_coverage_pct"], 100.0)

    def test_build_weighted_weather_rows_weights_degree_days_before_aggregation(self):
        payloads = [
            {"daily": {"time": ["2026-06-05"], "temperature_2m_mean": [10.0]}},
            {"daily": {"time": ["2026-06-05"], "temperature_2m_mean": [26.0]}},
        ]
        locations = [
            {"name": "Cold", "latitude": 50.0, "longitude": 10.0, "weight": 0.5},
            {"name": "Warm", "latitude": 40.0, "longitude": 10.0, "weight": 0.5},
        ]

        rows = build_weighted_weather_rows(payloads, locations, as_of="2026-06-05")

        self.assertEqual(rows[0]["weighted_temperature_c"], 18.0)
        self.assertEqual(rows[0]["hdd18"], 4.0)
        self.assertEqual(rows[0]["cdd22"], 2.0)

    def test_pull_eu_weather_forecast_fetches_multi_location_payload_and_writes_csv(self):
        payload = [
            {
                "location_id": index,
                "daily": {"time": ["2026-06-05"], "temperature_2m_mean": [10.0 + index]},
            }
            for index, _ in enumerate(EU_WEATHER_LOCATIONS)
        ]

        with tempfile.TemporaryDirectory() as tmp:
            processed_dir = Path(tmp)
            with patch(
                "europe_gas_pipeline.weather_forecast.urlopen",
                return_value=_json_response(payload),
            ) as mocked:
                rows = pull_eu_weather_forecast(
                    processed_dir,
                    past_days=7,
                    forecast_days=16,
                    timeout_seconds=13,
                    as_of="2026-06-05",
                )

            written = read_csv(processed_dir / "eu_weather_forecast_daily.csv")

        url = mocked.call_args.args[0]
        self.assertEqual(len(rows), 1)
        self.assertEqual(written[0]["model"], "ecmwf_ifs025")
        self.assertIn("/v1/ecmwf?", url)
        self.assertIn("models=ecmwf_ifs025", url)
        self.assertIn("past_days=7", url)
        self.assertIn("forecast_days=16", url)
        self.assertEqual(mocked.call_args.kwargs["timeout"], 13)

    def test_pull_eu_weather_forecast_reports_source_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("europe_gas_pipeline.weather_forecast.urlopen", side_effect=URLError("offline")):
                with self.assertRaisesRegex(RuntimeError, "Open-Meteo ECMWF request failed"):
                    pull_eu_weather_forecast(tmp)

    def test_pull_eu_weather_forecast_preserves_last_good_file_on_empty_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            processed_dir = Path(tmp)
            path = processed_dir / "eu_weather_forecast_daily.csv"
            path.write_text("period,hdd18\n2026-06-05,2.0\n", encoding="utf-8")
            with patch("europe_gas_pipeline.weather_forecast.urlopen", return_value=_json_response({})):
                with self.assertRaisesRegex(RuntimeError, "no usable"):
                    pull_eu_weather_forecast(processed_dir)

            self.assertIn("2026-06-05,2.0", path.read_text(encoding="utf-8"))

    def test_pull_eu_weather_forecast_reports_api_error_payloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch(
                "europe_gas_pipeline.weather_forecast.urlopen",
                return_value=_json_response({"error": True, "reason": "invalid forecast horizon"}),
            ):
                with self.assertRaisesRegex(RuntimeError, "invalid forecast horizon"):
                    pull_eu_weather_forecast(tmp)


def _direction(
    operator: str,
    point: str,
    direction: str,
    tso_country: str,
    adjacent_country: str,
    **overrides,
):
    row = {
        "operatorKey": operator,
        "pointKey": point,
        "directionKey": direction,
        "tSOCountry": tso_country,
        "adjacentCountry": adjacent_country,
        "crossBorderPointType": "Cross-Border EU|Non-EU",
        "isDoubleReporting": False,
    }
    row.update(overrides)
    return row


def _flow(
    row_id: str,
    operator: str,
    point: str,
    direction: str,
    period: str,
    value: str,
    unit: str = "kWh/d",
):
    return {
        "id": row_id,
        "operatorKey": operator,
        "pointKey": point,
        "directionKey": direction,
        "periodFrom": f"{period}T06:00:00+02:00",
        "unit": unit,
        "value": value,
    }


def _json_response(payload):
    return io.BytesIO(json.dumps(payload).encode("utf-8"))


if __name__ == "__main__":
    unittest.main()
