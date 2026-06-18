from __future__ import annotations

import csv
import io
import json
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from europe_gas_pipeline.global_lng_terminals import GEM_SPREADSHEET_ID, GEM_SUMMARY_URL
from europe_gas_pipeline.io import read_csv, write_csv


CHINA_GAS_SUMMARY_FIELDS = [
    "country",
    "category",
    "metric",
    "status",
    "value",
    "unit",
    "source",
    "release",
    "source_url",
    "analyst_note",
]

CHINA_STORAGE_REFERENCE_FIELDS = [
    "country",
    "category",
    "metric",
    "status",
    "value",
    "unit",
    "source",
    "release",
    "source_url",
    "analyst_note",
]

CHINA_GAS_FLOW_FIELDS = [
    "country",
    "period",
    "flow_code",
    "flow_group",
    "unit_measure",
    "value_mcm",
    "value_bcm",
    "assessment_code",
    "source",
    "release",
    "source_url",
]

CHINA_GAS_HUB_FIELDS = [
    "hub_name",
    "hub_type",
    "region",
    "role",
    "linked_assets",
    "source",
    "source_url",
    "analyst_note",
]

GEM_PIPELINE_SHEET = "Pipeline km by country/area"
GEM_LNG_IMPORT_SHEET = "LNG import capacity by country/area"
GEM_PIPELINE_RAW_FILE = "gem_gas_pipeline_km_by_country.csv"
GEM_LNG_IMPORT_RAW_FILE = "gem_lng_import_capacity_by_country.csv"
CHINA_EIA_REFERENCE_RAW_FILE = "china_eia_gas_reference.csv"
JODI_CHINA_GAS_RAW_FILE = "jodi_china_gas_monthly.csv"
CHINA_SUMMARY_FILE = "china_gas_infrastructure_summary.csv"
CHINA_FLOWS_FILE = "china_gas_flows_monthly.csv"
CHINA_HUB_FILE = "china_gas_hub_summary.csv"

EIA_CHINA_BRIEF_URL = "https://www.eia.gov/international/content/analysis/countries_long/China/pdf/China-2025.pdf"
JODI_GAS_DOWNLOAD_PAGE = "https://www.jodidata.org/gas/database/data-downloads.aspx"
JODI_GAS_FILES_API = "https://api.publisher.jodidata.org/web/files/gas"

JODI_FLOW_LABELS = {
    "INSDPROD": "Domestic production",
    "TOTIMPSB": "Total imports",
    "IMPLNG": "LNG imports",
    "IMPPIP": "Pipeline imports",
    "TOTEXPSB": "Total exports",
    "EXPLNG": "LNG exports",
    "EXPPIP": "Pipeline exports",
    "STCHANAT": "Stock change",
    "DEMAND": "Observed demand",
    "GDINCTRO": "Calculated demand",
    "CSNATTER": "Closing stocks",
}

