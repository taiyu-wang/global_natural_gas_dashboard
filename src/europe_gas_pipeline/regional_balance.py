from __future__ import annotations

import calendar
from pathlib import Path
from typing import Any

from europe_gas_pipeline.io import parse_float, read_csv, write_csv
from europe_gas_pipeline.us_storage import BCF_TO_TWH


REGIONAL_BALANCE_FIELDS = [
    "region",
    "period",
    "frequency",
    "production_twh_d",
    "pipeline_imports_twh_d",
    "pipeline_exports_twh_d",
    "lng_imports_twh_d",
    "lng_exports_twh_d",
    "lng_sendout_twh_d",
    "demand_proxy_twh_d",
    "storage_inventory_twh",
    "storage_change_twh",
    "net_storage_injection_twh_d",
    "observed_supply_twh_d",
    "observed_disposition_twh_d",
    "balance_residual_twh_d",
    "coverage_status",
    "source_notes",
]

BCM_TO_TWH = 11.3912724


def build_regional_gas_balance(raw_dir: str | Path, processed_dir: str | Path) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    processed_path = Path(processed_dir)
    processed_path.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    rows.extend(_eu_balance_rows(processed_path / "eu_gas_balance_daily.csv"))
    rows.extend(_us_balance_rows(raw_path, processed_path))
    rows.extend(_china_balance_rows(processed_path / "china_gas_flows_monthly.csv"))
    rows.sort(key=lambda row: (row["region"], row["period"]))

    write_csv(processed_path / "regional_gas_balance_monthly.csv", rows, REGIONAL_BALANCE_FIELDS)
    return rows


def _eu_balance_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    by_month: dict[str, list[dict[str, str]]] = {}
    for row in read_csv(path):
        period = row.get("period", "")[:7]
        if period:
            by_month.setdefault(period, []).append(row)

    rows = []
    for period, month_rows in by_month.items():
        row = {
            "region": "EU",
            "period": period,
            "frequency": "monthly_avg_daily",
            "production_twh_d": _mean_field(month_rows, "domestic_production_twh_d"),
            "pipeline_imports_twh_d": _mean_field(month_rows, "pipeline_imports_twh_d"),
            "pipeline_exports_twh_d": _mean_field(month_rows, "pipeline_exports_twh_d"),
            "lng_imports_twh_d": "",
            "lng_exports_twh_d": "",
            "lng_sendout_twh_d": _mean_field(month_rows, "lng_sendout_twh_d"),
            "demand_proxy_twh_d": _mean_field(month_rows, "eurostat_demand_twh_d"),
            "storage_inventory_twh": _last_field(month_rows, "storage_twh"),
            "storage_change_twh": _sum_field(month_rows, "storage_change_twh"),
            "net_storage_injection_twh_d": _mean_field(month_rows, "net_storage_injection_twh_d"),
            "observed_supply_twh_d": _mean_field(month_rows, "total_observed_supply_twh_d"),
            "observed_disposition_twh_d": "",
            "balance_residual_twh_d": _mean_field(month_rows, "apparent_market_balance_twh_d"),
            "coverage_status": "partial" if _mean_field(month_rows, "eurostat_demand_twh_d") == "" else "balance proxy",
            "source_notes": "EU daily AGSI/ALSI balance averaged to month; pipeline and demand fields depend on optional raw files.",
        }
        row["observed_supply_twh_d"] = row["observed_supply_twh_d"] or _sum_present(
            row["production_twh_d"],
            row["pipeline_imports_twh_d"],
            row["lng_sendout_twh_d"],
        )
        row["observed_disposition_twh_d"] = _sum_present(
            row["demand_proxy_twh_d"],
            row["pipeline_exports_twh_d"],
            row["net_storage_injection_twh_d"],
        )
        rows.append(_clean_row(row))
    return rows


