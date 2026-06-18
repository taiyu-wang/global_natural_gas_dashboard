from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.request import urlopen

from europe_gas_pipeline.io import parse_float, read_csv, write_csv


MMBTU_PER_1000_M3 = 35.3146667
MWH_PER_MMBTU = 0.29307107
TANKERMAP_TTF_URL = "https://tankermap.com/market-data/ttf"
TANKERMAP_JKM_URL = "https://tankermap.com/market-data/jkm"
DBNOMICS_TTF_WINTER26_URL = "https://api.db.nomics.world/v22/series/ICE/DUTCH_TTF_GAS_FUTURES/D.6277409?observations=1"

PRICE_CONTEXT_FIELDS = [
    "period",
    "signal",
    "marker",
    "contract",
    "value_usd_mmbtu",
    "unit",
    "status",
    "source",
    "source_notes",
]

PUBLIC_PRICE_MARK_FIELDS = [
    "period",
    "marker",
    "contract",
    "price_usd_mmbtu",
    "source",
    "source_notes",
]


def build_market_price_context(raw_dir: str | Path, processed_dir: str | Path) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    processed_path = Path(processed_dir)
    processed_path.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    henry_hub = _henry_hub_prices(raw_path / "eia_natural_gas_prices_weekly.csv")
    price_marks = _global_price_marks(raw_path)
    periods = sorted(set(henry_hub) | set(price_marks))

    for period in periods:
        period_hh = henry_hub.get(period, {})
        period_marks = price_marks.get(period, {})
        hh_front = period_hh.get("front_month")
        hh_c4 = period_hh.get("c4")
        hh_spot = period_hh.get("spot")
        if hh_front is not None:
            rows.append(_row(period, "Henry Hub front-month", "Henry Hub", "front_month", hh_front, "available", "EIA"))
        if hh_spot is not None:
            rows.append(_row(period, "Henry Hub spot", "Henry Hub", "spot", hh_spot, "available", "EIA"))
        if hh_front is not None and hh_c4 is not None:
            rows.append(_row(period, "Henry Hub C4-C1 spread", "Henry Hub", "C4-C1", hh_c4 - hh_front, "derived", "EIA"))

        ttf_front = period_marks.get(("TTF", "front_month"))
        ttf_winter = period_marks.get(("TTF", "winter"))
        jkm_front = period_marks.get(("JKM", "front_month"))
        if ttf_front is not None:
            rows.append(_row(period, "TTF front-month", "TTF", "front_month", ttf_front, "available", "Local price marks"))
        if ttf_winter is not None:
            rows.append(_row(period, "TTF winter", "TTF", "winter", ttf_winter, "available", "Local price marks"))
        if jkm_front is not None:
            rows.append(_row(period, "JKM front-month", "JKM", "front_month", jkm_front, "available", "Local price marks"))
        if ttf_front is not None and ttf_winter is not None:
            rows.append(_row(period, "TTF winter-front spread", "TTF", "winter-front", ttf_winter - ttf_front, "derived", "Local price marks"))
        if ttf_front is not None and jkm_front is not None:
            rows.append(_row(period, "JKM vs TTF front-month", "JKM-TTF", "front_month", jkm_front - ttf_front, "derived", "Local price marks"))
        hh_for_spread, hh_notes = _latest_henry_hub_for_spread(henry_hub, period, hh_front)
        if ttf_front is not None and hh_for_spread is not None:
            rows.append(
                _row(
                    period,
                    "TTF-HH front-month spread",
                    "TTF-HH",
                    "front_month",
                    ttf_front - hh_for_spread,
                    "derived",
                    "EIA + local price marks",
                    hh_notes,
                )
            )
        if period_hh and not period_marks:
            rows.append(
                _row(
                    period,
                    "TTF/JKM licensed marks unavailable",
                    "TTF/JKM",
                    "",
                    "",
                    "missing optional marks",
                    "Local price marks",
                    "Add raw/global_gas_prices.csv or raw/gas_price_marks.csv to calculate TTF, JKM, and LNG arb spreads.",
                )
            )

    rows.sort(key=lambda row: (row["period"], row["signal"]))
    write_csv(processed_path / "gas_price_context_daily.csv", rows, PRICE_CONTEXT_FIELDS)
    return rows


def pull_public_price_marks(raw_dir: str | Path, eurusd: float = 1.09, timeout_seconds: int = 20) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    raw_path.mkdir(parents=True, exist_ok=True)
    ttf = parse_tankermap_latest_value(_fetch_text(TANKERMAP_TTF_URL, timeout_seconds))
    jkm = parse_tankermap_latest_value(_fetch_text(TANKERMAP_JKM_URL, timeout_seconds))
    winter = parse_dbnomics_latest_value(_fetch_json(DBNOMICS_TTF_WINTER26_URL, timeout_seconds))
    rows = build_public_price_mark_rows(ttf, jkm, winter, eurusd=eurusd)
    write_csv(raw_path / "global_gas_prices.csv", rows, PUBLIC_PRICE_MARK_FIELDS)
    return rows


def parse_tankermap_latest_value(html: str) -> dict[str, Any]:
    match = re.search(
        r"The latest value shown on this page is \$([0-9,]+(?:\.[0-9]+)?)\. The latest chart bar is ([0-9]{4}-[0-9]{2}-[0-9]{2})\.",
        html,
    )
    if not match:
        raise ValueError("Could not find latest TankerMap market value in page HTML.")
    return {"period": match.group(2), "value_usd_per_1000_m3": float(match.group(1).replace(",", ""))}


