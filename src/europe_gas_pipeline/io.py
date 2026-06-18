from __future__ import annotations

import csv
import tempfile
from pathlib import Path
from typing import Any


def write_csv(path: str | Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            newline="",
            dir=output_path.parent,
            prefix=f".{output_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        tmp_path.replace(output_path)
    finally:
        if tmp_path and tmp_path.exists():
            tmp_path.unlink()


def upsert_csv(
    path: str | Path,
    rows: list[dict[str, Any]],
    fieldnames: list[str],
    key_fields: list[str],
) -> list[dict[str, Any]]:
    output_path = Path(path)
    existing = read_csv(output_path) if output_path.exists() else []
    merged: dict[tuple[str, ...], dict[str, Any]] = {}

    for position, row in enumerate(existing + rows):
        key_values = tuple(str(row.get(field, "")) for field in key_fields)
        key = key_values if any(key_values) else ("__row__", str(position))
        merged[key] = row

    output = list(merged.values())
    write_csv(output_path, output, fieldnames)
    return output


def read_csv(path: str | Path) -> list[dict[str, str]]:
    with Path(path).open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def parse_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
