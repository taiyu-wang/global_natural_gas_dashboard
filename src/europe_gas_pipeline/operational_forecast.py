from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean
from typing import Any

from europe_gas_pipeline.io import parse_float, read_csv, write_csv


OPERATIONAL_FORECAST_FIELDS = [
    "period",
    "forecast_day",
    "latest_actual_period",
    "latest_storage_twh",
    "working_gas_volume_twh",
    "baseline_recent_injection_twh_d",
    "forecast_hdd18",
    "weather_hdd_reference",
    "weather_adjustment_twh_d",
    "pipeline_net_imports_twh_d",
    "pipeline_reference_twh_d",
    "pipeline_adjustment_twh_d",
    "lng_sendout_twh_d",
    "lng_reference_twh_d",
    "lng_adjustment_twh_d",
    "baseline_net_injection_twh_d",
    "low_net_injection_twh_d",
    "high_net_injection_twh_d",
    "baseline_storage_twh",
    "low_storage_twh",
    "high_storage_twh",
    "baseline_full_pct",
    "low_full_pct",
    "high_full_pct",
    "target_90_storage_twh",
    "baseline_gap_to_90_twh",
    "weather_basis",
    "input_coverage_status",
    "method",
]


def build_eu_operational_forecast(
    raw_dir: str | Path,
    processed_dir: str | Path,
    horizon_days: int = 30,
    recent_window_days: int = 14,
    hdd_sensitivity_twh_d: float = 0.12,
    low_adjustment_twh_d: float = -1.0,
    high_adjustment_twh_d: float = 1.0,
) -> list[dict[str, Any]]:
    """Build a transparent short-term EU storage forecast from public operational proxies."""
    raw_path = Path(raw_dir)
    processed_path = Path(processed_dir)
    processed_path.mkdir(parents=True, exist_ok=True)

    storage = _storage_history(raw_path / "agsi_storage_daily.csv")
    if not storage or horizon_days < 1:
        raise RuntimeError("No usable EU AGSI storage rows; preserving last good operational forecast.")

    weather = _weather_history(processed_path / "eu_weather_forecast_daily.csv")
    pipeline = _pipeline_history(raw_path / "eu_pipeline_flow_daily.csv")
    lng = _lng_history(raw_path / "alsi_lng_daily.csv")

    latest = storage[-1]
    latest_period = latest["period"]
    recent_injection = _recent_mean(storage, "net_injection_twh_d", recent_window_days) or 0.0
    working_gas = latest["working_gas_volume_twh"] or _working_gas_from_full(latest)
    target_90 = working_gas * 0.9 if working_gas else None

    hdd_reference = _reference_mean(weather, "hdd18", latest_period, recent_window_days)
    pipeline_latest_row = _latest_row(pipeline, latest_period)
    pipeline_available = _is_recent(pipeline, latest_period)
    pipeline_reference = _reference_mean(pipeline, "net_pipeline_imports_twh_d", latest_period, recent_window_days)
    pipeline_latest = pipeline_latest_row.get("net_pipeline_imports_twh_d") if pipeline_available and pipeline_latest_row else None
    pipeline_adjustment = _difference(pipeline_latest, pipeline_reference)
    lng_available = _is_recent(lng, latest_period)
    lng_reference = _reference_mean(lng, "lng_sendout_twh_d", latest_period, recent_window_days)
    lng_latest = _latest_value(lng, "lng_sendout_twh_d", latest_period) if lng_available else None
    lng_adjustment = _difference(lng_latest, lng_reference)

    baseline_storage = latest["storage_twh"]
    low_storage = latest["storage_twh"]
    high_storage = latest["storage_twh"]
    rows = []
    for forecast_day in range(1, horizon_days + 1):
        period = latest_period + timedelta(days=forecast_day)
        weather_row = next((row for row in weather if row["period"] == period), None)
        forecast_hdd = weather_row["hdd18"] if weather_row else hdd_reference
        driver_decay = max(0.0, 1.0 - ((forecast_day - 1) / 14))
        weather_adjustment = (
            -hdd_sensitivity_twh_d * (forecast_hdd - hdd_reference)
            if forecast_hdd is not None and hdd_reference is not None
            else 0.0
        )
        applied_pipeline_adjustment = pipeline_adjustment * driver_decay
        applied_lng_adjustment = lng_adjustment * driver_decay
        baseline_injection = recent_injection + weather_adjustment + applied_pipeline_adjustment + applied_lng_adjustment
        low_injection = baseline_injection + low_adjustment_twh_d
        high_injection = baseline_injection + high_adjustment_twh_d

        baseline_storage = _bounded_storage(baseline_storage + baseline_injection, working_gas)
        low_storage = _bounded_storage(low_storage + low_injection, working_gas)
        high_storage = _bounded_storage(high_storage + high_injection, working_gas)
        rows.append(
            {
                "period": period.isoformat(),
                "forecast_day": forecast_day,
                "latest_actual_period": latest_period.isoformat(),
                "latest_storage_twh": _round(latest["storage_twh"]),
                "working_gas_volume_twh": _blank_round(working_gas),
                "baseline_recent_injection_twh_d": _round(recent_injection),
                "forecast_hdd18": _blank_round(forecast_hdd),
                "weather_hdd_reference": _blank_round(hdd_reference),
                "weather_adjustment_twh_d": _round(weather_adjustment),
                "pipeline_net_imports_twh_d": _blank_round(pipeline_latest),
                "pipeline_reference_twh_d": _blank_round(pipeline_reference),
                "pipeline_adjustment_twh_d": _round(applied_pipeline_adjustment),
                "lng_sendout_twh_d": _blank_round(lng_latest),
                "lng_reference_twh_d": _blank_round(lng_reference),
                "lng_adjustment_twh_d": _round(applied_lng_adjustment),
                "baseline_net_injection_twh_d": _round(baseline_injection),
                "low_net_injection_twh_d": _round(low_injection),
                "high_net_injection_twh_d": _round(high_injection),
                "baseline_storage_twh": _round(baseline_storage),
                "low_storage_twh": _round(low_storage),
                "high_storage_twh": _round(high_storage),
                "baseline_full_pct": _full_pct(baseline_storage, working_gas),
                "low_full_pct": _full_pct(low_storage, working_gas),
                "high_full_pct": _full_pct(high_storage, working_gas),
                "target_90_storage_twh": _blank_round(target_90),
                "baseline_gap_to_90_twh": _blank_round(max(target_90 - baseline_storage, 0.0))
                if target_90 is not None
                else "",
                "weather_basis": "ECMWF IFS forecast proxy" if weather_row else "recent HDD reference fallback",
                "input_coverage_status": _coverage_status(
                    _weather_state(weather_row),
                    _pipeline_state(pipeline_latest_row, pipeline_available),
                    "complete" if lng_available else "missing",
                ),
                "method": (
                    "Recent AGSI net injection plus explicit ECMWF-HDD, ENTSOG external pipeline-flow, "
                    "and GIE LNG-sendout proxy adjustments; flow deviations decay over 14 days and "
                    "low/high cases shift daily injection."
                ),
            }
        )

    write_csv(processed_path / "eu_operational_storage_forecast_daily.csv", rows, OPERATIONAL_FORECAST_FIELDS)
    return rows