EIA_CHINA_REFERENCE_ROWS = [
    {
        "country": "China",
        "category": "Underground gas storage",
        "metric": "Storage facilities",
        "status": "Operating",
        "value": 35,
        "unit": "count",
        "source": "U.S. Energy Information Administration China Country Analysis Brief",
        "release": "May 2025",
        "source_url": EIA_CHINA_BRIEF_URL,
        "analyst_note": "EIA describes this as more than 35 operating underground natural gas storage facilities at end-2023.",
    },
    {
        "country": "China",
        "category": "Underground gas storage",
        "metric": "Storage capacity",
        "status": "Operating",
        "value": 0.94,
        "unit": "Tcf",
        "source": "U.S. Energy Information Administration China Country Analysis Brief",
        "release": "May 2025",
        "source_url": EIA_CHINA_BRIEF_URL,
        "analyst_note": "Combined operating underground gas storage capacity at end-2023; China does not publish AGSI-style daily stock levels.",
    },
    {
        "country": "China",
        "category": "Underground gas storage",
        "metric": "Storage projects",
        "status": "Under construction",
        "value": 36,
        "unit": "count",
        "source": "U.S. Energy Information Administration China Country Analysis Brief",
        "release": "May 2025",
        "source_url": EIA_CHINA_BRIEF_URL,
        "analyst_note": "EIA reports 36 underground gas storage projects under construction at end-2023.",
    },
    {
        "country": "China",
        "category": "Underground gas storage",
        "metric": "Storage capacity additions by 2028",
        "status": "Under construction",
        "value": 1.2,
        "unit": "Tcf",
        "source": "U.S. Energy Information Administration China Country Analysis Brief",
        "release": "May 2025",
        "source_url": EIA_CHINA_BRIEF_URL,
        "analyst_note": "EIA states projects under construction would add 1.2 Tcf of capacity by 2028 if completed.",
    },
    {
        "country": "China",
        "category": "LNG regasification terminals",
        "metric": "Operating terminals",
        "status": "Operating",
        "value": 29,
        "unit": "count",
        "source": "U.S. Energy Information Administration China Country Analysis Brief",
        "release": "May 2025",
        "source_url": EIA_CHINA_BRIEF_URL,
        "analyst_note": "EIA reports 29 operating LNG regasification terminals in 2023.",
    },
    {
        "country": "China",
        "category": "LNG regasification terminals",
        "metric": "Terminal capacity",
        "status": "Operating",
        "value": 6.2,
        "unit": "Tcf/year",
        "source": "U.S. Energy Information Administration China Country Analysis Brief",
        "release": "May 2025",
        "source_url": EIA_CHINA_BRIEF_URL,
        "analyst_note": "EIA benchmark for China's 2023 operating regasification capacity.",
    },
    {
        "country": "China",
        "category": "LNG regasification terminals",
        "metric": "Average terminal utilization",
        "status": "Operating",
        "value": 55,
        "unit": "percent",
        "source": "U.S. Energy Information Administration China Country Analysis Brief",
        "release": "May 2025",
        "source_url": EIA_CHINA_BRIEF_URL,
        "analyst_note": "EIA reports China's LNG terminal average utilization rate in 2023.",
    },
    {
        "country": "China",
        "category": "Domestic gas production",
        "metric": "Natural gas production",
        "status": "Annual 2023",
        "value": 8.5,
        "unit": "Tcf/year",
        "source": "U.S. Energy Information Administration China Country Analysis Brief",
        "release": "May 2025",
        "source_url": EIA_CHINA_BRIEF_URL,
        "analyst_note": "EIA reports China's natural gas production totaled 8.5 Tcf in 2023; current JODI China monthly file does not provide usable production rows.",
    },
]

