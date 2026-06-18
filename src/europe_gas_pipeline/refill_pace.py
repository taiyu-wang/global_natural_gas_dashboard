from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean
from typing import Any

from europe_gas_pipeline.io import parse_float, read_csv, write_csv


EU_REFILL_PACE_FIELDS = [
    "period",
    "storage_twh",
    "working_gas_volume_twh",
    "full_pct",
    "net_injection_twh_d",
    "net_injection_7d_twh_d",
    "net_injection_14d_twh_d",
    "net_injection_30d_twh_d",
    "normal_net_injection_twh_d",
    "target_90_storage_twh",
    "target_95_storage_twh",
    "target_90_gap_twh",
    "target_95_gap_twh",
    "days_to_nov1",
    "required_90_twh_d",
    "required_95_twh_d",
    "days_to_90_at_30d_rate",
    "days_to_95_at_30d_rate",
    "target_90_status",
    "target_95_status",
    "baseline_target_miss_probability",
    "low_case_target_miss_probability",
    "high_case_target_miss_probability",
    "method",
]


def build_eu_refill_pace(
    raw_dir: str | Path,
    processed_dir: str | Path,
    current_year: int | None = None,
    target_month: int = 11,
    target_day: int = 1,
) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    processed_path = Path(processed_dir)
    processed_path.mkdir(parents=True, exist_ok=True)

    history = _eu_storage_rows(raw_path / "agsi_storage_daily.csv", current_year=current_year)
    rows = _build_refill_rows(history, target_month, target_day)
    write_csv(processed_path / "eu_refill_pace_daily.csv", rows, EU_REFILL_PACE_FIELDS)
    return rows


def _build_refill_rows(history: list[dict[str, Any]], target_month: int, target_day: int) -> list[dict[str, Any]]:
    if not history:
        return []

    rows: list[dict[str, Any]] = []
    all_net_by_period = {row["period"]: row["net_injection_twh_d"] for row in history}
    historical_by_key = _historical_net_by_key(history)
    current_year = max(row["period"].year for row in history)
    current_rows = [row for row in history if row["period"].year == current_year]
    for index, row in enumerate(current_rows):
        period = row["period"]
        working_gas = row["working_gas_volume_twh"] or _working_gas_from_full(row)
        target_date = date(period.year, target_month, target_day)
        days_to_target = max((target_date - period).days, 0)
        target_90 = working_gas * 0.90 if working_gas else None
        target_95 = working_gas * 0.95 if working_gas else None
        gap_90 = _target_gap(target_90, row["storage_twh"])
        gap_95 = _target_gap(target_95, row["storage_twh"])
        rate_7d = _trailing_rate(current_rows[: index + 1], 7)
        rate_14d = _trailing_rate(current_rows[: index + 1], 14)
        rate_30d = _trailing_rate(current_rows[: index + 1], 30)
        normal_rate = _normal_seasonal_rate(period, historical_by_key)
        baseline_miss = _target_miss_probability(rate_30d, gap_90, days_to_target, 0.0)
        low_miss = _target_miss_probability(rate_30d, gap_90, days_to_target, -1.0)
        high_miss = _target_miss_probability(rate_30d, gap_90, days_to_target, 1.0)
        rows.append(
            {
                "period": period.isoformat(),
                "storage_twh": _round(row["storage_twh"]),
                "working_gas_volume_twh": _round(working_gas) if working_gas else "",
                "full_pct": _round(row["full_pct"]) if row["full_pct"] is not None else "",
                "net_injection_twh_d": _round(row["net_injection_twh_d"]),
                "net_injection_7d_twh_d": rate_7d,
                "net_injection_14d_twh_d": rate_14d,
                "net_injection_30d_twh_d": rate_30d,
                "normal_net_injection_twh_d": normal_rate,
                "target_90_storage_twh": _round(target_90) if target_90 is not None else "",
                "target_95_storage_twh": _round(target_95) if target_95 is not None else "",
                "target_90_gap_twh": gap_90,
                "target_95_gap_twh": gap_95,
                "days_to_nov1": days_to_target,
                "required_90_twh_d": _required_rate(gap_90, days_to_target),
                "required_95_twh_d": _required_rate(gap_95, days_to_target),
                "days_to_90_at_30d_rate": _days_to_target_at_rate(gap_90, rate_30d),
                "days_to_95_at_30d_rate": _days_to_target_at_rate(gap_95, rate_30d),
                "target_90_status": _target_status(gap_90, rate_30d, days_to_target),
                "target_95_status": _target_status(gap_95, rate_30d, days_to_target),
                "baseline_target_miss_probability": baseline_miss,
                "low_case_target_miss_probability": low_miss,
                "high_case_target_miss_probability": high_miss,
                "method": "Actual AGSI net injections; normal pace uses prior-year same seasonal day with +/-3 day fallback.",
            }
        )
    return rows


