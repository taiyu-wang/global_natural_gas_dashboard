from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

from europe_gas_pipeline.analytics import build_storage_analytics
from europe_gas_pipeline.balance import build_eu_balance
from europe_gas_pipeline.china_gas import (
    build_china_gas_flows_monthly,
    build_china_gas_hub_summary,
    build_china_gas_infrastructure_summary,
    pull_china_gas_flow_sources,
    pull_china_gas_infrastructure_sources,
)
from europe_gas_pipeline.config import load_config, resolve_path
from europe_gas_pipeline.consolidate import build_consolidated_gas_database
from europe_gas_pipeline.country_storage import build_country_storage_ytd_targets, import_country_storage_from_sqlite, pull_country_storage
from europe_gas_pipeline.data_quality import build_data_quality_report
from europe_gas_pipeline.demand import build_demand_features
from europe_gas_pipeline.eia_client import EiaClient
from europe_gas_pipeline.eia_normalize import EIA_KEY_FIELDS, eia_fieldnames, eia_filename, normalize_eia_rows
from europe_gas_pipeline.entsog_flows import pull_entsog_external_pipeline_flows
from europe_gas_pipeline.gie_client import GieClient
from europe_gas_pipeline.global_lng_terminals import build_global_lng_terminal_summary, pull_gem_lng_terminal_summaries
from europe_gas_pipeline.io import upsert_csv, write_csv
from europe_gas_pipeline.normalize import (
    ABOUT_FIELDS,
    IIP_FIELDS,
    LNG_FIELDS,
    NEWS_FIELDS,
    STORAGE_FIELDS,
    UNAVAILABILITY_FIELDS,
    normalize_iip,
    normalize_about_listing,
    normalize_lng,
    normalize_news,
    normalize_storage,
    normalize_unavailability,
)
from europe_gas_pipeline.operational_forecast import build_eu_operational_forecast
from europe_gas_pipeline.price_context import build_market_price_context, pull_public_price_marks
from europe_gas_pipeline.providers import PROVIDER_FIELDS, load_dataproviders
from europe_gas_pipeline.refresh_dag import RefreshNodeError, build_default_refresh_dag
from europe_gas_pipeline.refill_pace import build_eu_refill_pace
from europe_gas_pipeline.regional_balance import build_regional_gas_balance
from europe_gas_pipeline.storage_outlook import build_storage_outlook
from europe_gas_pipeline.us_production import build_us_production_projection
from europe_gas_pipeline.us_storage import build_us_storage_focus
from europe_gas_pipeline.weather_forecast import pull_eu_weather_forecast


