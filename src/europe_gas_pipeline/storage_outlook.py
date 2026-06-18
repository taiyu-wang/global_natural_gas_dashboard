from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean
from typing import Any

from europe_gas_pipeline.io import parse_float, read_csv, write_csv


STORAGE_OUTLOOK_FIELDS = [
    "period",
    "day_of_year",
    "latest_actual_period",
    "latest_storage_twh",
    "historical_avg_change_twh_d",
    "historical_p10_change_twh_d",
    "historical_p90_change_twh_d",
    "baseline_storage_twh",
    "low_storage_twh",
    "high_storage_twh",
    "baseline_full_pct",
    "low_full_pct",
    "high_full_pct",
    "target_90pct_storage_twh",
    "target_90pct_gap_twh",
]


def build_storage_outlook(
    raw_dir: str | Path,
    processed_dir: str | Path,
    horizon_days: int = 180,
    low_adjustment_twh_d: float = -1.0,
    high_adjustment_twh_d: float = 1.0,
    target_full_pct: float = 90.0,
) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    processed_path = Path(processed_dir)
    processed_path.mkdir(parents=True, exist_ok=True)
    history = _eu_storage_history(raw_path / "agsi_storage_daily.csv")
    rows = _build_outlook_rows(history, horizon_days, low_adjustment_twh_d, high_adjustment_twh_d, target_full_pct)
    write_csv(processed_path / "storage_outlook_daily.csv", rows, STORAGE_OUTLOOK_FIELDS)
    return rows


def _build_outlook_rows(
    history: list[dict[str, Any]],
    horizon_days: int,
    low_adjustment_twh_d: float,
    high_adjustment_twh_d: float,
    target_full_pct: float,
) -> list[dict[str, Any]]:
    if not history or horizon_days < 1:
        return []

    changes_by_day = _historical_changes_by_day(history)
    latest = max(history, key=lambda row: row["period"])
    latest_period = latest["period"]
    latest_storage = latest["storage_twh"]
    working_gas = latest.get("working_gas_volume_twh") or _working_gas_from_full(latest)
    target_storage = working_gas * (target_full_pct / 100) if working_gas else None

    baseline = latest_storage
    low = latest_storage
    high = latest_storage
    rows: list[dict[str, Any]] = []
    for offset in range(1, horizon_days + 1):
        period = latest_period + timedelta(days=offset)
        day = period.timetuple().tm_yday
        historical_changes = changes_by_day.get(_seasonal_key(period), [])
        avg_change = mean(historical_changes) if historical_changes else 0.0
        p10 = _percentile(historical_changes, 0.1) if historical_changes else 0.0
        p90 = _percentile(historical_changes, 0.9) if historical_changes else 0.0

        baseline = _round(baseline + avg_change)
        low = _round(low + avg_change + low_adjustment_twh_d)
        high = _round(high + avg_change + high_adjustment_twh_d)

        rows.append(
            {
                "period": period.isoformat(),
                "day_of_year": day,
                "latest_actual_period": latest_period.isoformat(),
                "latest_storage_twh": latest_storage,
                "historical_avg_change_twh_d": _round(avg_change),
                "historical_p10_change_twh_d": _round(p10),
                "historical_p90_change_twh_d": _round(p90),
                "baseline_storage_twh": baseline,
                "low_storage_twh": low,
                "high_storage_twh": high,
                "baseline_full_pct": _full_pct(baseline, working_gas),
                "low_full_pct": _full_pct(low, working_gas),
                "high_full_pct": _full_pct(high, working_gas),
                "target_90pct_storage_twh": _round(target_storage) if target_storage is not None else "",
                "target_90pct_gap_twh": _round(target_storage - baseline) if target_storage is not None else "",
            }
        )
    return rows


def _eu_storage_history(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    output: list[dict[str, Any]] = []
    for row in read_csv(path):
        if row.get("scope", "").upper() != "EU" and row.get("code", "").lower() != "eu":
            continue
        period = _parse_date(row.get("gas_day_start", ""))
        storage = parse_float(row.get("gas_in_storage_twh"))
        if period is None or storage is None:
            continue
        output.append(
            {
                "period": period,
                "storage_twh": storage,
                "working_gas_volume_twh": parse_float(row.get("working_gas_volume_twh")),
                "full_pct": parse_float(row.get("full_pct")),
            }
        )
    return sorted(output, key=lambda item: item["period"])


def _historical_changes_by_day(history: list[dict[str, Any]]) -> dict[str, list[float]]:
    changes: defaultdict[str, list[float]] = defaultdict(list)
    by_period = {row["period"]: row for row in history}
    latest_year = max(row["period"].year for row in history)
    for row in history:
        next_day = row["period"] + timedelta(days=1)
        next_row = by_period.get(next_day)
        if not next_row or row["period"].year >= latest_year:
            continue
        changes[_seasonal_key(next_day)].append(next_row["storage_twh"] - row["storage_twh"])
    return dict(changes)


def _seasonal_key(value: date) -> str:
    return value.strftime("%m-%d")


def _working_gas_from_full(row: dict[str, Any]) -> float | None:
    full_pct = row.get("full_pct")
    storage = row.get("storage_twh")
    if full_pct in (None, 0) or storage is None:
        return None
    return storage / (full_pct / 100)


def _full_pct(storage: float, working_gas: float | None) -> float | str:
    if not working_gas:
        return ""
    return _round(storage / working_gas * 100)


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = (len(ordered) - 1) * percentile
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    weight = index - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _parse_date(value: str) -> date | None:
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _round(value: float) -> float:
    return round(value, 6)