def _eu_storage_rows(path: Path, current_year: int | None = None) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for raw in read_csv(path):
        if raw.get("scope", "").upper() != "EU" and raw.get("code", "").lower() != "eu":
            continue
        period = _parse_date(raw.get("gas_day_start", ""))
        storage = parse_float(raw.get("gas_in_storage_twh"))
        if period is None or storage is None:
            continue
        if current_year is not None and period.year > current_year:
            continue
        rows.append(
            {
                "period": period,
                "storage_twh": storage,
                "working_gas_volume_twh": parse_float(raw.get("working_gas_volume_twh")),
                "full_pct": parse_float(raw.get("full_pct")),
                "net_injection_twh_d": _net_injection(raw),
            }
        )
    return sorted(rows, key=lambda item: item["period"])


def _net_injection(row: dict[str, str]) -> float:
    injection = parse_float(row.get("injection_gwh_d"))
    withdrawal = parse_float(row.get("withdrawal_gwh_d"))
    if injection is not None or withdrawal is not None:
        return ((injection or 0.0) - (withdrawal or 0.0)) / 1000
    net_withdrawal = parse_float(row.get("net_withdrawal_gwh_d"))
    return -(net_withdrawal or 0.0) / 1000


def _historical_net_by_key(history: list[dict[str, Any]]) -> dict[str, list[float]]:
    latest_year = max(row["period"].year for row in history)
    output: defaultdict[str, list[float]] = defaultdict(list)
    for row in history:
        if row["period"].year >= latest_year:
            continue
        output[row["period"].strftime("%m-%d")].append(row["net_injection_twh_d"])
    return dict(output)


def _normal_seasonal_rate(period: date, historical_by_key: dict[str, list[float]]) -> float | str:
    keys = [period.strftime("%m-%d")]
    for offset in range(1, 4):
        keys.append((period - timedelta(days=offset)).strftime("%m-%d"))
        keys.append((period + timedelta(days=offset)).strftime("%m-%d"))
    values: list[float] = []
    for key in keys:
        values.extend(historical_by_key.get(key, []))
        if values:
            break
    return _round(mean(values)) if values else ""


def _trailing_rate(rows: list[dict[str, Any]], window: int) -> float | str:
    values = [row["net_injection_twh_d"] for row in rows[-window:]]
    return _round(mean(values)) if values else ""


def _target_gap(target: float | None, storage: float) -> float | str:
    if target is None:
        return ""
    return _round(max(target - storage, 0.0))


def _required_rate(gap: Any, days: int) -> float | str:
    parsed = parse_float(gap)
    if parsed is None:
        return ""
    if parsed <= 0:
        return 0.0
    if days <= 0:
        return ""
    return _round(parsed / days)


def _days_to_target_at_rate(gap: Any, rate: Any) -> float | str:
    parsed_gap = parse_float(gap)
    parsed_rate = parse_float(rate)
    if parsed_gap is None or parsed_rate is None:
        return ""
    if parsed_gap <= 0:
        return 0.0
    if parsed_rate <= 0:
        return ""
    return _round(parsed_gap / parsed_rate)


def _target_status(gap: Any, rate: Any, days: int) -> str:
    parsed_gap = parse_float(gap)
    parsed_rate = parse_float(rate)
    if parsed_gap is None:
        return "not assessed"
    if parsed_gap <= 0:
        return "target met"
    required = _required_rate(parsed_gap, days)
    if parsed_rate is None or required == "":
        return "not assessed"
    return "on track" if parsed_rate >= required else "requires faster injections"


def _target_miss_probability(rate: Any, gap: Any, days: int, rate_adjustment: float) -> float | str:
    parsed_rate = parse_float(rate)
    parsed_gap = parse_float(gap)
    if parsed_rate is None or parsed_gap is None or days <= 0:
        return ""
    projected = max(parsed_rate + rate_adjustment, 0.0) * days
    if parsed_gap <= 0 or projected >= parsed_gap * 1.05:
        return 0.0
    if projected <= parsed_gap * 0.80:
        return 1.0
    shortfall_share = (parsed_gap - projected) / max(parsed_gap * 0.25, 1e-9)
    return _round(min(max(shortfall_share, 0.0), 1.0))


def _working_gas_from_full(row: dict[str, Any]) -> float | None:
    full_pct = row.get("full_pct")
    storage = row.get("storage_twh")
    if not full_pct or storage is None:
        return None
    return storage / (full_pct / 100)


def _parse_date(value: str) -> date | None:
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _round(value: float) -> float:
    return round(value, 6)