STORAGE_KEY_FIELDS = ["scope", "country", "company_eic", "facility_eic", "code", "gas_day_start"]
LNG_KEY_FIELDS = ["scope", "country", "company_eic", "facility_eic", "code", "gas_day_start"]
UNAVAILABILITY_KEY_FIELDS = [
    "dataset",
    "published",
    "company_eic",
    "facility_eic",
    "start",
    "end",
    "type",
    "description",
]
IIP_KEY_FIELDS = ["message_id", "submitted", "published", "asset_code", "from", "to", "status"]
NEWS_KEY_FIELDS = ["url", "start_at", "title"]
ABOUT_KEY_FIELDS = ["platform", "record_type", "company_eic", "facility_eic", "facility_name"]
DEFAULT_STORAGE_COUNTRIES = ["AT", "BE", "BG", "CZ", "DE", "DK", "FR", "HR", "HU", "IE", "IT", "LV", "NL", "PL", "PT", "RO", "SK", "ES", "SE", "GB", "UA"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Pull and normalize GIE Europe gas data.")
    parser.add_argument("--config", default="config/default.json")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("providers")
    refresh = subparsers.add_parser("refresh-dag")
    refresh.add_argument(
        "--target",
        action="append",
        required=True,
        help="Refresh DAG target or node. Repeatable. Examples: all, eu_storage, regional_balance, price_context.",
    )
    refresh.add_argument("--list", action="store_true", help="Print available DAG nodes and aliases before running.")
    subparsers.add_parser("pull-global-lng-terminals")
    subparsers.add_parser("build-global-lng-terminals")
    subparsers.add_parser("pull-china-gas-infrastructure")
    subparsers.add_parser("build-china-gas-infrastructure")
    subparsers.add_parser("pull-china-gas-flows")
    subparsers.add_parser("build-china-gas-flows")
    subparsers.add_parser("build-china-gas-hubs")

    storage = subparsers.add_parser("pull-storage")
    _add_common_facility_args(storage)
    _add_output_mode_arg(storage)
    storage.add_argument("--type", choices=["eu", "ne", "ai"], dest="market_type")

    country_storage = subparsers.add_parser("pull-storage-countries")
    country_storage.add_argument("--country", action="append", help="AGSI country code. Repeatable. Defaults to configured Europe storage country list.")
    country_storage.add_argument("--countries", help="Comma-separated AGSI country codes.")
    country_storage.add_argument("--from", dest="from_date")
    country_storage.add_argument("--to", dest="to_date")
    _add_output_mode_arg(country_storage)

    lng = subparsers.add_parser("pull-lng")
    _add_common_facility_args(lng)
    _add_output_mode_arg(lng)
    lng.add_argument("--type", choices=["eu", "ne", "ai"], dest="market_type")

    agsi_un = subparsers.add_parser("pull-agsi-unavailability")
    _add_unavailability_args(agsi_un)
    _add_output_mode_arg(agsi_un)

    alsi_un = subparsers.add_parser("pull-alsi-unavailability")
    _add_unavailability_args(alsi_un)
    _add_output_mode_arg(alsi_un)

    iip = subparsers.add_parser("pull-iip")
    iip.add_argument("--from", dest="from_date")
    iip.add_argument("--to", dest="to_date")
    iip.add_argument("--published")
    iip.add_argument("--status", choices=["active", "inactive", "dismissed"])
    iip.add_argument("--message-report-type", choices=["gas", "other"])
    _add_output_mode_arg(iip)

    news = subparsers.add_parser("pull-news")
    news.add_argument("--platform", choices=["agsi", "alsi"], default="agsi")
    _add_output_mode_arg(news)

    about = subparsers.add_parser("pull-about")
    about.add_argument("--platform", choices=["agsi", "alsi"], default="agsi")
    _add_output_mode_arg(about)

    eia_meta = subparsers.add_parser("eia-metadata")
    eia_meta.add_argument("--route", default="", help="EIA v2 route, for example natural-gas/stor/wkly.")

    eia_facet = subparsers.add_parser("pull-eia-facet")
    eia_facet.add_argument("--route", required=True, help="EIA v2 route, for example natural-gas/stor/wkly.")
    eia_facet.add_argument("--facet", required=True, help="Facet id, for example series or duoarea.")
    _add_output_mode_arg(eia_facet)

    eia = subparsers.add_parser("pull-eia")
    _add_eia_pull_args(eia)

    eia_storage = subparsers.add_parser("pull-eia-gas-storage-weekly")
    eia_storage.add_argument("--from", dest="from_date")
    eia_storage.add_argument("--to", dest="to_date")
    eia_storage.add_argument("--duoarea", action="append", help="Optional EIA duoarea facet, repeatable.")
    eia_storage.add_argument("--series", action="append", help="Optional EIA series facet, repeatable.")
    eia_storage.add_argument("--out-name")
    _add_output_mode_arg(eia_storage)

    subparsers.add_parser("build-analytics")
    data_quality = subparsers.add_parser("build-data-quality")
    data_quality.add_argument("--as-of", help="Optional report date, YYYY-MM-DD. Defaults to today.")

    subparsers.add_parser("build-balance")
    subparsers.add_parser("build-regional-balance")
    entsog = subparsers.add_parser("pull-entsog-flows")
    entsog.add_argument("--from", dest="from_date", required=True)
    entsog.add_argument("--to", dest="to_date", required=True)
    weather = subparsers.add_parser("pull-weather-forecast")
    weather.add_argument("--past-days", type=int, default=30)
    weather.add_argument("--forecast-days", type=int, default=16)
    operational = subparsers.add_parser("build-operational-forecast")
    operational.add_argument("--horizon-days", type=int, default=30)
    operational.add_argument("--recent-window-days", type=int, default=14)
    operational.add_argument("--hdd-sensitivity-twh-d", type=float, default=0.12)
    operational.add_argument("--low-adjustment-twh-d", type=float, default=-1.0)
    operational.add_argument("--high-adjustment-twh-d", type=float, default=1.0)
    public_prices = subparsers.add_parser("pull-public-price-marks")
    public_prices.add_argument("--eurusd", type=float, default=float(os.environ.get("EURUSD", "1.09")))
    subparsers.add_parser("build-price-context")
    subparsers.add_parser("build-us-storage")
    us_production = subparsers.add_parser("build-us-production")
    us_production.add_argument("--horizon-months", type=int, default=12)
    us_production.add_argument("--trailing-growth-months", type=int, default=12)
    us_production.add_argument("--volatility-months", type=int, default=24)

    demand = subparsers.add_parser("build-demand-features")
    demand.add_argument(
        "--weather-file",
        help="Optional weather CSV with period/date, hdd, and cdd columns. Defaults to processed/weather_daily.csv when present.",
    )
    demand.add_argument("--hdd-sensitivity-twh", type=float, default=0.12)
    demand.add_argument("--cdd-sensitivity-twh", type=float, default=0.02)

    outlook = subparsers.add_parser("build-storage-outlook")
    outlook.add_argument("--horizon-days", type=int, default=180)
    outlook.add_argument("--low-adjustment-twh-d", type=float, default=-1.0)
    outlook.add_argument("--high-adjustment-twh-d", type=float, default=1.0)
    outlook.add_argument("--target-full-pct", type=float, default=90.0)

    refill = subparsers.add_parser("build-refill-pace")
    refill.add_argument("--current-year", type=int)
    refill.add_argument("--target-month", type=int, default=11)
    refill.add_argument("--target-day", type=int, default=1)

    country_import = subparsers.add_parser("import-country-storage")
    country_import.add_argument(
        "--sqlite-path",
        help="Path to legacy agsi_storage.db. Defaults to the workspace-level agsi_storage.db when present.",
    )

    country_targets = subparsers.add_parser("build-country-storage-targets")
    country_targets.add_argument("--current-year", type=int)
    country_targets.add_argument("--target-month", type=int, default=11)
    country_targets.add_argument("--target-day", type=int, default=1)
    country_targets.add_argument("--target-full-pct", type=float, default=90.0)

    consolidated = subparsers.add_parser("build-consolidated")
    consolidated.add_argument("--from", dest="from_date")
    consolidated.add_argument("--to", dest="to_date")

    args = parser.parse_args()
    config_path = Path(args.config).resolve()
    config = load_config(config_path)
    raw_dir = resolve_path(config_path, config["paths"]["raw_dir"])
    processed_dir = resolve_path(config_path, config["paths"]["processed_dir"])
    raw_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)

    if args.command == "refresh-dag":
        dag = build_default_refresh_dag()
        if args.list:
            print("Aliases:")
            for alias in sorted(dag.aliases):
                print(f"  {alias}: {', '.join(dag.aliases[alias])}")
            print("Nodes:")
            for node_name in sorted(dag.nodes):
                node = dag.nodes[node_name]
                deps = ", ".join(node.depends_on) or "none"
                outputs = ", ".join(node.outputs) or "none"
                print(f"  {node.name}: depends={deps}; outputs={outputs}")
        try:
            result = dag.run(args.target, config_path)
        except RefreshNodeError as exc:
            raise SystemExit(str(exc)) from exc
        print(f"Refresh DAG {result.status}: {result.target} ({len(result.node_results)} nodes, run_id={result.run_id})")
        for node_result in result.node_results:
            row_text = "" if node_result.row_count is None else f", rows={node_result.row_count}"
            print(f"  {node_result.status}: {node_result.name}{row_text}")
        return

    if args.command == "providers":
        providers = load_dataproviders(config["paths"]["provider_csv"])
        output = processed_dir / "gie_providers.csv"
        write_csv(output, providers, PROVIDER_FIELDS)
        print(f"Wrote {len(providers)} provider rows: {output}")
        return

    if args.command == "pull-global-lng-terminals":
        rows = pull_gem_lng_terminal_summaries(raw_dir)
        print(f"Wrote {sum(row['row_count'] for row in rows)} GEM LNG terminal country rows into {raw_dir}")
        return

    if args.command == "build-global-lng-terminals":
        rows = build_global_lng_terminal_summary(raw_dir, processed_dir)
        output = processed_dir / "global_lng_terminal_country_summary.csv"
        print(f"Wrote {len(rows)} global LNG terminal country rows: {output}")
        return

    if args.command == "pull-china-gas-infrastructure":
        rows = pull_china_gas_infrastructure_sources(raw_dir)
        print(f"Wrote {sum(row['row_count'] for row in rows)} China gas source rows into {raw_dir}")
        return

    if args.command == "build-china-gas-infrastructure":
        rows = build_china_gas_infrastructure_summary(raw_dir, processed_dir)
        output = processed_dir / "china_gas_infrastructure_summary.csv"
        print(f"Wrote {len(rows)} China gas infrastructure summary rows: {output}")
        return

    if args.command == "pull-china-gas-flows":
        rows = pull_china_gas_flow_sources(raw_dir)
        print(f"Wrote {sum(row['row_count'] for row in rows)} JODI China gas flow rows into {raw_dir}")
        return

    if args.command == "build-china-gas-flows":
        rows = build_china_gas_flows_monthly(raw_dir, processed_dir)
        output = processed_dir / "china_gas_flows_monthly.csv"
        print(f"Wrote {len(rows)} China monthly gas flow rows: {output}")
        return

    if args.command == "build-china-gas-hubs":
        rows = build_china_gas_hub_summary(processed_dir)
        output = processed_dir / "china_gas_hub_summary.csv"
        print(f"Wrote {len(rows)} China gas hub rows: {output}")
        return

    if args.command == "build-analytics":
        raw_storage = raw_dir / "agsi_storage_daily.csv"
        output = processed_dir / "agsi_storage_analytics.csv"
        seasonal_years = int(config.get("analytics", {}).get("seasonal_years", 5))
        rows = build_storage_analytics(raw_storage, output, seasonal_years=seasonal_years)
        print(f"Wrote {len(rows)} analytics rows: {output}")
        return

    if args.command == "build-data-quality":
        rows = build_data_quality_report(raw_dir, processed_dir, as_of=args.as_of)
        output = processed_dir / "data_quality_report.csv"
        print(f"Wrote {len(rows)} data quality rows: {output}")
        return

    if args.command == "build-balance":
        rows = build_eu_balance(raw_dir, processed_dir)
        output = processed_dir / "eu_gas_balance_daily.csv"
        print(f"Wrote {len(rows)} EU gas balance rows: {output}")
        return

    if args.command == "build-regional-balance":
        rows = build_regional_gas_balance(raw_dir, processed_dir)
        output = processed_dir / "regional_gas_balance_monthly.csv"
        print(f"Wrote {len(rows)} regional gas balance rows: {output}")
        return

    if args.command == "pull-entsog-flows":
        rows = pull_entsog_external_pipeline_flows(raw_dir, start=args.from_date, end=args.to_date)
        output = raw_dir / "eu_pipeline_flow_daily.csv"
        print(f"Wrote {len(rows)} ENTSOG external pipeline flow rows: {output}")
        return

    if args.command == "pull-weather-forecast":
        rows = pull_eu_weather_forecast(processed_dir, past_days=args.past_days, forecast_days=args.forecast_days)
        output = processed_dir / "eu_weather_forecast_daily.csv"
        print(f"Wrote {len(rows)} EU weather forecast rows: {output}")
        return

    if args.command == "build-operational-forecast":
        rows = build_eu_operational_forecast(
            raw_dir,
            processed_dir,
            horizon_days=args.horizon_days,
            recent_window_days=args.recent_window_days,
            hdd_sensitivity_twh_d=args.hdd_sensitivity_twh_d,
            low_adjustment_twh_d=args.low_adjustment_twh_d,
            high_adjustment_twh_d=args.high_adjustment_twh_d,
        )
        output = processed_dir / "eu_operational_storage_forecast_daily.csv"
        print(f"Wrote {len(rows)} EU operational storage forecast rows: {output}")
        return

    if args.command == "build-price-context":
        rows = build_market_price_context(raw_dir, processed_dir)
        output = processed_dir / "gas_price_context_daily.csv"
        print(f"Wrote {len(rows)} gas price context rows: {output}")
        return

    if args.command == "pull-public-price-marks":
        rows = pull_public_price_marks(raw_dir, eurusd=args.eurusd)
        output = raw_dir / "global_gas_prices.csv"
        print(f"Wrote {len(rows)} public price mark rows: {output}")
        return

    if args.command == "build-us-storage":
        rows = build_us_storage_focus(raw_dir, processed_dir)
        output = processed_dir / "us_storage_weekly.csv"
        print(f"Wrote {len(rows)} US storage rows: {output}")
        return

    if args.command == "build-us-production":
        rows = build_us_production_projection(
            raw_dir,
            processed_dir,
            horizon_months=args.horizon_months,
            trailing_growth_months=args.trailing_growth_months,
            volatility_months=args.volatility_months,
        )
        output = processed_dir / "us_production_projection_monthly.csv"
        print(f"Wrote {len(rows)} US production projection rows: {output}")
        return

    if args.command == "build-demand-features":
        weather_path = Path(args.weather_file) if args.weather_file else processed_dir / "weather_daily.csv"
        if not weather_path.exists():
            weather_path = None
        output = processed_dir / "eu_demand_features_daily.csv"
        rows = build_demand_features(
            processed_dir / "eu_gas_balance_daily.csv",
            weather_path,
            output,
            hdd_sensitivity_twh=args.hdd_sensitivity_twh,
            cdd_sensitivity_twh=args.cdd_sensitivity_twh,
        )
        print(f"Wrote {len(rows)} EU demand feature rows: {output}")
        return

    if args.command == "build-storage-outlook":
        rows = build_storage_outlook(
            raw_dir,
            processed_dir,
            horizon_days=args.horizon_days,
            low_adjustment_twh_d=args.low_adjustment_twh_d,
            high_adjustment_twh_d=args.high_adjustment_twh_d,
            target_full_pct=args.target_full_pct,
        )
        output = processed_dir / "storage_outlook_daily.csv"
        print(f"Wrote {len(rows)} storage outlook rows: {output}")
        return

    if args.command == "build-refill-pace":
        rows = build_eu_refill_pace(
            raw_dir,
            processed_dir,
            current_year=args.current_year,
            target_month=args.target_month,
            target_day=args.target_day,
        )
        output = processed_dir / "eu_refill_pace_daily.csv"
        print(f"Wrote {len(rows)} EU refill pace rows: {output}")
        return

    if args.command == "import-country-storage":
        sqlite_path = Path(args.sqlite_path) if args.sqlite_path else _default_legacy_storage_db(config_path)
        output = raw_dir / "agsi_storage_country_daily.csv"
        rows = import_country_storage_from_sqlite(sqlite_path, output)
        print(f"Wrote {len(rows)} country storage rows: {output}")
        return

    if args.command == "build-country-storage-targets":
        rows = build_country_storage_ytd_targets(
            raw_dir,
            processed_dir,
            current_year=args.current_year,
            target_month=args.target_month,
            target_day=args.target_day,
            target_full_pct=args.target_full_pct,
        )
        output = processed_dir / "country_storage_ytd_targets.csv"
        print(f"Wrote {len(rows)} country storage target rows: {output}")
        return

    if args.command == "pull-storage-countries":
        client = _client(config)
        countries = _country_codes(args)
        rows = pull_country_storage(
            client,
            config["api"]["agsi_base_url"],
            raw_dir,
            countries,
            from_date=args.from_date,
            to_date=args.to_date,
            page_size=int(config["api"]["page_size"]),
            replace=args.replace,
        )
        output = raw_dir / "agsi_storage_country_daily.csv"
        print(f"Wrote {len(rows)} country storage rows for {len(countries)} countries: {output}")
        return

    if args.command == "build-consolidated":
        rows = build_consolidated_gas_database(raw_dir, processed_dir, start=args.from_date, end=args.to_date)
        csv_output = processed_dir / "consolidated_gas_database.csv"
        sqlite_output = processed_dir / "consolidated_gas_database.sqlite"
        print(f"Wrote {len(rows)} consolidated gas rows: {csv_output}")
        print(f"Wrote SQLite database: {sqlite_output}")
        return

    if args.command == "eia-metadata":
        response = _eia_client(config).metadata(args.route)
        _print_eia_metadata(response)
        return

    if args.command == "pull-eia-facet":
        rows = _eia_client(config).facet(args.route, args.facet)
        normalized = [{"route": args.route.strip("/"), "facet": args.facet, **row} for row in rows]
        fields = eia_fieldnames(normalized)
        output = raw_dir / f"eia_{args.route.strip('/').replace('/', '_')}_facet_{args.facet}.csv"
        written = _write_pull_output(output, normalized, fields, ["route", "facet", "id"], args.replace)
        print(f"Wrote {len(written)} EIA facet rows: {output}")
        return

    if args.command == "pull-eia":
        route = args.route.strip("/")
        params = _eia_params(args)
        rows = _eia_client(config).iter_data(route, params, int(config["api"].get("eia_page_size", 5000)))
        normalized = normalize_eia_rows(rows, route, args.frequency)
        fields = eia_fieldnames(normalized)
        output = raw_dir / (args.out_name or eia_filename(route, args.frequency))
        written = _write_pull_output(output, normalized, fields, EIA_KEY_FIELDS, args.replace)
        print(f"Wrote {len(written)} EIA rows: {output}")
        return

    if args.command == "pull-eia-gas-storage-weekly":
        route = "natural-gas/stor/wkly"
        params = _eia_weekly_storage_params(args)
        rows = _eia_client(config).iter_data(route, params, int(config["api"].get("eia_page_size", 5000)))
        normalized = normalize_eia_rows(rows, route, "weekly")
        fields = eia_fieldnames(normalized)
        output = raw_dir / (args.out_name or "eia_natural_gas_storage_weekly.csv")
        written = _write_pull_output(output, normalized, fields, EIA_KEY_FIELDS, args.replace)
        print(f"Wrote {len(written)} EIA weekly gas storage rows: {output}")
        return

    client = _client(config)
    page_size = int(config["api"]["page_size"])

    if args.command == "pull-storage":
        params = _facility_params(args)
        rows = client.iter_pages(config["api"]["agsi_base_url"], params, page_size)
        normalized = normalize_storage(rows, _scope(args), params)
        output = raw_dir / "agsi_storage_daily.csv"
        written = _write_pull_output(output, normalized, STORAGE_FIELDS, STORAGE_KEY_FIELDS, args.replace)
        print(f"Wrote {len(written)} AGSI storage rows: {output}")
    elif args.command == "pull-lng":
        params = _facility_params(args)
        rows = client.iter_pages(config["api"]["alsi_base_url"], params, page_size)
        normalized = normalize_lng(rows, _scope(args), params)
        output = raw_dir / "alsi_lng_daily.csv"
        written = _write_pull_output(output, normalized, LNG_FIELDS, LNG_KEY_FIELDS, args.replace)
        print(f"Wrote {len(written)} ALSI LNG rows: {output}")
    elif args.command == "pull-agsi-unavailability":
        params = _unavailability_params(args)
        rows = client.iter_pages(f"{config['api']['agsi_base_url']}/unavailability", params, page_size)
        normalized = normalize_unavailability(rows, "AGSI")
        output = raw_dir / "agsi_unavailability.csv"
        written = _write_pull_output(output, normalized, UNAVAILABILITY_FIELDS, UNAVAILABILITY_KEY_FIELDS, args.replace)
        print(f"Wrote {len(written)} AGSI unavailability rows: {output}")
    elif args.command == "pull-alsi-unavailability":
        params = _unavailability_params(args)
        rows = client.iter_pages(f"{config['api']['alsi_base_url']}/unavailability", params, page_size)
        normalized = normalize_unavailability(rows, "ALSI")
        output = raw_dir / "alsi_unavailability.csv"
        written = _write_pull_output(output, normalized, UNAVAILABILITY_FIELDS, UNAVAILABILITY_KEY_FIELDS, args.replace)
        print(f"Wrote {len(written)} ALSI unavailability rows: {output}")
    elif args.command == "pull-iip":
        params = {
            "from": args.from_date,
            "to": args.to_date,
            "published": args.published,
            "status": args.status,
            "message_reportType": args.message_report_type,
        }
        rows = client.iter_pages(config["api"]["iip_base_url"], params, page_size)
        normalized = normalize_iip(rows)
        output = raw_dir / "iip_umm.csv"
        written = _write_pull_output(output, normalized, IIP_FIELDS, IIP_KEY_FIELDS, args.replace)
        print(f"Wrote {len(written)} IIP UMM rows: {output}")
    elif args.command == "pull-news":
        base = config["api"]["agsi_base_url"] if args.platform == "agsi" else config["api"]["alsi_base_url"]
        rows = client.iter_pages(f"{base}/news", {}, page_size)
        normalized = normalize_news(rows)
        output = raw_dir / f"{args.platform}_news.csv"
        written = _write_pull_output(output, normalized, NEWS_FIELDS, NEWS_KEY_FIELDS, args.replace)
        print(f"Wrote {len(written)} {args.platform.upper()} news rows: {output}")
    elif args.command == "pull-about":
        base = config["api"]["agsi_base_url"] if args.platform == "agsi" else config["api"]["alsi_base_url"]
        payload = client.get(f"{base}/about", {"show": "listing"})
        rows = payload.get("data") if isinstance(payload, dict) else payload
        rows = rows or []
        if not isinstance(rows, list):
            raise SystemExit("Expected an about listing response with an array.")
        normalized = normalize_about_listing(rows, args.platform.upper())
        output = raw_dir / f"{args.platform}_about_listing.csv"
        written = _write_pull_output(output, normalized, ABOUT_FIELDS, ABOUT_KEY_FIELDS, args.replace)
        print(f"Wrote {len(written)} {args.platform.upper()} about rows: {output}")


