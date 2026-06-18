from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    checks = [
        check_pipeline_outputs,
        check_country_targets,
        check_us_storage,
        check_data_quality,
        check_readme_commands,
        check_streamlit_app,
        check_dashboard_design,
    ]
    results = [check() for check in checks]
    score = sum(1 for result in results if result["passed"])
    payload = {
        "score": score,
        "max_score": len(results),
        "pass_rate": round(score / len(results) * 100, 1),
        "checks": results,
    }
    print(json.dumps(payload, indent=2))
    return 0 if score == len(results) else 1


def check_pipeline_outputs() -> dict[str, object]:
    required = [
        "data/processed/country_storage_ytd_targets.csv",
        "data/processed/us_storage_weekly.csv",
        "data/processed/data_quality_report.csv",
        "data/processed/storage_outlook_daily.csv",
    ]
    missing = [path for path in required if not (ROOT / path).exists() or (ROOT / path).stat().st_size == 0]
    return result("Pipeline outputs", not missing, f"Missing or empty: {missing}")


def check_country_targets() -> dict[str, object]:
    rows = read_csv("data/processed/country_storage_ytd_targets.csv")
    current = [row for row in rows if row.get("is_current_year") == "true"]
    ok = bool(current) and all(row.get("target_date", "").endswith("-11-01") for row in current)
    ok = ok and all(has_number(row.get("target_gap_pct")) and has_number(row.get("target_gap_twh")) for row in current)
    return result("Country 90% target gaps", ok, f"Current rows: {len(current)}")


def check_us_storage() -> dict[str, object]:
    rows = read_csv("data/processed/us_storage_weekly.csv")
    lower48 = [
        row
        for row in rows
        if row.get("region_code") == "R48"
        and row.get("storage_type") == "total"
        and has_number(row.get("working_gas_bcf"))
        and has_number(row.get("working_gas_twh"))
    ]
    return result("US Lower 48 storage", bool(lower48), f"Lower 48 rows: {len(lower48)}")


def check_data_quality() -> dict[str, object]:
    rows = read_csv("data/processed/data_quality_report.csv")
    files = {row.get("source_file") for row in rows}
    required = {"country_storage_ytd_targets.csv", "us_storage_weekly.csv", "agsi_storage_country_daily.csv"}
    return result("Data QA coverage", required.issubset(files), f"Missing from QA: {sorted(required - files)}")


def check_readme_commands() -> dict[str, object]:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    required = ["pull-storage-countries", "build-us-storage", "build-country-storage-targets"]
    missing = [item for item in required if item not in text]
    return result("README command coverage", not missing, f"Missing README terms: {missing}")


def check_streamlit_app() -> dict[str, object]:
    command = [
        str(ROOT / ".venv/bin/python"),
        "-c",
        "from streamlit.testing.v1 import AppTest; "
        "app=AppTest.from_file('app.py'); "
        "app.run(timeout=30); "
        "raise SystemExit(len(app.exception))",
    ]
    completed = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, check=False)
    details = (completed.stdout + completed.stderr)[-1000:]
    return result("Streamlit app exceptions", completed.returncode == 0, details)


def check_dashboard_design() -> dict[str, object]:
    text = (ROOT / "app.py").read_text(encoding="utf-8")
    required_terms = ["Global Storage", "Country Targets", "US Storage", "Gap to 90%", "Lower 48"]
    has_terms = all(term in text for term in required_terms)
    no_deprecated_width = "use_container_width" not in text
    named_figures = sum(text.count(term) for term in ["title=", "update_layout("]) >= 6
    ok = has_terms and no_deprecated_width and named_figures
    details = f"has_terms={has_terms}, no_deprecated_width={no_deprecated_width}, named_figures={named_figures}"
    return result("Clean analyst dashboard design", ok, details)


def read_csv(path: str) -> list[dict[str, str]]:
    with (ROOT / path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def has_number(value: object) -> bool:
    try:
        float(str(value))
        return True
    except (TypeError, ValueError):
        return False


def result(name: str, passed: bool, details: str) -> dict[str, object]:
    return {"name": name, "passed": passed, "details": details}


if __name__ == "__main__":
    raise SystemExit(main())
