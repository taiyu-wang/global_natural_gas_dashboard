from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

from europe_gas_pipeline.io import read_csv, write_csv


DATA_QUALITY_FIELDS = [
    "source_layer",
    "source_file",
    "row_count",
    "column_count",
    "date_column",
    "min_period",
    "max_period",
    "latest_age_days",
    "missing_daily_periods",
    "duplicate_key_rows",
]

DATE_COLUMNS = ["gas_day_start", "period", "published", "start", "end", "date"]

KEY_FIELDS_BY_FILE = {
    "agsi_storage_daily.csv": ["scope", "country", "code", "gas_day_start"],
    "alsi_lng_daily.csv": ["scope", "country", "code", "gas_day_start"],
    "agsi_unavailability.csv": ["dataset", "published", "facility_eic", "start", "end", "type"],
    "alsi_unavailability.csv": ["dataset", "published", "facility_eic", "start", "end", "type"],
    "eia_natural_gas_storage_weekly.csv": ["route", "frequency", "period", "series", "duoarea"],
    "eia_natural_gas_storage_monthly.csv": ["route", "frequency", "period", "series", "duoarea"],
    "eia_natural_gas_prices_weekly.csv": ["route", "frequency", "period", "series", "duoarea"],
    "eia_natural_gas_production_monthly.csv": ["route", "frequency", "period", "series", "duoarea"],
    "eia_natural_gas_imports_monthly.csv": ["route", "frequency", "period", "series", "duoarea"],
    "eia_natural_gas_exports_monthly.csv": ["route", "frequency", "period", "series", "duoarea"],
    "eu_pipeline_flow_daily.csv": ["period", "flow_group"],
    "gem_lng_import_capacity_by_country.csv": ["Operating"],
    "gem_lng_export_capacity_by_country.csv": ["Operating"],
    "gem_gas_pipeline_km_by_country.csv": ["Operating"],
    "china_eia_gas_reference.csv": ["category", "metric", "status", "unit"],
    "jodi_china_gas_monthly.csv": ["REF_AREA", "TIME_PERIOD", "FLOW_BREAKDOWN", "UNIT_MEASURE"],
    "global_lng_terminal_country_summary.csv": ["country", "flow_type"],
    "china_gas_infrastructure_summary.csv": ["category", "metric", "status", "unit"],
    "china_gas_flows_monthly.csv": ["period", "flow_code"],
    "china_gas_hub_summary.csv": ["hub_name", "hub_type"],
    "us_production_projection_monthly.csv": ["period", "production_metric", "scenario"],
    "eu_weather_forecast_daily.csv": ["period"],
    "eu_operational_storage_forecast_daily.csv": ["period"],
}


def build_data_quality_report(
    raw_dir: str | Path,
    processed_dir: str | Path,
    as_of: str | date | None = None,
) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    processed_path = Path(processed_dir)
    processed_path.mkdir(parents=True, exist_ok=True)
    as_of_date = _parse_date(as_of) if as_of else date.today()

    rows: list[dict[str, Any]] = []
    for layer, root in (("raw", raw_path), ("processed", processed_path)):
        if not root.exists():
            continue
        for path in sorted(root.glob("*.csv")):
            if path.name == "data_quality_report.csv":
                continue
            rows.append(_profile_csv(path, layer, as_of_date))

    write_csv(processed_path / "data_quality_report.csv", rows, DATA_QUALITY_FIELDS)
    return rows


def _profile_csv(path: Path, layer: str, as_of: date) -> dict[str, Any]:
    rows = read_csv(path)
    columns = list(rows[0].keys()) if rows else []
    date_column = _pick_date_column(columns)
    freshness_column = "latest_actual_period" if "latest_actual_period" in columns else date_column
    periods = [_parse_date(row.get(date_column)) for row in rows] if date_column else []
    freshness_periods = [_parse_date(row.get(freshness_column)) for row in rows] if freshness_column else []
    periods = [period for period in periods if period is not None]
    freshness_periods = [period for period in freshness_periods if period is not None]
    min_period = min(periods) if periods else None
    max_period = max(periods) if periods else None
    duplicate_key_rows = _count_duplicate_key_rows(path.name, rows, columns)

    return {
        "source_layer": layer,
        "source_file": path.name,
        "row_count": len(rows),
        "column_count": len(columns),
        "date_column": date_column,
        "min_period": min_period.isoformat() if min_period else "",
        "max_period": max_period.isoformat() if max_period else "",
        "latest_age_days": max((as_of - max(freshness_periods)).days, 0) if freshness_periods else "",
        "missing_daily_periods": _count_missing_daily_periods(periods),
        "duplicate_key_rows": duplicate_key_rows,
    }


def _pick_date_column(columns: list[str]) -> str:
    for column in DATE_COLUMNS:
        if column in columns:
            return column
    return ""


def _parse_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if value in (None, ""):
        return None
    text = str(value)
    for length, fmt in ((10, "%Y-%m-%d"), (7, "%Y-%m"), (4, "%Y")):
        try:
            parsed = datetime.strptime(text[:length], fmt).date()
            if length == 7:
                return date(parsed.year, parsed.month, 1)
            if length == 4:
                return date(parsed.year, 1, 1)
            return parsed
        except ValueError:
            continue
    return None


def _count_missing_daily_periods(periods: list[date]) -> int:
    if not periods:
        return 0
    unique = set(periods)
    span_days = (max(unique) - min(unique)).days + 1
    return max(0, span_days - len(unique))


def _count_duplicate_key_rows(file_name: str, rows: list[dict[str, str]], columns: list[str]) -> int:
    key_fields = KEY_FIELDS_BY_FILE.get(file_name)
    if not key_fields or not all(field in columns for field in key_fields):
        return 0
    seen: set[tuple[str, ...]] = set()
    duplicates = 0
    for row in rows:
        key = tuple(row.get(field, "") for field in key_fields)
        if key in seen:
            duplicates += 1
        else:
            seen.add(key)
    return duplicates