def _client(config: dict[str, Any]) -> GieClient:
    key = os.environ.get("GIE_API_KEY")
    if not key:
        raise SystemExit("Set GIE_API_KEY in your environment before calling GIE APIs.")
    api = config["api"]
    return GieClient(
        api_key=key,
        calls_per_minute=int(api["calls_per_minute"]),
        timeout_seconds=int(api["timeout_seconds"]),
        max_retries=int(api["max_retries"]),
    )


def _eia_client(config: dict[str, Any]) -> EiaClient:
    key = os.environ.get("EIA_API_KEY")
    if not key:
        raise SystemExit("Set EIA_API_KEY in your environment before calling EIA APIs.")
    api = config["api"]
    return EiaClient(
        api_key=key,
        base_url=api.get("eia_base_url", "https://api.eia.gov/v2"),
        calls_per_minute=int(api.get("eia_calls_per_minute", api["calls_per_minute"])),
        timeout_seconds=int(api["timeout_seconds"]),
        max_retries=int(api["max_retries"]),
    )


def _add_common_facility_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--country")
    parser.add_argument("--company")
    parser.add_argument("--facility")
    parser.add_argument("--from", dest="from_date")
    parser.add_argument("--to", dest="to_date")
    parser.add_argument("--date")
    parser.add_argument("--updated")


