from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path
from statistics import mean
from typing import Any

from europe_gas_pipeline.io import parse_float, read_csv, upsert_csv, write_csv
from europe_gas_pipeline.normalize import STORAGE_FIELDS, normalize_storage


COUNTRY_STORAGE_YTD_TARGET_FIELDS = [
    "country",
    "name",
    "year",
    "period",
    "month_day",
    "day_of_year",
    "gas_in_storage_twh",
    "working_gas_volume_twh",
    "full_pct",
    "is_current_year",
    "target_date",
    "target_full_pct",
    "target_storage_twh",
    "target_gap_twh",
    "target_gap_pct",
    "country_5y_avg_twh",
    "country_5y_p10_twh",
    "country_5y_p90_twh",
    "country_vs_5y_avg_twh",
    "country_storage_percentile_rank",
    "country_seasonal_signal",
    "days_to_target",
    "required_refill_twh_d",
    "required_refill_pct_d",
    "country_refill_status",
    "country_risk_score",
]

COUNTRY_STORAGE_KEY_FIELDS = ["scope", "country", "company_eic", "facility_eic", "code", "gas_day_start"]


def import_country_storage_from_sqlite(sqlite_path: str | Path, output_path: str | Path) -> list[dict[str, Any]]:
    source = Path(sqlite_path)
    if not source.exists():
        raise FileNotFoundError(f"Country storage SQLite file not found: {source}")

    with sqlite3.connect(source) as conn:
        conn.row_factory = sqlite3.Row
        rows = [
            _normalize_row(dict(row))
            for row in conn.execute(
                """
                SELECT *
                FROM storage_daily
                ORDER BY gas_day, country_code
                """
            )
        ]

    write_csv(output_path, rows, STORAGE_FIELDS)
    return rows


def pull_country_storage(
    client: Any,
    base_url: str,
    raw_dir: str | Path,
    countries: list[str],
    from_date: str | None = None,
    to_date: str | None = None,
    page_size: int = 300,
    replace: bool = False,
) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    raw_path.mkdir(parents=True, exist_ok=True)
    normalized: list[dict[str, Any]] = []
    for country in countries:
        code = country.strip().upper()
        if not code:
            continue
        params = {
            "country": code,
            "from": from_date,
            "to": to_date,
            "reverse": 0,
        }
        rows = client.iter_pages(base_url, params, page_size)
        normalized.extend(normalize_storage(rows, "country", params))

    output = raw_path / "agsi_storage_country_daily.csv"
    if replace:
        write_csv(output, normalized, STORAGE_FIELDS)
        return normalized
    return upsert_csv(output, normalized, STORAGE_FIELDS, COUNTRY_STORAGE_KEY_FIELDS)


def build_country_storage_ytd_targets(
    raw_dir: str | Path,
    processed_dir: str | Path,
    current_year: int | None = None,
    target_month: int = 11,
    target_day: int = 1,
    target_full_pct: float = 90.0,
) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    processed_path = Path(processed_dir)
    processed_path.mkdir(parents=True, exist_ok=True)
    rows = _read_country_storage(raw_path / "agsi_storage_country_daily.csv")
    if not rows:
        output: list[dict[str, Any]] = []
        write_csv(processed_path / "country_storage_ytd_targets.csv", output, COUNTRY_STORAGE_YTD_TARGET_FIELDS)
        return output

    selected_year = current_year or max(row["period"].year for row in rows)
    target_date = date(selected_year, target_month, target_day)
    seasonal_values = _seasonal_values_by_country_day(rows)
    output = [
        _target_row(row, selected_year, target_date, target_full_pct, seasonal_values)
        for row in rows
        if row["period"].month < target_month
        or (row["period"].month == target_month and row["period"].day <= target_day)
    ]
    write_csv(processed_path / "country_storage_ytd_targets.csv", output, COUNTRY_STORAGE_YTD_TARGET_FIELDS)
    return output


def _normalize_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "scope": "country",
        "country": row.get("country_code", ""),
        "company_eic": "",
        "facility_eic": "",
        "name": row.get("country_name", ""),
        "code": row.get("country_code", ""),
        "type": "",
        "gas_day_start": row.get("gas_day", ""),
        "updated_at": row.get("updated_at", ""),
        "gas_in_storage_twh": row.get("gas_in_storage_twh", ""),
        "consumption_twh": row.get("consumption_gwh", ""),
        "consumption_full_pct": row.get("consumption_full_pct", ""),
        "injection_gwh_d": row.get("injection_gwh", ""),
        "withdrawal_gwh_d": row.get("withdrawal_gwh", ""),
        "net_withdrawal_gwh_d": row.get("net_withdrawal_gwh", ""),
        "working_gas_volume_twh": row.get("working_gas_vol_twh", ""),
        "injection_capacity_gwh_d": row.get("injection_cap_gwh", ""),
        "withdrawal_capacity_gwh_d": row.get("withdrawal_cap_gwh", ""),
        "contracted_capacity_twh": row.get("contracted_cap_twh", ""),
        "available_capacity_twh": row.get("available_cap_twh", ""),
        "covered_capacity_pct": row.get("covered_cap_pct", ""),
        "full_pct": row.get("full_pct", ""),
        "status": row.get("status", ""),
        "trend": row.get("trend_pct", ""),
        "info_json": "[]",
    }


