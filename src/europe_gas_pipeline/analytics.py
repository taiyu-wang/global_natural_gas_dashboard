from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from statistics import mean
from typing import Any

from europe_gas_pipeline.io import parse_float, read_csv, write_csv


STORAGE_ANALYTICS_FIELDS = [
    "scope",
    "country",
    "code",
    "name",
    "gas_day_start",
    "year",
    "month",
    "day_of_year",
    "gas_in_storage_twh",
    "working_gas_volume_twh",
    "full_pct",
    "injection_gwh_d",
    "withdrawal_gwh_d",
    "net_withdrawal_gwh_d",
    "gas_in_storage_yoy_delta_twh",
    "gas_in_storage_seasonal_avg_twh",
    "gas_in_storage_p10_twh",
    "gas_in_storage_p90_twh",
    "gas_in_storage_vs_seasonal_twh",
    "full_seasonal_avg_pct",
    "full_vs_seasonal_pct",
    "storage_percentile_rank",
    "full_percentile_rank",
    "net_injection_twh_d",
    "trailing_7d_net_injection_twh_d",
    "days_to_90pct_at_7d_rate",
    "storage_signal",
    "market_bias",
    "trading_implication",
]


def build_storage_analytics(
    raw_storage_path: str | Path,
    output_path: str | Path,
    seasonal_years: int = 5,
) -> list[dict[str, Any]]:
    rows = read_csv(raw_storage_path)
    by_entity_day: dict[tuple[str, str, int], dict[str, Any]] = {}
    for row in rows:
        gas_day = _parse_date(row.get("gas_day_start", ""))
        if gas_day is None:
            continue
        key = _entity_key(row)
        by_entity_day[(key[0], key[1], gas_day.toordinal())] = row

    seasonal_values: defaultdict[tuple[str, str, str], list[tuple[int, float, float | None]]] = defaultdict(list)
    net_injection_by_entity: defaultdict[tuple[str, str], list[tuple[date, float]]] = defaultdict(list)
    for row in rows:
        gas_day = _parse_date(row.get("gas_day_start", ""))
        storage = parse_float(row.get("gas_in_storage_twh"))
        full = parse_float(row.get("full_pct"))
        if gas_day is None or storage is None:
            continue
        key = _entity_key(row)
        seasonal_values[(key[0], key[1], _seasonal_day_key(gas_day))].append((gas_day.year, storage, full))
        net_injection = _net_injection_twh_d(row)
        if net_injection is not None:
            net_injection_by_entity[key].append((gas_day, net_injection))

    trailing_net_injection = _trailing_net_injection_by_entity_day(net_injection_by_entity)

    output: list[dict[str, Any]] = []
    for row in sorted(rows, key=lambda item: (item.get("scope", ""), item.get("code", ""), item.get("gas_day_start", ""))):
        gas_day = _parse_date(row.get("gas_day_start", ""))
        storage = parse_float(row.get("gas_in_storage_twh"))
        if gas_day is None:
            continue
        key = _entity_key(row)
        prior_year_day = _same_day_prior_year(gas_day)
        last_year = (
            by_entity_day.get((key[0], key[1], prior_year_day.toordinal()))
            if prior_year_day
            else None
        )
        last_year_storage = parse_float(last_year.get("gas_in_storage_twh")) if last_year else None
        seasonal = [
            item
            for item in seasonal_values.get((key[0], key[1], _seasonal_day_key(gas_day)), [])
            if gas_day.year - seasonal_years <= item[0] < gas_day.year
        ]
        seasonal_storage = [item[1] for item in seasonal]
        seasonal_full = [item[2] for item in seasonal if item[2] is not None]
        seasonal_storage_avg = mean(seasonal_storage) if seasonal_storage else None
        seasonal_full_avg = mean(seasonal_full) if seasonal_full else None
        seasonal_storage_p10 = _percentile(seasonal_storage, 0.1) if seasonal_storage else None
        seasonal_storage_p90 = _percentile(seasonal_storage, 0.9) if seasonal_storage else None
        storage_percentile = _percentile_rank(seasonal_storage, storage) if seasonal_storage and storage is not None else None
        full = parse_float(row.get("full_pct"))
        full_percentile = _percentile_rank(seasonal_full, full) if seasonal_full and full is not None else None
        net_injection = _net_injection_twh_d(row)
        trailing_7d = trailing_net_injection.get((key[0], key[1], gas_day))
        days_to_90 = _days_to_90pct(storage, row, trailing_7d)
        signal = _storage_signal(storage, seasonal_storage_p10, seasonal_storage_p90, storage_percentile)
        market_bias = _market_bias(signal)
        output.append(
            {
                "scope": row.get("scope", ""),
                "country": row.get("country", ""),
                "code": row.get("code", ""),
                "name": row.get("name", ""),
                "gas_day_start": row.get("gas_day_start", ""),
                "year": gas_day.year,
                "month": gas_day.month,
                "day_of_year": gas_day.timetuple().tm_yday,
                "gas_in_storage_twh": row.get("gas_in_storage_twh", ""),
                "working_gas_volume_twh": row.get("working_gas_volume_twh", ""),
                "full_pct": row.get("full_pct", ""),
                "injection_gwh_d": row.get("injection_gwh_d", ""),
                "withdrawal_gwh_d": row.get("withdrawal_gwh_d", ""),
                "net_withdrawal_gwh_d": row.get("net_withdrawal_gwh_d", ""),
                "gas_in_storage_yoy_delta_twh": (
                    storage - last_year_storage
                    if storage is not None and last_year_storage is not None
                    else ""
                ),
                "gas_in_storage_seasonal_avg_twh": seasonal_storage_avg if seasonal_storage_avg is not None else "",
                "gas_in_storage_p10_twh": seasonal_storage_p10 if seasonal_storage_p10 is not None else "",
                "gas_in_storage_p90_twh": seasonal_storage_p90 if seasonal_storage_p90 is not None else "",
                "gas_in_storage_vs_seasonal_twh": (
                    storage - seasonal_storage_avg
                    if storage is not None and seasonal_storage_avg is not None
                    else ""
                ),
                "full_seasonal_avg_pct": seasonal_full_avg if seasonal_full_avg is not None else "",
                "full_vs_seasonal_pct": (
                    full - seasonal_full_avg
                    if full is not None and seasonal_full_avg is not None
                    else ""
                ),
                "storage_percentile_rank": _round(storage_percentile) if storage_percentile is not None else "",
                "full_percentile_rank": _round(full_percentile) if full_percentile is not None else "",
                "net_injection_twh_d": _round(net_injection) if net_injection is not None else "",
                "trailing_7d_net_injection_twh_d": _round(trailing_7d) if trailing_7d is not None else "",
                "days_to_90pct_at_7d_rate": _round(days_to_90, 3) if days_to_90 is not None else "",
                "storage_signal": signal,
                "market_bias": market_bias,
                "trading_implication": _trading_implication(signal),
            }
        )
    write_csv(output_path, output, STORAGE_ANALYTICS_FIELDS)
    return output


