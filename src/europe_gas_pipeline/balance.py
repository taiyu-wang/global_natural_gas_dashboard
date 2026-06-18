from __future__ import annotations

from calendar import monthrange
from datetime import date
from pathlib import Path
from typing import Any

from europe_gas_pipeline.io import parse_float, read_csv, write_csv


EU_BALANCE_FIELDS = [
    "period",
    "storage_twh",
    "storage_full_pct",
    "storage_change_twh",
    "injection_twh_d",
    "withdrawal_twh_d",
    "net_storage_injection_twh_d",
    "lng_inventory_twh",
    "lng_inventory_change_twh",
    "lng_sendout_twh_d",
    "pipeline_imports_twh_d",
    "pipeline_exports_twh_d",
    "domestic_production_twh_d",
    "eurostat_demand_twh_d",
    "total_observed_supply_twh_d",
    "supply_available_to_market_twh_d",
    "apparent_market_balance_twh_d",
]


def build_eu_balance(raw_dir: str | Path, processed_dir: str | Path) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    processed_path = Path(processed_dir)
    processed_path.mkdir(parents=True, exist_ok=True)

    storage_by_day = _eu_rows_by_day(raw_path / "agsi_storage_daily.csv")
    lng_by_day = _eu_rows_by_day(raw_path / "alsi_lng_daily.csv")
    flow_by_day = _flow_rows_by_day(raw_path / "eu_pipeline_flow_daily.csv")
    demand_by_day = _monthly_demand_by_day(raw_path / "eurostat_gas_demand_monthly.csv")
    days = sorted(set(storage_by_day) | set(lng_by_day))

    rows: list[dict[str, Any]] = []
    previous_storage: float | None = None
    previous_lng_inventory: float | None = None
    for day in days:
        storage = storage_by_day.get(day, {})
        lng = lng_by_day.get(day, {})
        flows = flow_by_day.get(day, {})
        storage_twh = parse_float(storage.get("gas_in_storage_twh"))
        lng_inventory_twh = _gwh_to_twh(lng.get("inventory_gwh"))
        injection_twh_d = _gwh_to_twh(storage.get("injection_gwh_d"))
        withdrawal_twh_d = _gwh_to_twh(storage.get("withdrawal_gwh_d"))
        lng_sendout_twh_d = _gwh_to_twh(lng.get("sendout_gwh_d"))
        net_storage_injection = _subtract(injection_twh_d, withdrawal_twh_d)
        pipeline_imports = flows.get("pipeline_imports_twh_d")
        pipeline_exports = flows.get("pipeline_exports_twh_d")
        domestic_production = flows.get("domestic_production_twh_d")
        eurostat_demand = demand_by_day.get(day)
        total_observed_supply = _sum_values(
            pipeline_imports,
            domestic_production,
            lng_sendout_twh_d,
            withdrawal_twh_d,
        )
        apparent_market_balance = _market_balance(
            total_observed_supply,
            injection_twh_d,
            pipeline_exports,
            eurostat_demand,
        )

        row = {
            "period": day,
            "storage_twh": _blank_none(storage_twh),
            "storage_full_pct": _blank_none(parse_float(storage.get("full_pct"))),
            "storage_change_twh": _change(storage_twh, previous_storage),
            "injection_twh_d": _blank_none(injection_twh_d),
            "withdrawal_twh_d": _blank_none(withdrawal_twh_d),
            "net_storage_injection_twh_d": _blank_none(net_storage_injection),
            "lng_inventory_twh": _blank_none(lng_inventory_twh),
            "lng_inventory_change_twh": _change(lng_inventory_twh, previous_lng_inventory),
            "lng_sendout_twh_d": _blank_none(lng_sendout_twh_d),
            "pipeline_imports_twh_d": _blank_none(pipeline_imports),
            "pipeline_exports_twh_d": _blank_none(pipeline_exports),
            "domestic_production_twh_d": _blank_none(domestic_production),
            "eurostat_demand_twh_d": _blank_none(eurostat_demand),
            "total_observed_supply_twh_d": _blank_none(total_observed_supply),
            "supply_available_to_market_twh_d": _blank_none(_subtract(lng_sendout_twh_d, net_storage_injection)),
            "apparent_market_balance_twh_d": _blank_none(apparent_market_balance),
        }
        rows.append(row)

        if storage_twh is not None:
            previous_storage = storage_twh
        if lng_inventory_twh is not None:
            previous_lng_inventory = lng_inventory_twh

    write_csv(processed_path / "eu_gas_balance_daily.csv", rows, EU_BALANCE_FIELDS)
    return rows