def _us_balance_rows(raw_path: Path, processed_path: Path) -> list[dict[str, Any]]:
    production = _us_production_by_month(processed_path / "us_production_projection_monthly.csv")
    imports = _eia_trade_by_month(raw_path / "eia_natural_gas_imports_monthly.csv", {"IRP": "pipeline_imports_twh_d", "IML": "lng_imports_twh_d"})
    exports = _eia_trade_by_month(raw_path / "eia_natural_gas_exports_monthly.csv", {"ENP": "pipeline_exports_twh_d", "ENG": "lng_exports_twh_d", "EVT": "lng_exports_twh_d"})
    storage = _eia_storage_by_month(raw_path / "eia_natural_gas_storage_monthly.csv")
    months = sorted(set(production) | set(imports) | set(exports) | set(storage))

    rows = []
    for period in months:
        fields = {}
        fields.update(imports.get(period, {}))
        fields.update(exports.get(period, {}))
        fields.update(storage.get(period, {}))
        fields["production_twh_d"] = production.get(period, "")
        observed_supply = _sum_present(fields.get("production_twh_d"), fields.get("pipeline_imports_twh_d"), fields.get("lng_imports_twh_d"))
        observed_disposition = _sum_present(fields.get("pipeline_exports_twh_d"), fields.get("lng_exports_twh_d"), fields.get("net_storage_injection_twh_d"))
        rows.append(
            _clean_row(
                {
                    "region": "US",
                    "period": period,
                    "frequency": "monthly_avg_daily",
                    "production_twh_d": fields.get("production_twh_d", ""),
                    "pipeline_imports_twh_d": fields.get("pipeline_imports_twh_d", ""),
                    "pipeline_exports_twh_d": fields.get("pipeline_exports_twh_d", ""),
                    "lng_imports_twh_d": fields.get("lng_imports_twh_d", ""),
                    "lng_exports_twh_d": fields.get("lng_exports_twh_d", ""),
                    "lng_sendout_twh_d": "",
                    "demand_proxy_twh_d": "",
                    "storage_inventory_twh": fields.get("storage_inventory_twh", ""),
                    "storage_change_twh": fields.get("storage_change_twh", ""),
                    "net_storage_injection_twh_d": fields.get("net_storage_injection_twh_d", ""),
                    "observed_supply_twh_d": observed_supply,
                    "observed_disposition_twh_d": observed_disposition,
                    "balance_residual_twh_d": "",
                    "coverage_status": "partial",
                    "source_notes": "EIA monthly US production/trade/storage proxy; no demand series is included yet.",
                }
            )
        )
    return rows


def _china_balance_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    flows: dict[str, dict[str, float]] = {}
    for row in read_csv(path):
        period = row.get("period", "")[:7]
        flow = row.get("flow_group", "")
        value_bcm = parse_float(row.get("value_bcm"))
        if not period or value_bcm is None:
            continue
        flows.setdefault(period, {})
        flows[period][flow] = flows[period].get(flow, 0.0) + value_bcm

    rows = []
    for period, month_flows in sorted(flows.items()):
        days = _days_in_month(period)
        fields = {
            "pipeline_imports_twh_d": _bcm_month_to_twh_d(month_flows.get("Pipeline imports"), days),
            "pipeline_exports_twh_d": _bcm_month_to_twh_d(month_flows.get("Pipeline exports"), days),
            "lng_imports_twh_d": _bcm_month_to_twh_d(month_flows.get("LNG imports"), days),
            "lng_exports_twh_d": _bcm_month_to_twh_d(month_flows.get("LNG exports"), days),
            "demand_proxy_twh_d": _bcm_month_to_twh_d(month_flows.get("Observed demand"), days),
            "net_storage_injection_twh_d": _bcm_month_to_twh_d(month_flows.get("Stock change"), days),
            "storage_inventory_twh": _bcm_to_twh(month_flows.get("Closing stocks")),
        }
        observed_supply = _sum_present(fields["pipeline_imports_twh_d"], fields["lng_imports_twh_d"])
        observed_disposition = _sum_present(
            fields["demand_proxy_twh_d"],
            fields["pipeline_exports_twh_d"],
            fields["lng_exports_twh_d"],
            fields["net_storage_injection_twh_d"],
        )
        rows.append(
            _clean_row(
                {
                    "region": "China",
                    "period": period,
                    "frequency": "monthly_avg_daily",
                    "production_twh_d": "",
                    "pipeline_imports_twh_d": fields["pipeline_imports_twh_d"],
                    "pipeline_exports_twh_d": fields["pipeline_exports_twh_d"],
                    "lng_imports_twh_d": fields["lng_imports_twh_d"],
                    "lng_exports_twh_d": fields["lng_exports_twh_d"],
                    "lng_sendout_twh_d": "",
                    "demand_proxy_twh_d": fields["demand_proxy_twh_d"],
                    "storage_inventory_twh": fields["storage_inventory_twh"],
                    "storage_change_twh": "",
                    "net_storage_injection_twh_d": fields["net_storage_injection_twh_d"],
                    "observed_supply_twh_d": observed_supply,
                    "observed_disposition_twh_d": observed_disposition,
                    "balance_residual_twh_d": _subtract(observed_supply, observed_disposition),
                    "coverage_status": "partial",
                    "source_notes": "JODI China monthly trade/demand rows converted from bcm to average TWh/d; production and live storage are not available.",
                }
            )
        )
    return rows