def _read_country_storage(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for row in read_csv(path):
        period = _parse_date(row.get("gas_day_start", ""))
        storage = parse_float(row.get("gas_in_storage_twh"))
        full = parse_float(row.get("full_pct"))
        working_gas = parse_float(row.get("working_gas_volume_twh"))
        if period is None or storage is None or full is None:
            continue
        if working_gas is None and full:
            working_gas = storage / (full / 100)
        rows.append(
            {
                "country": row.get("country") or row.get("code") or "",
                "name": row.get("name", ""),
                "period": period,
                "storage": storage,
                "working_gas": working_gas,
                "full": full,
            }
        )
    return sorted(rows, key=lambda item: (item["country"], item["period"]))


def _target_row(
    row: dict[str, Any],
    current_year: int,
    target_date: date,
    target_full_pct: float,
    seasonal_values: dict[tuple[str, str], list[tuple[int, float]]],
) -> dict[str, Any]:
    working_gas = row.get("working_gas")
    target_storage = working_gas * (target_full_pct / 100) if working_gas else None
    target_gap_twh = target_storage - row["storage"] if target_storage is not None else None
    target_gap_pct = target_full_pct - row["full"]
    seasonal = [
        storage
        for year, storage in seasonal_values.get((row["country"], row["period"].strftime("%m-%d")), [])
        if row["period"].year - 5 <= year < row["period"].year
    ]
    seasonal_avg = mean(seasonal) if seasonal else None
    seasonal_p10 = _percentile(seasonal, 0.1) if seasonal else None
    seasonal_p90 = _percentile(seasonal, 0.9) if seasonal else None
    seasonal_percentile = _percentile_rank(seasonal, row["storage"]) if seasonal else None
    seasonal_signal = _seasonal_signal(row["storage"], seasonal_p10, seasonal_p90, seasonal_percentile)
    days_to_target = max((target_date - row["period"]).days, 0)
    required_refill = target_gap_twh / days_to_target if target_gap_twh is not None and target_gap_twh > 0 and days_to_target > 0 else 0.0
    required_refill_pct = target_gap_pct / days_to_target if target_gap_pct > 0 and days_to_target > 0 else 0.0
    refill_status = _refill_status(target_gap_twh, required_refill_pct, seasonal_signal)
    risk_score = _country_risk_score(target_gap_twh, required_refill_pct, seasonal_signal)
    return {
        "country": row["country"],
        "name": row["name"],
        "year": row["period"].year,
        "period": row["period"].isoformat(),
        "month_day": row["period"].strftime("%m-%d"),
        "day_of_year": row["period"].timetuple().tm_yday,
        "gas_in_storage_twh": _round(row["storage"]),
        "working_gas_volume_twh": _round(working_gas) if working_gas is not None else "",
        "full_pct": _round(row["full"]),
        "is_current_year": "true" if row["period"].year == current_year else "false",
        "target_date": target_date.isoformat(),
        "target_full_pct": _round(target_full_pct),
        "target_storage_twh": _round(target_storage) if target_storage is not None else "",
        "target_gap_twh": _round(target_gap_twh) if target_gap_twh is not None else "",
        "target_gap_pct": _round(target_gap_pct),
        "country_5y_avg_twh": _round(seasonal_avg) if seasonal_avg is not None else "",
        "country_5y_p10_twh": _round(seasonal_p10) if seasonal_p10 is not None else "",
        "country_5y_p90_twh": _round(seasonal_p90) if seasonal_p90 is not None else "",
        "country_vs_5y_avg_twh": _round(row["storage"] - seasonal_avg) if seasonal_avg is not None else "",
        "country_storage_percentile_rank": _round(seasonal_percentile) if seasonal_percentile is not None else "",
        "country_seasonal_signal": seasonal_signal,
        "days_to_target": days_to_target,
        "required_refill_twh_d": _round(required_refill),
        "required_refill_pct_d": _round(required_refill_pct),
        "country_refill_status": refill_status,
        "country_risk_score": _round(risk_score),
    }


def _seasonal_values_by_country_day(rows: list[dict[str, Any]]) -> dict[tuple[str, str], list[tuple[int, float]]]:
    output: dict[tuple[str, str], list[tuple[int, float]]] = {}
    for row in rows:
        key = (row["country"], row["period"].strftime("%m-%d"))
        output.setdefault(key, []).append((row["period"].year, row["storage"]))
    return output


def _seasonal_signal(
    storage: float,
    seasonal_p10: float | None,
    seasonal_p90: float | None,
    percentile_rank: float | None,
) -> str:
    if seasonal_p10 is not None and storage < seasonal_p10:
        return "below seasonal range"
    if seasonal_p90 is not None and storage > seasonal_p90:
        return "above seasonal range"
    if percentile_rank is None:
        return "insufficient history"
    if percentile_rank <= 20:
        return "low seasonal percentile"
    if percentile_rank >= 80:
        return "high seasonal percentile"
    return "normal"


def _refill_status(target_gap_twh: float | None, required_refill_pct_d: float, seasonal_signal: str) -> str:
    if target_gap_twh is None:
        return "not assessed"
    if target_gap_twh <= 0:
        return "target met"
    if seasonal_signal == "below seasonal range" or required_refill_pct_d >= 0.2:
        return "high refill risk"
    if required_refill_pct_d >= 0.1:
        return "watch"
    return "on track"


def _country_risk_score(target_gap_twh: float | None, required_refill_pct_d: float, seasonal_signal: str) -> float:
    score = max(target_gap_twh or 0.0, 0.0)
    score += max(required_refill_pct_d, 0.0) * 100
    if seasonal_signal == "below seasonal range":
        score += 25
    elif seasonal_signal == "low seasonal percentile":
        score += 10
    return score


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
    return lower_or_equal / len(values) * 100


def _parse_date(value: str) -> date | None:
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _round(value: float) -> float:
    return round(value, 6)