def _add_unavailability_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--country")
    parser.add_argument("--company")
    parser.add_argument("--facility")
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--from", dest="from_date")
    parser.add_argument("--to", dest="to_date")
    parser.add_argument("--type", choices=["Planned", "Unplanned"])
    parser.add_argument("--end-flag", choices=["confirmed", "estimate"])


def _add_output_mode_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Replace the target raw CSV instead of merging rows into the existing file.",
    )


def _add_eia_pull_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--route", required=True, help="EIA v2 route without /data, for example natural-gas/stor/wkly.")
    parser.add_argument("--frequency", help="EIA frequency id, for example weekly, monthly, annual, or daily.")
    parser.add_argument("--data", action="append", help="Data column to request; repeatable. Defaults to value.")
    parser.add_argument("--facet", action="append", default=[], help="Facet filter as key=value; repeatable.")
    parser.add_argument("--from", dest="from_date")
    parser.add_argument("--to", dest="to_date")
    parser.add_argument("--sort-column", default="period")
    parser.add_argument("--sort-direction", choices=["asc", "desc"], default="asc")
    parser.add_argument("--out-name")
    _add_output_mode_arg(parser)


def _facility_params(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "type": args.market_type,
        "country": args.country,
        "company": args.company,
        "facility": args.facility,
        "from": args.from_date,
        "to": args.to_date,
        "date": args.date,
        "updated": args.updated,
        "reverse": 0,
    }