def parse_dbnomics_latest_value(payload: dict[str, Any]) -> dict[str, Any]:
    docs = payload.get("series", {}).get("docs", [])
    if not docs:
        raise ValueError("DBnomics payload did not include any series docs.")
    periods = docs[0].get("period", [])
    values = docs[0].get("value", [])
    for period, value in reversed(list(zip(periods, values))):
        parsed = parse_float(value)
        if period and parsed is not None:
            return {"period": str(period), "value_eur_mwh": parsed}
    raise ValueError("DBnomics payload did not include a numeric latest observation.")


def build_public_price_mark_rows(
    ttf: dict[str, Any],
    jkm: dict[str, Any],
    ttf_winter: dict[str, Any],
    eurusd: float,
) -> list[dict[str, Any]]:
    period = str(ttf["period"])
    return [
        {
            "period": period,
            "marker": "TTF",
            "contract": "front_month",
            "price_usd_mmbtu": _round(parse_float(ttf["value_usd_per_1000_m3"]) / MMBTU_PER_1000_M3),
            "source": "TankerMap",
            "source_notes": "Latest TTF page value converted from USD/1,000 m3 to USD/MMBtu.",
        },
        {
            "period": period,
            "marker": "JKM",
            "contract": "front_month",
            "price_usd_mmbtu": _round(parse_float(jkm["value_usd_per_1000_m3"]) / MMBTU_PER_1000_M3),
            "source": "TankerMap",
            "source_notes": "Latest JKM page value converted from USD/1,000 m3 to USD/MMBtu.",
        },
        {
            "period": period,
            "marker": "TTF",
            "contract": "winter",
            "price_usd_mmbtu": _round((parse_float(ttf_winter["value_eur_mwh"]) or 0.0) * MWH_PER_MMBTU * eurusd),
            "source": "DBnomics ICE Dutch TTF Gas Futures",
            "source_notes": f"Winter observation date {ttf_winter['period']}; EUR/MWh converted to USD/MMBtu with EURUSD={eurusd}.",
        },
    ]


def _henry_hub_prices(path: Path) -> dict[str, dict[str, float]]:
    if not path.exists():
        return {}
    output: dict[str, dict[str, float]] = {}
    for row in read_csv(path):
        period = row.get("period", "")[:10]
        value = parse_float(row.get("value"))
        if not period or value is None:
            continue
        process = row.get("process", "")
        series = row.get("series", "")
        field = ""
        if process == "PE1" or series == "RNGC1":
            field = "front_month"
        elif process == "PE4" or series == "RNGC4":
            field = "c4"
        elif process == "PS0" or series == "RNGWHHD":
            field = "spot"
        if field:
            output.setdefault(period, {})[field] = value
    return output


def _latest_henry_hub_for_spread(henry_hub: dict[str, dict[str, float]], period: str, same_day_front: float | None) -> tuple[float | None, str]:
    if same_day_front is not None:
        return same_day_front, ""
    eligible = [key for key in henry_hub if key <= period]
    for key in sorted(eligible, reverse=True):
        values = henry_hub[key]
        if values.get("front_month") is not None:
            return values["front_month"], f"TTF date uses latest available Henry Hub front-month from {key}."
        if values.get("spot") is not None:
            return values["spot"], f"TTF date uses latest available Henry Hub spot from {key}."
    return None, ""


def _global_price_marks(raw_path: Path) -> dict[str, dict[tuple[str, str], float]]:
    output: dict[str, dict[tuple[str, str], float]] = {}
    for filename in ("global_gas_prices.csv", "gas_price_marks.csv"):
        path = raw_path / filename
        if not path.exists():
            continue
        for row in read_csv(path):
            period = row.get("period", row.get("date", ""))[:10]
            marker = _normalize_marker(row.get("marker") or row.get("hub") or row.get("price_marker") or "")
            contract = _normalize_contract(row.get("contract") or row.get("tenor") or row.get("strip") or "")
            value = _price_value(row)
            if period and marker and contract and value is not None:
                output.setdefault(period, {})[(marker, contract)] = value
    return output


def _price_value(row: dict[str, str]) -> float | None:
    for column in ("price_usd_mmbtu", "value_usd_mmbtu", "usd_mmbtu", "price", "value"):
        value = parse_float(row.get(column))
        if value is not None:
            return value
    return None


def _normalize_marker(value: str) -> str:
    marker = value.strip().upper().replace(" ", "_")
    aliases = {
        "DUTCH_TTF": "TTF",
        "TTF_NATURAL_GAS": "TTF",
        "PLATTS_JKM": "JKM",
        "JAPAN_KOREA_MARKER": "JKM",
        "HENRY_HUB": "Henry Hub",
    }
    return aliases.get(marker, marker)


def _normalize_contract(value: str) -> str:
    contract = value.strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "front": "front_month",
        "frontmonth": "front_month",
        "m1": "front_month",
        "c1": "front_month",
        "winter_strip": "winter",
        "winter_26": "winter",
        "win": "winter",
    }
    return aliases.get(contract, contract)


def _row(
    period: str,
    signal: str,
    marker: str,
    contract: str,
    value: Any,
    status: str,
    source: str,
    notes: str = "",
) -> dict[str, Any]:
    parsed = parse_float(value)
    return {
        "period": period,
        "signal": signal,
        "marker": marker,
        "contract": contract,
        "value_usd_mmbtu": round(parsed, 6) if parsed is not None else "",
        "unit": "$/MMBtu" if parsed is not None else "",
        "status": status,
        "source": source,
        "source_notes": notes,
    }


def _fetch_text(url: str, timeout_seconds: int) -> str:
    with urlopen(url, timeout=timeout_seconds) as response:
        return response.read().decode("utf-8", "replace")


def _fetch_json(url: str, timeout_seconds: int) -> dict[str, Any]:
    with urlopen(url, timeout=timeout_seconds) as response:
        return json.load(response)


def _round(value: float | None) -> float | str:
    return round(value, 6) if value is not None else ""
