from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from europe_gas_pipeline.io import parse_float, write_csv


OPEN_METEO_ECMWF_URL = "https://api.open-meteo.com/v1/ecmwf"
OPEN_METEO_MODEL = "ecmwf_ifs025"
OPEN_METEO_SOURCE = "Open-Meteo ECMWF API"

# Fixed representative-market weights approximate relative weather-sensitive gas
# demand across the EU while retaining geographic coverage. They are a modeling
# proxy, not official country consumption shares, and intentionally sum to 1.0.
EU_WEATHER_LOCATIONS: tuple[dict[str, Any], ...] = (
    {"name": "Berlin, Germany", "latitude": 52.52, "longitude": 13.41, "weight": 0.22},
    {"name": "Milan, Italy", "latitude": 45.46, "longitude": 9.19, "weight": 0.18},
    {"name": "Paris, France", "latitude": 48.86, "longitude": 2.35, "weight": 0.15},
    {"name": "Amsterdam, Netherlands", "latitude": 52.37, "longitude": 4.90, "weight": 0.13},
    {"name": "Madrid, Spain", "latitude": 40.42, "longitude": -3.70, "weight": 0.10},
    {"name": "Warsaw, Poland", "latitude": 52.23, "longitude": 21.01, "weight": 0.09},
    {"name": "Vienna, Austria", "latitude": 48.21, "longitude": 16.37, "weight": 0.07},
    {"name": "Bucharest, Romania", "latitude": 44.43, "longitude": 26.10, "weight": 0.06},
)

WEATHER_FORECAST_FIELDS = [
    "period",
    "weighted_temperature_c",
    "hdd18",
    "cdd22",
    "location_coverage_pct",
    "forecast_flag",
    "model",
    "source",
]


def build_weighted_weather_rows(
    payloads: dict[str, Any] | Sequence[dict[str, Any]],
    locations: Sequence[Mapping[str, Any]],
    as_of: str | date | None = None,
) -> list[dict[str, Any]]:
    payload_list = [payloads] if isinstance(payloads, dict) else list(payloads)
    weights = [_positive_weight(location.get("weight")) for location in locations]
    total_weight = sum(weights)
    if total_weight <= 0:
        return []

    temperatures: defaultdict[str, dict[int, float]] = defaultdict(dict)
    for fallback_index, payload in enumerate(payload_list):
        if not isinstance(payload, dict):
            continue
        location_index = _location_index(payload.get("location_id"), fallback_index)
        if location_index < 0 or location_index >= len(locations) or weights[location_index] <= 0:
            continue
        daily = payload.get("daily")
        if not isinstance(daily, dict):
            continue
        periods = daily.get("time")
        values = daily.get("temperature_2m_mean")
        if not isinstance(periods, list) or not isinstance(values, list):
            continue
        for period_value, temperature_value in zip(periods, values):
            period = str(period_value or "")[:10]
            temperature = parse_float(temperature_value)
            if period and temperature is not None:
                temperatures[period][location_index] = temperature

    as_of_text = _as_of_text(as_of)
    rows: list[dict[str, Any]] = []
    for period in sorted(temperatures):
        daily_values = temperatures[period]
        available_weight = sum(weights[index] for index in daily_values)
        if available_weight <= 0:
            continue
        weighted_temperature = sum(
            temperature * weights[index]
            for index, temperature in daily_values.items()
        ) / available_weight
        weighted_hdd = sum(
            max(18.0 - temperature, 0.0) * weights[index]
            for index, temperature in daily_values.items()
        ) / available_weight
        weighted_cdd = sum(
            max(temperature - 22.0, 0.0) * weights[index]
            for index, temperature in daily_values.items()
        ) / available_weight
        weighted_temperature = round(weighted_temperature, 6)
        rows.append(
            {
                "period": period,
                "weighted_temperature_c": weighted_temperature,
                "hdd18": round(weighted_hdd, 6),
                "cdd22": round(weighted_cdd, 6),
                "location_coverage_pct": round(available_weight / total_weight * 100, 6),
                "forecast_flag": "true" if period > as_of_text else "false",
                "model": OPEN_METEO_MODEL,
                "source": OPEN_METEO_SOURCE,
            }
        )
    return rows


def pull_eu_weather_forecast(
    processed_dir: str | Path,
    past_days: int = 30,
    forecast_days: int = 16,
    timeout_seconds: int = 45,
    as_of: str | date | None = None,
) -> list[dict[str, Any]]:
    if past_days < 0:
        raise ValueError("past_days must be zero or greater")
    if forecast_days < 1:
        raise ValueError("forecast_days must be at least one")

    processed_path = Path(processed_dir)
    processed_path.mkdir(parents=True, exist_ok=True)
    url = f"{OPEN_METEO_ECMWF_URL}?{urlencode({
        'latitude': ','.join(str(location['latitude']) for location in EU_WEATHER_LOCATIONS),
        'longitude': ','.join(str(location['longitude']) for location in EU_WEATHER_LOCATIONS),
        'daily': 'temperature_2m_mean',
        'models': OPEN_METEO_MODEL,
        'past_days': past_days,
        'forecast_days': forecast_days,
        'timezone': 'GMT',
        'temperature_unit': 'celsius',
    })}"
    payload = _fetch_json(url, timeout_seconds)
    rows = build_weighted_weather_rows(payload, EU_WEATHER_LOCATIONS, as_of=as_of)
    if not rows:
        raise RuntimeError("Open-Meteo ECMWF response contained no usable weather rows; preserving last good file.")
    write_csv(processed_path / "eu_weather_forecast_daily.csv", rows, WEATHER_FORECAST_FIELDS)
    return rows


def _positive_weight(value: Any) -> float:
    parsed = parse_float(value)
    return parsed if parsed is not None and parsed > 0 else 0.0


def _location_index(value: Any, fallback: int) -> int:
    try:
        return int(value) if value not in (None, "") else fallback
    except (TypeError, ValueError):
        return fallback


def _as_of_text(value: str | date | None) -> str:
    if value is None:
        return date.today().isoformat()
    return (value.isoformat() if isinstance(value, date) else str(value))[:10]


def _fetch_json(url: str, timeout_seconds: int) -> dict[str, Any] | list[dict[str, Any]]:
    try:
        with urlopen(url, timeout=timeout_seconds) as response:
            content = response.read().decode("utf-8")
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Open-Meteo ECMWF request failed with HTTP {exc.code}: {url}\n{detail}") from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError(f"Open-Meteo ECMWF request failed: {url}") from exc

    try:
        payload = json.loads(content)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Open-Meteo ECMWF returned invalid JSON: {url}") from exc
    if isinstance(payload, dict):
        if payload.get("error"):
            reason = str(payload.get("reason") or "unknown API error")
            raise RuntimeError(f"Open-Meteo ECMWF returned an error: {reason}")
        return payload
    if isinstance(payload, list) and all(isinstance(item, dict) for item in payload):
        return payload
    raise RuntimeError(f"Open-Meteo ECMWF returned an unexpected payload: {url}")