CHINA_GAS_HUB_ROWS = [
    {
        "hub_name": "Central Asia-China import corridor",
        "hub_type": "Pipeline import corridor",
        "region": "Northwest China / Xinjiang entry",
        "role": "Pipeline gas import corridor feeding west-east trunkline demand centers.",
        "linked_assets": "Central Asia-China pipeline system, West-East gas transmission grid",
        "source": "EIA China Country Analysis Brief; GEM GGIT summary tables",
        "source_url": EIA_CHINA_BRIEF_URL,
        "analyst_note": "Reference corridor view; JODI provides monthly aggregate pipeline imports but not border-point nominations.",
    },
    {
        "hub_name": "Russia-China northeast import corridor",
        "hub_type": "Pipeline import corridor",
        "region": "Northeast China",
        "role": "Russian pipeline supply into northern and eastern China.",
        "linked_assets": "Power of Siberia / China-Russia East Route corridor",
        "source": "EIA China Country Analysis Brief; GEM GGIT summary tables",
        "source_url": EIA_CHINA_BRIEF_URL,
        "analyst_note": "Reference corridor view; public monthly flow split by corridor is not available from JODI.",
    },
    {
        "hub_name": "Myanmar-China southwest import corridor",
        "hub_type": "Pipeline import corridor",
        "region": "Southwest China / Yunnan entry",
        "role": "Pipeline import corridor into southwest China.",
        "linked_assets": "Myanmar-China gas pipeline corridor",
        "source": "EIA China Country Analysis Brief; GEM GGIT summary tables",
        "source_url": EIA_CHINA_BRIEF_URL,
        "analyst_note": "Reference corridor view; use aggregate JODI pipeline-import series for monthly flow trend.",
    },
    {
        "hub_name": "Bohai and North China LNG receiving area",
        "hub_type": "LNG coastal import hub",
        "region": "North China coast",
        "role": "Winter-demand receiving area connected to northern pipeline and storage demand centers.",
        "linked_assets": "Coastal LNG regasification terminals and northern transmission grid",
        "source": "GEM GGIT LNG terminal summary tables",
        "source_url": GEM_SUMMARY_URL,
        "analyst_note": "Country-level GEM capacity is public; terminal-by-terminal live sendout is not available in this project.",
    },
    {
        "hub_name": "Yangtze River Delta LNG and storage area",
        "hub_type": "LNG coastal import hub",
        "region": "East China coast",
        "role": "High-demand coastal receiving and balancing area for industrial and city-gas load.",
        "linked_assets": "Jiangsu/Zhejiang/Shanghai LNG receiving terminals, salt-cavern storage projects",
        "source": "EIA China Country Analysis Brief; GEM GGIT LNG terminal summary tables",
        "source_url": EIA_CHINA_BRIEF_URL,
        "analyst_note": "Useful for analyst map/reference context; public monthly terminal operations are not available from JODI.",
    },
    {
        "hub_name": "Pearl River Delta and South China LNG receiving area",
        "hub_type": "LNG coastal import hub",
        "region": "South China coast",
        "role": "Coastal LNG receiving area for Guangdong and nearby demand centers.",
        "linked_assets": "Guangdong/Pearl River Delta LNG receiving terminals",
        "source": "GEM GGIT LNG terminal summary tables",
        "source_url": GEM_SUMMARY_URL,
        "analyst_note": "Reference hub view built from public capacity sources, not live terminal sendout.",
    },
    {
        "hub_name": "North China underground storage cluster",
        "hub_type": "Storage hub",
        "region": "North China",
        "role": "Seasonal balancing hub for northern winter demand and pipeline imports.",
        "linked_assets": "Underground gas storage facilities serving Beijing-Tianjin-Hebei and northern markets",
        "source": "EIA China Country Analysis Brief",
        "source_url": EIA_CHINA_BRIEF_URL,
        "analyst_note": "EIA provides national storage capacity/project counts, not AGSI-style facility-level daily stocks.",
    },
    {
        "hub_name": "Yangtze River Delta underground storage cluster",
        "hub_type": "Storage hub",
        "region": "East China",
        "role": "Coastal-demand balancing hub with salt-cavern storage potential.",
        "linked_assets": "East China underground gas storage and coastal receiving infrastructure",
        "source": "EIA China Country Analysis Brief",
        "source_url": EIA_CHINA_BRIEF_URL,
        "analyst_note": "Reference storage-hub context; monthly JODI closing stocks can indicate national trend but not hub-level stocks.",
    },
]