def _storage_history(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    output = []
    for row in read_csv(path):
        if row.get("scope", "").upper() != "EU" and row.get("code", "").lower() != "eu":
            continue
        period = _parse_date(row.get("gas_day_start", ""))
        storage = parse_float(row.get("gas_in_storage_twh"))
        if period is None or storage is None:
            continue
        injection = parse_float(row.get("injection_gwh_d"))
        withdrawal = parse_float(row.get("withdrawal_gwh_d"))
        net_withdrawal = parse_float(row.get("net_withdrawal_gwh_d"))
        if injection is not None and withdrawal is not None:
            net_injection = (injection - withdrawal) / 1000
        elif net_withdrawal is not None:
            net_injection = -net_withdrawal / 1000
        else:
            net_injection = None
        output.append(
            {
                "period": period,
                "storage_twh": storage,
                "working_gas_volume_twh": parse_float(row.get("working_gas_volume_twh")),
                "full_pct": parse_float(row.get("full_pct")),
                "net_injection_twh_d": net_injection,
            }
        )
    return sorted(output, key=lambda row: row["period"])


def _weather_history(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    output = []
    for row in read_csv(path):
        period = _parse_date(row.get("period", ""))
        hdd = parse_float(row.get("hdd18"))
        if period is not None and hdd is not None:
            output.append(
                {
                    "period": period,
                    "hdd18": hdd,
                    "location_coverage_pct": parse_float(row.get("location_coverage_pct")),
                }
            )
    return sorted(output, key=lambda row: row["period"])


def _pipeline_history(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    by_period: dict[date, dict[str, Any]] = {}
    for row in read_csv(path):
        period = _parse_date(row.get("period") or row.get("gas_day_start") or "")
        value = parse_float(row.get("value_twh_d") or row.get("twh_d"))
        group = (row.get("flow_group") or row.get("direction") or "").lower()
        if period is None or value is None or group not in {"import", "imports", "entry", "export", "exports", "exit"}:
            continue
        values = by_period.setdefault(period, {"imports": 0.0, "exports": 0.0, "coverage_status": "complete"})
        values["imports" if group in {"import", "imports", "entry"} else "exports"] += value
        if str(row.get("coverage_status", "")).lower() == "partial":
            values["coverage_status"] = "partial"
    return [
        {
            "period": period,
            "net_pipeline_imports_twh_d": values["imports"] - values["exports"],
            "coverage_status": values["coverage_status"],
        }
        for period, values in sorted(by_period.items())
    ]


def _lng_history(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    output = []
    for row in read_csv(path):
        if row.get("scope", "").upper() != "EU" and row.get("code", "").lower() != "eu":
            continue
        period = _parse_date(row.get("gas_day_start", ""))
        sendout = parse_float(row.get("sendout_gwh_d"))
        if period is not None and sendout is not None:
            output.append({"period": period, "lng_sendout_twh_d": sendout / 1000})
    return sorted(output, key=lambda row: row["period"])


def _recent_mean(rows: list[dict[str, Any]], field: str, window: int) -> float | None:
    values = [row[field] for row in rows[-max(window, 1) :] if row.get(field) is not None]
    return mean(values) if values else None


def _reference_mean(rows: list[dict[str, Any]], field: str, as_of: date, window: int) -> float | None:
    values = [row[field] for row in rows if row["period"] <= as_of and row["period"] > as_of - timedelta(days=window)]
    return mean(values) if values else None


def _latest_value(rows: list[dict[str, Any]], field: str, as_of: date) -> float | None:
    eligible = [row for row in rows if row["period"] <= as_of]
    return eligible[-1][field] if eligible else None


def _latest_row(rows: list[dict[str, Any]], as_of: date) -> dict[str, Any] | None:
    eligible = [row for row in rows if row["period"] <= as_of]
    return eligible[-1] if eligible else None


def _is_recent(rows: list[dict[str, Any]], as_of: date, max_age_days: int = 7) -> bool:
    eligible = [row for row in rows if row["period"] <= as_of]
    return bool(eligible) and (as_of - eligible[-1]["period"]).days <= max_age_days


def _difference(current: float | None, reference: float | None) -> float:
    return (current - reference) if current is not None and reference is not None else 0.0


def _weather_state(row: dict[str, Any] | None) -> str:
    if not row:
        return "missing"
    coverage = row.get("location_coverage_pct")
    return "complete" if coverage is None or coverage >= 95 else "partial"


def _pipeline_state(row: dict[str, Any] | None, available: bool) -> str:
    if not available or not row:
        return "missing"
    return "partial" if row.get("coverage_status") == "partial" else "complete"


def _coverage_status(weather: str, pipeline: str, lng: str) -> str:
    states = [weather, pipeline, lng]
    if all(state == "complete" for state in states):
        return "complete"
    if all(state == "missing" for state in states):
        return "storage only"
    return "partial"


def _working_gas_from_full(row: dict[str, Any]) -> float | None:
    full_pct = row.get("full_pct")
    return row["storage_twh"] / (full_pct / 100) if full_pct else None


def _bounded_storage(storage: float, working_gas: float | None) -> float:
    return min(max(storage, 0.0), working_gas) if working_gas else max(storage, 0.0)


def _full_pct(storage: float, working_gas: float | None) -> float | str:
    return _round(storage / working_gas * 100) if working_gas else ""


def _blank_round(value: float | None) -> float | str:
    return _round(value) if value is not None else ""


def _parse_date(value: str) -> date | None:
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _round(value: float) -> float:
    return round(value, 6)