def _unavailability_params(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "country": args.country,
        "company": args.company,
        "facility": args.facility,
        "start": args.start or args.from_date,
        "end": args.end or args.to_date,
        "type": args.type,
        "end_flag": args.end_flag,
    }


def _scope(args: argparse.Namespace) -> str:
    if getattr(args, "facility", None):
        return "facility"
    if getattr(args, "company", None):
        return "company"
    if getattr(args, "country", None):
        return "country"
    if getattr(args, "market_type", None):
        return args.market_type.upper()
    return "all"


def _eia_params(args: argparse.Namespace) -> list[tuple[str, Any]]:
    params: list[tuple[str, Any]] = []
    if args.frequency:
        params.append(("frequency", args.frequency))
    for data_item in args.data or ["value"]:
        params.append(("data[]", data_item))
    if args.from_date:
        params.append(("start", args.from_date))
    if args.to_date:
        params.append(("end", args.to_date))
    for facet in args.facet:
        params.extend(_parse_eia_facet(facet))
    params.extend(
        [
            ("sort[0][column]", args.sort_column),
            ("sort[0][direction]", args.sort_direction),
        ]
    )
    return params


def _eia_weekly_storage_params(args: argparse.Namespace) -> list[tuple[str, Any]]:
    params: list[tuple[str, Any]] = [
        ("frequency", "weekly"),
        ("data[]", "value"),
    ]
    if args.from_date:
        params.append(("start", args.from_date))
    if args.to_date:
        params.append(("end", args.to_date))
    for duoarea in args.duoarea or []:
        params.append(("facets[duoarea][]", duoarea))
    for series in args.series or []:
        params.append(("facets[series][]", series))
    params.extend(
        [
            ("sort[0][column]", "period"),
            ("sort[0][direction]", "asc"),
        ]
    )
    return params