def pull_china_gas_infrastructure_sources(raw_dir: str | Path, timeout_seconds: int = 30) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    raw_path.mkdir(parents=True, exist_ok=True)

    downloads = [
        (GEM_PIPELINE_SHEET, GEM_PIPELINE_RAW_FILE),
        (GEM_LNG_IMPORT_SHEET, GEM_LNG_IMPORT_RAW_FILE),
    ]
    outputs: list[dict[str, Any]] = []
    for sheet, raw_file in downloads:
        url = _sheet_csv_url(sheet)
        target = raw_path / raw_file
        with urllib.request.urlopen(url, timeout=timeout_seconds) as response:
            content = response.read().decode("utf-8-sig")
        target.write_text(content, encoding="utf-8")
        outputs.append(
            {
                "source": "Global Energy Monitor Global Gas Infrastructure Tracker summary tables",
                "raw_file": raw_file,
                "row_count": sum(1 for _ in csv.DictReader(content.splitlines())),
                "source_url": GEM_SUMMARY_URL,
            }
        )

    write_csv(raw_path / CHINA_EIA_REFERENCE_RAW_FILE, EIA_CHINA_REFERENCE_ROWS, CHINA_STORAGE_REFERENCE_FIELDS)
    outputs.append(
        {
            "source": "U.S. Energy Information Administration China Country Analysis Brief",
            "raw_file": CHINA_EIA_REFERENCE_RAW_FILE,
            "row_count": len(EIA_CHINA_REFERENCE_ROWS),
            "source_url": EIA_CHINA_BRIEF_URL,
        }
    )
    return outputs


def pull_china_gas_flow_sources(raw_dir: str | Path, timeout_seconds: int = 60) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    raw_path.mkdir(parents=True, exist_ok=True)

    with urllib.request.urlopen(JODI_GAS_FILES_API, timeout=timeout_seconds) as response:
        metadata = json.loads(response.read().decode("utf-8"))
    publication_id = metadata["publicationId"]
    csv_file = next(file for file in metadata["files"] if file.get("format") == "CSV" and not file.get("ignore"))
    download_url = f"https://www.jodidata.org/jodi-publisher/gas/{publication_id}/{csv_file['filename']}"

    with urllib.request.urlopen(download_url, timeout=timeout_seconds) as response:
        content = response.read()
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        csv_name = next(name for name in archive.namelist() if name.lower().endswith(".csv"))
        text = archive.read(csv_name).decode("utf-8-sig")

    rows = []
    for row in csv.DictReader(text.splitlines()):
        if row.get("REF_AREA") != "CN":
            continue
        if row.get("ENERGY_PRODUCT") != "NATGAS":
            continue
        if row.get("FLOW_BREAKDOWN") not in JODI_FLOW_LABELS:
            continue
        if row.get("UNIT_MEASURE") != "M3":
            continue
        rows.append(row)

    target = raw_path / JODI_CHINA_GAS_RAW_FILE
    write_csv(
        target,
        rows,
        ["REF_AREA", "TIME_PERIOD", "ENERGY_PRODUCT", "FLOW_BREAKDOWN", "UNIT_MEASURE", "OBS_VALUE", "ASSESSMENT_CODE"],
    )
    return [
        {
            "source": "JODI-Gas World Database",
            "raw_file": target.name,
            "row_count": len(rows),
            "publication_id": publication_id,
            "source_url": JODI_GAS_DOWNLOAD_PAGE,
        }
    ]


def build_china_gas_infrastructure_summary(raw_dir: str | Path, processed_dir: str | Path) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    processed_path = Path(processed_dir)
    processed_path.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    rows.extend(_build_storage_reference_rows(raw_path))
    rows.extend(_build_lng_import_rows(raw_path))
    rows.extend(_build_pipeline_rows(raw_path))
    rows.sort(key=lambda row: (row["category"], row["metric"], row["status"], row["unit"]))

    write_csv(processed_path / CHINA_SUMMARY_FILE, rows, CHINA_GAS_SUMMARY_FIELDS)
    return rows


