import tempfile
import unittest
from pathlib import Path

from europe_gas_pipeline.io import write_csv
from europe_gas_pipeline.operational_forecast import build_eu_operational_forecast


class OperationalForecastTests(unittest.TestCase):
    def test_build_forecast_applies_weather_pipeline_and_lng_adjustments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            processed.mkdir()

            write_csv(
                raw / "agsi_storage_daily.csv",
                [
                    {
                        "scope": "EU",
                        "code": "eu",
                        "gas_day_start": "2026-05-01",
                        "gas_in_storage_twh": "100",
                        "working_gas_volume_twh": "200",
                        "full_pct": "50",
                        "injection_gwh_d": "2000",
                        "withdrawal_gwh_d": "0",
                    },
                    {
                        "scope": "EU",
                        "code": "eu",
                        "gas_day_start": "2026-05-02",
                        "gas_in_storage_twh": "102",
                        "working_gas_volume_twh": "200",
                        "full_pct": "51",
                        "injection_gwh_d": "2000",
                        "withdrawal_gwh_d": "0",
                    },
                ],
                [
                    "scope",
                    "code",
                    "gas_day_start",
                    "gas_in_storage_twh",
                    "working_gas_volume_twh",
                    "full_pct",
                    "injection_gwh_d",
                    "withdrawal_gwh_d",
                ],
            )
            write_csv(
                raw / "eu_pipeline_flow_daily.csv",
                [
                    {"period": "2026-05-01", "flow_group": "import", "value_twh_d": "10"},
                    {"period": "2026-05-02", "flow_group": "import", "value_twh_d": "12", "coverage_status": "partial"},
                    {"period": "2026-05-01", "flow_group": "export", "value_twh_d": "2"},
                    {"period": "2026-05-02", "flow_group": "export", "value_twh_d": "2"},
                ],
                ["period", "flow_group", "value_twh_d", "coverage_status"],
            )
            write_csv(
                raw / "alsi_lng_daily.csv",
                [
                    {"scope": "EU", "code": "eu", "gas_day_start": "2026-05-01", "sendout_gwh_d": "4000"},
                    {"scope": "EU", "code": "eu", "gas_day_start": "2026-05-02", "sendout_gwh_d": "6000"},
                ],
                ["scope", "code", "gas_day_start", "sendout_gwh_d"],
            )
            write_csv(
                processed / "eu_weather_forecast_daily.csv",
                [
                    {
                        "period": "2026-05-01",
                        "hdd18": "4",
                        "forecast_flag": "actual",
                        "location_coverage_pct": "100",
                    },
                    {
                        "period": "2026-05-02",
                        "hdd18": "6",
                        "forecast_flag": "actual",
                        "location_coverage_pct": "100",
                    },
                    {
                        "period": "2026-05-03",
                        "hdd18": "7",
                        "forecast_flag": "forecast",
                        "location_coverage_pct": "100",
                    },
                ],
                ["period", "hdd18", "forecast_flag", "location_coverage_pct"],
            )

            rows = build_eu_operational_forecast(
                raw,
                processed,
                horizon_days=2,
                recent_window_days=2,
                hdd_sensitivity_twh_d=0.5,
                low_adjustment_twh_d=-1.0,
                high_adjustment_twh_d=1.0,
            )
            output_exists = (processed / "eu_operational_storage_forecast_daily.csv").exists()

        self.assertEqual(len(rows), 2)
        first = rows[0]
        self.assertEqual(first["period"], "2026-05-03")
        self.assertEqual(first["baseline_recent_injection_twh_d"], 2.0)
        self.assertEqual(first["weather_adjustment_twh_d"], -1.0)
        self.assertEqual(first["pipeline_adjustment_twh_d"], 1.0)
        self.assertEqual(first["lng_adjustment_twh_d"], 1.0)
        self.assertEqual(first["baseline_net_injection_twh_d"], 3.0)
        self.assertEqual(first["baseline_storage_twh"], 105.0)
        self.assertEqual(first["low_storage_twh"], 104.0)
        self.assertEqual(first["high_storage_twh"], 106.0)
        self.assertEqual(first["baseline_full_pct"], 52.5)
        self.assertEqual(first["baseline_gap_to_90_twh"], 75.0)
        self.assertEqual(first["input_coverage_status"], "partial")
        self.assertEqual(rows[1]["weather_basis"], "recent HDD reference fallback")
        self.assertEqual(rows[1]["input_coverage_status"], "partial")
        self.assertLess(rows[1]["pipeline_adjustment_twh_d"], first["pipeline_adjustment_twh_d"])
        self.assertLess(rows[1]["lng_adjustment_twh_d"], first["lng_adjustment_twh_d"])
        self.assertTrue(output_exists)

    def test_build_forecast_degrades_gracefully_without_optional_drivers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            processed.mkdir()
            write_csv(
                raw / "agsi_storage_daily.csv",
                [
                    {
                        "scope": "EU",
                        "code": "eu",
                        "gas_day_start": "2026-05-02",
                        "gas_in_storage_twh": "102",
                        "working_gas_volume_twh": "200",
                        "full_pct": "51",
                        "injection_gwh_d": "2000",
                        "withdrawal_gwh_d": "0",
                    }
                ],
                [
                    "scope",
                    "code",
                    "gas_day_start",
                    "gas_in_storage_twh",
                    "working_gas_volume_twh",
                    "full_pct",
                    "injection_gwh_d",
                    "withdrawal_gwh_d",
                ],
            )

            rows = build_eu_operational_forecast(raw, processed, horizon_days=1)

        self.assertEqual(rows[0]["baseline_net_injection_twh_d"], 2.0)
        self.assertEqual(rows[0]["weather_adjustment_twh_d"], 0.0)
        self.assertEqual(rows[0]["pipeline_adjustment_twh_d"], 0.0)
        self.assertEqual(rows[0]["lng_adjustment_twh_d"], 0.0)
        self.assertEqual(rows[0]["input_coverage_status"], "storage only")

    def test_build_forecast_uses_reported_net_withdrawal_when_components_are_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            processed.mkdir()
            write_csv(
                raw / "agsi_storage_daily.csv",
                [
                    {
                        "scope": "EU",
                        "code": "eu",
                        "gas_day_start": "2026-05-20",
                        "gas_in_storage_twh": "102",
                        "working_gas_volume_twh": "200",
                        "full_pct": "51",
                        "withdrawal_gwh_d": "1000",
                        "net_withdrawal_gwh_d": "-2500",
                    }
                ],
                [
                    "scope",
                    "code",
                    "gas_day_start",
                    "gas_in_storage_twh",
                    "working_gas_volume_twh",
                    "full_pct",
                    "injection_gwh_d",
                    "withdrawal_gwh_d",
                    "net_withdrawal_gwh_d",
                ],
            )

            rows = build_eu_operational_forecast(raw, processed, horizon_days=1)

        self.assertEqual(rows[0]["baseline_recent_injection_twh_d"], 2.5)

    def test_build_forecast_does_not_apply_stale_pipeline_or_lng_signals(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            processed.mkdir()
            write_csv(
                raw / "agsi_storage_daily.csv",
                [
                    {
                        "scope": "EU",
                        "code": "eu",
                        "gas_day_start": "2026-05-20",
                        "gas_in_storage_twh": "102",
                        "working_gas_volume_twh": "200",
                        "full_pct": "51",
                        "injection_gwh_d": "2000",
                        "withdrawal_gwh_d": "0",
                    }
                ],
                [
                    "scope",
                    "code",
                    "gas_day_start",
                    "gas_in_storage_twh",
                    "working_gas_volume_twh",
                    "full_pct",
                    "injection_gwh_d",
                    "withdrawal_gwh_d",
                ],
            )
            write_csv(
                raw / "eu_pipeline_flow_daily.csv",
                [{"period": "2026-05-01", "flow_group": "import", "value_twh_d": "12"}],
                ["period", "flow_group", "value_twh_d"],
            )
            write_csv(
                raw / "alsi_lng_daily.csv",
                [{"scope": "EU", "code": "eu", "gas_day_start": "2026-05-01", "sendout_gwh_d": "6000"}],
                ["scope", "code", "gas_day_start", "sendout_gwh_d"],
            )

            rows = build_eu_operational_forecast(raw, processed, horizon_days=1)

        self.assertEqual(rows[0]["pipeline_adjustment_twh_d"], 0.0)
        self.assertEqual(rows[0]["lng_adjustment_twh_d"], 0.0)
        self.assertEqual(rows[0]["input_coverage_status"], "storage only")


if __name__ == "__main__":
    unittest.main()