def _parse_eia_facet(value: str) -> list[tuple[str, str]]:
    if "=" not in value:
        raise SystemExit(f"Expected --facet as key=value, got {value!r}.")
    key, raw_values = value.split("=", 1)
    key = key.strip()
    values = [item.strip() for item in raw_values.split(",") if item.strip()]
    if not key or not values:
        raise SystemExit(f"Expected --facet as key=value, got {value!r}.")
    return [(f"facets[{key}][]", item) for item in values]


def _country_codes(args: argparse.Namespace) -> list[str]:
    codes: list[str] = []
    for code in args.country or []:
        codes.append(code)
    if args.countries:
        codes.extend(args.countries.split(","))
    normalized = []
    for code in codes or DEFAULT_STORAGE_COUNTRIES:
        item = code.strip().upper()
        if item and item not in normalized:
            normalized.append(item)
    return normalized


def _default_legacy_storage_db(config_path: Path) -> Path:
    for parent in config_path.resolve().parents:
        candidate = parent / "agsi_storage.db"
        if candidate.exists():
            return candidate
    return config_path.resolve().parents[3] / "agsi_storage.db"


def _print_eia_metadata(response: dict[str, Any]) -> None:
    print(f"Route: {response.get('id', '')}")
    if response.get("name"):
        print(f"Name: {response['name']}")
    if response.get("description"):
        print(f"Description: {response['description']}")
    routes = response.get("routes") if isinstance(response.get("routes"), list) else []
    if routes:
        print("Routes:")
        for route in routes:
            print(f"  {route.get('id', '')}: {route.get('name', '')}")
    facets = response.get("facets") if isinstance(response.get("facets"), list) else []
    if facets:
        print("Facets:")
        for facet in facets:
            print(f"  {facet.get('id', '')}: {facet.get('description', '')}")
    frequency = response.get("frequency") if isinstance(response.get("frequency"), list) else []
    if frequency:
        print("Frequencies:")
        for item in frequency:
            print(f"  {item.get('id', '')}: query={item.get('query', '')}, format={item.get('format', '')}")


def _write_pull_output(
    output: Path,
    rows: list[dict[str, Any]],
    fields: list[str],
    key_fields: list[str],
    replace: bool,
) -> list[dict[str, Any]]:
    if replace:
        write_csv(output, rows, fields)
        return rows
    return upsert_csv(output, rows, fields, key_fields)


if __name__ == "__main__":
    main()
