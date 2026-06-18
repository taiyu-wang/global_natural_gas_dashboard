from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from europe_gas_pipeline.io import parse_float, read_csv, write_csv


CONSOLIDATED_FIELDS = [
    "source",
    "dataset",
    "route",
    "frequency",
    "period",
    "geography",
    "geography_code",
    "series",
    "metric",
    "metric_name",
    "value",
    "units",
    "product",
    "process",
    "source_file",
]


def build_consolidated_gas_database(
    raw_dir: str | Path,
    processed_dir: str | Path,
    start: str | None = None,
    end: str | None = None,
) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    output_path = Path(processed_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    rows.extend(_gie_storage_rows(raw_path / "agsi_storage_daily.csv"))
    rows.extend(_gie_lng_rows(raw_path / "alsi_lng_daily.csv"))
    rows.extend(_gie_unavailability_rows(raw_path / "agsi_unavailability.csv"))
    rows.extend(_gie_unavailability_rows(raw_path / "alsi_unavailability.csv"))
    for path in sorted(raw_path.glob("eia_*.csv")):
        rows.extend(_eia_rows(path))

    rows = [
        row
        for row in rows
        if row.get("period")
        and row.get("value") not in (None, "")
        and _period_in_range(str(row["period"]), start, end)
    ]
    rows.sort(key=lambda row: (row["source"], row["dataset"], row["period"], row["series"], row["metric"]))

    csv_path = output_path / "consolidated_gas_database.csv"
    sqlite_path = output_path / "consolidated_gas_database.sqlite"
    write_csv(csv_path, rows, CONSOLIDATED_FIELDS)
    _write_sqlite(sqlite_path, rows)
    return rows


def _gie_storage_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    output: list[dict[str, Any]] = []
    metrics = [
        ("gas_in_storage_twh", "Gas in storage", "TWh"),
        ("working_gas_volume_twh", "Working gas volume", "TWh"),
        ("full_pct", "Storage fullness", "%"),
        ("injection_gwh_d", "Injection", "GWh/d"),
        ("withdrawal_gwh_d", "Withdrawal", "GWh/d"),
        ("net_withdrawal_gwh_d", "Net withdrawal", "GWh/d"),
        ("injection_capacity_gwh_d", "Injection capacity", "GWh/d"),
        ("withdrawal_capacity_gwh_d", "Withdrawal capacity", "GWh/d"),
    ]
    for row in read_csv(path):
        geography = row.get("name") or row.get("country") or row.get("scope") or "EU"
        geography_code = row.get("code") or row.get("country") or row.get("scope")
        series = f"AGSI:{row.get('scope', '')}:{geography_code}"
        for field, name, units in metrics:
            output.append(
                _row(
                    source="GIE",
                    dataset="AGSI storage",
                    route="agsi/storage",
                    frequency="daily",
                    period=row.get("gas_day_start", ""),
                    geography=geography,
                    geography_code=geography_code,
                    series=series,
                    metric=field,
                    metric_name=name,
                    value=row.get(field, ""),
                    units=units,
                    product="Natural Gas",
                    process=row.get("type", ""),
                    source_file=path.name,
                )
            )
    return output


def _gie_lng_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    output: list[dict[str, Any]] = []
    metrics = [
        ("inventory_lng_1000_m3", "LNG inventory", "1000 m3 LNG"),
        ("inventory_gwh", "LNG inventory", "GWh"),
        ("sendout_gwh_d", "LNG sendout", "GWh/d"),
        ("dtmi_lng_1000_m3", "DTMI LNG", "1000 m3 LNG"),
        ("dtmi_gwh", "DTMI", "GWh"),
        ("dtrs_gwh_d", "DTRS", "GWh/d"),
        ("contracted_capacity_gwh_d", "Contracted LNG capacity", "GWh/d"),
        ("available_capacity_gwh_d", "Available LNG capacity", "GWh/d"),
    ]
    for row in read_csv(path):
        geography = row.get("name") or row.get("country") or row.get("scope") or "EU"
        geography_code = row.get("code") or row.get("country") or row.get("scope")
        series = f"ALSI:{row.get('scope', '')}:{geography_code}"
        for field, name, units in metrics:
            output.append(
                _row(
                    source="GIE",
                    dataset="ALSI LNG",
                    route="alsi/lng",
                    frequency="daily",
                    period=row.get("gas_day_start", ""),
                    geography=geography,
                    geography_code=geography_code,
                    series=series,
                    metric=field,
                    metric_name=name,
                    value=row.get(field, ""),
                    units=units,
                    product="LNG",
                    process=row.get("type", ""),
                    source_file=path.name,
                )
            )
    return output


def _gie_unavailability_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    output: list[dict[str, Any]] = []
    metrics = [
        ("volume_twh", "Unavailable volume", "TWh"),
        ("injection_gwh_d", "Unavailable injection", "GWh/d"),
        ("withdrawal_gwh_d", "Unavailable withdrawal", "GWh/d"),
        ("capacity_gwh_d", "Unavailable capacity", "GWh/d"),
    ]
    for row in read_csv(path):
        geography = row.get("facility_name") or row.get("company_name") or row.get("country")
        geography_code = row.get("facility_eic") or row.get("company_eic") or row.get("country")
        series = f"{row.get('dataset', '')}:unavailability:{geography_code}:{row.get('published', '')}"
        for field, name, units in metrics:
            output.append(
                _row(
                    source="GIE",
                    dataset=f"{row.get('dataset', 'GIE')} unavailability",
                    route=f"{row.get('dataset', 'gie').lower()}/unavailability",
                    frequency="event",
                    period=row.get("start") or row.get("published", ""),
                    geography=geography,
                    geography_code=geography_code,
                    series=series,
                    metric=field,
                    metric_name=name,
                    value=row.get(field, ""),
                    units=units,
                    product="Natural Gas",
                    process=row.get("type", ""),
                    source_file=path.name,
                )
            )
    return output


def _eia_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists() or "_facet_" in path.name:
        return []
    output: list[dict[str, Any]] = []
    for row in read_csv(path):
        route = row.get("route", "")
        if not route:
            continue
        output.append(
            _row(
                source="EIA",
                dataset=_eia_dataset_name(route),
                route=route,
                frequency=row.get("frequency", ""),
                period=row.get("period", ""),
                geography=row.get("area-name") or row.get("duoarea", ""),
                geography_code=row.get("duoarea", ""),
                series=row.get("series", ""),
                metric="value",
                metric_name=row.get("series-description") or row.get("process-name") or "Value",
                value=row.get("value", ""),
                units=row.get("units", ""),
                product=row.get("product-name", ""),
                process=row.get("process-name", ""),
                source_file=path.name,
            )
        )
    return output


def _eia_dataset_name(route: str) -> str:
    names = {
        "natural-gas/stor/wkly": "EIA weekly natural gas storage",
        "natural-gas/stor/sum": "EIA monthly natural gas storage",
        "natural-gas/pri/fut": "EIA natural gas spot and futures prices",
        "natural-gas/prod/sum": "EIA natural gas production",
        "natural-gas/move/impc": "EIA natural gas imports by country",
        "natural-gas/move/expc": "EIA natural gas exports by country",
    }
    return names.get(route, f"EIA {route}")


def _row(**kwargs: Any) -> dict[str, Any]:
    row = {field: kwargs.get(field, "") for field in CONSOLIDATED_FIELDS}
    value = parse_float(row["value"])
    row["value"] = value if value is not None else row["value"]
    return row


def _period_in_range(period: str, start: str | None, end: str | None) -> bool:
    normalized = _normalize_period(period)
    if not normalized:
        return False
    if start and normalized < _normalize_period(start):
        return False
    if end and normalized > _normalize_period(end):
        return False
    return True


def _normalize_period(value: str) -> str:
    if len(value) >= 10 and value[4:5] == "-" and value[7:8] == "-":
        return value[:10]
    if len(value) >= 7 and value[4:5] == "-":
        return f"{value[:7]}-01"
    if len(value) >= 4 and value[:4].isdigit():
        return f"{value[:4]}-01-01"
    return ""


def _write_sqlite(path: Path, rows: list[dict[str, Any]]) -> None:
    if path.exists():
        path.unlink()
    with sqlite3.connect(path) as conn:
        conn.execute(
            """
            CREATE TABLE gas_timeseries (
                source TEXT,
                dataset TEXT,
                route TEXT,
                frequency TEXT,
                period TEXT,
                geography TEXT,
                geography_code TEXT,
                series TEXT,
                metric TEXT,
                metric_name TEXT,
                value REAL,
                units TEXT,
                product TEXT,
                process TEXT,
                source_file TEXT
            )
            """
        )
        conn.executemany(
            f"INSERT INTO gas_timeseries ({', '.join(CONSOLIDATED_FIELDS)}) "
            f"VALUES ({', '.join(['?'] * len(CONSOLIDATED_FIELDS))})",
            [[row.get(field, "") for field in CONSOLIDATED_FIELDS] for row in rows],
        )
        conn.execute("CREATE INDEX idx_gas_timeseries_period ON gas_timeseries(period)")
        conn.execute("CREATE INDEX idx_gas_timeseries_dataset ON gas_timeseries(dataset)")
        conn.execute("CREATE INDEX idx_gas_timeseries_series ON gas_timeseries(series)")
        conn.execute("CREATE INDEX idx_gas_timeseries_geo ON gas_timeseries(geography_code)")
