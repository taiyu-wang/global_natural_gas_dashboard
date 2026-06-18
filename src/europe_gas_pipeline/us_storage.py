from __future__ import annotations

from pathlib import Path
from typing import Any

from europe_gas_pipeline.io import parse_float, read_csv, write_csv


BCF_TO_TWH = 0.2930718181818182

US_STORAGE_FIELDS = [
    "market",
    "period",
    "region_code",
    "region",
    "storage_type",
    "working_gas_bcf",
    "working_gas_twh",
    "source_series",
    "source_description",
]

REGION_NAMES = {
    "R48": "Lower 48",
    "R31": "East",
    "R32": "Midwest",
    "R33": "South Central",
    "R34": "Mountain",
    "R35": "Pacific",
}

STORAGE_TYPE_BY_PROCESS = {
    "SWO": "total",
    "SSO": "salt",
    "SNO": "nonsalt",
}


def build_us_storage_focus(raw_dir: str | Path, processed_dir: str | Path) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    processed_path = Path(processed_dir)
    processed_path.mkdir(parents=True, exist_ok=True)

    rows = [
        _normalize_row(row)
        for row in read_csv(raw_path / "eia_natural_gas_storage_weekly.csv")
        if _is_storage_row(row)
    ]
    rows.sort(key=lambda row: (row["period"], _region_rank(row["region_code"]), row["region_code"], row["storage_type"]))
    write_csv(processed_path / "us_storage_weekly.csv", rows, US_STORAGE_FIELDS)
    return rows


def _is_storage_row(row: dict[str, str]) -> bool:
    return row.get("route", "natural-gas/stor/wkly") == "natural-gas/stor/wkly" and row.get("process", "") in STORAGE_TYPE_BY_PROCESS


def _normalize_row(row: dict[str, str]) -> dict[str, Any]:
    region_code = row.get("duoarea", "")
    value = parse_float(row.get("value"))
    return {
        "market": "US",
        "period": row.get("period", ""),
        "region_code": region_code,
        "region": REGION_NAMES.get(region_code, row.get("area-name") or region_code),
        "storage_type": STORAGE_TYPE_BY_PROCESS.get(row.get("process", ""), row.get("process-name", "")),
        "working_gas_bcf": value if value is not None else "",
        "working_gas_twh": round(value * BCF_TO_TWH, 6) if value is not None else "",
        "source_series": row.get("series", ""),
        "source_description": row.get("series-description", ""),
    }


def _region_rank(region_code: str) -> int:
    return 0 if region_code == "R48" else 1
