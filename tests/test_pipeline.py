import tempfile
import unittest
import sqlite3
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from europe_gas_pipeline.analytics import build_storage_analytics
from europe_gas_pipeline.balance import build_eu_balance
from europe_gas_pipeline.china_gas import (
    build_china_gas_flows_monthly,
    build_china_gas_hub_summary,
    build_china_gas_infrastructure_summary,
)
from europe_gas_pipeline.consolidate import build_consolidated_gas_database
from europe_gas_pipeline.country_storage import build_country_storage_ytd_targets, import_country_storage_from_sqlite, pull_country_storage
from europe_gas_pipeline.data_quality import build_data_quality_report
from europe_gas_pipeline.demand import build_demand_features
from europe_gas_pipeline.eia_client import EiaClient
from europe_gas_pipeline.eia_normalize import eia_fieldnames, normalize_eia_rows
from europe_gas_pipeline.gie_client import GieClient
from europe_gas_pipeline.global_lng_terminals import (
    add_lng_flow_labels,
    build_global_lng_terminal_summary,
    build_key_lng_terminal_map_points,
)
from europe_gas_pipeline.io import read_csv, upsert_csv, write_csv
from europe_gas_pipeline.normalize import normalize_storage
from europe_gas_pipeline.providers import load_dataproviders
from europe_gas_pipeline.price_context import (
    build_market_price_context,
    build_public_price_mark_rows,
    parse_dbnomics_latest_value,
    parse_tankermap_latest_value,
)
from europe_gas_pipeline.refill_pace import build_eu_refill_pace
from europe_gas_pipeline.regional_balance import build_regional_gas_balance
from europe_gas_pipeline.risk_signals import build_storage_price_risk_signals
from europe_gas_pipeline.storage_outlook import build_storage_outlook
from europe_gas_pipeline.us_production import build_us_production_projection
from europe_gas_pipeline.us_storage import build_us_storage_focus