def _entity_key(row: dict[str, str]) -> tuple[str, str]:
    return row.get("scope", ""), row.get("code", "") or row.get("country", "")


def _parse_date(value: str) -> date | None:
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _same_day_prior_year(value: date) -> date | None:
    try:
        return date(value.year - 1, value.month, value.day)
    except ValueError:
        return None


def _seasonal_day_key(value: date) -> str:
    return value.strftime("%m-%d")


def _net_injection_twh_d(row: dict[str, Any]) -> float | None:
    injection = parse_float(row.get("injection_gwh_d"))
    withdrawal = parse_float(row.get("withdrawal_gwh_d"))
    if injection is not None or withdrawal is not None:
        return ((injection or 0.0) - (withdrawal or 0.0)) / 1000.0
    net_withdrawal = parse_float(row.get("net_withdrawal_gwh_d"))
    if net_withdrawal is None:
        return None
    return -net_withdrawal / 1000.0


def _trailing_net_injection_by_entity_day(
    net_injection_by_entity: dict[tuple[str, str], list[tuple[date, float]]],
    window_days: int = 7,
) -> dict[tuple[str, str, date], float]:
    output: dict[tuple[str, str, date], float] = {}
    for key, points in net_injection_by_entity.items():
        ordered = sorted(points, key=lambda item: item[0])
        for index, (period, _value) in enumerate(ordered):
            window_start = max(0, index - window_days + 1)
            values = [item[1] for item in ordered[window_start : index + 1]]
            if values:
                output[(key[0], key[1], period)] = mean(values)
    return output


def _days_to_90pct(storage_twh: float | None, row: dict[str, Any], daily_rate_twh: float | None) -> float | None:
    working_gas = parse_float(row.get("working_gas_volume_twh"))
    full_pct = parse_float(row.get("full_pct"))
    if working_gas is None and storage_twh is not None and full_pct not in (None, 0):
        working_gas = storage_twh / (full_pct / 100.0)
    if storage_twh is None or working_gas is None or not daily_rate_twh or daily_rate_twh <= 0:
        return None
    target = working_gas * 0.9
    gap = target - storage_twh
    if gap <= 0:
        return 0.0
    return gap / daily_rate_twh


def _storage_signal(
    storage_twh: float | None,
    seasonal_p10: float | None,
    seasonal_p90: float | None,
    percentile_rank: float | None,
) -> str:
    if storage_twh is None:
        return "insufficient data"
    if seasonal_p10 is not None and storage_twh < seasonal_p10:
        return "below seasonal range"
    if seasonal_p90 is not None and storage_twh > seasonal_p90:
        return "above seasonal range"
    if percentile_rank is None:
        return "normal"
    if percentile_rank <= 20:
        return "tight"
    if percentile_rank >= 80:
        return "comfortable"
    return "normal"


def _market_bias(signal: str) -> str:
    if signal in {"below seasonal range", "tight"}:
        return "bullish storage signal"
    if signal in {"above seasonal range", "comfortable"}:
        return "bearish storage signal"
    if signal == "insufficient data":
        return "not assessed"
    return "neutral storage signal"


def _trading_implication(signal: str) -> str:
    implications = {
        "below seasonal range": "Storage below seasonal range can support TTF winter risk premium, pull LNG toward Europe, and tighten JKM/Atlantic basin optionality.",
        "tight": "Low percentile storage is a bullish risk flag for TTF and winter spreads; watch LNG sendout, pipeline supply, and weather revisions.",
        "above seasonal range": "Storage above seasonal range is generally bearish for TTF prompt/seasonal spreads and can reduce Europe's LNG pull versus JKM.",
        "comfortable": "High percentile storage points to comfortable regional balance unless production, LNG, or weather shocks emerge.",
        "normal": "Storage is near seasonal norms; price direction likely depends more on weather, LNG outages, pipeline flows, and Henry Hub/JKM cross-market signals.",
        "insufficient data": "Insufficient history for a storage signal; use raw inventory, capacity, and source freshness before drawing market conclusions.",
    }
    return implications.get(signal, implications["normal"])


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = (len(ordered) - 1) * percentile
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    weight = index - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _percentile_rank(values: list[float], value: float) -> float:
    if not values:
        return 0.0
    lower_or_equal = sum(1 for item in values if item <= value)
    return lower_or_equal / len(values) * 100.0


def _round(value: float, digits: int = 3) -> float:
    return round(value, digits)