def build_china_gas_flows_monthly(raw_dir: str | Path, processed_dir: str | Path) -> list[dict[str, Any]]:
    raw_path = Path(raw_dir)
    processed_path = Path(processed_dir)
    processed_path.mkdir(parents=True, exist_ok=True)

    path = raw_path / JODI_CHINA_GAS_RAW_FILE
    if not path.exists():
        rows: list[dict[str, Any]] = []
    else:
        rows = [_normalize_jodi_flow_row(row) for row in read_csv(path)]
        rows = [row for row in rows if row]
        rows.extend(_derive_missing_lng_trade_rows(rows))
        rows.sort(key=lambda row: (row["period"], row["flow_code"]))

    write_csv(processed_path / CHINA_FLOWS_FILE, rows, CHINA_GAS_FLOW_FIELDS)
    return rows


def build_china_gas_hub_summary(processed_dir: str | Path) -> list[dict[str, Any]]:
    processed_path = Path(processed_dir)
    processed_path.mkdir(parents=True, exist_ok=True)
    rows = [dict(row) for row in CHINA_GAS_HUB_ROWS]
    write_csv(processed_path / CHINA_HUB_FILE, rows, CHINA_GAS_HUB_FIELDS)
    return rows


def _normalize_jodi_flow_row(row: dict[str, str]) -> dict[str, Any]:
    if row.get("REF_AREA") != "CN" or row.get("ENERGY_PRODUCT") != "NATGAS":
        return {}
    flow_code = row.get("FLOW_BREAKDOWN", "")
    if flow_code not in JODI_FLOW_LABELS:
        return {}
    if row.get("UNIT_MEASURE") != "M3":
        return {}
    value_mcm = _parse_number(row.get("OBS_VALUE"))
    if value_mcm is None:
        return {}
    return {
        "country": "China",
        "period": row.get("TIME_PERIOD", ""),
        "flow_code": flow_code,
        "flow_group": JODI_FLOW_LABELS[flow_code],
        "unit_measure": "million cubic meters",
        "value_mcm": round(value_mcm, 4),
        "value_bcm": round(value_mcm / 1000.0, 4),
        "assessment_code": row.get("ASSESSMENT_CODE", ""),
        "source": "JODI-Gas World Database",
        "release": "Latest public publication",
        "source_url": JODI_GAS_DOWNLOAD_PAGE,
    }


def _derive_missing_lng_trade_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_period: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        by_period.setdefault(row["period"], {})[row["flow_code"]] = row

    derived_rows: list[dict[str, Any]] = []
    derived_rows.extend(
        _derive_missing_flow_rows(
            by_period,
            total_code="TOTIMPSB",
            pipeline_code="IMPPIP",
            direct_lng_code="IMPLNG",
            derived_lng_code="IMPLNG_DERIVED",
            flow_group="LNG imports",
        )
    )
    derived_rows.extend(
        _derive_missing_flow_rows(
            by_period,
            total_code="TOTEXPSB",
            pipeline_code="EXPPIP",
            direct_lng_code="EXPLNG",
            derived_lng_code="EXPLNG_DERIVED",
            flow_group="LNG exports",
        )
    )
    return derived_rows


