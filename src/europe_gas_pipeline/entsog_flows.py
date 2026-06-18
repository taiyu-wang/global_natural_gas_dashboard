from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from europe_gas_pipeline.io import parse_float, upsert_csv


EU27_COUNTRY_CODES = frozenset(
    {
        "AT",
        "BE",
        "BG",
        "HR",
        "CY",
        "CZ",
        "DK",
        "EE",
        "FI",
        "FR",
        "DE",
        "GR",
        "HU",
        "IE",
        "IT",
        "LV",
        "LT",
        "LU",
        "MT",
        "NL",
        "PL",
        "PT",
        "RO",
        "SK",
        "SI",
        "ES",
        "SE",
    }
)

ENTSOG_BASE_URL = "https://transparency.entsog.eu/api/v1"
ENTSOG_FLOW_SOURCE = "ENTSOG Transparency Platform"
ENTSOG_FLOW_FIELDS = [
    "period",
    "flow_group",
    "value_twh_d",
    "point_count",
    "coverage_status",
    "source",
]


def build_external_pipeline_flow_rows(
    operational_rows: Iterable[dict[str, Any]],
    direction_rows: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    eligible: dict[tuple[str, str, str], str] = {}
    expected: defaultdict[str, set[tuple[str, str, str]]] = defaultdict(set)
    for row in direction_rows:
        key = _direction_key(row)
        direction = key[2].lower()
        if not _is_external_eu_direction(row) or direction not in {"entry", "exit"}:
            continue
        flow_group = "import" if direction == "entry" else "export"
        eligible[key] = flow_group
        expected[flow_group].add(key)

    values: defaultdict[tuple[str, str], float] = defaultdict(float)
    observed: defaultdict[tuple[str, str], set[tuple[str, str, str]]] = defaultdict(set)
    seen_ids: set[str] = set()
    for row in operational_rows:
        row_id = row.get("id")
        if row_id not in (None, ""):
            normalized_id = str(row_id)
            if normalized_id in seen_ids:
                continue
            seen_ids.add(normalized_id)

        key = _direction_key(row)
        flow_group = eligible.get(key)
        if not flow_group or _normalized_unit(row.get("unit")) != "kwh/d":
            continue
        value_kwh_d = parse_float(row.get("value"))
        period = str(row.get("periodFrom") or row.get("period") or "")[:10]
        if value_kwh_d is None or not period:
            continue

        group_key = (period, flow_group)
        values[group_key] += value_kwh_d / 1_000_000_000
        observed[group_key].add(key)

    rows: list[dict[str, Any]] = []
    for period, flow_group in sorted(values, key=lambda item: (item[0], _flow_group_rank(item[1]))):
        observed_keys = observed[(period, flow_group)]
        rows.append(
            {
                "period": period,
                "flow_group": flow_group,
                "value_twh_d": round(values[(period, flow_group)], 6),
                "point_count": len(observed_keys),
                "coverage_status": "complete" if observed_keys == expected[flow_group] else "partial",
                "source": ENTSOG_FLOW_SOURCE,
            }
        )
    return rows


def pull_entsog_external_pipeline_flows(
    raw_dir: str | Path,
    start: str | date,
    end: str | date,
    timeout_seconds: int = 45,
) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    raw_path.mkdir(parents=True, exist_ok=True)

    operational_url = f"{ENTSOG_BASE_URL}/operationaldatas.json?{urlencode({
        'indicator': 'Physical Flow',
        'periodType': 'day',
        'from': _date_text(start),
        'to': _date_text(end),
        'includeExemptions': 0,
        'limit': -1,
    })}"
    directions_url = f"{ENTSOG_BASE_URL}/operatorpointdirections.json?{urlencode({
        'hasData': 1,
        'limit': -1,
    })}"

    operational_rows = _fetch_rows(
        operational_url,
        "operationaldatas",
        "ENTSOG operational data",
        timeout_seconds,
    )
    direction_rows = _fetch_rows(
        directions_url,
        "operatorpointdirections",
        "ENTSOG operator-point directions",
        timeout_seconds,
    )
    rows = build_external_pipeline_flow_rows(operational_rows, direction_rows)
    if not rows:
        raise RuntimeError("ENTSOG physical-flow response contained no usable EU external pipeline rows; preserving last good file.")
    merged = upsert_csv(
        raw_path / "eu_pipeline_flow_daily.csv",
        rows,
        ENTSOG_FLOW_FIELDS,
        ["period", "flow_group"],
    )
    return sorted(merged, key=lambda row: (str(row.get("period", "")), _flow_group_rank(str(row.get("flow_group", "")))))


def _is_external_eu_direction(row: dict[str, Any]) -> bool:
    tso_country = str(row.get("tSOCountry") or "").strip().upper()
    adjacent_country = str(row.get("adjacentCountry") or "").strip().upper()
    point_type = str(row.get("crossBorderPointType") or "").strip().lower()
    return (
        point_type == "cross-border eu|non-eu"
        and tso_country in EU27_COUNTRY_CODES
        and bool(adjacent_country)
        and adjacent_country not in EU27_COUNTRY_CODES
        and not _is_true(row.get("isDoubleReporting"))
        and not _is_true(row.get("isInvalid"))
    )


def _direction_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("operatorKey") or "").strip(),
        str(row.get("pointKey") or "").strip(),
        str(row.get("directionKey") or "").strip().lower(),
    )


def _is_true(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def _normalized_unit(value: Any) -> str:
    return str(value or "").strip().lower().replace(" ", "")


def _flow_group_rank(flow_group: str) -> int:
    return {"import": 0, "export": 1}.get(flow_group, 9)


def _date_text(value: str | date) -> str:
    text = value.isoformat() if isinstance(value, date) else str(value)
    text = text[:10]
    if not text:
        raise ValueError("ENTSOG start and end dates must not be empty")
    return text


def _fetch_rows(url: str, wrapper: str, label: str, timeout_seconds: int) -> list[dict[str, Any]]:
    try:
        with urlopen(url, timeout=timeout_seconds) as response:
            content = response.read().decode("utf-8")
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{label} request failed with HTTP {exc.code}: {url}\n{detail}") from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError(f"{label} request failed: {url}") from exc

    try:
        payload = json.loads(content)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{label} returned invalid JSON: {url}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get(wrapper), list):
        raise RuntimeError(f"{label} returned an unexpected payload; expected {wrapper!r}: {url}")
    return [row for row in payload[wrapper] if isinstance(row, dict)]
