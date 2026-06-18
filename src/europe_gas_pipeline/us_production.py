from __future__ import annotations

import calendar
from datetime import date
from pathlib import Path
from typing import Any

from europe_gas_pipeline.io import parse_float, read_csv, write_csv
from europe_gas_pipeline.us_storage import BCF_TO_TWH


US_PRODUCTION_FIELDS = [
    "market",
    "period",
    "geography_code",
    "geography",
    "production_metric",
    "scenario",
    "is_projection",
    "production_bcf_d",
    "production_twh_d",
    "source_series",
    "source_description",
    "method",
]

PROCESS_NAMES = {
    "FPD": "Dry Production",
    "VGM": "Marketed Production",
    "FGW": "Gross Withdrawals",
}

SCENARIOS = {
    "baseline": 0.0,
    "low": -0.5,
    "high": 0.5,
}


def build_us_production_projection(
    raw_dir: str | Path,
    processed_dir: str | Path,
    horizon_months: int = 12,
    trailing_growth_months: int = 12,
    volatility_months: int = 24,
) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    processed_path = Path(processed_dir)
    processed_path.mkdir(parents=True, exist_ok=True)

    actual_rows = _normalize_actual_rows(raw_path / "eia_natural_gas_production_monthly.csv")
    projected_rows: list[dict[str, Any]] = []
    for metric in sorted({row["production_metric"] for row in actual_rows}):
        metric_rows = [row for row in actual_rows if row["production_metric"] == metric]
        projected_rows.extend(
            _project_metric(metric_rows, horizon_months, trailing_growth_months, volatility_months)
        )

    rows = sorted(
        actual_rows + projected_rows,
        key=lambda row: (
            row["production_metric"],
            row["period"],
            _scenario_rank(row["scenario"]),
        ),
    )
    write_csv(processed_path / "us_production_projection_monthly.csv", rows, US_PRODUCTION_FIELDS)
    return rows


def _normalize_actual_rows(path: Path) -> list[dict[str, Any]]:
    rows = [
        _normalize_row(row)
        for row in read_csv(path)
        if row.get("route", "natural-gas/prod/sum") == "natural-gas/prod/sum"
        and row.get("duoarea") == "NUS"
        and row.get("process") in PROCESS_NAMES
    ]
    rows = [row for row in rows if row]

    latest_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        key = (row["period"], row["production_metric"])
        if key not in latest_by_key or _unit_rank(row["source_description"]) < _unit_rank(latest_by_key[key]["source_description"]):
            latest_by_key[key] = row
    return sorted(latest_by_key.values(), key=lambda row: (row["production_metric"], row["period"]))


def _normalize_row(row: dict[str, str]) -> dict[str, Any]:
    value = parse_float(row.get("value"))
    period = row.get("period", "")
    if value is None or not period:
        return {}

    units = row.get("units", "").upper()
    if units in {"MMCF/D", "MMCFD"}:
        production_bcf_d = value / 1000
    else:
        production_bcf_d = value / _days_in_month(period) / 1000

    return {
        "market": "US",
        "period": period,
        "geography_code": row.get("duoarea", ""),
        "geography": row.get("area-name", "") or "U.S.",
        "production_metric": PROCESS_NAMES.get(row.get("process", ""), row.get("process-name", "")),
        "scenario": "actual",
        "is_projection": "false",
        "production_bcf_d": round(production_bcf_d, 6),
        "production_twh_d": round(production_bcf_d * BCF_TO_TWH, 6),
        "source_series": row.get("series", ""),
        "source_description": row.get("series-description", ""),
        "method": "EIA monthly actual",
    }


def _project_metric(
    actual_rows: list[dict[str, Any]],
    horizon_months: int,
    trailing_growth_months: int,
    volatility_months: int,
) -> list[dict[str, Any]]:
    if not actual_rows:
        return []

    actual_rows = sorted(actual_rows, key=lambda row: row["period"])
    latest = actual_rows[-1]
    values = [float(row["production_bcf_d"]) for row in actual_rows]
    changes = [current - previous for previous, current in zip(values, values[1:])]
    recent_changes = changes[-trailing_growth_months:] or [0.0]
    volatility_changes = changes[-volatility_months:] or recent_changes
    baseline_change = sum(recent_changes) / len(recent_changes)
    change_volatility = _sample_std(volatility_changes)

    rows: list[dict[str, Any]] = []
    for scenario, volatility_multiplier in SCENARIOS.items():
        monthly_change = baseline_change + volatility_multiplier * change_volatility
        for step in range(1, horizon_months + 1):
            period = _add_months(latest["period"], step)
            production_bcf_d = max(0.0, float(latest["production_bcf_d"]) + monthly_change * step)
            rows.append(
                {
                    "market": "US",
                    "period": period,
                    "geography_code": latest["geography_code"],
                    "geography": latest["geography"],
                    "production_metric": latest["production_metric"],
                    "scenario": scenario,
                    "is_projection": "true",
                    "production_bcf_d": round(production_bcf_d, 6),
                    "production_twh_d": round(production_bcf_d * BCF_TO_TWH, 6),
                    "source_series": latest["source_series"],
                    "source_description": latest["source_description"],
                    "method": f"Trailing {len(recent_changes)}m change +/- 0.5x {len(volatility_changes)}m volatility",
                }
            )
    return rows


def _days_in_month(period: str) -> int:
    year, month = [int(part) for part in period[:7].split("-")]
    return calendar.monthrange(year, month)[1]


def _add_months(period: str, months: int) -> str:
    year, month = [int(part) for part in period[:7].split("-")]
    month_index = year * 12 + month - 1 + months
    next_year = month_index // 12
    next_month = month_index % 12 + 1
    return date(next_year, next_month, 1).strftime("%Y-%m")


def _sample_std(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / (len(values) - 1)
    return variance**0.5


def _unit_rank(source_description: str) -> int:
    return 0 if "(MMcf)" in source_description else 1


def _scenario_rank(scenario: str) -> int:
    return {"actual": 0, "baseline": 1, "low": 2, "high": 3}.get(scenario, 9)