def _us_production_by_month(path: Path) -> dict[str, float]:
    if not path.exists():
        return {}
    output = {}
    for row in read_csv(path):
        if row.get("production_metric") != "Dry Production" or str(row.get("scenario", "")).lower() != "actual":
            continue
        value = parse_float(row.get("production_twh_d"))
        if value is not None:
            output[row.get("period", "")[:7]] = value
    return output


def _eia_trade_by_month(path: Path, process_map: dict[str, str]) -> dict[str, dict[str, float]]:
    if not path.exists():
        return {}
    output: dict[str, dict[str, float]] = {}
    for row in read_csv(path):
        field = process_map.get(row.get("process", ""))
        if not field:
            continue
        period = row.get("period", "")[:7]
        if row.get("duoarea") not in {"NUS-Z00", "NUS"}:
            continue
        value = _mmcf_month_to_twh_d(row.get("value"), period)
        if period and value is not None:
            output.setdefault(period, {})
            output[period][field] = _round(output[period].get(field, 0.0) + value)
    return output


def _eia_storage_by_month(path: Path) -> dict[str, dict[str, float]]:
    if not path.exists():
        return {}
    output: dict[str, dict[str, float]] = {}
    for row in read_csv(path):
        period = row.get("period", "")[:7]
        process = row.get("process", "")
        if row.get("duoarea") not in {"NUS", "R48"} or not period:
            continue
        value = _mmcf_to_twh(row.get("value"))
        if value is None:
            continue
        output.setdefault(period, {})
        if process == "SAO":
            output[period]["storage_inventory_twh"] = value
        elif process == "SAH":
            output[period]["storage_change_twh"] = value
        elif process == "SAI":
            output[period]["_storage_injection_twh"] = output[period].get("_storage_injection_twh", 0.0) + value
        elif process == "SAW":
            output[period]["_storage_withdrawal_twh"] = output[period].get("_storage_withdrawal_twh", 0.0) + value
    for period, values in output.items():
        if "_storage_injection_twh" in values or "_storage_withdrawal_twh" in values:
            values["net_storage_injection_twh_d"] = _round(
                (values.get("_storage_injection_twh", 0.0) - values.get("_storage_withdrawal_twh", 0.0)) / _days_in_month(period)
            )
        values.pop("_storage_injection_twh", None)
        values.pop("_storage_withdrawal_twh", None)
    return output


def _mean_field(rows: list[dict[str, str]], field: str) -> float | str:
    values = [parse_float(row.get(field)) for row in rows]
    values = [value for value in values if value is not None]
    return _round(sum(values) / len(values)) if values else ""


def _sum_field(rows: list[dict[str, str]], field: str) -> float | str:
    values = [parse_float(row.get(field)) for row in rows]
    values = [value for value in values if value is not None]
    return _round(sum(values)) if values else ""


def _last_field(rows: list[dict[str, str]], field: str) -> float | str:
    for row in reversed(rows):
        value = parse_float(row.get(field))
        if value is not None:
            return _round(value)
    return ""


def _sum_present(*values: Any) -> float | str:
    parsed = [parse_float(value) for value in values if value != ""]
    parsed = [value for value in parsed if value is not None]
    return _round(sum(parsed)) if parsed else ""


def _subtract(left: Any, right: Any) -> float | str:
    left_value = parse_float(left)
    right_value = parse_float(right)
    if left_value is None or right_value is None:
        return ""
    return _round(left_value - right_value)


def _mmcf_month_to_twh_d(value: Any, period: str) -> float | None:
    twh = _mmcf_to_twh(value)
    if twh is None or not period:
        return None
    return _round(twh / _days_in_month(period))


def _mmcf_to_twh(value: Any) -> float | None:
    parsed = parse_float(value)
    return _round(parsed / 1000 * BCF_TO_TWH) if parsed is not None else None


def _bcm_month_to_twh_d(value: Any, days: int) -> float | str:
    twh = _bcm_to_twh(value)
    return _round(twh / days) if twh != "" else ""


def _bcm_to_twh(value: Any) -> float | str:
    parsed = parse_float(value)
    return _round(parsed * BCM_TO_TWH) if parsed is not None else ""


def _days_in_month(period: str) -> int:
    year, month = [int(part) for part in period[:7].split("-")]
    return calendar.monthrange(year, month)[1]


def _clean_row(row: dict[str, Any]) -> dict[str, Any]:
    return {field: row.get(field, "") for field in REGIONAL_BALANCE_FIELDS}


def _round(value: float) -> float:
    return round(value, 6)