def _derive_missing_flow_rows(
    by_period: dict[str, dict[str, dict[str, Any]]],
    total_code: str,
    pipeline_code: str,
    direct_lng_code: str,
    derived_lng_code: str,
    flow_group: str,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for period, period_rows in by_period.items():
        if direct_lng_code in period_rows:
            continue
        total = period_rows.get(total_code)
        pipeline = period_rows.get(pipeline_code)
        if not total or not pipeline:
            continue
        value_mcm = float(total["value_mcm"]) - float(pipeline["value_mcm"])
        if value_mcm < 0:
            continue
        rows.append(
            {
                "country": "China",
                "period": period,
                "flow_code": derived_lng_code,
                "flow_group": flow_group,
                "unit_measure": "million cubic meters",
                "value_mcm": round(value_mcm, 4),
                "value_bcm": round(value_mcm / 1000.0, 4),
                "assessment_code": "derived",
                "source": "JODI-Gas World Database; derived as total trade minus pipeline trade",
                "release": "Latest public publication",
                "source_url": JODI_GAS_DOWNLOAD_PAGE,
            }
        )
    return rows


def _build_storage_reference_rows(raw_path: Path) -> list[dict[str, Any]]:
    path = raw_path / CHINA_EIA_REFERENCE_RAW_FILE
    if path.exists():
        rows = read_csv(path)
    else:
        rows = [dict(row) for row in EIA_CHINA_REFERENCE_ROWS]
    return [_summary_row(row) for row in rows]


def _build_lng_import_rows(raw_path: Path) -> list[dict[str, Any]]:
    path = raw_path / GEM_LNG_IMPORT_RAW_FILE
    if not path.exists():
        return []
    china = _find_country_row(read_csv(path), "China")
    if not china:
        return []
    status_map = {
        "Operating": "Operating",
        "Construction": "Construction",
        "Proposed": "Proposed",
        "In Development (Proposed + Construction)": "In development",
    }
    rows: list[dict[str, Any]] = []
    for source_status, status in status_map.items():
        value = _parse_number(china.get(source_status))
        if value is None:
            continue
        rows.append(
            _summary_row(
                {
                    "country": "China",
                    "category": "LNG regasification terminals",
                    "metric": "Terminal capacity",
                    "status": status,
                    "value": value,
                    "unit": "mtpa",
                    "source": "Global Energy Monitor Global Gas Infrastructure Tracker",
                    "release": "September 2025",
                    "source_url": GEM_SUMMARY_URL,
                    "analyst_note": "GEM public LNG import terminal capacity summary by country and status.",
                }
            )
        )
    return rows


def _build_pipeline_rows(raw_path: Path) -> list[dict[str, Any]]:
    path = raw_path / GEM_PIPELINE_RAW_FILE
    if not path.exists():
        return []
    china = _find_country_row(read_csv(path), "China")
    if not china:
        return []
    status_map = {
        "Operating": "Operating",
        "Construction": "Construction",
        "Proposed": "Proposed",
        "In Development (Proposed + Construction)": "In development",
        "Shelved": "Shelved",
        "Cancelled": "Cancelled",
        "Retired": "Retired",
    }
    rows: list[dict[str, Any]] = []
    for source_status, status in status_map.items():
        value = _parse_number(china.get(source_status))
        if value is None:
            continue
        rows.append(
            _summary_row(
                {
                    "country": "China",
                    "category": "Gas transmission pipelines",
                    "metric": "Pipeline length",
                    "status": status,
                    "value": value,
                    "unit": "km",
                    "source": "Global Energy Monitor Global Gas Infrastructure Tracker",
                    "release": "November 2025",
                    "source_url": GEM_SUMMARY_URL,
                    "analyst_note": "GEM public transmission pipeline kilometers by country and status; excludes distribution and gathering pipelines.",
                }
            )
        )
    return rows


def _find_country_row(rows: list[dict[str, str]], country: str) -> dict[str, str]:
    for row in rows:
        country_column = _country_column(row)
        if row.get(country_column, "").strip() == country:
            return row
    return {}


def _country_column(row: dict[str, str]) -> str:
    for column in row:
        if "Country/Area" in column:
            return column
    return next(iter(row), "")


def _summary_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "country": row.get("country", "China"),
        "category": row.get("category", ""),
        "metric": row.get("metric", ""),
        "status": row.get("status", ""),
        "value": round(_parse_number(row.get("value")) or 0.0, 4),
        "unit": row.get("unit", ""),
        "source": row.get("source", ""),
        "release": row.get("release", ""),
        "source_url": row.get("source_url", ""),
        "analyst_note": row.get("analyst_note", ""),
    }


def _parse_number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _sheet_csv_url(sheet_name: str) -> str:
    base_url = f"https://docs.google.com/spreadsheets/d/{GEM_SPREADSHEET_ID}/gviz/tq"
    return base_url + "?" + urllib.parse.urlencode({"tqx": "out:csv", "sheet": sheet_name})