class ProviderTests(unittest.TestCase):
    def test_load_dataproviders_extracts_company_and_facility(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "providers.csv"
            path.write_text(
                '"Country";"Type";"EIC Code";"URL";"Short Name";"Name"\n'
                '"BE";"ASR";"21Z";'
                '"https://agsi.gie.eu/api?country=BE&company=21X&facility=21Z";'
                '"";"UGS Loenhout"\n',
                encoding="utf-8",
            )

            rows = load_dataproviders(path)

        self.assertEqual(rows[0]["country"], "BE")
        self.assertEqual(rows[0]["company_eic"], "21X")
        self.assertEqual(rows[0]["facility_eic"], "21Z")


class NormalizeTests(unittest.TestCase):
    def test_normalize_storage_flattens_agsi_record(self):
        rows = normalize_storage(
            [
                {
                    "name": "EU",
                    "code": "EU",
                    "gasDayStart": "2024-01-01",
                    "gasInStorage": "900",
                    "workingGasVolume": "1100",
                    "full": "81.8",
                    "status": "C",
                }
            ],
            "EU",
            {"type": "eu"},
        )

        self.assertEqual(rows[0]["gas_day_start"], "2024-01-01")
        self.assertEqual(rows[0]["full_pct"], "81.8")


class ClientTests(unittest.TestCase):
    def test_iter_pages_uses_last_page(self):
        client = GieClient("key", calls_per_minute=9999)
        responses = [
            {"last_page": 2, "data": [{"page": 1}]},
            {"last_page": 2, "data": [{"page": 2}]},
        ]

        with patch.object(client, "get", side_effect=responses) as mocked:
            rows = client.iter_pages("https://example.test/api", {"type": "eu"}, 300)

        self.assertEqual(rows, [{"page": 1}, {"page": 2}])
        self.assertEqual(mocked.call_args_list[1].args[1]["page"], 2)


class EiaTests(unittest.TestCase):
    def test_iter_data_uses_offset_and_total(self):
        client = EiaClient("key", calls_per_minute=9999)
        responses = [
            {"response": {"total": "3", "data": [{"period": "2024-01"}, {"period": "2024-02"}]}},
            {"response": {"total": "3", "data": [{"period": "2024-03"}]}},
        ]

        with patch.object(client, "get", side_effect=responses) as mocked:
            rows = client.iter_data("natural-gas/stor/wkly", [("data[]", "value")], page_size=2)

        self.assertEqual([row["period"] for row in rows], ["2024-01", "2024-02", "2024-03"])
        self.assertEqual(mocked.call_args_list[0].args[0], "natural-gas/stor/wkly/data")
        self.assertIn(("offset", 2), mocked.call_args_list[1].args[1])

    def test_normalize_eia_rows_adds_route_and_frequency(self):
        rows = normalize_eia_rows(
            [{"period": "2026-05-01", "series": "NW2_EPG0_SWO_R48_BCF", "value": "2205"}],
            "natural-gas/stor/wkly",
            "weekly",
        )

        self.assertEqual(rows[0]["route"], "natural-gas/stor/wkly")
        self.assertEqual(rows[0]["frequency"], "weekly")
        self.assertEqual(eia_fieldnames(rows)[:4], ["route", "frequency", "period", "series"])

    def test_eia_client_redacts_api_key_from_errors(self):
        client = EiaClient("secret-key", calls_per_minute=9999, max_retries=0)

        with patch("europe_gas_pipeline.eia_client.urlopen", side_effect=URLError("offline")):
            with self.assertRaises(RuntimeError) as raised:
                client.get("natural-gas/stor/wkly")

        message = str(raised.exception)
        self.assertNotIn("secret-key", message)
        self.assertIn("api_key=REDACTED", message)


class IoTests(unittest.TestCase):
    def test_upsert_csv_updates_existing_key_and_keeps_new_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rows.csv"
            fields = ["id", "gas_day_start", "value"]
            write_csv(
                path,
                [
                    {"id": "EU", "gas_day_start": "2024-01-01", "value": "old"},
                    {"id": "DE", "gas_day_start": "2024-01-01", "value": "keep"},
                ],
                fields,
            )

            rows = upsert_csv(
                path,
                [
                    {"id": "EU", "gas_day_start": "2024-01-01", "value": "new"},
                    {"id": "EU", "gas_day_start": "2024-01-02", "value": "add"},
                ],
                fields,
                ["id", "gas_day_start"],
            )

        self.assertEqual(len(rows), 3)
        by_key = {(row["id"], row["gas_day_start"]): row["value"] for row in rows}
        self.assertEqual(by_key[("EU", "2024-01-01")], "new")
        self.assertEqual(by_key[("DE", "2024-01-01")], "keep")
        self.assertEqual(by_key[("EU", "2024-01-02")], "add")


class AnalyticsTests(unittest.TestCase):
    def test_build_storage_analytics_adds_yoy_delta(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw.csv"
            out = Path(tmp) / "analytics.csv"
            fields = [
                "scope",
                "country",
                "code",
                "name",
                "gas_day_start",
                "gas_in_storage_twh",
                "working_gas_volume_twh",
                "full_pct",
                "injection_gwh_d",
                "withdrawal_gwh_d",
                "net_withdrawal_gwh_d",
            ]
            write_csv(
                raw,
                [
                    {
                        "scope": "EU",
                        "country": "",
                        "code": "EU",
                        "name": "EU",
                        "gas_day_start": "2023-01-01",
                        "gas_in_storage_twh": "700",
                        "full_pct": "70",
                    },
                    {
                        "scope": "EU",
                        "country": "",
                        "code": "EU",
                        "name": "EU",
                        "gas_day_start": "2024-01-01",
                        "gas_in_storage_twh": "800",
                        "full_pct": "80",
                    },
                ],
                fields,
            )

            build_storage_analytics(raw, out)
            rows = read_csv(out)

        self.assertEqual(rows[1]["gas_in_storage_yoy_delta_twh"], "100.0")
        self.assertEqual(rows[1]["gas_in_storage_seasonal_avg_twh"], "700.0")
        self.assertEqual(rows[1]["gas_in_storage_vs_seasonal_twh"], "100.0")
        self.assertEqual(rows[1]["full_vs_seasonal_pct"], "10.0")

    def test_build_storage_analytics_adds_trading_signal_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw.csv"
            out = Path(tmp) / "analytics.csv"
            fields = [
                "scope",
                "country",
                "code",
                "name",
                "gas_day_start",
                "gas_in_storage_twh",
                "working_gas_volume_twh",
                "full_pct",
                "injection_gwh_d",
                "withdrawal_gwh_d",
                "net_withdrawal_gwh_d",
            ]
            rows = []
            for year, storage, full in [
                (2021, 600, 60),
                (2022, 650, 65),
                (2023, 700, 70),
                (2024, 750, 75),
                (2025, 800, 80),
                (2026, 850, 85),
            ]:
                rows.append(
                    {
                        "scope": "EU",
                        "country": "",
                        "code": "EU",
                        "name": "EU",
                        "gas_day_start": f"{year}-05-01",
                        "gas_in_storage_twh": str(storage),
                        "working_gas_volume_twh": "1000",
                        "full_pct": str(full),
                        "injection_gwh_d": "4000",
                        "withdrawal_gwh_d": "500",
                        "net_withdrawal_gwh_d": "-3500",
                    }
                )
            write_csv(raw, rows, fields)

            build_storage_analytics(raw, out)
            output = read_csv(out)

        latest = output[-1]
        self.assertEqual(latest["gas_in_storage_p10_twh"], "620.0")
        self.assertEqual(latest["gas_in_storage_p90_twh"], "780.0")
        self.assertEqual(latest["storage_percentile_rank"], "100.0")
        self.assertEqual(latest["net_injection_twh_d"], "3.5")
        self.assertEqual(latest["days_to_90pct_at_7d_rate"], "14.286")
        self.assertEqual(latest["storage_signal"], "above seasonal range")
        self.assertEqual(latest["market_bias"], "bearish storage signal")
        self.assertIn("TTF", latest["trading_implication"])


class ConsolidateTests(unittest.TestCase):
    def test_build_consolidated_gas_database_combines_gie_and_eia(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            write_csv(
                raw / "agsi_storage_daily.csv",
                [
                    {
                        "scope": "EU",
                        "code": "eu",
                        "name": "EU",
                        "gas_day_start": "2026-05-01",
                        "gas_in_storage_twh": "374.3",
                        "full_pct": "33.1",
                    }
                ],
                ["scope", "code", "name", "gas_day_start", "gas_in_storage_twh", "full_pct"],
            )
            write_csv(
                raw / "eia_natural_gas_storage_weekly.csv",
                [
                    {
                        "route": "natural-gas/stor/wkly",
                        "frequency": "weekly",
                        "period": "2026-05-01",
                        "duoarea": "R48",
                        "area-name": "Lower 48",
                        "series": "NW2_EPG0_SWO_R48_BCF",
                        "series-description": "Weekly Lower 48 storage",
                        "value": "2205",
                        "units": "BCF",
                    }
                ],
                [
                    "route",
                    "frequency",
                    "period",
                    "duoarea",
                    "area-name",
                    "series",
                    "series-description",
                    "value",
                    "units",
                ],
            )

            rows = build_consolidated_gas_database(raw, processed)
            self.assertTrue((processed / "consolidated_gas_database.csv").exists())
            self.assertTrue((processed / "consolidated_gas_database.sqlite").exists())

            datasets = {row["dataset"] for row in rows}
            self.assertIn("AGSI storage", datasets)
            self.assertIn("EIA weekly natural gas storage", datasets)

    def test_build_consolidated_gas_database_applies_date_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            write_csv(
                raw / "eia_natural_gas_storage_weekly.csv",
                [
                    {
                        "route": "natural-gas/stor/wkly",
                        "frequency": "weekly",
                        "period": "2021-05-07",
                        "series": "old",
                        "value": "1",
                    },
                    {
                        "route": "natural-gas/stor/wkly",
                        "frequency": "weekly",
                        "period": "2021-05-14",
                        "series": "keep",
                        "value": "2",
                    },
                ],
                ["route", "frequency", "period", "series", "value"],
            )

            rows = build_consolidated_gas_database(raw, processed, start="2021-05-12", end="2021-05-31")

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["series"], "keep")


class DataQualityTests(unittest.TestCase):
    def test_build_data_quality_report_tracks_coverage_and_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            processed.mkdir()
            write_csv(
                raw / "agsi_storage_daily.csv",
                [
                    {"scope": "EU", "country": "", "code": "eu", "gas_day_start": "2026-05-01", "gas_in_storage_twh": "390"},
                    {"scope": "EU", "country": "", "code": "eu", "gas_day_start": "2026-05-01", "gas_in_storage_twh": "391"},
                    {"scope": "EU", "country": "", "code": "eu", "gas_day_start": "2026-05-03", "gas_in_storage_twh": "397"},
                ],
                ["scope", "country", "code", "gas_day_start", "gas_in_storage_twh"],
            )

            rows = build_data_quality_report(raw, processed, as_of="2026-05-04")
            self.assertTrue((processed / "data_quality_report.csv").exists())

        report = {row["source_file"]: row for row in rows}
        self.assertEqual(report["agsi_storage_daily.csv"]["row_count"], 3)
        self.assertEqual(report["agsi_storage_daily.csv"]["min_period"], "2026-05-01")
        self.assertEqual(report["agsi_storage_daily.csv"]["max_period"], "2026-05-03")
        self.assertEqual(report["agsi_storage_daily.csv"]["missing_daily_periods"], 1)
        self.assertEqual(report["agsi_storage_daily.csv"]["duplicate_key_rows"], 1)


class BalanceTests(unittest.TestCase):
    def test_build_eu_balance_combines_storage_and_lng_stock_changes(self):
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
                        "gas_in_storage_twh": "390",
                        "injection_gwh_d": "3000",
                        "withdrawal_gwh_d": "200",
                        "full_pct": "34",
                    },
                    {
                        "scope": "EU",
                        "code": "eu",
                        "gas_day_start": "2026-05-02",
                        "gas_in_storage_twh": "394",
                        "injection_gwh_d": "3500",
                        "withdrawal_gwh_d": "100",
                        "full_pct": "35",
                    },
                ],
                ["scope", "code", "gas_day_start", "gas_in_storage_twh", "injection_gwh_d", "withdrawal_gwh_d", "full_pct"],
            )
            write_csv(
                raw / "alsi_lng_daily.csv",
                [
                    {"scope": "EU", "code": "eu", "gas_day_start": "2026-05-01", "inventory_gwh": "30000", "sendout_gwh_d": "3600"},
                    {"scope": "EU", "code": "eu", "gas_day_start": "2026-05-02", "inventory_gwh": "31000", "sendout_gwh_d": "3700"},
                ],
                ["scope", "code", "gas_day_start", "inventory_gwh", "sendout_gwh_d"],
            )

            rows = build_eu_balance(raw, processed)
            self.assertTrue((processed / "eu_gas_balance_daily.csv").exists())

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["period"], "2026-05-02")
        self.assertEqual(rows[1]["storage_change_twh"], 4.0)
        self.assertEqual(rows[1]["net_storage_injection_twh_d"], 3.4)
        self.assertEqual(rows[1]["lng_inventory_change_twh"], 1.0)
        self.assertEqual(rows[1]["lng_sendout_twh_d"], 3.7)

    def test_build_eu_balance_uses_optional_flow_and_monthly_demand_inputs(self):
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
                        "gas_in_storage_twh": "390",
                        "injection_gwh_d": "3000",
                        "withdrawal_gwh_d": "200",
                        "full_pct": "34",
                    }
                ],
                ["scope", "code", "gas_day_start", "gas_in_storage_twh", "injection_gwh_d", "withdrawal_gwh_d", "full_pct"],
            )
            write_csv(
                raw / "alsi_lng_daily.csv",
                [{"scope": "EU", "code": "eu", "gas_day_start": "2026-05-01", "inventory_gwh": "30000", "sendout_gwh_d": "3600"}],
                ["scope", "code", "gas_day_start", "inventory_gwh", "sendout_gwh_d"],
            )
            write_csv(
                raw / "eu_pipeline_flow_daily.csv",
                [
                    {"period": "2026-05-01", "flow_group": "import", "value_gwh_d": "5000"},
                    {"period": "2026-05-01", "flow_group": "export", "value_gwh_d": "500"},
                    {"period": "2026-05-01", "flow_group": "production", "value_gwh_d": "300"},
                ],
                ["period", "flow_group", "value_gwh_d"],
            )
            write_csv(
                raw / "eurostat_gas_demand_monthly.csv",
                [{"period": "2026-05", "demand_twh": "62"}],
                ["period", "demand_twh"],
            )

            rows = build_eu_balance(raw, processed)

        self.assertEqual(rows[0]["pipeline_imports_twh_d"], 5.0)
        self.assertEqual(rows[0]["pipeline_exports_twh_d"], 0.5)
        self.assertEqual(rows[0]["domestic_production_twh_d"], 0.3)
        self.assertEqual(rows[0]["eurostat_demand_twh_d"], 2.0)
        self.assertEqual(rows[0]["total_observed_supply_twh_d"], 9.1)
        self.assertEqual(rows[0]["apparent_market_balance_twh_d"], 3.6)


