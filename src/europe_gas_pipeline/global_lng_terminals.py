from __future__ import annotations

import csv
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from europe_gas_pipeline.io import parse_float, read_csv, write_csv


GEM_SPREADSHEET_ID = "1NbEpGt2K5nY0XTSB_vlOyw9Ug8ZmvvOaRPuO9TgISIw"
GEM_SUMMARY_URL = "https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/summary-tables/"
GEM_DOWNLOAD_URL = "https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/download-data/"

SHEETS = {
    "import": {
        "sheet": "LNG import capacity by country/area",
        "raw_file": "gem_lng_import_capacity_by_country.csv",
    },
    "export": {
        "sheet": "LNG export capacity by country/area",
        "raw_file": "gem_lng_export_capacity_by_country.csv",
    },
}

GLOBAL_LNG_TERMINAL_FIELDS = [
    "source",
    "release",
    "country",
    "flow_type",
    "flow_label",
    "terminal_role",
    "proposed_mtpa",
    "construction_mtpa",
    "in_development_mtpa",
    "shelved_mtpa",
    "cancelled_mtpa",
    "operating_mtpa",
    "idled_mtpa",
    "mothballed_mtpa",
    "retired_mtpa",
    "existing_capacity_mtpa",
    "future_capacity_mtpa",
    "potential_capacity_mtpa",
    "source_url",
]

STATUS_COLUMNS = {
    "Proposed": "proposed_mtpa",
    "Construction": "construction_mtpa",
    "In Development (Proposed + Construction)": "in_development_mtpa",
    "Shelved": "shelved_mtpa",
    "Cancelled": "cancelled_mtpa",
    "Operating": "operating_mtpa",
    "Idled": "idled_mtpa",
    "Mothballed": "mothballed_mtpa",
    "Retired": "retired_mtpa",
}

FLOW_LABELS = {
    "import": {
        "flow_label": "Regasification / import",
        "terminal_role": "Regasified LNG for domestic gas supply",
    },
    "export": {
        "flow_label": "Liquefaction / export",
        "terminal_role": "Liquefied gas for LNG exports",
    },
}

KEY_LNG_TERMINAL_REFERENCES = [
    {
        "country": "United States",
        "flow_type": "export",
        "terminal_area": "US Gulf Coast liquefaction terminals",
        "lat": 29.4,
        "lon": -93.4,
        "map_note": "US export cluster around Sabine Pass, Corpus Christi, Freeport, Cameron, Calcasieu Pass, and Plaquemines.",
    },
    {
        "country": "Qatar",
        "flow_type": "export",
        "terminal_area": "Ras Laffan LNG complex",
        "lat": 25.9,
        "lon": 51.6,
        "map_note": "QatarEnergy LNG liquefaction hub and North Field expansion center.",
    },
    {
        "country": "Australia",
        "flow_type": "export",
        "terminal_area": "Australia liquefaction terminals",
        "lat": -20.8,
        "lon": 116.7,
        "map_note": "Major export terminals across Western Australia, Northern Territory, and Queensland.",
    },
    {
        "country": "Malaysia",
        "flow_type": "export",
        "terminal_area": "Bintulu LNG complex",
        "lat": 3.3,
        "lon": 113.1,
        "map_note": "Core Malaysian liquefaction hub.",
    },
    {
        "country": "Indonesia",
        "flow_type": "export",
        "terminal_area": "Bontang and Tangguh LNG",
        "lat": -1.0,
        "lon": 122.0,
        "map_note": "Indonesian export system represented by its major liquefaction areas.",
    },
    {
        "country": "Nigeria",
        "flow_type": "export",
        "terminal_area": "Bonny Island LNG",
        "lat": 4.4,
        "lon": 7.2,
        "map_note": "Nigeria LNG export hub.",
    },
    {
        "country": "Algeria",
        "flow_type": "export",
        "terminal_area": "Arzew and Skikda LNG",
        "lat": 35.8,
        "lon": 0.0,
        "map_note": "North African liquefaction terminals serving Atlantic and Mediterranean markets.",
    },
    {
        "country": "Russia",
        "flow_type": "export",
        "terminal_area": "Yamal and Sakhalin LNG",
        "lat": 68.8,
        "lon": 70.8,
        "map_note": "Russian LNG export areas represented by Yamal and Far East supply.",
    },
    {
        "country": "Japan",
        "flow_type": "import",
        "terminal_area": "Tokyo Bay / major Japan import terminals",
        "lat": 35.5,
        "lon": 140.0,
        "map_note": "Japan regasification system represented by Tokyo Bay and other major import clusters.",
    },
    {
        "country": "South Korea",
        "flow_type": "import",
        "terminal_area": "Pyeongtaek and Korean import terminals",
        "lat": 37.0,
        "lon": 126.8,
        "map_note": "Korean regasification system represented by Pyeongtaek and other major receiving terminals.",
    },
    {
        "country": "China",
        "flow_type": "import",
        "terminal_area": "China coastal regasification terminals",
        "lat": 22.7,
        "lon": 114.5,
        "map_note": "Coastal import terminals represented by southern and eastern China clusters.",
    },
    {
        "country": "India",
        "flow_type": "import",
        "terminal_area": "Dahej and west coast LNG terminals",
        "lat": 21.7,
        "lon": 72.5,
        "map_note": "Indian regasification system represented by Dahej and west coast import terminals.",
    },
    {
        "country": "France",
        "flow_type": "import",
        "terminal_area": "French Atlantic and Mediterranean LNG terminals",
        "lat": 44.7,
        "lon": 1.7,
        "map_note": "French regasification portfolio represented by Dunkerque, Montoir, and Fos terminals.",
    },
    {
        "country": "Spain",
        "flow_type": "import",
        "terminal_area": "Spanish LNG import terminals",
        "lat": 40.0,
        "lon": -3.7,
        "map_note": "Spanish regasification system represented by its distributed terminal network.",
    },
    {
        "country": "United Kingdom",
        "flow_type": "import",
        "terminal_area": "Isle of Grain and Milford Haven LNG",
        "lat": 51.7,
        "lon": -2.9,
        "map_note": "UK regasification terminals represented by Isle of Grain, South Hook, and Dragon.",
    },
    {
        "country": "Turkey",
        "flow_type": "import",
        "terminal_area": "Turkish LNG and FSRU terminals",
        "lat": 40.8,
        "lon": 28.0,
        "map_note": "Turkish regasification system represented by Marmara Ereglisi, Aliaga, and FSRUs.",
    },
]


