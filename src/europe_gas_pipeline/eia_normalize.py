from __future__ import annotations

from typing import Any


EIA_PREFERRED_FIELDS = [
    "route",
    "frequency",
    "period",
    "duoarea",
    "area-name",
    "product",
    "product-name",
    "process",
    "process-name",
    "series",
    "series-description",
    "value",
    "units",
]

EIA_KEY_FIELDS = ["route", "frequency", "period", "series"]


def normalize_eia_rows(rows: list[dict[str, Any]], route: str, frequency: str | None) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for row in rows:
        item = {"route": route.strip("/"), "frequency": frequency or ""}
        item.update({key: "" if value is None else value for key, value in row.items()})
        normalized.append(item)
    return normalized


def eia_fieldnames(rows: list[dict[str, Any]]) -> list[str]:
    seen = {field for row in rows for field in row}
    ordered = [field for field in EIA_PREFERRED_FIELDS if field in seen]
    ordered.extend(sorted(seen - set(ordered)))
    return ordered or EIA_PREFERRED_FIELDS


def eia_filename(route: str, frequency: str | None) -> str:
    safe_route = route.strip("/").replace("/", "_").replace("-", "_")
    safe_frequency = (frequency or "default").replace("/", "_").replace("-", "_")
    return f"eia_{safe_route}_{safe_frequency}.csv"
