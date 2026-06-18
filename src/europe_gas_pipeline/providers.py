from __future__ import annotations

import csv
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse


PROVIDER_FIELDS = [
    "country",
    "provider_type",
    "eic_code",
    "url",
    "short_name",
    "name",
    "company_eic",
    "facility_eic",
]


def load_dataproviders(path: str | Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=";")
        for row in reader:
            url = row.get("URL", "")
            query = parse_qs(urlparse(url).query)
            rows.append(
                {
                    "country": row.get("Country", ""),
                    "provider_type": row.get("Type", ""),
                    "eic_code": row.get("EIC Code", ""),
                    "url": url,
                    "short_name": row.get("Short Name", ""),
                    "name": row.get("Name", ""),
                    "company_eic": _first(query.get("company")),
                    "facility_eic": _first(query.get("facility")),
                }
            )
    return rows


def provider_lookup(rows: list[dict[str, Any]]) -> dict[tuple[str, str, str], dict[str, Any]]:
    lookup: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in rows:
        key = (
            str(row.get("country") or ""),
            str(row.get("company_eic") or ""),
            str(row.get("facility_eic") or ""),
        )
        lookup[key] = row
    return lookup


def _first(values: list[str] | None) -> str:
    return values[0] if values else ""
