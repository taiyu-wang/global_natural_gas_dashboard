from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any

from europe_gas_pipeline.io import parse_float, read_csv, write_csv


DEMAND_FEATURE_FIELDS = [
    "period",
    "hdd",
    "cdd",
    "weather_demand_index_twh_d",
    "eurostat_demand_twh_d",
    "net_storage_injection_twh_d",
    "lng_sendout_twh_d",
    "supply_available_to_market_twh_d",
    "demand_residual_proxy_twh_d",
]


def build_demand_features(
    balance_path: str | Path,
    weather_path: str | Path | None,
    output_path: str | Path,
    hdd_sensitivity_twh: float = 0.12,
    cdd_sensitivity_twh: float = 0.02,
) -> list[dict[str, Any]]:
    weather_by_day = _daily_weather(weather_path) if weather_path else {}
    rows: list[dict[str, Any]] = []
    for balance in read_csv(balance_path):
        period = balance.get("period", "")[:10]
        if not period:
            continue
        weather = weather_by_day.get(period, {})
        hdd = weather.get("hdd")
        cdd = weather.get("cdd")
        weather_index = _weather_index(hdd, cdd, hdd_sensitivity_twh, cdd_sensitivity_twh)
        net_storage_injection = parse_float(balance.get("net_storage_injection_twh_d"))
        lng_sendout = parse_float(balance.get("lng_sendout_twh_d"))
        eurostat_demand = parse_float(balance.get("eurostat_demand_twh_d"))
        supply_available = parse_float(balance.get("supply_available_to_market_twh_d"))
        if supply_available is None and lng_sendout is not None and net_storage_injection is not None:
            supply_available = _round(lng_sendout - net_storage_injection)
        demand_anchor = eurostat_demand if eurostat_demand is not None else supply_available

        rows.append(
            {
                "period": period,
                "hdd": hdd if hdd is not None else "",
                "cdd": cdd if cdd is not None else "",
                "weather_demand_index_twh_d": weather_index if weather_index is not None else "",
                "eurostat_demand_twh_d": eurostat_demand if eurostat_demand is not None else "",
                "net_storage_injection_twh_d": net_storage_injection if net_storage_injection is not None else "",
                "lng_sendout_twh_d": lng_sendout if lng_sendout is not None else "",
                "supply_available_to_market_twh_d": supply_available if supply_available is not None else "",
                "demand_residual_proxy_twh_d": (
                    _round(demand_anchor - weather_index)
                    if demand_anchor is not None and weather_index is not None
                    else ""
                ),
            }
        )

    write_csv(output_path, rows, DEMAND_FEATURE_FIELDS)
    return rows


def _daily_weather(path: str | Path | None) -> dict[str, dict[str, float]]:
    if not path or not Path(path).exists():
        return {}
    grouped: defaultdict[str, dict[str, list[float]]] = defaultdict(lambda: {"hdd": [], "cdd": []})
    for row in read_csv(path):
        period = (row.get("period") or row.get("date") or row.get("gas_day_start") or "")[:10]
        if not period:
            continue
        for field in ("hdd", "cdd"):
            value = parse_float(row.get(field))
            if value is not None:
                grouped[period][field].append(value)
    return {
        period: {
            field: _round(mean(values))
            for field, values in metrics.items()
            if values
        }
        for period, metrics in grouped.items()
    }


def _weather_index(
    hdd: float | None,
    cdd: float | None,
    hdd_sensitivity_twh: float,
    cdd_sensitivity_twh: float,
) -> float | None:
    if hdd is None and cdd is None:
        return None
    return _round((hdd or 0.0) * hdd_sensitivity_twh + (cdd or 0.0) * cdd_sensitivity_twh)


def _round(value: float) -> float:
    return round(value, 6)