def _eu_rows_by_day(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    output: dict[str, dict[str, str]] = {}
    for row in read_csv(path):
        if not _is_eu_row(row):
            continue
        day = row.get("gas_day_start", "")[:10]
        if day:
            output[day] = row
    return output


def _flow_rows_by_day(path: Path) -> dict[str, dict[str, float]]:
    if not path.exists():
        return {}
    output: dict[str, dict[str, float]] = {}
    for row in read_csv(path):
        period = (row.get("period") or row.get("gas_day_start") or row.get("date") or "")[:10]
        group = (row.get("flow_group") or row.get("category") or row.get("direction") or "").strip().lower()
        value = _flow_value_twh(row)
        if not period or value is None:
            continue
        field = _flow_group_field(group)
        if not field:
            continue
        output.setdefault(period, {"pipeline_imports_twh_d": 0.0, "pipeline_exports_twh_d": 0.0, "domestic_production_twh_d": 0.0})
        output[period][field] = _round(output[period][field] + value)
    return output


def _flow_value_twh(row: dict[str, str]) -> float | None:
    twh = parse_float(row.get("value_twh_d") or row.get("twh_d"))
    if twh is not None:
        return twh
    gwh = parse_float(row.get("value_gwh_d") or row.get("gwh_d") or row.get("value"))
    return _round(gwh / 1000) if gwh is not None else None


def _flow_group_field(group: str) -> str:
    if group in {"import", "imports", "pipeline_import", "pipeline_imports", "entry"}:
        return "pipeline_imports_twh_d"
    if group in {"export", "exports", "pipeline_export", "pipeline_exports", "exit"}:
        return "pipeline_exports_twh_d"
    if group in {"production", "domestic_production", "indigenous_production"}:
        return "domestic_production_twh_d"
    return ""


def _monthly_demand_by_day(path: Path) -> dict[str, float]:
    if not path.exists():
        return {}
    output: dict[str, float] = {}
    for row in read_csv(path):
        period = row.get("period", "")
        if len(period) < 7:
            continue
        demand = parse_float(row.get("demand_twh") or row.get("value_twh") or row.get("value"))
        if demand is None:
            continue
        year = int(period[:4])
        month = int(period[5:7])
        days = monthrange(year, month)[1]
        daily = _round(demand / days)
        for day in range(1, days + 1):
            output[date(year, month, day).isoformat()] = daily
    return output


def _is_eu_row(row: dict[str, str]) -> bool:
    return row.get("scope", "").upper() == "EU" or row.get("code", "").lower() == "eu"


def _gwh_to_twh(value: Any) -> float | None:
    parsed = parse_float(value)
    return _round(parsed / 1000) if parsed is not None else None


def _change(current: float | None, previous: float | None) -> float | str:
    if current is None or previous is None:
        return ""
    return _round(current - previous)


def _subtract(left: float | None, right: float | None) -> float | None:
    if left is None or right is None:
        return None
    return _round(left - right)


def _sum_values(*values: float | None) -> float | None:
    present = [value for value in values if value is not None]
    if not present:
        return None
    return _round(sum(present))


def _market_balance(
    total_observed_supply: float | None,
    injection_twh_d: float | None,
    pipeline_exports_twh_d: float | None,
    eurostat_demand_twh_d: float | None,
) -> float | None:
    if total_observed_supply is None or eurostat_demand_twh_d is None:
        return None
    return _round(total_observed_supply - (injection_twh_d or 0.0) - (pipeline_exports_twh_d or 0.0) - eurostat_demand_twh_d)


def _blank_none(value: float | None) -> float | str:
    return value if value is not None else ""


def _round(value: float) -> float:
    return round(value, 6)