def pull_gem_lng_terminal_summaries(raw_dir: str | Path, timeout_seconds: int = 30) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    raw_path.mkdir(parents=True, exist_ok=True)

    outputs: list[dict[str, Any]] = []
    for flow_type, config in SHEETS.items():
        url = _sheet_csv_url(config["sheet"])
        target = raw_path / config["raw_file"]
        with urllib.request.urlopen(url, timeout=timeout_seconds) as response:
            content = response.read().decode("utf-8-sig")
        target.write_text(content, encoding="utf-8")
        row_count = sum(1 for _ in csv.DictReader(content.splitlines()))
        outputs.append(
            {
                "flow_type": flow_type,
                "raw_file": target.name,
                "row_count": row_count,
                "source_url": url,
            }
        )
    return outputs


def build_global_lng_terminal_summary(raw_dir: str | Path, processed_dir: str | Path) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    processed_path = Path(processed_dir)
    processed_path.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    for flow_type, config in SHEETS.items():
        for row in read_csv(raw_path / config["raw_file"]):
            normalized = _normalize_country_row(row, flow_type)
            if normalized:
                rows.append(normalized)

    rows.sort(key=lambda row: (row["country"], row["flow_type"]))
    write_csv(processed_path / "global_lng_terminal_country_summary.csv", rows, GLOBAL_LNG_TERMINAL_FIELDS)
    return rows


def add_lng_flow_labels(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    labeled_rows: list[dict[str, Any]] = []
    for row in rows:
        labeled = dict(row)
        flow_type = str(labeled.get("flow_type", "")).strip().lower()
        label = FLOW_LABELS.get(flow_type, {"flow_label": flow_type.title(), "terminal_role": ""})
        labeled["flow_label"] = label["flow_label"]
        labeled["terminal_role"] = label["terminal_role"]
        labeled_rows.append(labeled)
    return labeled_rows


def build_key_lng_terminal_map_points(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows_by_key = {
        (str(row.get("country", "")).strip(), str(row.get("flow_type", "")).strip().lower()): row
        for row in rows
    }
    points: list[dict[str, Any]] = []
    for reference in KEY_LNG_TERMINAL_REFERENCES:
        key = (reference["country"], reference["flow_type"])
        summary = rows_by_key.get(key)
        if not summary:
            continue
        operating = parse_float(summary.get("operating_mtpa")) or 0.0
        future = parse_float(summary.get("future_capacity_mtpa")) or 0.0
        capacity_basis = operating + future
        if capacity_basis <= 0:
            continue
        flow_label = summary.get("flow_label") or FLOW_LABELS[reference["flow_type"]]["flow_label"]
        points.append(
            {
                **reference,
                "flow_label": flow_label,
                "operating_mtpa": round(operating, 4),
                "future_capacity_mtpa": round(future, 4),
                "capacity_basis_mtpa": round(capacity_basis, 4),
            }
        )
    points.sort(key=lambda row: row["capacity_basis_mtpa"], reverse=True)
    return points


def _normalize_country_row(row: dict[str, str], flow_type: str) -> dict[str, Any]:
    country_column = _country_column(row)
    country = row.get(country_column, "").strip() if country_column else ""
    if not country or country.lower() == "total":
        return {}

    values = {field: parse_float(row.get(source)) or 0.0 for source, field in STATUS_COLUMNS.items()}
    existing = values["operating_mtpa"] + values["idled_mtpa"] + values["mothballed_mtpa"]
    future = values["in_development_mtpa"] or values["proposed_mtpa"] + values["construction_mtpa"]
    potential = existing + future

    return add_lng_flow_labels([{
        "source": "Global Energy Monitor Global Gas Infrastructure Tracker",
        "release": "September 2025",
        "country": country,
        "flow_type": flow_type,
        **{field: round(value, 4) for field, value in values.items()},
        "existing_capacity_mtpa": round(existing, 4),
        "future_capacity_mtpa": round(future, 4),
        "potential_capacity_mtpa": round(potential, 4),
        "source_url": GEM_SUMMARY_URL,
    }])[0]


def _country_column(row: dict[str, str]) -> str:
    for column in row:
        if "Country/Area" in column:
            return column
    return next(iter(row), "")


def _sheet_csv_url(sheet_name: str) -> str:
    base_url = f"https://docs.google.com/spreadsheets/d/{GEM_SPREADSHEET_ID}/gviz/tq"
    return base_url + "?" + urllib.parse.urlencode({"tqx": "out:csv", "sheet": sheet_name})