class DemandTests(unittest.TestCase):
    def test_build_demand_features_merges_weather_and_estimates_weather_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            processed = root / "processed"
            processed.mkdir()
            balance = processed / "eu_gas_balance_daily.csv"
            weather = processed / "weather_daily.csv"
            write_csv(
                balance,
                [
                    {
                        "period": "2026-05-01",
                        "storage_change_twh": "4",
                        "net_storage_injection_twh_d": "3.4",
                        "lng_sendout_twh_d": "3.7",
                    }
                ],
                ["period", "storage_change_twh", "net_storage_injection_twh_d", "lng_sendout_twh_d"],
            )
            write_csv(
                weather,
                [
                    {"period": "2026-05-01", "country": "DE", "hdd": "8", "cdd": "0"},
                    {"period": "2026-05-01", "country": "FR", "hdd": "4", "cdd": "1"},
                ],
                ["period", "country", "hdd", "cdd"],
            )

            rows = build_demand_features(
                balance,
                weather,
                processed / "eu_demand_features_daily.csv",
                hdd_sensitivity_twh=0.1,
                cdd_sensitivity_twh=0.02,
            )
            self.assertTrue((processed / "eu_demand_features_daily.csv").exists())

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["hdd"], 6.0)
        self.assertEqual(rows[0]["cdd"], 0.5)
        self.assertEqual(rows[0]["weather_demand_index_twh_d"], 0.61)
        self.assertEqual(rows[0]["supply_available_to_market_twh_d"], 0.3)

    def test_build_demand_features_prefers_eurostat_demand_for_residual(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            processed = root / "processed"
            processed.mkdir()
            balance = processed / "eu_gas_balance_daily.csv"
            weather = processed / "weather_daily.csv"
            write_csv(
                balance,
                [
                    {
                        "period": "2026-05-01",
                        "eurostat_demand_twh_d": "2",
                        "net_storage_injection_twh_d": "3.4",
                        "lng_sendout_twh_d": "3.7",
                    }
                ],
                ["period", "eurostat_demand_twh_d", "net_storage_injection_twh_d", "lng_sendout_twh_d"],
            )
            write_csv(
                weather,
                [{"period": "2026-05-01", "country": "DE", "hdd": "6", "cdd": "0.5"}],
                ["period", "country", "hdd", "cdd"],
            )

            rows = build_demand_features(
                balance,
                weather,
                processed / "eu_demand_features_daily.csv",
                hdd_sensitivity_twh=0.1,
                cdd_sensitivity_twh=0.02,
            )

        self.assertEqual(rows[0]["eurostat_demand_twh_d"], 2.0)
        self.assertEqual(rows[0]["demand_residual_proxy_twh_d"], 1.39)


class RegionalBalanceTests(unittest.TestCase):
    def test_build_regional_gas_balance_combines_eu_us_and_china_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            processed = root / "processed"
            raw = root / "raw"
            processed.mkdir()
            raw.mkdir()
            write_csv(
                processed / "eu_gas_balance_daily.csv",
                [
                    {
                        "period": "2026-05-01",
                        "domestic_production_twh_d": "1.0",
                        "pipeline_imports_twh_d": "2.0",
                        "pipeline_exports_twh_d": "0.5",
                        "lng_sendout_twh_d": "1.2",
                        "eurostat_demand_twh_d": "3.0",
                        "net_storage_injection_twh_d": "0.7",
                        "apparent_market_balance_twh_d": "0.0",
                    },
                    {
                        "period": "2026-05-02",
                        "domestic_production_twh_d": "1.2",
                        "pipeline_imports_twh_d": "2.2",
                        "pipeline_exports_twh_d": "0.4",
                        "lng_sendout_twh_d": "1.0",
                        "eurostat_demand_twh_d": "3.1",
                        "net_storage_injection_twh_d": "0.8",
                        "apparent_market_balance_twh_d": "0.1",
                    },
                ],
                [
                    "period",
                    "domestic_production_twh_d",
                    "pipeline_imports_twh_d",
                    "pipeline_exports_twh_d",
                    "lng_sendout_twh_d",
                    "eurostat_demand_twh_d",
                    "net_storage_injection_twh_d",
                    "apparent_market_balance_twh_d",
                ],
            )
            write_csv(
                processed / "us_production_projection_monthly.csv",
                [
                    {
                        "period": "2026-05",
                        "production_metric": "Dry Production",
                        "scenario": "actual",
                        "production_twh_d": "30",
                    }
                ],
                ["period", "production_metric", "scenario", "production_twh_d"],
            )
            write_csv(
                raw / "eia_natural_gas_imports_monthly.csv",
                [
                    {"period": "2026-05", "process": "IRP", "duoarea": "NUS-Z00", "value": "31000", "units": "MMCF"},
                    {"period": "2026-05", "process": "IML", "duoarea": "NUS-Z00", "value": "3100", "units": "MMCF"},
                ],
                ["period", "process", "duoarea", "value", "units"],
            )
            write_csv(
                raw / "eia_natural_gas_exports_monthly.csv",
                [
                    {"period": "2026-05", "process": "ENP", "duoarea": "NUS-Z00", "value": "62000", "units": "MMCF"},
                    {"period": "2026-05", "process": "ENG", "duoarea": "NUS-Z00", "value": "93000", "units": "MMCF"},
                ],
                ["period", "process", "duoarea", "value", "units"],
            )
            write_csv(
                raw / "eia_natural_gas_storage_monthly.csv",
                [
                    {"period": "2026-05", "process": "SAI", "duoarea": "NUS", "value": "31000", "units": "MMCF"},
                    {"period": "2026-05", "process": "SAW", "duoarea": "NUS", "value": "15500", "units": "MMCF"},
                ],
                ["period", "process", "duoarea", "value", "units"],
            )
            write_csv(
                processed / "china_gas_flows_monthly.csv",
                [
                    {"period": "2026-05", "flow_group": "LNG imports", "value_bcm": "5"},
                    {"period": "2026-05", "flow_group": "Pipeline imports", "value_bcm": "4"},
                    {"period": "2026-05", "flow_group": "LNG exports", "value_bcm": "1"},
                    {"period": "2026-05", "flow_group": "Observed demand", "value_bcm": "20"},
                    {"period": "2026-05", "flow_group": "Stock change", "value_bcm": "2"},
                ],
                ["period", "flow_group", "value_bcm"],
            )

            rows = build_regional_gas_balance(raw, processed)

        by_region = {(row["region"], row["period"]): row for row in rows}
        self.assertEqual(by_region[("EU", "2026-05")]["production_twh_d"], 1.1)
        self.assertEqual(by_region[("EU", "2026-05")]["balance_residual_twh_d"], 0.05)
        self.assertAlmostEqual(by_region[("US", "2026-05")]["pipeline_imports_twh_d"], 0.293072, places=6)
        self.assertAlmostEqual(by_region[("US", "2026-05")]["lng_exports_twh_d"], 0.879215, places=6)
        self.assertEqual(by_region[("China", "2026-05")]["lng_imports_twh_d"], 1.837302)
        self.assertEqual(by_region[("China", "2026-05")]["demand_proxy_twh_d"], 7.349208)


class RefillPaceTests(unittest.TestCase):
    def test_build_eu_refill_pace_adds_required_pace_and_target_risk(self):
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
                        "gas_day_start": "2025-05-01",
                        "gas_in_storage_twh": "600",
                        "working_gas_volume_twh": "1000",
                        "full_pct": "60",
                        "injection_gwh_d": "4000",
                        "withdrawal_gwh_d": "1000",
                    },
                    {
                        "scope": "EU",
                        "code": "eu",
                        "gas_day_start": "2026-05-01",
                        "gas_in_storage_twh": "500",
                        "working_gas_volume_twh": "1000",
                        "full_pct": "50",
                        "injection_gwh_d": "3000",
                        "withdrawal_gwh_d": "1000",
                    },
                    {
                        "scope": "EU",
                        "code": "eu",
                        "gas_day_start": "2026-05-02",
                        "gas_in_storage_twh": "502",
                        "working_gas_volume_twh": "1000",
                        "full_pct": "50.2",
                        "injection_gwh_d": "3500",
                        "withdrawal_gwh_d": "500",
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

            rows = build_eu_refill_pace(raw, processed, current_year=2026, target_month=11, target_day=1)

        latest = rows[-1]
        self.assertEqual(latest["period"], "2026-05-02")
        self.assertEqual(latest["net_injection_7d_twh_d"], 2.5)
        self.assertEqual(latest["normal_net_injection_twh_d"], 3.0)
        self.assertEqual(latest["required_90_twh_d"], 2.174863)
        self.assertEqual(latest["required_95_twh_d"], 2.448087)
        self.assertEqual(latest["days_to_90_at_30d_rate"], 159.2)
        self.assertEqual(latest["target_90_status"], "on track")


class PriceContextTests(unittest.TestCase):
    def test_parse_public_price_sources_normalizes_tankermap_and_ice_ttf_marks(self):
        ttf_html = 'The latest value shown on this page is $590.45. The latest chart bar is 2026-06-04.'
        jkm_html = 'The latest value shown on this page is $664.45. The latest chart bar is 2026-06-04.'
        winter_payload = {
            "series": {
                "docs": [
                    {
                        "period": ["2026-06-02", "2026-06-03"],
                        "value": [45.566, 46.664],
                    }
                ]
            }
        }

        ttf = parse_tankermap_latest_value(ttf_html)
        jkm = parse_tankermap_latest_value(jkm_html)
        winter = parse_dbnomics_latest_value(winter_payload)
        rows = build_public_price_mark_rows(ttf, jkm, winter, eurusd=1.09)

        by_key = {(row["marker"], row["contract"]): row for row in rows}
        self.assertEqual(ttf["period"], "2026-06-04")
        self.assertAlmostEqual(by_key[("TTF", "front_month")]["price_usd_mmbtu"], 16.719682, places=6)
        self.assertAlmostEqual(by_key[("JKM", "front_month")]["price_usd_mmbtu"], 18.815129, places=6)
        self.assertAlmostEqual(by_key[("TTF", "winter")]["price_usd_mmbtu"], 14.906697, places=6)
        self.assertIn("Winter observation date 2026-06-03", by_key[("TTF", "winter")]["source_notes"])

    def test_build_market_price_context_adds_henry_hub_and_optional_global_spreads(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            processed.mkdir()
            write_csv(
                raw / "eia_natural_gas_prices_weekly.csv",
                [
                    {"period": "2026-05-01", "process": "PE1", "series": "RNGC1", "value": "3.00", "units": "$/MMBTU"},
                    {"period": "2026-05-01", "process": "PE4", "series": "RNGC4", "value": "3.40", "units": "$/MMBTU"},
                    {"period": "2026-05-01", "process": "PS0", "series": "RNGWHHD", "value": "2.80", "units": "$/MMBTU"},
                ],
                ["period", "process", "series", "value", "units"],
            )
            write_csv(
                raw / "global_gas_prices.csv",
                [
                    {"period": "2026-05-01", "marker": "TTF", "contract": "front_month", "price_usd_mmbtu": "10.0"},
                    {"period": "2026-05-01", "marker": "TTF", "contract": "winter", "price_usd_mmbtu": "12.0"},
                    {"period": "2026-05-01", "marker": "JKM", "contract": "front_month", "price_usd_mmbtu": "11.5"},
                ],
                ["period", "marker", "contract", "price_usd_mmbtu"],
            )

            rows = build_market_price_context(raw, processed)

        by_signal = {row["signal"]: row for row in rows}
        self.assertEqual(by_signal["Henry Hub front-month"]["value_usd_mmbtu"], 3.0)
        self.assertEqual(by_signal["Henry Hub C4-C1 spread"]["value_usd_mmbtu"], 0.4)
        self.assertEqual(by_signal["TTF winter-front spread"]["value_usd_mmbtu"], 2.0)
        self.assertEqual(by_signal["JKM vs TTF front-month"]["value_usd_mmbtu"], 1.5)
        self.assertEqual(by_signal["TTF-HH front-month spread"]["value_usd_mmbtu"], 7.0)

    def test_build_market_price_context_uses_latest_henry_hub_for_newer_public_ttf_marks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            processed.mkdir()
            write_csv(
                raw / "eia_natural_gas_prices_weekly.csv",
                [{"period": "2026-05-01", "process": "PS0", "series": "RNGWHHD", "value": "2.80", "units": "$/MMBTU"}],
                ["period", "process", "series", "value", "units"],
            )
            write_csv(
                raw / "global_gas_prices.csv",
                [
                    {"period": "2026-06-04", "marker": "TTF", "contract": "front_month", "price_usd_mmbtu": "16.7"},
                    {"period": "2026-06-04", "marker": "TTF", "contract": "winter", "price_usd_mmbtu": "14.9"},
                    {"period": "2026-06-04", "marker": "JKM", "contract": "front_month", "price_usd_mmbtu": "18.8"},
                ],
                ["period", "marker", "contract", "price_usd_mmbtu"],
            )

            rows = build_market_price_context(raw, processed)

        by_signal = {row["signal"]: row for row in rows if row["period"] == "2026-06-04"}
        self.assertEqual(by_signal["TTF winter-front spread"]["value_usd_mmbtu"], -1.8)
        self.assertEqual(by_signal["JKM vs TTF front-month"]["value_usd_mmbtu"], 2.1)
        self.assertEqual(by_signal["TTF-HH front-month spread"]["value_usd_mmbtu"], 13.9)
        self.assertIn("latest available Henry Hub", by_signal["TTF-HH front-month spread"]["source_notes"])


class RiskSignalTests(unittest.TestCase):
    def test_build_storage_price_risk_signals_combines_storage_refill_country_and_price_context(self):
        rows = build_storage_price_risk_signals(
            analytics_rows=[
                {
                    "scope": "EU",
                    "gas_day_start": "2026-05-10",
                    "storage_signal": "below seasonal range",
                    "market_bias": "bullish storage signal",
                    "gas_in_storage_vs_seasonal_twh": "-180",
                    "storage_percentile_rank": "0",
                    "trading_implication": "Raises TTF winter risk.",
                }
            ],
            refill_rows=[
                {
                    "period": "2026-05-10",
                    "target_90_status": "requires faster injections",
                    "net_injection_30d_twh_d": "2.0",
                    "required_90_twh_d": "3.0",
                    "baseline_target_miss_probability": "1",
                }
            ],
            country_target_rows=[
                {
                    "country": "DE",
                    "name": "Germany",
                    "period": "2026-05-10",
                    "is_current_year": "true",
                    "country_refill_status": "high refill risk",
                    "country_risk_score": "88",
                    "target_gap_twh": "80",
                },
                {
                    "country": "FR",
                    "name": "France",
                    "period": "2026-05-10",
                    "is_current_year": "true",
                    "country_refill_status": "watch",
                    "country_risk_score": "40",
                    "target_gap_twh": "20",
                },
            ],
            price_context_rows=[
                {"period": "2026-05-01", "signal": "TTF-HH front-month spread", "value_usd_mmbtu": "3.5"},
                {"period": "2026-05-01", "signal": "JKM vs TTF front-month", "value_usd_mmbtu": "1.5"},
            ],
        )

        by_signal = {row["signal"]: row for row in rows}
        self.assertEqual(by_signal["EU storage regime"]["bias"], "bullish TTF risk")
        self.assertEqual(by_signal["EU refill trajectory"]["status"], "requires faster injections")
        self.assertIn("Germany", by_signal["Country storage stress"]["evidence"])
        self.assertEqual(by_signal["LNG price pull"]["status"], "Asia premium / Europe competition")
        self.assertEqual(by_signal["TTF winter risk read"]["status"], "high bullish risk")
        self.assertGreater(by_signal["TTF winter risk read"]["risk_score"], 3)


class CountryStorageTests(unittest.TestCase):
    def test_import_country_storage_from_sqlite_writes_normalized_storage_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "agsi_storage.db"
            output = root / "country_storage.csv"
            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    """
                    CREATE TABLE storage_daily (
                        gas_day TEXT,
                        country_code TEXT,
                        country_name TEXT,
                        gas_in_storage_twh REAL,
                        working_gas_vol_twh REAL,
                        contracted_cap_twh REAL,
                        available_cap_twh REAL,
                        injection_gwh REAL,
                        withdrawal_gwh REAL,
                        net_withdrawal_gwh REAL,
                        injection_cap_gwh REAL,
                        withdrawal_cap_gwh REAL,
                        consumption_gwh REAL,
                        consumption_full_pct REAL,
                        covered_cap_pct TEXT,
                        full_pct REAL,
                        trend_pct REAL,
                        status TEXT,
                        updated_at TEXT
                    )
                    """
                )
                conn.execute(
                    "INSERT INTO storage_daily VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        "2026-05-01",
                        "DE",
                        "Germany",
                        70.0,
                        250.0,
                        190.0,
                        60.0,
                        300.0,
                        10.0,
                        -290.0,
                        4000.0,
                        7000.0,
                        900.0,
                        7.8,
                        "100",
                        28.0,
                        0.1,
                        "C",
                        "2026-05-01 12:00:00",
                    ),
                )

            rows = import_country_storage_from_sqlite(db_path, output)
            self.assertTrue(output.exists())

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["scope"], "country")
        self.assertEqual(rows[0]["country"], "DE")
        self.assertEqual(rows[0]["gas_day_start"], "2026-05-01")
        self.assertEqual(rows[0]["gas_in_storage_twh"], 70.0)

    def test_build_country_storage_ytd_targets_adds_nov_target_gap(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            processed.mkdir()
            write_csv(
                raw / "agsi_storage_country_daily.csv",
                [
                    {
                        "scope": "country",
                        "country": "DE",
                        "name": "Germany",
                        "gas_day_start": "2025-05-01",
                        "gas_in_storage_twh": "120",
                        "working_gas_volume_twh": "200",
                        "full_pct": "60",
                    },
                    {
                        "scope": "country",
                        "country": "DE",
                        "name": "Germany",
                        "gas_day_start": "2025-11-01",
                        "gas_in_storage_twh": "190",
                        "working_gas_volume_twh": "200",
                        "full_pct": "95",
                    },
                    {
                        "scope": "country",
                        "country": "DE",
                        "name": "Germany",
                        "gas_day_start": "2026-05-01",
                        "gas_in_storage_twh": "100",
                        "working_gas_volume_twh": "200",
                        "full_pct": "50",
                    },
                ],
                ["scope", "country", "name", "gas_day_start", "gas_in_storage_twh", "working_gas_volume_twh", "full_pct"],
            )

            rows = build_country_storage_ytd_targets(raw, processed, current_year=2026, target_month=11, target_day=1, target_full_pct=90)
            self.assertTrue((processed / "country_storage_ytd_targets.csv").exists())

        latest = [row for row in rows if row["country"] == "DE" and row["year"] == 2026][0]
        prior = [row for row in rows if row["country"] == "DE" and row["year"] == 2025 and row["month_day"] == "11-01"][0]
        self.assertEqual(latest["is_current_year"], "true")
        self.assertEqual(latest["target_date"], "2026-11-01")
        self.assertEqual(latest["target_full_pct"], 90)
        self.assertEqual(latest["target_storage_twh"], 180.0)
        self.assertEqual(latest["target_gap_twh"], 80.0)
        self.assertEqual(latest["target_gap_pct"], 40.0)
        self.assertEqual(prior["target_gap_pct"], -5.0)

    def test_build_country_storage_ytd_targets_adds_country_risk_ranking_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            processed.mkdir()
            rows = []
            for year, storage in [(2021, 130), (2022, 140), (2023, 150), (2024, 160), (2025, 170)]:
                rows.append(
                    {
                        "scope": "country",
                        "country": "DE",
                        "name": "Germany",
                        "gas_day_start": f"{year}-05-01",
                        "gas_in_storage_twh": str(storage),
                        "working_gas_volume_twh": "200",
                        "full_pct": str(storage / 2),
                    }
                )
            rows.extend(
                [
                    {
                        "scope": "country",
                        "country": "DE",
                        "name": "Germany",
                        "gas_day_start": "2026-05-01",
                        "gas_in_storage_twh": "100",
                        "working_gas_volume_twh": "200",
                        "full_pct": "50",
                    },
                    {
                        "scope": "country",
                        "country": "FR",
                        "name": "France",
                        "gas_day_start": "2026-05-01",
                        "gas_in_storage_twh": "120",
                        "working_gas_volume_twh": "150",
                        "full_pct": "80",
                    },
                ]
            )
            write_csv(
                raw / "agsi_storage_country_daily.csv",
                rows,
                ["scope", "country", "name", "gas_day_start", "gas_in_storage_twh", "working_gas_volume_twh", "full_pct"],
            )

            output = build_country_storage_ytd_targets(raw, processed, current_year=2026, target_month=11, target_day=1, target_full_pct=90)

        by_country = {row["country"]: row for row in output if row["is_current_year"] == "true"}
        self.assertEqual(by_country["DE"]["country_seasonal_signal"], "below seasonal range")
        self.assertEqual(by_country["DE"]["country_storage_percentile_rank"], 0.0)
        self.assertEqual(by_country["DE"]["country_vs_5y_avg_twh"], -50.0)
        self.assertEqual(by_country["DE"]["required_refill_twh_d"], 0.434783)
        self.assertEqual(by_country["DE"]["country_refill_status"], "high refill risk")
        self.assertGreater(by_country["DE"]["country_risk_score"], by_country["FR"]["country_risk_score"])

    def test_pull_country_storage_writes_country_file(self):
        calls = []

        class FakeClient:
            def iter_pages(self, base_url, params, page_size):
                calls.append((base_url, params, page_size))
                return [
                    {
                        "name": "Germany",
                        "code": "DE",
                        "gasDayStart": params["from"],
                        "gasInStorage": "70",
                        "workingGasVolume": "250",
                        "full": "28",
                    }
                ]

        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw"
            rows = pull_country_storage(
                FakeClient(),
                "https://agsi.test/api",
                raw,
                ["DE", "FR"],
                from_date="2026-05-01",
                to_date="2026-05-02",
                page_size=300,
                replace=True,
            )

        self.assertEqual(len(rows), 2)
        self.assertEqual([call[1]["country"] for call in calls], ["DE", "FR"])
        self.assertEqual(rows[0]["scope"], "country")
        self.assertEqual(rows[0]["country"], "DE")


class UsStorageTests(unittest.TestCase):
    def test_build_us_storage_focus_extracts_lower48_and_regions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            processed.mkdir()
            write_csv(
                raw / "eia_natural_gas_storage_weekly.csv",
                [
                    {
                        "period": "2026-05-01",
                        "duoarea": "R48",
                        "series": "NW2_EPG0_SWO_R48_BCF",
                        "series-description": "Weekly Lower 48 storage",
                        "process": "SWO",
                        "process-name": "Underground Storage - Working Gas",
                        "value": "2205",
                        "units": "BCF",
                    },
                    {
                        "period": "2026-05-01",
                        "duoarea": "R33",
                        "series": "NW2_EPG0_SSO_R33_BCF",
                        "series-description": "Weekly South Central Salt storage",
                        "process": "SSO",
                        "process-name": "Salt Underground Storage - Working Gas",
                        "value": "300",
                        "units": "BCF",
                    },
                ],
                ["period", "duoarea", "series", "series-description", "process", "process-name", "value", "units"],
            )

            rows = build_us_storage_focus(raw, processed)
            self.assertTrue((processed / "us_storage_weekly.csv").exists())

        lower48 = rows[0]
        self.assertEqual(len(rows), 2)
        self.assertEqual(lower48["market"], "US")
        self.assertEqual(lower48["region"], "Lower 48")
        self.assertEqual(lower48["storage_type"], "total")
        self.assertEqual(lower48["working_gas_bcf"], 2205.0)
        self.assertAlmostEqual(lower48["working_gas_twh"], 646.223359)


class UsProductionTests(unittest.TestCase):
    def test_build_us_production_projection_normalizes_and_projects_dry_gas(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            processed.mkdir()
            write_csv(
                raw / "eia_natural_gas_production_monthly.csv",
                [
                    {
                        "route": "natural-gas/prod/sum",
                        "frequency": "monthly",
                        "period": "2026-01",
                        "duoarea": "NUS",
                        "area-name": "U.S.",
                        "process": "FPD",
                        "process-name": "Dry Production",
                        "series": "N9070US2",
                        "series-description": "U.S. Dry Natural Gas Production (MMcf)",
                        "value": "3100000",
                        "units": "MMCF",
                    },
                    {
                        "route": "natural-gas/prod/sum",
                        "frequency": "monthly",
                        "period": "2026-02",
                        "duoarea": "NUS",
                        "area-name": "U.S.",
                        "process": "FPD",
                        "process-name": "Dry Production",
                        "series": "N9070US2",
                        "series-description": "U.S. Dry Natural Gas Production (MMcf)",
                        "value": "2912000",
                        "units": "MMCF",
                    },
                    {
                        "route": "natural-gas/prod/sum",
                        "frequency": "monthly",
                        "period": "2026-03",
                        "duoarea": "NUS",
                        "area-name": "U.S.",
                        "process": "FPD",
                        "process-name": "Dry Production",
                        "series": "N9070US2",
                        "series-description": "U.S. Dry Natural Gas Production (MMcf)",
                        "value": "3224000",
                        "units": "MMCF",
                    },
                ],
                [
                    "route",
                    "frequency",
                    "period",
                    "duoarea",
                    "area-name",
                    "process",
                    "process-name",
                    "series",
                    "series-description",
                    "value",
                    "units",
                ],
            )

            rows = build_us_production_projection(raw, processed, horizon_months=2, trailing_growth_months=2, volatility_months=2)
            self.assertTrue((processed / "us_production_projection_monthly.csv").exists())

        actual = [row for row in rows if row["scenario"] == "actual"]
        projections = [row for row in rows if row["scenario"] == "baseline"]
        self.assertEqual(len(actual), 3)
        self.assertEqual(len(projections), 2)
        self.assertEqual(actual[0]["production_metric"], "Dry Production")
        self.assertEqual(actual[0]["production_bcf_d"], 100.0)
        self.assertEqual(projections[0]["period"], "2026-04")
        self.assertEqual(projections[0]["is_projection"], "true")


class GlobalLngTerminalTests(unittest.TestCase):
    def test_add_lng_flow_labels_marks_regasification_and_liquefaction(self):
        rows = add_lng_flow_labels(
            [
                {"country": "Japan", "flow_type": "import"},
                {"country": "United States", "flow_type": "export"},
            ]
        )

        by_country = {row["country"]: row for row in rows}
        self.assertEqual(by_country["Japan"]["flow_label"], "Regasification / import")
        self.assertEqual(by_country["Japan"]["terminal_role"], "Regasified LNG for domestic gas supply")
        self.assertEqual(by_country["United States"]["flow_label"], "Liquefaction / export")
        self.assertEqual(by_country["United States"]["terminal_role"], "Liquefied gas for LNG exports")

    def test_build_global_lng_terminal_summary_combines_import_and_export_country_capacity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            processed.mkdir()
            country_header = "LNG import capacity by country/area and status (mtpa) Country/Area"
            fields = [
                country_header,
                "Proposed",
                "Construction",
                "In Development (Proposed + Construction)",
                "Shelved",
                "Cancelled",
                "Operating",
                "Idled",
                "Mothballed",
                "Retired",
            ]
            write_csv(
                raw / "gem_lng_import_capacity_by_country.csv",
                [
                    {
                        country_header: "Japan",
                        "Proposed": "2",
                        "Construction": "3",
                        "In Development (Proposed + Construction)": "5",
                        "Operating": "230",
                        "Idled": "1",
                    }
                ],
                fields,
            )
            write_csv(
                raw / "gem_lng_export_capacity_by_country.csv",
                [
                    {
                        country_header: "United States",
                        "Proposed": "40",
                        "Construction": "30",
                        "In Development (Proposed + Construction)": "70",
                        "Operating": "95",
                    }
                ],
                fields,
            )

            rows = build_global_lng_terminal_summary(raw, processed)
            self.assertTrue((processed / "global_lng_terminal_country_summary.csv").exists())

        by_key = {(row["country"], row["flow_type"]): row for row in rows}
        self.assertEqual(by_key[("Japan", "import")]["existing_capacity_mtpa"], 231.0)
        self.assertEqual(by_key[("Japan", "import")]["future_capacity_mtpa"], 5.0)
        self.assertEqual(by_key[("United States", "export")]["potential_capacity_mtpa"], 165.0)
        self.assertEqual(by_key[("Japan", "import")]["flow_label"], "Regasification / import")
        self.assertEqual(by_key[("United States", "export")]["flow_label"], "Liquefaction / export")

    def test_build_key_lng_terminal_map_points_uses_available_country_flow_capacity(self):
        summary = [
            {
                "country": "Japan",
                "flow_type": "import",
                "flow_label": "Regasification / import",
                "operating_mtpa": 230,
                "future_capacity_mtpa": 5,
            },
            {
                "country": "United States",
                "flow_type": "export",
                "flow_label": "Liquefaction / export",
                "operating_mtpa": 95,
                "future_capacity_mtpa": 30,
            },
            {
                "country": "Qatar",
                "flow_type": "export",
                "flow_label": "Liquefaction / export",
                "operating_mtpa": 77,
                "future_capacity_mtpa": 48,
            },
        ]

        points = build_key_lng_terminal_map_points(summary)

        point_names = {row["terminal_area"] for row in points}
        self.assertIn("Tokyo Bay / major Japan import terminals", point_names)
        self.assertIn("US Gulf Coast liquefaction terminals", point_names)
        self.assertIn("Ras Laffan LNG complex", point_names)
        self.assertTrue(all(row["capacity_basis_mtpa"] > 0 for row in points))
        self.assertTrue(all(row["flow_label"] in {"Regasification / import", "Liquefaction / export"} for row in points))


class ChinaGasInfrastructureTests(unittest.TestCase):
    def test_build_china_gas_infrastructure_summary_combines_storage_lng_and_pipeline_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            processed.mkdir()
            pipeline_country_header = "Global pipeline km by country/area and status Global Gas Infrastructure Tracker (GGIT) Gas Pipelines data, November 2025 release Global Energy Monitor Country/Area"
            write_csv(
                raw / "gem_gas_pipeline_km_by_country.csv",
                [
                    {
                        pipeline_country_header: "China",
                        "Proposed": "30,181",
                        "Construction": "21,733",
                        "In Development (Proposed + Construction)": "51,914",
                        "Operating": "143,477",
                        "Retired": "337",
                    },
                    {pipeline_country_header: "Japan", "Operating": "9,000"},
                ],
                [
                    pipeline_country_header,
                    "Proposed",
                    "Construction",
                    "In Development (Proposed + Construction)",
                    "Operating",
                    "Retired",
                ],
            )
            lng_country_header = "LNG import capacity by country/area and status (mtpa) Country/Area"
            write_csv(
                raw / "gem_lng_import_capacity_by_country.csv",
                [
                    {
                        lng_country_header: "China",
                        "Proposed": "94.4",
                        "Construction": "97.0",
                        "In Development (Proposed + Construction)": "191.4",
                        "Operating": "156.5",
                    }
                ],
                [
                    lng_country_header,
                    "Proposed",
                    "Construction",
                    "In Development (Proposed + Construction)",
                    "Operating",
                ],
            )

            rows = build_china_gas_infrastructure_summary(raw, processed)
            self.assertTrue((processed / "china_gas_infrastructure_summary.csv").exists())

        by_key = {(row["category"], row["metric"], row["status"], row["unit"]): row for row in rows}
        self.assertEqual(by_key[("Gas transmission pipelines", "Pipeline length", "Operating", "km")]["value"], 143477.0)
        self.assertEqual(by_key[("Gas transmission pipelines", "Pipeline length", "In development", "km")]["value"], 51914.0)
        self.assertEqual(by_key[("LNG regasification terminals", "Terminal capacity", "Operating", "mtpa")]["value"], 156.5)
        self.assertEqual(by_key[("Underground gas storage", "Storage capacity", "Operating", "Tcf")]["value"], 0.94)
        self.assertEqual(by_key[("Underground gas storage", "Storage projects", "Under construction", "count")]["value"], 36.0)

    def test_build_china_gas_flows_monthly_normalizes_jodi_flow_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            processed.mkdir()
            fields = ["REF_AREA", "TIME_PERIOD", "ENERGY_PRODUCT", "FLOW_BREAKDOWN", "UNIT_MEASURE", "OBS_VALUE", "ASSESSMENT_CODE"]
            write_csv(
                raw / "jodi_china_gas_monthly.csv",
                [
                    {"REF_AREA": "CN", "TIME_PERIOD": "2026-01", "ENERGY_PRODUCT": "NATGAS", "FLOW_BREAKDOWN": "INSDPROD", "UNIT_MEASURE": "M3", "OBS_VALUE": "20000", "ASSESSMENT_CODE": "2"},
                    {"REF_AREA": "CN", "TIME_PERIOD": "2026-01", "ENERGY_PRODUCT": "NATGAS", "FLOW_BREAKDOWN": "IMPLNG", "UNIT_MEASURE": "M3", "OBS_VALUE": "9000", "ASSESSMENT_CODE": "2"},
                    {"REF_AREA": "CN", "TIME_PERIOD": "2026-01", "ENERGY_PRODUCT": "NATGAS", "FLOW_BREAKDOWN": "IMPPIP", "UNIT_MEASURE": "M3", "OBS_VALUE": "6000", "ASSESSMENT_CODE": "2"},
                    {"REF_AREA": "CN", "TIME_PERIOD": "2026-01", "ENERGY_PRODUCT": "NATGAS", "FLOW_BREAKDOWN": "EXPLNG", "UNIT_MEASURE": "M3", "OBS_VALUE": "10", "ASSESSMENT_CODE": "3"},
                    {"REF_AREA": "CN", "TIME_PERIOD": "2026-02", "ENERGY_PRODUCT": "NATGAS", "FLOW_BREAKDOWN": "TOTIMPSB", "UNIT_MEASURE": "M3", "OBS_VALUE": "10000", "ASSESSMENT_CODE": "3"},
                    {"REF_AREA": "CN", "TIME_PERIOD": "2026-02", "ENERGY_PRODUCT": "NATGAS", "FLOW_BREAKDOWN": "IMPPIP", "UNIT_MEASURE": "M3", "OBS_VALUE": "4000", "ASSESSMENT_CODE": "3"},
                    {"REF_AREA": "CN", "TIME_PERIOD": "2026-02", "ENERGY_PRODUCT": "NATGAS", "FLOW_BREAKDOWN": "TOTEXPSB", "UNIT_MEASURE": "M3", "OBS_VALUE": "900", "ASSESSMENT_CODE": "3"},
                    {"REF_AREA": "CN", "TIME_PERIOD": "2026-02", "ENERGY_PRODUCT": "NATGAS", "FLOW_BREAKDOWN": "EXPPIP", "UNIT_MEASURE": "M3", "OBS_VALUE": "200", "ASSESSMENT_CODE": "3"},
                    {"REF_AREA": "JP", "TIME_PERIOD": "2026-01", "ENERGY_PRODUCT": "NATGAS", "FLOW_BREAKDOWN": "IMPLNG", "UNIT_MEASURE": "M3", "OBS_VALUE": "1000", "ASSESSMENT_CODE": "2"},
                ],
                fields,
            )

            rows = build_china_gas_flows_monthly(raw, processed)
            self.assertTrue((processed / "china_gas_flows_monthly.csv").exists())

        by_flow = {(row["period"], row["flow_code"]): row for row in rows}
        self.assertEqual(by_flow[("2026-01", "INSDPROD")]["flow_group"], "Domestic production")
        self.assertEqual(by_flow[("2026-01", "INSDPROD")]["value_bcm"], 20.0)
        self.assertEqual(by_flow[("2026-01", "IMPLNG")]["flow_group"], "LNG imports")
        self.assertEqual(by_flow[("2026-01", "IMPPIP")]["value_bcm"], 6.0)
        self.assertEqual(by_flow[("2026-01", "EXPLNG")]["flow_group"], "LNG exports")
        self.assertEqual(by_flow[("2026-01", "EXPLNG")]["value_bcm"], 0.01)
        self.assertEqual(by_flow[("2026-02", "IMPLNG_DERIVED")]["flow_group"], "LNG imports")
        self.assertEqual(by_flow[("2026-02", "IMPLNG_DERIVED")]["value_bcm"], 6.0)
        self.assertEqual(by_flow[("2026-02", "EXPLNG_DERIVED")]["flow_group"], "LNG exports")
        self.assertEqual(by_flow[("2026-02", "EXPLNG_DERIVED")]["value_bcm"], 0.7)
        self.assertEqual(by_flow[("2026-02", "EXPLNG_DERIVED")]["assessment_code"], "derived")

    def test_build_china_gas_hub_summary_writes_transportation_and_storage_hubs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            processed = root / "processed"
            rows = build_china_gas_hub_summary(processed)
            self.assertTrue((processed / "china_gas_hub_summary.csv").exists())

        hub_types = {row["hub_type"] for row in rows}
        self.assertIn("Pipeline import corridor", hub_types)
        self.assertIn("LNG coastal import hub", hub_types)
        self.assertIn("Storage hub", hub_types)
        self.assertTrue(all(row["source_url"] for row in rows))


class StorageOutlookTests(unittest.TestCase):
    def test_build_storage_outlook_projects_from_historical_daily_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            raw.mkdir()
            processed.mkdir()
            write_csv(
                raw / "agsi_storage_daily.csv",
                [
                    {"scope": "EU", "code": "eu", "gas_day_start": "2024-05-01", "gas_in_storage_twh": "100", "working_gas_volume_twh": "200", "full_pct": "50"},
                    {"scope": "EU", "code": "eu", "gas_day_start": "2024-05-02", "gas_in_storage_twh": "102", "working_gas_volume_twh": "200", "full_pct": "51"},
                    {"scope": "EU", "code": "eu", "gas_day_start": "2025-05-01", "gas_in_storage_twh": "120", "working_gas_volume_twh": "200", "full_pct": "60"},
                    {"scope": "EU", "code": "eu", "gas_day_start": "2025-05-02", "gas_in_storage_twh": "123", "working_gas_volume_twh": "200", "full_pct": "61.5"},
                    {"scope": "EU", "code": "eu", "gas_day_start": "2026-05-01", "gas_in_storage_twh": "130", "working_gas_volume_twh": "200", "full_pct": "65"},
                ],
                ["scope", "code", "gas_day_start", "gas_in_storage_twh", "working_gas_volume_twh", "full_pct"],
            )

            rows = build_storage_outlook(raw, processed, horizon_days=1, low_adjustment_twh_d=-0.5, high_adjustment_twh_d=0.5)
            self.assertTrue((processed / "storage_outlook_daily.csv").exists())

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["period"], "2026-05-02")
        self.assertEqual(rows[0]["baseline_storage_twh"], 132.5)
        self.assertEqual(rows[0]["low_storage_twh"], 132.0)
        self.assertEqual(rows[0]["high_storage_twh"], 133.0)
        self.assertEqual(rows[0]["target_90pct_gap_twh"], 47.5)


if __name__ == "__main__":
    unittest.main()
