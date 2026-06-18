from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st


ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
CONFIG_PATH = ROOT / "config" / "default.json"

sys.path.insert(0, str(SRC))

from europe_gas_pipeline.global_lng_terminals import add_lng_flow_labels, build_key_lng_terminal_map_points
from europe_gas_pipeline.risk_signals import build_storage_price_risk_signals


METRIC_LABELS = {
    "gas_in_storage_twh": "Storage inventory",
    "full_pct": "Fullness",
    "injection_gwh_d": "Injection",
    "withdrawal_gwh_d": "Withdrawal",
    "net_withdrawal_gwh_d": "Net withdrawal",
    "target_gap_pct": "Gap to 90%",
    "target_gap_twh": "Gap to 90%",
    "net_storage_injection_twh_d": "Net storage injection",
    "lng_sendout_twh_d": "LNG sendout",
    "supply_available_to_market_twh_d": "Supply available to market",
    "baseline_storage_twh": "Baseline storage path",
    "low_storage_twh": "Low storage path",
    "high_storage_twh": "High storage path",
    "target_90pct_storage_twh": "90% target",
    "inventory_gwh": "LNG inventory",
    "sendout_gwh_d": "LNG sendout",
    "dtmi_gwh": "Days to minimum inventory",
    "covered_capacity_pct": "Covered capacity",
    "production_twh_d": "Production",
    "pipeline_imports_twh_d": "Pipeline imports",
    "pipeline_exports_twh_d": "Pipeline exports",
    "lng_imports_twh_d": "LNG imports",
    "lng_exports_twh_d": "LNG exports",
    "demand_proxy_twh_d": "Demand proxy",
    "observed_supply_twh_d": "Observed supply",
    "observed_disposition_twh_d": "Observed disposition",
    "balance_residual_twh_d": "Implied balance residual",
    "net_injection_7d_twh_d": "7D net injection",
    "net_injection_14d_twh_d": "14D net injection",
    "net_injection_30d_twh_d": "30D net injection",
    "normal_net_injection_twh_d": "Normal seasonal pace",
    "required_90_twh_d": "Required pace to 90%",
    "required_95_twh_d": "Required pace to 95%",
}

HOVER_LABELS = {
    **METRIC_LABELS,
    "actual": "Actual",
    "baseline": "Baseline",
    "bias": "Market bias",
    "capacity_mtpa": "Capacity",
    "capacity_stage": "Capacity stage",
    "case": "Scenario",
    "component": "Component",
    "confidence": "Confidence",
    "country": "Country",
    "country_refill_status": "Refill status",
    "country_seasonal_signal": "Seasonal position",
    "country_storage_percentile_rank": "Historical percentile",
    "country_vs_5y_avg_twh": "Storage vs 5-year average",
    "covered_capacity_pct": "Covered capacity",
    "data_type": "Data type",
    "days_to_target": "Days until target",
    "display_metric": "Storage metric",
    "evidence": "Evidence",
    "flow_group": "Flow",
    "flow_label": "Terminal role",
    "full_pct": "Current fullness",
    "gas_day": "Gas day",
    "gas_day_start": "Gas day",
    "hub_count": "Reference hubs",
    "hub_type": "Hub type",
    "inventory_gwh": "Inventory",
    "latest_age_days": "Latest data age",
    "market": "Market",
    "metric": "Metric",
    "miss_probability": "Target miss probability",
    "month_day": "Calendar day",
    "name": "Name",
    "period": "Date",
    "required_refill_twh_d": "Required refill pace",
    "risk_score": "Risk contribution",
    "scenario": "Scenario",
    "scope": "Scope",
    "signal": "Signal",
    "source_file": "File",
    "status": "Status",
    "storage_twh": "Storage",
    "target_gap_pct": "Gap to 90% target",
    "target_gap_twh": "Gap to 90% target",
    "train_scope": "Train group",
    "trains": "Train count",
    "value": "Value",
    "value_bcm": "Volume",
    "value_twh_d": "Balance component",
    "value_usd_mmbtu": "Price",
    "volume_twh": "Unavailable volume",
    "working_gas_bcf": "Working gas",
}

EXPECTED_STORAGE_COUNTRIES = {
    "AT": "Austria",
    "BE": "Belgium",
    "BG": "Bulgaria",
    "CZ": "Czech Republic",
    "DE": "Germany",
    "DK": "Denmark",
    "ES": "Spain",
    "FR": "France",
    "GB": "United Kingdom",
    "HR": "Croatia",
    "HU": "Hungary",
    "IE": "Ireland",
    "IT": "Italy",
    "LV": "Latvia",
    "NL": "Netherlands",
    "PL": "Poland",
    "PT": "Portugal",
    "RO": "Romania",
    "SE": "Sweden",
    "SK": "Slovakia",
    "UA": "Ukraine",
}

FRESHNESS_THRESHOLDS_DAYS = {
    "agsi_storage_daily.csv": 3,
    "alsi_lng_daily.csv": 3,
    "eu_gas_balance_daily.csv": 3,
    "agsi_storage_analytics.csv": 3,
    "storage_outlook_daily.csv": 3,
    "eu_refill_pace_daily.csv": 3,
    "eu_operational_storage_forecast_daily.csv": 3,
    "gas_price_context_daily.csv": 7,
    "agsi_storage_country_daily.csv": 14,
    "country_storage_ytd_targets.csv": 14,
    "us_storage_weekly.csv": 10,
    "us_production_projection_monthly.csv": 45,
    "regional_gas_balance_monthly.csv": 45,
    "china_gas_flows_monthly.csv": 75,
}

_PLOTLY_CHART = st.plotly_chart


def _chart_title(
    market_question: str,
    trading_read: str | None = None,
    unit_note: str | None = None,
) -> str:
    """Return a consistent analyst-style Plotly title block."""
    lines = [market_question]
    details = [part for part in [trading_read, unit_note] if part]
    if details:
        lines.append(f"<sup>{' | '.join(details)}</sup>")
    return "<br>".join(lines)


def _plotly_chart(fig, **kwargs) -> None:
    _apply_friendly_hover_labels(fig)
    _PLOTLY_CHART(fig, **kwargs)


def _apply_friendly_hover_labels(fig) -> None:
    for trace in getattr(fig, "data", []):
        template = getattr(trace, "hovertemplate", None)
        if not template:
            continue
        for field, label in HOVER_LABELS.items():
            template = template.replace(f"{field}=", f"{label}: ")
        trace.hovertemplate = template
    fig.update_layout(hoverlabel={"align": "left"})


def _missing_country_storage_rows(country_storage: pd.DataFrame) -> list[str]:
    if country_storage.empty or "country" not in country_storage.columns:
        return []
    actual = set(country_storage["country"].dropna().astype(str).str.upper().unique())
    return [f"{name} ({code})" for code, name in EXPECTED_STORAGE_COUNTRIES.items() if code not in actual]


def _stale_source_rows(quality: pd.DataFrame, source_files: list[str] | None = None) -> pd.DataFrame:
    if quality.empty or not {"source_file", "latest_age_days"}.issubset(quality.columns):
        return pd.DataFrame()
    frame = quality.copy()
    frame["latest_age_days"] = pd.to_numeric(frame["latest_age_days"], errors="coerce")
    if source_files:
        frame = frame.loc[frame["source_file"].astype(str).isin(source_files)]
    thresholds = frame["source_file"].astype(str).map(FRESHNESS_THRESHOLDS_DAYS).fillna(30)
    stale = frame.loc[frame["latest_age_days"].notna() & (frame["latest_age_days"] > thresholds)].copy()
    stale["freshness_threshold_days"] = thresholds.loc[stale.index]
    return stale.sort_values("latest_age_days", ascending=False)


PAGE_SOURCE_FILES = {
    "Global Storage": ["agsi_storage_daily.csv", "alsi_lng_daily.csv", "agsi_storage_country_daily.csv", "us_storage_weekly.csv"],
    "EU Storage": ["agsi_storage_daily.csv", "agsi_storage_country_daily.csv", "country_storage_ytd_targets.csv", "eu_gas_balance_daily.csv", "alsi_lng_daily.csv"],
    "Regional Gas Balance": ["regional_gas_balance_monthly.csv", "eu_gas_balance_daily.csv"],
    "EU Forward Balance": ["eu_operational_storage_forecast_daily.csv", "eu_weather_forecast_daily.csv", "eu_pipeline_flow_daily.csv", "alsi_lng_daily.csv"],
    "EU Refill Pace": ["eu_refill_pace_daily.csv", "agsi_storage_daily.csv"],
    "Price Context": ["gas_price_context_daily.csv", "global_gas_prices.csv", "eia_natural_gas_prices_weekly.csv"],
    "Storage-to-Price Risk": ["agsi_storage_analytics.csv", "eu_refill_pace_daily.csv", "gas_price_context_daily.csv", "country_storage_ytd_targets.csv"],
    "Trading Signal Monitor": ["agsi_storage_analytics.csv", "storage_outlook_daily.csv", "country_storage_ytd_targets.csv"],
    "US Production and Storage": ["us_storage_weekly.csv", "us_production_projection_monthly.csv"],
    "China Gas": ["china_gas_flows_monthly.csv", "china_gas_infrastructure_summary.csv"],
    "Global LNG Terminals": ["global_lng_terminal_country_summary.csv"],
    "Data Quality & Sources": ["data_quality_report.csv", "refresh_runs.csv", "refresh_node_runs.csv"],
}


def _render_data_reliability_banner(quality: pd.DataFrame, page: str) -> None:
    stale = _stale_source_rows(quality, PAGE_SOURCE_FILES.get(page))
    if stale.empty:
        return
    top = stale.head(3)
    details = "; ".join(
        f"{row.source_file}: {_format_number(row.latest_age_days, ' days')} old"
        for row in top.itertuples(index=False)
    )
    st.warning(
        "Data reliability flag: one or more sources for this page are stale versus their expected refresh cadence. "
        f"{details}. Treat trading signals with reduced confidence until refreshed."
    )

PAGE_GROUPS = [
    {
        "name": "Market Monitor",
        "pages": ["Global Storage", "Storage-to-Price Risk", "Trading Signal Monitor", "Price Context"],
    },
    {
        "name": "Regional Fundamentals",
        "pages": ["Regional Gas Balance", "EU Forward Balance", "EU Storage", "EU Refill Pace", "US Production and Storage", "China Gas"],
    },
    {
        "name": "Infrastructure & Data",
        "pages": ["Global LNG Terminals", "Data Quality & Sources"],
    },
]

REFRESH_TARGET_BY_PAGE = {
    "Global Storage": "global_storage",
    "Storage-to-Price Risk": "storage_to_price_risk",
    "Trading Signal Monitor": "trading_signal_monitor",
    "Price Context": "price_context",
    "Regional Gas Balance": "regional_balance",
    "EU Forward Balance": "eu_forward_balance",
    "EU Storage": "eu_storage",
    "EU Refill Pace": "eu_refill_pace",
    "US Production and Storage": "us_storage_production",
    "China Gas": "china_gas",
    "Global LNG Terminals": "global_lng_terminals",
    "Data Quality & Sources": "data_quality",
}


st.set_page_config(
    page_title="Global Natural Gas Storage Monitor",
    page_icon="",
    layout="wide",
)


def main() -> None:
    _load_secrets_into_environment()

    st.title("Global Natural Gas Storage Monitor")
    st.caption("Global gas storage, EU storage balance, and US production/storage tracking.")

    storage = _read_csv(RAW_DIR / "agsi_storage_daily.csv", date_columns=["gas_day_start"])
    country_storage = _read_csv(RAW_DIR / "agsi_storage_country_daily.csv", date_columns=["gas_day_start"])
    lng = _read_csv(RAW_DIR / "alsi_lng_daily.csv", date_columns=["gas_day_start"])
    unavailability = _read_csv(RAW_DIR / "agsi_unavailability.csv", date_columns=["start", "end", "published"])
    consolidated = _read_csv(PROCESSED_DIR / "consolidated_gas_database.csv", date_columns=["period"])
    analytics = _read_csv(PROCESSED_DIR / "agsi_storage_analytics.csv", date_columns=["gas_day_start"])
    balance = _read_csv(PROCESSED_DIR / "eu_gas_balance_daily.csv", date_columns=["period"])
    demand = _read_csv(PROCESSED_DIR / "eu_demand_features_daily.csv", date_columns=["period"])
    quality = _read_csv(PROCESSED_DIR / "data_quality_report.csv")
    outlook = _read_csv(PROCESSED_DIR / "storage_outlook_daily.csv", date_columns=["period", "latest_actual_period"])
    country_targets = _read_csv(PROCESSED_DIR / "country_storage_ytd_targets.csv", date_columns=["period", "target_date"])
    us_storage = _read_csv(PROCESSED_DIR / "us_storage_weekly.csv", date_columns=["period"])
    us_production = _read_csv(PROCESSED_DIR / "us_production_projection_monthly.csv", date_columns=["period"])
    global_lng_terminals = _read_csv(PROCESSED_DIR / "global_lng_terminal_country_summary.csv")
    china_gas = _read_csv(PROCESSED_DIR / "china_gas_infrastructure_summary.csv")
    china_flows = _read_csv(PROCESSED_DIR / "china_gas_flows_monthly.csv", date_columns=["period"])
    china_hubs = _read_csv(PROCESSED_DIR / "china_gas_hub_summary.csv")
    regional_balance = _read_csv(PROCESSED_DIR / "regional_gas_balance_monthly.csv", date_columns=["period"])
    operational_forecast = _read_csv(
        PROCESSED_DIR / "eu_operational_storage_forecast_daily.csv",
        date_columns=["period", "latest_actual_period"],
    )
    refill_pace = _read_csv(PROCESSED_DIR / "eu_refill_pace_daily.csv", date_columns=["period"])
    price_context = _read_csv(PROCESSED_DIR / "gas_price_context_daily.csv", date_columns=["period"])
    page = _render_page_navigation()

    with st.sidebar:
        st.header("Controls")
        st.write("Data refreshes use Streamlit secrets, not hard-coded keys.")
        lookback_days = st.slider("Refresh lookback days", 7, 365, 45)
        st.divider()
        _refresh_controls(lookback_days, page)
        st.divider()
        st.caption("Deploy main file path:")
        st.code("quant_analysis/europe_gas_pipeline/app.py", language="text")

    if storage.empty and lng.empty and consolidated.empty and operational_forecast.empty:
        st.warning("No local data files found yet. Add API secrets and use the sidebar refresh buttons.")
        return

    _render_page_kpis(
        page,
        storage,
        lng,
        analytics,
        outlook,
        quality,
        country_targets,
        us_storage,
        us_production,
        regional_balance,
        operational_forecast,
        refill_pace,
        price_context,
        global_lng_terminals,
        china_gas,
        china_flows,
    )
    _render_page_status_bar(page, quality, analytics, refill_pace, price_context)

    if page == "Global Storage":
        _render_trading_signal_monitor(analytics, outlook, country_targets, quality)
        _render_overview(storage, lng, analytics)
        _render_global_storage(storage, country_storage, us_storage)
        with st.expander("Data QA"):
            _render_data_quality(quality)
    elif page == "Storage-to-Price Risk":
        _render_storage_price_risk(analytics, refill_pace, country_targets, price_context)
    elif page == "EU Storage":
        eu_tabs = st.tabs(["Aggregate", "Country Targets", "Balance", "LNG & Operations", "Data"])
        with eu_tabs[0]:
            _render_storage(storage, analytics)
            _render_storage_outlook(outlook)
        with eu_tabs[1]:
            _render_country_storage(country_storage)
            _render_country_storage_targets(country_targets)
        with eu_tabs[2]:
            _render_balance(balance)
            _render_demand(demand)
        with eu_tabs[3]:
            _render_lng(lng)
            _render_unavailability(unavailability)
        with eu_tabs[4]:
            _render_data_tables(
                storage,
                country_storage,
                lng,
                unavailability,
                consolidated,
                analytics,
                balance,
                demand,
                quality,
                outlook,
                country_targets,
                us_storage,
                us_production,
                global_lng_terminals,
                china_gas,
                china_flows,
                china_hubs,
                regional_balance,
                refill_pace,
                price_context,
            )
    elif page == "Regional Gas Balance":
        _render_regional_balance(regional_balance)
    elif page == "EU Forward Balance":
        _render_eu_forward_balance(operational_forecast)
    elif page == "US Production and Storage":
        _render_us_production(us_production)
        _render_us_storage(us_storage)
        with st.expander("EIA source series"):
            _render_eia(consolidated)
    elif page == "EU Refill Pace":
        _render_refill_pace(refill_pace)
    elif page == "Price Context":
        _render_price_context(price_context)
    elif page == "Global LNG Terminals":
        _render_global_lng_terminals(global_lng_terminals)
    elif page == "China Gas":
        _render_china_gas(china_gas, china_flows, china_hubs)
    elif page == "Trading Signal Monitor":
        _render_trading_signal_monitor(analytics, outlook, country_targets, quality)
    elif page == "Data Quality & Sources":
        _render_data_quality(quality)
        _render_data_tables(
            storage,
            country_storage,
            lng,
            unavailability,
            consolidated,
            analytics,
            balance,
            demand,
            quality,
            outlook,
            country_targets,
            us_storage,
            us_production,
            global_lng_terminals,
            china_gas,
            china_flows,
            china_hubs,
            regional_balance,
            refill_pace,
            price_context,
        )


def _load_secrets_into_environment() -> None:
    try:
        secrets = dict(st.secrets)
    except Exception:
        secrets = {}
    for key in ("GIE_API_KEY", "EIA_API_KEY"):
        if key in secrets and key not in os.environ:
            os.environ[key] = str(secrets[key])


def _render_page_navigation() -> str:
    group_names = [group["name"] for group in PAGE_GROUPS]
    selected_group = _single_select("Objective", group_names, key="page_group", default=group_names[0])
    group = next(item for item in PAGE_GROUPS if item["name"] == selected_group)
    default_page = group["pages"][0]
    return _single_select("Page", group["pages"], key=f"page_choice_{selected_group}", default=default_page)


def _single_select(label: str, options: list[str], key: str, default: str) -> str:
    if hasattr(st, "pills"):
        selected = st.pills(label, options, default=default, key=key)
        return selected or default
    return st.radio(
        label,
        options,
        index=options.index(default) if default in options else 0,
        horizontal=True,
        key=key,
    )


@st.cache_data(show_spinner=False)
def _read_csv(path: Path, date_columns: list[str] | None = None) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    try:
        frame = pd.read_csv(path)
    except Exception as exc:
        st.warning(f"Could not load {path.name}: {exc}")
        return pd.DataFrame()
    for column in date_columns or []:
        if column in frame.columns:
            frame[column] = pd.to_datetime(frame[column], errors="coerce")
    return frame


def _render_page_kpis(
    page: str,
    storage: pd.DataFrame,
    lng: pd.DataFrame,
    analytics: pd.DataFrame,
    outlook: pd.DataFrame,
    quality: pd.DataFrame,
    country_targets: pd.DataFrame,
    us_storage: pd.DataFrame,
    us_production: pd.DataFrame,
    regional_balance: pd.DataFrame,
    operational_forecast: pd.DataFrame,
    refill_pace: pd.DataFrame,
    price_context: pd.DataFrame,
    global_lng_terminals: pd.DataFrame,
    china_gas: pd.DataFrame,
    china_flows: pd.DataFrame,
) -> None:
    latest_storage = _latest_row(storage, "gas_day_start")
    latest_lng = _latest_row(lng, "gas_day_start")
    latest_analytics = _latest_signal_row(analytics, "EU")
    latest_outlook = _latest_row(outlook, "period")
    refill_latest = _latest_row(refill_pace, "period")
    cards: list[tuple[str, str, str | None]] = []

    if page in {"Global Storage", "Trading Signal Monitor"}:
        cards = [
            ("EU Storage", _format_number(latest_storage.get("gas_in_storage_twh"), " TWh"), _format_number(latest_storage.get("full_pct"), "% full")),
            ("5Y Deviation", _format_number(latest_analytics.get("gas_in_storage_vs_seasonal_twh"), " TWh"), _format_number(latest_analytics.get("storage_percentile_rank"), " pctile")),
            ("90% Target Gap", _format_number(latest_outlook.get("target_90pct_gap_twh"), " TWh"), str(latest_outlook.get("latest_actual_period", ""))[:10]),
            ("Net Injection", _format_number(latest_analytics.get("net_injection_twh_d"), " TWh/d"), _format_number(latest_analytics.get("trailing_7d_net_injection_twh_d"), " TWh/d 7D")),
            ("EU LNG Inventory", _format_number(latest_lng.get("inventory_gwh"), " GWh"), _data_freshness_label(quality)),
        ]
    elif page == "Storage-to-Price Risk":
        country_risk = _country_target_risk(country_targets)
        cards = [
            ("Storage Signal", str(latest_analytics.get("storage_signal", "n/a")), str(latest_analytics.get("market_bias", ""))),
            ("Refill Pace", str(refill_latest.get("target_90_status", "n/a")), _format_number(refill_latest.get("required_90_twh_d"), " TWh/d required")),
            ("Country Risk", country_risk["status"], country_risk["bias"]),
            ("JKM-TTF", _format_number(_latest_price_signal_value(price_context, "JKM vs TTF front-month"), " $/MMBtu"), "Asia pull over Europe"),
            ("TTF-HH", _format_number(_latest_price_signal_value(price_context, "TTF-HH front-month spread"), " $/MMBtu"), "LNG arb proxy"),
        ]
    elif page == "Price Context":
        cards = [
            ("TTF Front", _format_number(_latest_price_signal_value(price_context, "TTF front-month"), " $/MMBtu"), _latest_price_signal_date(price_context, "TTF front-month")),
            ("JKM Front", _format_number(_latest_price_signal_value(price_context, "JKM front-month"), " $/MMBtu"), _latest_price_signal_date(price_context, "JKM front-month")),
            ("Henry Hub", _format_number(_latest_price_signal_value(price_context, "Henry Hub spot"), " $/MMBtu"), _latest_price_signal_date(price_context, "Henry Hub spot")),
            ("JKM-TTF", _format_number(_latest_price_signal_value(price_context, "JKM vs TTF front-month"), " $/MMBtu"), "positive favors Asia cargo pull"),
            ("TTF-HH", _format_number(_latest_price_signal_value(price_context, "TTF-HH front-month spread"), " $/MMBtu"), "before freight/fuel"),
        ]
    elif page == "Regional Gas Balance":
        eu = _latest_region_balance(regional_balance, "EU")
        cards = [
            ("EU Supply", _format_number(eu.get("observed_supply_twh_d"), " TWh/d"), _balance_period(eu)),
            ("EU Disposition", _format_number(eu.get("observed_disposition_twh_d"), " TWh/d"), "demand + exports + injection"),
            ("Storage Injection", _format_number(eu.get("net_storage_injection_twh_d"), " TWh/d"), "market sink"),
            ("Residual", _format_number(eu.get("balance_residual_twh_d"), " TWh/d"), str(eu.get("coverage_status", ""))),
            ("LNG Sendout", _format_number(eu.get("lng_sendout_twh_d"), " TWh/d"), "EU balance support"),
        ]
    elif page == "EU Forward Balance":
        first_forecast = _first_forecast_row(operational_forecast)
        cards = [
            ("Latest Storage", _format_number(first_forecast.get("latest_storage_twh"), " TWh"), str(first_forecast.get("latest_actual_period", ""))[:10]),
            ("Baseline Injection", _format_number(first_forecast.get("baseline_net_injection_twh_d"), " TWh/d"), "forecast case"),
            ("Gap to 90%", _format_number(first_forecast.get("baseline_gap_to_90_twh"), " TWh"), "baseline path"),
            ("Weather Adj.", _format_number(first_forecast.get("weather_adjustment_twh_d"), " TWh/d"), str(first_forecast.get("weather_basis", ""))[:28]),
            ("Coverage", str(first_forecast.get("input_coverage_status", "n/a")), "input confidence"),
        ]
    elif page == "EU Storage":
        country_risk = _country_target_risk(country_targets)
        balance_latest = _latest_row(regional_balance.loc[regional_balance["region"].eq("EU")] if "region" in regional_balance.columns else regional_balance, "period")
        cards = [
            ("EU Storage", _format_number(latest_storage.get("gas_in_storage_twh"), " TWh"), _format_number(latest_storage.get("full_pct"), "% full")),
            ("Net Injection", _format_number(latest_analytics.get("net_injection_twh_d"), " TWh/d"), _format_number(latest_analytics.get("trailing_7d_net_injection_twh_d"), " TWh/d 7D")),
            ("5Y Deviation", _format_number(latest_analytics.get("gas_in_storage_vs_seasonal_twh"), " TWh"), _format_number(latest_analytics.get("storage_percentile_rank"), " pctile")),
            ("Country Risk", country_risk["status"], country_risk["bias"]),
            ("LNG Sendout", _format_number(balance_latest.get("lng_sendout_twh_d"), " TWh/d"), "balance input"),
        ]
    elif page == "EU Refill Pace":
        cards = [
            ("7D Injection", _format_number(refill_latest.get("net_injection_7d_twh_d"), " TWh/d"), "current pace"),
            ("30D Injection", _format_number(refill_latest.get("net_injection_30d_twh_d"), " TWh/d"), "trend pace"),
            ("Normal Pace", _format_number(refill_latest.get("normal_net_injection_twh_d"), " TWh/d"), "seasonal norm"),
            ("Required to 90%", _format_number(refill_latest.get("required_90_twh_d"), " TWh/d"), str(refill_latest.get("target_90_status", ""))),
            ("Days to Nov 1", _format_number(refill_latest.get("days_to_nov1"), " days"), _format_number(refill_latest.get("target_90_gap_twh"), " TWh gap")),
        ]
    elif page == "US Production and Storage":
        us_total = _latest_us_storage_total(us_storage)
        us_prod = _latest_us_production(us_production, scenario="actual")
        us_proj = _latest_us_production(us_production, scenario="baseline")
        cards = [
            ("Lower 48 Storage", _format_number(us_total.get("working_gas_twh"), " TWh"), _balance_period(us_total)),
            ("Working Gas", _format_number(us_total.get("working_gas_bcf"), " Bcf"), str(us_total.get("region", ""))),
            ("Dry Production", _format_number(us_prod.get("production_twh_d"), " TWh/d"), _balance_period(us_prod)),
            ("Baseline Projection", _format_number(us_proj.get("production_twh_d"), " TWh/d"), _balance_period(us_proj)),
            ("Data Freshness", _data_freshness_label(quality), "EIA cadence"),
        ]
    elif page == "China Gas":
        total_imports_period, total_imports = _latest_flow_value(china_flows, "Total imports") if not china_flows.empty else (None, 0.0)
        lng_period, lng_imports = _latest_flow_value(china_flows, "LNG imports") if not china_flows.empty else (None, 0.0)
        pipeline_period, pipeline_imports = _latest_flow_value(china_flows, "Pipeline imports") if not china_flows.empty else (None, 0.0)
        cards = [
            ("Total Imports", _format_number(total_imports, " bcm/mo"), _date_label(total_imports_period)),
            ("LNG Imports", _format_number(lng_imports, " bcm/mo"), _date_label(lng_period)),
            ("Pipeline Imports", _format_number(pipeline_imports, " bcm/mo"), _date_label(pipeline_period)),
            ("Storage Capacity", _format_number(_china_metric_value(china_gas, "Storage", "Working gas capacity", "Reference", "bcm"), " bcm"), "public benchmark"),
            ("Regas Capacity", _format_number(_china_metric_value(china_gas, "LNG", "Regasification capacity", "Operating", "mtpa"), " mtpa"), "operating"),
        ]
    elif page == "Global LNG Terminals":
        import_rows = global_lng_terminals.loc[global_lng_terminals["flow_type"].eq("import")] if "flow_type" in global_lng_terminals.columns else pd.DataFrame()
        export_rows = global_lng_terminals.loc[global_lng_terminals["flow_type"].eq("export")] if "flow_type" in global_lng_terminals.columns else pd.DataFrame()
        cards = [
            ("Regas Existing", _format_number(import_rows.get("existing_capacity_mtpa", pd.Series(dtype=float)).sum(), " mtpa"), "import capacity"),
            ("Liquefaction Existing", _format_number(export_rows.get("existing_capacity_mtpa", pd.Series(dtype=float)).sum(), " mtpa"), "export capacity"),
            ("Regas Future", _format_number(import_rows.get("future_capacity_mtpa", pd.Series(dtype=float)).sum(), " mtpa"), "construction + proposed"),
            ("Liquefaction Future", _format_number(export_rows.get("future_capacity_mtpa", pd.Series(dtype=float)).sum(), " mtpa"), "construction + proposed"),
            ("Countries", _format_number(global_lng_terminals.get("country", pd.Series(dtype=object)).nunique()), "GEM summary"),
        ]
    elif page == "Data Quality & Sources":
        stale = _stale_source_rows(quality)
        refresh_runs = _read_csv(PROCESSED_DIR / "refresh_runs.csv")
        latest_refresh = _latest_row(refresh_runs, "started_at_utc") if not refresh_runs.empty else pd.Series(dtype=object)
        cards = [
            ("Source Files", _format_number(len(quality)), "profiled"),
            ("Stale Files", _format_number(len(stale)), "above threshold"),
            ("Latest Run", str(latest_refresh.get("status", "n/a")), str(latest_refresh.get("target", ""))[:24]),
            ("Run Duration", _format_number(latest_refresh.get("duration_seconds"), " sec"), str(latest_refresh.get("started_at_utc", ""))[:10]),
        ]

    if cards:
        _render_metric_cards(cards)


def _render_metric_cards(cards: list[tuple[str, str, str | None]]) -> None:
    columns = st.columns(min(len(cards), 5))
    for index, (label, value, delta) in enumerate(cards):
        columns[index % len(columns)].metric(label, value, delta)


def _render_page_status_bar(
    page: str,
    quality: pd.DataFrame,
    analytics: pd.DataFrame,
    refill_pace: pd.DataFrame,
    price_context: pd.DataFrame,
) -> None:
    stale = _stale_source_rows(quality, PAGE_SOURCE_FILES.get(page))
    freshness = "Fresh" if stale.empty else f"Stale: {len(stale)} source{'s' if len(stale) != 1 else ''}"
    confidence = _page_confidence_label(quality, stale)
    regime = _page_market_regime(page, analytics, refill_pace, price_context)
    refresh_runs = _read_csv(PROCESSED_DIR / "refresh_runs.csv")
    latest_refresh = _latest_row(refresh_runs, "started_at_utc") if not refresh_runs.empty else pd.Series(dtype=object)
    last_refresh = str(latest_refresh.get("started_at_utc", ""))[:16].replace("T", " ") or "n/a"
    target = str(latest_refresh.get("target", ""))

    cols = st.columns(4)
    cols[0].caption(f"Data freshness: **{freshness}**")
    cols[1].caption(f"Market regime: **{regime}**")
    cols[2].caption(f"Confidence: **{confidence}**")
    cols[3].caption(f"Last refresh: **{last_refresh}** {target[:22]}")


def _render_overview(storage: pd.DataFrame, lng: pd.DataFrame, analytics: pd.DataFrame) -> None:
    left, right = st.columns(2)
    with left:
        st.subheader("Storage Fill")
        if not analytics.empty and {"gas_day_start", "full_pct", "full_seasonal_avg_pct"}.issubset(analytics.columns):
            chart = analytics.copy()
            chart = chart.loc[chart["scope"].astype(str).str.upper().eq("EU")] if "scope" in chart.columns else chart
            chart = chart.dropna(subset=["gas_day_start"]).sort_values("gas_day_start").tail(365)
            for column in ["full_pct", "full_seasonal_avg_pct"]:
                chart[column] = pd.to_numeric(chart[column], errors="coerce")
            fig = go.Figure()
            fig.add_trace(
                go.Scatter(
                    x=chart["gas_day_start"],
                    y=chart["full_seasonal_avg_pct"],
                    mode="lines",
                    name="5Y seasonal average",
                    line={"color": "rgba(150, 156, 166, 0.85)", "dash": "dash"},
                    hovertemplate="Gas day=%{x|%Y-%m-%d}<br>5Y seasonal average=%{y:.1f}%<extra></extra>",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=chart["gas_day_start"],
                    y=chart["full_pct"],
                    mode="lines",
                    name="Actual fullness",
                    line={"color": "#5b9bd5", "width": 2.5},
                    hovertemplate="Gas day=%{x|%Y-%m-%d}<br>Actual fullness=%{y:.1f}%<extra></extra>",
                )
            )
            fig.add_hline(y=90, line_dash="dot", line_color="rgba(214, 106, 95, 0.85)", annotation_text="90% target")
            fig.update_layout(
                title=_chart_title(
                    "Is EU storage comfortably filled versus seasonal normal?",
                    "Trading read: low fullness or lagging injections keep TTF winter risk supported",
                    "Unit: % full; source: AGSI + derived 5Y normal",
                ),
                xaxis={"title": "Gas day"},
                yaxis={"title": "Storage fullness (%)"},
                legend={"title": None},
                height=390,
            )
            _plotly_chart(fig, width="stretch")
        elif not storage.empty:
            fig = px.line(
                storage.sort_values("gas_day_start"),
                x="gas_day_start",
                y="full_pct",
                color="scope",
                labels={"gas_day_start": "Gas day", "full_pct": "Storage fullness (%)"},
                title=_chart_title(
                    "How far is storage from winter readiness levels?",
                    "Trading read: distance from 90% frames refill risk",
                    "Unit: % full; source: AGSI",
                ),
            )
            fig.add_hline(y=90, line_dash="dot", line_color="rgba(214, 106, 95, 0.85)", annotation_text="90% target")
            _plotly_chart(fig, width="stretch")
        else:
            st.info("No AGSI storage file found.")
    with right:
        st.subheader("LNG Inventory")
        if not lng.empty:
            fig = px.line(
                lng.sort_values("gas_day_start"),
                x="gas_day_start",
                y="inventory_gwh",
                color="scope",
                labels={"gas_day_start": "Gas day", "inventory_gwh": "Inventory (GWh)"},
                title=_chart_title(
                    "Is LNG stock support available to sustain sendout or injections?",
                    "Trading read: low inventory can constrain short-term regas flexibility",
                    "Unit: GWh; source: ALSI",
                ),
            )
            _plotly_chart(fig, width="stretch")
        else:
            st.info("No ALSI LNG file found.")

    if not analytics.empty and "gas_in_storage_yoy_delta_twh" in analytics.columns:
        st.subheader("Storage Year-on-Year Delta")
        chart = analytics.copy()
        chart["gas_in_storage_yoy_delta_twh"] = pd.to_numeric(chart["gas_in_storage_yoy_delta_twh"], errors="coerce")
        chart = chart.dropna(subset=["gas_day_start", "gas_in_storage_yoy_delta_twh"]).sort_values("gas_day_start")
        if chart.empty:
            st.info("No year-on-year storage delta rows are available yet.")
        else:
            fig = go.Figure()
            for scope in sorted(chart["scope"].dropna().astype(str).unique()):
                scope_frame = chart.loc[chart["scope"].astype(str).eq(scope)]
                fig.add_trace(
                    go.Scatter(
                        x=scope_frame["gas_day_start"],
                        y=scope_frame["gas_in_storage_yoy_delta_twh"],
                        mode="lines",
                        name=scope,
                        line={"width": 2.4},
                        hovertemplate=(
                            "scope=%{fullData.name}<br>"
                            "Gas day=%{x|%Y-%m-%d}<br>"
                            "YoY delta=%{y:.1f} TWh<extra></extra>"
                        ),
                    )
                )
            fig.add_hline(y=0, line_color="rgba(180, 180, 180, 0.45)", line_width=1)
            fig.update_layout(
                title=_chart_title(
                    "Is the system tighter or looser than last year?",
                    "Trading read: YoY delta is a quick tightness screen before checking 5Y seasonal bands",
                    "Unit: TWh delta; source: AGSI-derived",
                ),
                xaxis={"title": "Gas day"},
                yaxis={"title": "YoY delta (TWh)"},
                legend={"title": "Scope"},
            )
            _plotly_chart(fig, width="stretch")


def _render_storage(storage: pd.DataFrame, analytics: pd.DataFrame) -> None:
    st.subheader("AGSI Storage")
    if storage.empty:
        st.info("No AGSI storage data available.")
        return

    filtered = _filter_by_scope_and_date(storage, "gas_day_start", "storage")
    chart_cols = [column for column in ["gas_in_storage_twh", "full_pct", "injection_gwh_d", "withdrawal_gwh_d"] if column in filtered.columns]
    y_axis = st.selectbox("Storage metric", chart_cols, index=0, format_func=_metric_label)
    fig = px.line(
        filtered.sort_values("gas_day_start"),
        x="gas_day_start",
        y=y_axis,
        color="scope",
        hover_data=["name", "status"] if "status" in filtered.columns else None,
        title=_chart_title(
            "Which AGSI storage metric is driving the selected scope?",
            "Trading read: compare stock, fullness, injections, and withdrawals before judging storage tightness",
            f"Metric: {_metric_label(y_axis)}; source: AGSI",
        ),
    )
    _plotly_chart(fig, width="stretch")
    with st.expander("Source rows", expanded=False):
        st.dataframe(filtered, width="stretch", hide_index=True)

    if not analytics.empty:
        with st.expander("Analytics table", expanded=False):
            st.dataframe(analytics.sort_values("gas_day_start", ascending=False), width="stretch", hide_index=True)


def _render_global_storage(storage: pd.DataFrame, country_storage: pd.DataFrame, us_storage: pd.DataFrame) -> None:
    st.subheader("Global Gas Storage")
    summaries = []
    latest_eu = _latest_row(storage, "gas_day_start")
    if not latest_eu.empty:
        summaries.append(
            {
                "market": "EU",
                "period": latest_eu.get("gas_day_start"),
                "region": "EU aggregate",
                "storage_twh": pd.to_numeric(pd.Series([latest_eu.get("gas_in_storage_twh")]), errors="coerce").iloc[0],
                "full_pct": pd.to_numeric(pd.Series([latest_eu.get("full_pct")]), errors="coerce").iloc[0],
            }
        )
    if not us_storage.empty:
        lower48 = us_storage.loc[
            us_storage["region_code"].astype(str).eq("R48") & us_storage["storage_type"].astype(str).eq("total")
        ]
        latest_us = _latest_row(lower48, "period")
        if not latest_us.empty:
            summaries.append(
                {
                    "market": "US",
                    "period": latest_us.get("period"),
                    "region": "Lower 48",
                    "storage_twh": pd.to_numeric(pd.Series([latest_us.get("working_gas_twh")]), errors="coerce").iloc[0],
                    "full_pct": None,
                }
            )
    summary = pd.DataFrame(summaries)
    if summary.empty:
        st.info("No EU or US storage summary data found.")
        return

    cols = st.columns(len(summary))
    for index, row in summary.reset_index(drop=True).iterrows():
        cols[index].metric(
            f"{row['market']} {row['region']}",
            _format_number(row.get("storage_twh"), " TWh"),
            _format_number(row.get("full_pct"), "%") if pd.notna(row.get("full_pct")) else str(row.get("period", ""))[:10],
        )

    chart_frames = []
    if not storage.empty:
        eu = storage[["gas_day_start", "gas_in_storage_twh"]].copy()
        eu = eu.rename(columns={"gas_day_start": "period", "gas_in_storage_twh": "storage_twh"})
        eu["market"] = "EU"
        chart_frames.append(eu)
    if not us_storage.empty:
        us = us_storage.loc[
            us_storage["region_code"].astype(str).eq("R48") & us_storage["storage_type"].astype(str).eq("total"),
            ["period", "working_gas_twh"],
        ].copy()
        us = us.rename(columns={"working_gas_twh": "storage_twh"})
        us["market"] = "US Lower 48"
        chart_frames.append(us)
    if chart_frames:
        combined = pd.concat(chart_frames, ignore_index=True)
        fig = px.line(
            combined.sort_values("period"),
            x="period",
            y="storage_twh",
            color="market",
            labels={"period": "Date", "storage_twh": "Working gas (TWh)", "market": "Market"},
            title=_chart_title(
                "How do EU and US working gas inventories compare?",
                "Trading read: cross-regional storage divergence can shape LNG pull and Henry Hub/TTF risk",
                "Unit: TWh; source: AGSI + EIA",
            ),
        )
        _plotly_chart(fig, width="stretch")

    if not country_storage.empty:
        latest_countries = (
            country_storage.dropna(subset=["gas_day_start"])
            .sort_values("gas_day_start")
            .groupby("country", as_index=False)
            .tail(1)
            .sort_values("gas_in_storage_twh", ascending=False)
        )
        latest_countries["display_country"] = latest_countries["name"].fillna(latest_countries["country"])
        st.subheader("Latest EU Country Storage")
        fig = px.bar(
            latest_countries,
            x="display_country",
            y="full_pct",
            custom_data=["display_country", "country", "full_pct", "gas_in_storage_twh"],
            labels={"display_country": "Country", "full_pct": "Storage full (%)"},
            title=_chart_title(
                "Which EU countries are furthest from the 90% fullness target?",
                "Trading read: low-fullness countries can drive regional refill pressure and policy risk",
                "Unit: % full; source: AGSI country storage",
            ),
        )
        fig.update_traces(
            hovertemplate=(
                "<b>%{customdata[0]}</b><br>"
                "Country code: %{customdata[1]}<br>"
                "Storage fullness: %{customdata[2]:.1f}%<br>"
                "Storage inventory: %{customdata[3]:.1f} TWh<extra></extra>"
            )
        )
        fig.add_hline(y=90, line_dash="dash", line_color="red")
        fig.update_layout(xaxis={"tickangle": -30})
        _plotly_chart(fig, width="stretch")
        missing_countries = _missing_country_storage_rows(country_storage)
        if missing_countries:
            st.caption(
                "Coverage note: the current AGSI country extract has no storage rows for "
                f"{', '.join(missing_countries)}. Missing countries are not plotted until GIE returns country or facility rows."
            )


def _render_country_storage(country_storage: pd.DataFrame) -> None:
    st.subheader("Country Storage")
    if country_storage.empty:
        st.info("No country-level AGSI storage file found. Use Import country storage in the sidebar.")
        return

    filtered = country_storage.copy()
    if "country" in filtered.columns:
        latest_by_country = (
            filtered.dropna(subset=["gas_day_start"])
            .sort_values("gas_day_start")
            .groupby("country", as_index=False)
            .tail(1)
            .sort_values("gas_in_storage_twh", ascending=False)
        )
        cols = st.columns(3)
        cols[0].metric("Countries", f"{latest_by_country['country'].nunique():,}")
        cols[1].metric("Latest Total Storage", _format_number(latest_by_country["gas_in_storage_twh"].sum(), " TWh"))
        cols[2].metric("Latest Avg Full", _format_number(latest_by_country["full_pct"].mean(), "%"))

        countries = sorted(filtered["country"].dropna().astype(str).unique())
        selected = st.multiselect("Countries", countries, default=countries[: min(8, len(countries))], key="country_storage_countries")
        if selected:
            filtered = filtered.loc[filtered["country"].astype(str).isin(selected)]
        missing_countries = _missing_country_storage_rows(country_storage)
        if missing_countries:
            st.caption(
                "Coverage note: no country-level AGSI rows are currently loaded for "
                f"{', '.join(missing_countries)}."
            )

    chart_cols = [column for column in ["gas_in_storage_twh", "full_pct", "injection_gwh_d", "withdrawal_gwh_d"] if column in filtered.columns]
    y_axis = st.selectbox("Country metric", chart_cols, index=0, key="country_storage_metric", format_func=_metric_label)
    fig = px.line(
        filtered.sort_values("gas_day_start"),
        x="gas_day_start",
        y=y_axis,
        color="country" if "country" in filtered.columns else "name",
        hover_data=["name", "status"] if "status" in filtered.columns else None,
        title=_chart_title(
            "How are country-level storage positions evolving?",
            "Trading read: country divergence highlights local refill stress behind the EU aggregate",
            f"Metric: {_metric_label(y_axis)}; source: AGSI country storage",
        ),
    )
    _plotly_chart(fig, width="stretch")
    with st.expander("Source rows", expanded=False):
        st.dataframe(filtered.sort_values("gas_day_start", ascending=False), width="stretch", hide_index=True)


def _render_country_storage_targets(country_targets: pd.DataFrame) -> None:
    st.subheader("Country Storage Targets")
    if country_targets.empty:
        st.info("No country target file found. Use Rebuild country targets in the sidebar.")
        return

    frame = country_targets.copy()
    countries = sorted(frame["country"].dropna().astype(str).unique()) if "country" in frame.columns else []
    selected_country = st.selectbox("Country", countries, index=countries.index("DE") if "DE" in countries else 0)
    country = frame.loc[frame["country"].astype(str).eq(selected_country)].copy()

    years = sorted(country["year"].dropna().astype(int).unique(), reverse=True)
    selected_years = st.multiselect("Years", years, default=years[: min(5, len(years))], key="country_target_years")
    if selected_years:
        country = country.loc[country["year"].astype(int).isin(selected_years)]

    metric = st.radio("Metric", ["full_pct", "target_gap_pct", "gas_in_storage_twh"], horizontal=True, key="country_target_metric", format_func=_metric_label)
    chart = country.sort_values(["year", "month_day"])
    month_day_order = sorted(chart["month_day"].dropna().astype(str).unique())
    tick_values = [day for day in ["01-01", "02-01", "03-01", "04-01", "05-01", "06-01", "07-01", "08-01", "09-01", "10-01", "11-01"] if day in month_day_order]
    tick_labels = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov"][: len(tick_values)]
    fig = px.line(
        chart,
        x="month_day",
        y=metric,
        color="year",
        labels={"month_day": "Calendar day", "full_pct": "Storage full (%)", "target_gap_pct": "Gap to 90% (pp)"},
        title=_chart_title(
            f"Is {selected_country} storage tracking above or below prior years?",
            "Trading read: YTD comparison shows whether current refill path is normal, tight, or unusually comfortable",
            f"Metric: {_metric_label(metric)}; source: AGSI country storage",
        ),
    )
    fig.update_xaxes(
        type="category",
        categoryorder="array",
        categoryarray=month_day_order,
        tickmode="array",
        tickvals=tick_values,
        ticktext=tick_labels,
    )
    if metric == "full_pct":
        fig.add_hline(y=90, line_dash="dash", line_color="red")
    _plotly_chart(fig, width="stretch")

    latest_current = (
        frame.loc[frame["is_current_year"].astype(str).str.lower().eq("true")]
        .dropna(subset=["period"])
        .sort_values("period")
        .groupby("country", as_index=False)
        .tail(1)
    )
    if not latest_current.empty:
        latest_current = latest_current.sort_values("target_gap_pct", ascending=False)
        _render_country_risk_ranking(latest_current)
        st.subheader("Current Gap to 90% by Nov 1")
        st.dataframe(
            latest_current[
                [
                    "country",
                    "name",
                    "period",
                    "full_pct",
                    "target_full_pct",
                    "target_gap_pct",
                    "target_gap_twh",
                    "target_date",
                ]
            ],
            width="stretch",
            hide_index=True,
        )

    with st.expander("Source rows", expanded=False):
        st.dataframe(chart.sort_values("period", ascending=False), width="stretch", hide_index=True)


def _render_country_risk_ranking(latest_current: pd.DataFrame) -> None:
    required_columns = {"target_gap_twh", "required_refill_twh_d", "country_seasonal_signal", "country_refill_status"}
    if latest_current.empty or not required_columns.issubset(latest_current.columns):
        return

    frame = latest_current.copy()
    for column in ["target_gap_twh", "required_refill_twh_d", "country_risk_score", "country_vs_5y_avg_twh", "full_pct"]:
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce").fillna(0)
    st.subheader("Country Storage Risk Ranking")
    st.caption("Ranks latest current-year country observations by target gap, seasonal position, and required refill pace to the Nov 1 90% target.")

    gap = frame.loc[frame["target_gap_twh"] > 0].sort_values("target_gap_twh", ascending=False).head(12)
    below = frame.loc[frame["country_seasonal_signal"].astype(str).eq("below seasonal range")].sort_values("country_vs_5y_avg_twh").head(12)
    pace = frame.loc[frame["required_refill_twh_d"] > 0].sort_values("required_refill_twh_d", ascending=False).head(12)
    fullness_scale = [(0.0, "#d66a5f"), (0.55, "#d9a441"), (1.0, "#7aa974")]

    tab_gap, tab_seasonal, tab_pace = st.tabs(["Largest TWh Gap", "Below Seasonal", "Required Refill Pace"])
    with tab_gap:
        if gap.empty:
            st.info("No positive country target gaps found.")
        else:
            fig = px.bar(
                gap,
                x="target_gap_twh",
                y="country",
                color="full_pct",
                orientation="h",
                custom_data=[
                    "name",
                    "target_gap_twh",
                    "full_pct",
                    "required_refill_twh_d",
                    "country_seasonal_signal",
                    "country_refill_status",
                ],
                labels={
                    "target_gap_twh": "Gap to 90% target (TWh)",
                    "country": "Country",
                    "full_pct": "Current fullness (%)",
                },
                title=_chart_title(
                    "Which countries have the largest TWh gap to the 90% target?",
                    "Trading read: largest absolute gaps carry the most refill-volume risk",
                    "Unit: TWh gap; source: derived AGSI country targets",
                ),
                color_continuous_scale=fullness_scale,
                range_color=[0, 100],
            )
            fig.update_traces(
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>"
                    "Gap to 90% target: %{customdata[1]:.1f} TWh<br>"
                    "Current fullness: %{customdata[2]:.1f}%<br>"
                    "Required refill pace: %{customdata[3]:.2f} TWh/d<br>"
                    "Seasonal position: %{customdata[4]}<br>"
                    "Refill status: %{customdata[5]}<extra></extra>"
                )
            )
            fig.update_layout(yaxis={"categoryorder": "total ascending"}, height=420)
            _plotly_chart(fig, width="stretch")
    with tab_seasonal:
        if below.empty:
            st.info("No latest country observations are below their 5-year seasonal range.")
        else:
            fig = px.bar(
                below,
                x="country_vs_5y_avg_twh",
                y="country",
                color="full_pct",
                orientation="h",
                custom_data=[
                    "name",
                    "country_vs_5y_avg_twh",
                    "full_pct",
                    "country_storage_percentile_rank",
                    "target_gap_twh",
                    "country_refill_status",
                ],
                labels={
                    "country_vs_5y_avg_twh": "Storage vs 5Y average (TWh)",
                    "country": "Country",
                    "full_pct": "Current fullness (%)",
                },
                title=_chart_title(
                    "Which countries are below their seasonal storage range?",
                    "Trading read: below-range countries can tighten regional balancing even if EU aggregate looks acceptable",
                    "Unit: TWh vs 5Y average; source: derived AGSI country history",
                ),
                color_continuous_scale=fullness_scale,
                range_color=[0, 100],
            )
            fig.update_traces(
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>"
                    "Storage vs 5-year average: %{customdata[1]:.1f} TWh<br>"
                    "Current fullness: %{customdata[2]:.1f}%<br>"
                    "Historical percentile: %{customdata[3]:.0f}<br>"
                    "Gap to 90% target: %{customdata[4]:.1f} TWh<br>"
                    "Refill status: %{customdata[5]}<extra></extra>"
                )
            )
            fig.add_vline(x=0, line_color="rgba(120,120,120,0.5)", line_width=1)
            fig.update_layout(yaxis={"categoryorder": "total ascending"}, height=420)
            _plotly_chart(fig, width="stretch")
    with tab_pace:
        if pace.empty:
            st.info("No positive required refill pace found.")
        else:
            fig = px.bar(
                pace,
                x="required_refill_twh_d",
                y="country",
                color="full_pct",
                orientation="h",
                custom_data=[
                    "name",
                    "required_refill_twh_d",
                    "target_gap_twh",
                    "target_gap_pct",
                    "days_to_target",
                    "full_pct",
                    "country_refill_status",
                ],
                labels={
                    "required_refill_twh_d": "Required refill pace (TWh/d)",
                    "country": "Country",
                    "full_pct": "Current fullness (%)",
                },
                title=_chart_title(
                    "Which countries require the fastest refill pace to hit 90% by Nov 1?",
                    "Trading read: high required pace flags execution risk if injections slow",
                    "Unit: TWh/d required; source: derived AGSI country targets",
                ),
                color_continuous_scale=fullness_scale,
                range_color=[0, 100],
            )
            fig.update_traces(
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>"
                    "Required refill pace: %{customdata[1]:.2f} TWh/d<br>"
                    "Gap to 90% target: %{customdata[2]:.1f} TWh<br>"
                    "Gap to 90% target: %{customdata[3]:.1f} percentage points<br>"
                    "Days until Nov 1 target: %{customdata[4]:.0f}<br>"
                    "Current fullness: %{customdata[5]:.1f}%<br>"
                    "Refill status: %{customdata[6]}<extra></extra>"
                )
            )
            fig.update_layout(yaxis={"categoryorder": "total ascending"}, height=420)
            _plotly_chart(fig, width="stretch")


def _render_storage_outlook(outlook: pd.DataFrame) -> None:
    st.subheader("Storage Outlook")
    if outlook.empty:
        st.info("No storage outlook file found. Use Rebuild storage outlook in the sidebar.")
        return

    target_dates = sorted(outlook["period"].dropna().dt.date.unique()) if "period" in outlook.columns else []
    target_row = pd.DataFrame()
    if target_dates:
        selected_target = st.selectbox("Target date", target_dates, index=min(90, len(target_dates) - 1))
        target_row = outlook.loc[outlook["period"].dt.date.eq(selected_target)].tail(1)
    if not target_row.empty:
        row = target_row.iloc[0]
        cols = st.columns(4)
        cols[0].metric("Baseline Storage", _format_number(row.get("baseline_storage_twh"), " TWh"))
        cols[1].metric("Baseline Full", _format_number(row.get("baseline_full_pct"), "%"))
        cols[2].metric("90% Gap", _format_number(row.get("target_90pct_gap_twh"), " TWh"))
        cols[3].metric("Latest Actual", str(row.get("latest_actual_period", ""))[:10])

    scenario_cols = [
        column
        for column in ["baseline_storage_twh", "low_storage_twh", "high_storage_twh", "target_90pct_storage_twh"]
        if column in outlook.columns
    ]
    selected = st.multiselect("Scenario paths", scenario_cols, default=scenario_cols, key="storage_outlook_paths", format_func=_metric_label)
    if selected:
        melted = outlook.melt(id_vars=["period"], value_vars=selected, var_name="scenario", value_name="storage_twh")
        fig = px.line(
            melted.sort_values("period"),
            x="period",
            y="storage_twh",
            color="scenario",
            labels={"period": "Date", "storage_twh": "Storage (TWh)", "scenario": "Scenario"},
            title=_chart_title(
                "Can EU storage reach the 90% winter-readiness target?",
                "Trading read: baseline follows normal seasonal changes; low/high are sensitivity cases, not probability bands",
                "Unit: TWh; source: AGSI-derived seasonal scenario",
            ),
        )
        _plotly_chart(fig, width="stretch")
    with st.expander("Source rows", expanded=False):
        st.dataframe(outlook, width="stretch", hide_index=True)


def _render_trading_signal_monitor(
    analytics: pd.DataFrame,
    outlook: pd.DataFrame,
    country_targets: pd.DataFrame,
    quality: pd.DataFrame,
) -> None:
    st.subheader("Trading Signal Monitor")
    if analytics.empty:
        st.info("No storage analytics found. Use Rebuild analytics in the EU Storage sidebar.")
        return

    latest_eu = _latest_signal_row(analytics, "EU")
    latest_outlook = _target_or_latest_outlook_row(outlook)
    country_risk = _country_target_risk(country_targets)
    freshness = _freshness_risk(quality)

    cols = st.columns(4)
    cols[0].metric("Storage Regime", str(latest_eu.get("storage_signal", "not assessed")).title())
    cols[1].metric("Market Bias", str(latest_eu.get("market_bias", "not assessed")).title())
    cols[2].metric("Storage Percentile", _format_number(latest_eu.get("storage_percentile_rank"), "th"))
    cols[3].metric("Days to 90%", _format_number(latest_eu.get("days_to_90pct_at_7d_rate"), " days"))

    st.caption(
        "Signals are storage-pressure interpretations, not price forecasts. They combine actual AGSI storage, derived seasonal statistics, "
        "and simple rule-based labels; weather, outages, pipeline flows, freight and prices still need separate judgement."
    )

    signal_rows = [
        {
            "signal": "EU storage balance",
            "status": str(latest_eu.get("storage_signal", "not assessed")),
            "bias": str(latest_eu.get("market_bias", "not assessed")),
            "evidence": (
                f"{_format_number(latest_eu.get('gas_in_storage_vs_seasonal_twh'), ' TWh')} vs 5Y avg; "
                f"{_format_number(latest_eu.get('storage_percentile_rank'), 'th percentile')}"
            ),
            "trading_read": latest_eu.get("trading_implication", ""),
            "data_type": "Actual + derived seasonal",
        },
        {
            "signal": "EU refill trajectory",
            "status": _refill_status(latest_outlook),
            "bias": _refill_bias(latest_outlook),
            "evidence": f"{_format_number(latest_outlook.get('target_90pct_gap_twh'), ' TWh')} gap to 90% target",
            "trading_read": "A larger remaining gap raises TTF winter-risk sensitivity to weak injections, LNG diversions, or colder weather.",
            "data_type": "Derived scenario",
        },
        {
            "signal": "Country target risk",
            "status": country_risk["status"],
            "bias": country_risk["bias"],
            "evidence": country_risk["evidence"],
            "trading_read": "Country gaps help identify where regional constraints or storage policy pressure may concentrate.",
            "data_type": "Actual + target rule",
        },
        {
            "signal": "Data freshness",
            "status": freshness["status"],
            "bias": freshness["bias"],
            "evidence": freshness["evidence"],
            "trading_read": "Stale source files should reduce confidence before using signals for TTF, JKM, Henry Hub, or LNG-flow conclusions.",
            "data_type": "Data quality",
        },
    ]
    signal_table = pd.DataFrame(signal_rows)
    st.dataframe(signal_table, width="stretch", hide_index=True)

    chart = analytics.copy()
    chart = chart.loc[chart["scope"].astype(str).str.upper().eq("EU")].copy() if "scope" in chart.columns else chart
    for column in ["gas_in_storage_twh", "gas_in_storage_seasonal_avg_twh", "gas_in_storage_p10_twh", "gas_in_storage_p90_twh"]:
        if column in chart.columns:
            chart[column] = pd.to_numeric(chart[column], errors="coerce")
    if not chart.empty and {"gas_day_start", "gas_in_storage_twh", "gas_in_storage_seasonal_avg_twh"}.issubset(chart.columns):
        chart = chart.dropna(subset=["gas_day_start"]).sort_values("gas_day_start").tail(365)
        fig = go.Figure()
        if {"gas_in_storage_p10_twh", "gas_in_storage_p90_twh"}.issubset(chart.columns):
            fig.add_trace(
                go.Scatter(
                    x=chart["gas_day_start"],
                    y=chart["gas_in_storage_p90_twh"],
                    mode="lines",
                    line={"width": 0},
                    showlegend=False,
                    hoverinfo="skip",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=chart["gas_day_start"],
                    y=chart["gas_in_storage_p10_twh"],
                    mode="lines",
                    fill="tonexty",
                    fillcolor="rgba(138, 166, 183, 0.18)",
                    line={"width": 0},
                    name="5Y p10-p90 band",
                )
            )
        fig.add_trace(
            go.Scatter(
                x=chart["gas_day_start"],
                y=chart["gas_in_storage_seasonal_avg_twh"],
                mode="lines",
                name="5Y average",
                line={"color": "rgba(120, 130, 140, 0.8)", "dash": "dash"},
            )
        )
        fig.add_trace(
            go.Scatter(
                x=chart["gas_day_start"],
                y=chart["gas_in_storage_twh"],
                mode="lines",
                name="Actual storage",
                line={"color": "#5b9bd5", "width": 2.6},
            )
        )
        fig.update_layout(
            title=_chart_title(
                "Is EU storage inside the 5Y seasonal band?",
                "Trading read: below-band storage supports winter-risk premium; above-band storage is bearish",
                "Unit: TWh; source: AGSI-derived seasonal band",
            ),
            xaxis={"title": "Gas day"},
            yaxis={"title": "Storage (TWh)"},
            legend={"title": "Series"},
            height=420,
        )
        _plotly_chart(fig, width="stretch")


def _render_storage_price_risk(
    analytics: pd.DataFrame,
    refill_pace: pd.DataFrame,
    country_targets: pd.DataFrame,
    price_context: pd.DataFrame,
) -> None:
    st.subheader("Storage-to-Price Risk Monitor")
    rows = build_storage_price_risk_signals(
        analytics.to_dict("records") if not analytics.empty else [],
        refill_pace.to_dict("records") if not refill_pace.empty else [],
        country_targets.to_dict("records") if not country_targets.empty else [],
        price_context.to_dict("records") if not price_context.empty else [],
    )
    frame = pd.DataFrame(rows)
    if frame.empty:
        st.info("No risk signals could be built from the current data files.")
        return

    frame["risk_score"] = pd.to_numeric(frame["risk_score"], errors="coerce").fillna(0)
    final = frame.loc[frame["signal"].eq("TTF winter risk read")].tail(1)
    final_row = final.iloc[0] if not final.empty else pd.Series(dtype="object")
    component_frame = frame.loc[~frame["signal"].eq("TTF winter risk read")].copy()

    cols = st.columns(4)
    cols[0].metric("TTF Risk Read", str(final_row.get("status", "not assessed")).title())
    cols[1].metric("Directional Bias", str(final_row.get("bias", "neutral")).title())
    cols[2].metric("Composite Score", _format_number(final_row.get("risk_score")))
    cols[3].metric("Confidence", str(final_row.get("confidence", "low")).title())
    st.caption(
        "This is a rule-based market-risk read. Positive scores are bullish TTF winter-risk pressure; negative scores are bearish/comfortable pressure. "
        "It is not a price forecast and should be checked against weather, outages, nominations, freight, and live market color."
    )

    score_colors = {
        "bullish TTF risk": "#d66a5f",
        "bullish TTF winter risk": "#d66a5f",
        "modestly bullish TTF risk": "#d9a441",
        "bearish TTF risk": "#7aa974",
        "neutral": "#9aa0a6",
        "not assessed": "#9aa0a6",
    }
    if not component_frame.empty:
        fig = px.bar(
            component_frame.sort_values("risk_score"),
            x="risk_score",
            y="signal",
            color="bias",
            orientation="h",
            hover_data=["status", "evidence", "confidence"],
            labels={"risk_score": "Risk contribution", "signal": "Signal", "bias": "Bias"},
            title=_chart_title(
                "Which components are driving the storage-price risk score?",
                "Trading read: separates storage, refill, country stress, and price-pull contributions",
                "Unit: risk score; source: derived signal monitor",
            ),
            color_discrete_map=score_colors,
        )
        fig.add_vline(x=0, line_color="rgba(140,140,140,0.55)", line_width=1)
        fig.update_layout(height=360)
        _plotly_chart(fig, width="stretch")

    display_cols = ["signal", "status", "bias", "risk_score", "evidence", "interpretation", "data_type", "confidence"]
    st.dataframe(frame[[column for column in display_cols if column in frame.columns]], width="stretch", hide_index=True)

    with st.expander("How to Read This"):
        st.markdown(
            """
            - **Storage regime** asks whether EU inventory is low or high versus seasonal history.
            - **Refill trajectory** asks whether current injections are enough to reach 90% by Nov 1.
            - **Country stress** highlights whether large countries are driving the gap.
            - **LNG price pull** checks whether TTF is competitive versus Henry Hub and JKM when optional price marks are available.
            - **Composite read** combines those signals into a directional TTF winter-risk view.
            """
        )


def _render_us_storage(us_storage: pd.DataFrame) -> None:
    st.subheader("US Storage")
    if us_storage.empty:
        st.info("No US storage file found. Use Rebuild US storage in the sidebar.")
        return

    storage_types = sorted(us_storage["storage_type"].dropna().astype(str).unique())
    selected_type = st.selectbox("Storage type", storage_types, index=storage_types.index("total") if "total" in storage_types else 0)
    subset = us_storage.loc[us_storage["storage_type"].astype(str).eq(selected_type)].copy()
    regions = sorted(subset["region"].dropna().astype(str).unique())
    selected_regions = st.multiselect("Regions", regions, default=regions[: min(6, len(regions))], key="us_storage_regions")
    if selected_regions:
        subset = subset.loc[subset["region"].astype(str).isin(selected_regions)]

    latest = (
        subset.dropna(subset=["period"])
        .sort_values("period")
        .groupby("region", as_index=False)
        .tail(1)
        .sort_values("working_gas_bcf", ascending=False)
    )
    if not latest.empty:
        st.dataframe(latest[["period", "region", "storage_type", "working_gas_bcf", "working_gas_twh"]], width="stretch", hide_index=True)

    fig = px.line(
        subset.sort_values("period"),
        x="period",
        y="working_gas_bcf",
        color="region",
        labels={"working_gas_bcf": "Working gas (Bcf)", "period": "Week"},
        title=_chart_title(
            "Where is US working gas storage building or drawing?",
            "Trading read: regional storage changes shape Henry Hub and LNG feedgas risk",
            "Unit: TWh; source: EIA weekly storage",
        ),
    )
    _plotly_chart(fig, width="stretch")
    with st.expander("Source rows", expanded=False):
        st.dataframe(subset.sort_values("period", ascending=False), width="stretch", hide_index=True)


def _render_us_production(production: pd.DataFrame) -> None:
    st.subheader("US Production")
    if production.empty:
        st.info("No US production projection file found. Use Rebuild US production in the sidebar.")
        return

    frame = production.copy()
    metrics = sorted(frame["production_metric"].dropna().astype(str).unique())
    selected_metric = st.selectbox(
        "Production metric",
        metrics,
        index=metrics.index("Dry Production") if "Dry Production" in metrics else 0,
    )
    subset = frame.loc[frame["production_metric"].astype(str).eq(selected_metric)].copy()
    scenario_order = ["actual", "baseline", "low", "high"]
    scenarios = [scenario for scenario in scenario_order if scenario in set(subset["scenario"].astype(str))]
    selected_scenarios = st.multiselect("Production scenarios", scenarios, default=scenarios, key="us_production_scenarios")
    if selected_scenarios:
        subset = subset.loc[subset["scenario"].astype(str).isin(selected_scenarios)]

    actual = subset.loc[subset["scenario"].astype(str).eq("actual")].dropna(subset=["period"]).sort_values("period")
    baseline = subset.loc[subset["scenario"].astype(str).eq("baseline")].dropna(subset=["period"]).sort_values("period")
    cols = st.columns(3)
    if not actual.empty:
        latest_actual = actual.iloc[-1]
        cols[0].metric("Latest Actual", _format_number(latest_actual.get("production_bcf_d"), " Bcf/d"))
        cols[1].metric("Latest Month", str(latest_actual.get("period", ""))[:7])
    if not baseline.empty:
        final_baseline = baseline.iloc[-1]
        cols[2].metric("12M Baseline", _format_number(final_baseline.get("production_bcf_d"), " Bcf/d"))

    colors = {
        "actual": "#6baed6",
        "baseline": "#74c476",
        "low": "#fdae6b",
        "high": "#9e9ac8",
    }
    fig = go.Figure()
    for scenario in scenario_order:
        scenario_frame = subset.loc[subset["scenario"].astype(str).eq(scenario)].sort_values("period")
        if scenario_frame.empty:
            continue
        fig.add_trace(
            go.Scatter(
                x=scenario_frame["period"],
                y=scenario_frame["production_bcf_d"],
                mode="lines",
                name=scenario.title(),
                line={
                    "color": colors.get(scenario, "#8c8c8c"),
                    "width": 2.4 if scenario == "actual" else 2,
                    "dash": "solid" if scenario == "actual" else "dash",
                },
            )
        )
    fig.update_layout(
            title=_chart_title(
                f"How is US {selected_metric} trending versus projection cases?",
                "Trading read: production growth affects Henry Hub balance and LNG feedgas availability",
                "Unit: TWh/d; source: EIA-derived production projection",
            ),
        xaxis={"title": "Month"},
        yaxis={"title": "Production (Bcf/d)"},
        legend={"title": "Scenario"},
    )
    _plotly_chart(fig, width="stretch")
    if "method" in subset.columns and subset["method"].notna().any():
        st.caption(str(subset["method"].dropna().iloc[-1]))
    st.dataframe(subset.sort_values("period", ascending=False), width="stretch", hide_index=True)


def _render_lng(lng: pd.DataFrame) -> None:
    st.subheader("ALSI LNG")
    if lng.empty:
        st.info("No ALSI LNG data available.")
        return

    filtered = _filter_by_scope_and_date(lng, "gas_day_start", "lng")
    chart_cols = [column for column in ["inventory_gwh", "sendout_gwh_d", "dtmi_gwh", "covered_capacity_pct"] if column in filtered.columns]
    y_axis = st.selectbox("LNG metric", chart_cols, index=0, format_func=_metric_label)
    fig = px.line(
        filtered.sort_values("gas_day_start"),
        x="gas_day_start",
        y=y_axis,
        color="scope",
        hover_data=["name", "status"] if "status" in filtered.columns else None,
        title=_chart_title(
            "How is EU LNG terminal operation supporting the gas balance?",
            "Trading read: sendout and inventory shifts indicate regas flexibility and storage support",
            f"Metric: {_metric_label(y_axis)}; source: ALSI",
        ),
    )
    _plotly_chart(fig, width="stretch")
    with st.expander("Source rows", expanded=False):
        st.dataframe(filtered, width="stretch", hide_index=True)


def _render_balance(balance: pd.DataFrame) -> None:
    st.subheader("EU Daily Balance")
    if balance.empty:
        st.info("No EU balance file found. Use Rebuild EU balance in the sidebar.")
        return
    st.caption(
        "Market question: is storage moving because LNG sendout, injections, or available supply changed? "
        "Bars use flow units on the right axis; storage stock uses TWh on the left axis."
    )

    filtered = balance.copy()
    metrics = [
        column
        for column in [
            "storage_twh",
            "net_storage_injection_twh_d",
            "lng_sendout_twh_d",
            "supply_available_to_market_twh_d",
        ]
        if column in filtered.columns
    ]
    selected_metrics = st.multiselect("Metrics", metrics, default=metrics[: min(4, len(metrics))], format_func=_metric_label)
    if selected_metrics:
        chart_frame = filtered.sort_values("period")
        stock_metrics = {"storage_twh"}
        bar_metrics = {
            "net_storage_injection_twh_d": {
                "name": "Net storage injection",
                "color": "rgba(104, 155, 210, 0.42)",
                "line": "rgba(104, 155, 210, 0.68)",
                "sign": 1,
            },
            "lng_sendout_twh_d": {
                "name": "LNG sendout",
                "color": "rgba(237, 141, 118, 0.38)",
                "line": "rgba(237, 141, 118, 0.62)",
                "sign": -1,
            },
        }
        fig = go.Figure()
        palette = px.colors.qualitative.Plotly
        for index, metric in enumerate(selected_metrics):
            if metric in stock_metrics:
                fig.add_trace(
                    go.Scatter(
                        x=chart_frame["period"],
                        y=chart_frame[metric],
                        mode="lines",
                        name="Storage stock",
                        yaxis="y",
                        line={"color": "rgba(116, 180, 235, 0.95)", "width": 2.4},
                    )
                )
                continue
            if metric in bar_metrics:
                config = bar_metrics[metric]
                values = pd.to_numeric(chart_frame[metric], errors="coerce").fillna(0).abs() * config["sign"]
                fig.add_trace(
                    go.Bar(
                        x=chart_frame["period"],
                        y=values,
                        name=config["name"],
                        yaxis="y2",
                        marker={"color": config["color"], "line": {"color": config["line"], "width": 0.5}},
                    )
                )
                continue
            fig.add_trace(
                go.Scatter(
                    x=chart_frame["period"],
                    y=chart_frame[metric],
                    mode="lines",
                    name=metric,
                    yaxis="y2",
                    line={"color": palette[index % len(palette)], "width": 1.8, "dash": "dot"},
                )
            )
        fig.update_layout(
            title=_chart_title(
                "Which daily balance components are moving EU storage?",
                "Trading read: LNG sendout is a market source; storage injection is a market sink",
                "Unit: TWh and TWh/d; source: AGSI/ALSI plus optional balance inputs",
            ),
            xaxis={"title": "Date"},
            yaxis={"title": "Storage stock (TWh)"},
            yaxis2={
                "title": "Daily LNG sendout / injection (TWh/d)",
                "overlaying": "y",
                "side": "right",
                "showgrid": False,
            },
            legend={"title": "Metric"},
            barmode="relative",
        )
        if not any(metric not in stock_metrics for metric in selected_metrics):
            fig.update_layout(yaxis2={"visible": False})
        _plotly_chart(fig, width="stretch")
    with st.expander("Source rows", expanded=False):
        st.dataframe(filtered.sort_values("period", ascending=False), width="stretch", hide_index=True)


def _render_regional_balance(regional_balance: pd.DataFrame) -> None:
    st.subheader("Regional Gas Balance")
    if regional_balance.empty:
        st.info("No regional balance file found. Use Rebuild regional balance in the sidebar.")
        return

    frame = regional_balance.copy()
    numeric_columns = [
        "production_twh_d",
        "pipeline_imports_twh_d",
        "pipeline_exports_twh_d",
        "lng_imports_twh_d",
        "lng_exports_twh_d",
        "lng_sendout_twh_d",
        "demand_proxy_twh_d",
        "net_storage_injection_twh_d",
        "observed_supply_twh_d",
        "observed_disposition_twh_d",
        "balance_residual_twh_d",
    ]
    for column in numeric_columns:
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")

    regions = sorted(frame["region"].dropna().astype(str).unique()) if "region" in frame.columns else []
    selected_region = st.selectbox("Region", regions, index=regions.index("EU") if "EU" in regions else 0, key="regional_balance_region")
    region_frame = frame.loc[frame["region"].astype(str).eq(selected_region)].copy().sort_values("period")
    if region_frame.empty:
        st.info("No rows for the selected region.")
        return

    latest = _latest_row(region_frame, "period")
    cols = st.columns(5)
    cols[0].metric("Production", _format_number(latest.get("production_twh_d"), " TWh/d"))
    cols[1].metric("Pipe Net Imports", _format_number(_numeric_value(latest.get("pipeline_imports_twh_d")) - _numeric_value(latest.get("pipeline_exports_twh_d")), " TWh/d"))
    cols[2].metric("LNG Import/Sendout", _format_number(_first_number(latest.get("lng_sendout_twh_d"), latest.get("lng_imports_twh_d")), " TWh/d"))
    cols[3].metric("Storage Injection", _format_number(latest.get("net_storage_injection_twh_d"), " TWh/d"))
    cols[4].metric("Residual", _format_number(latest.get("balance_residual_twh_d"), " TWh/d"))
    st.caption(
        "Monthly average daily rates. Positive bars are supply-side contributions; negative bars are disposition/sinks such as demand, exports, or storage injection. "
        "The residual is a diagnostic overlay, not a calibrated physical reconciliation."
    )

    component_specs = [
        ("production_twh_d", "Production", 1, "#7fb3d5"),
        ("pipeline_imports_twh_d", "Pipeline imports", 1, "#a9dfbf"),
        ("lng_imports_twh_d", "LNG imports", 1, "#f9d5a7"),
        ("lng_sendout_twh_d", "LNG sendout", 1, "#f9d5a7"),
        ("pipeline_exports_twh_d", "Pipeline exports", -1, "#d7bde2"),
        ("lng_exports_twh_d", "LNG exports", -1, "#f4b6a6"),
        ("demand_proxy_twh_d", "Demand proxy", -1, "#c7c7c7"),
        ("net_storage_injection_twh_d", "Storage injection", -1, "#8ecae6"),
    ]
    bars = []
    for column, label, sign, color in component_specs:
        if column not in region_frame.columns or region_frame[column].dropna().empty:
            continue
        component = region_frame[["period", column]].copy()
        component["component"] = label
        component["value_twh_d"] = component[column].fillna(0) * sign
        component["color"] = color
        bars.append(component[["period", "component", "value_twh_d"]])
    if bars:
        bar_frame = pd.concat(bars, ignore_index=True)
        fig = px.bar(
            bar_frame,
            x="period",
            y="value_twh_d",
            color="component",
            labels={"period": "Month", "value_twh_d": "Balance component (TWh/d)", "component": "Component"},
            title=_chart_title(
                f"What explains {selected_region} storage movement?",
                "Trading read: injection below zero is gas absorbed by storage; large residuals flag coverage or timing risk",
                "Unit: TWh/d; source: regional public-flow proxy",
            ),
            color_discrete_map={label: color for _, label, _, color in component_specs},
        )
        if "balance_residual_twh_d" in region_frame.columns:
            fig.add_trace(
                go.Scatter(
                    x=region_frame["period"],
                    y=region_frame["balance_residual_twh_d"],
                    mode="lines+markers",
                    name="Residual",
                    line={"color": "#f05a5a", "width": 2},
                    yaxis="y",
                )
            )
        fig.add_hline(y=0, line_color="rgba(140,140,140,0.45)", line_width=1)
        fig.update_layout(barmode="relative", legend={"title": "Component"})
        _plotly_chart(fig, width="stretch")

    overview_cols = [
        "region",
        "period",
        "production_twh_d",
        "pipeline_imports_twh_d",
        "pipeline_exports_twh_d",
        "lng_imports_twh_d",
        "lng_exports_twh_d",
        "lng_sendout_twh_d",
        "demand_proxy_twh_d",
        "net_storage_injection_twh_d",
        "balance_residual_twh_d",
        "coverage_status",
    ]
    st.dataframe(region_frame[[column for column in overview_cols if column in region_frame.columns]].sort_values("period", ascending=False), width="stretch", hide_index=True)


def _render_eu_forward_balance(operational_forecast: pd.DataFrame) -> None:
    st.subheader("EU Forward Balance")
    if operational_forecast.empty:
        st.info("No EU operational forecast found. Use Rebuild EU operational forecast in the sidebar.")
        return

    frame = operational_forecast.copy()
    numeric_columns = [
        "forecast_day",
        "latest_storage_twh",
        "working_gas_volume_twh",
        "baseline_recent_injection_twh_d",
        "forecast_hdd18",
        "weather_hdd_reference",
        "weather_adjustment_twh_d",
        "pipeline_net_imports_twh_d",
        "pipeline_reference_twh_d",
        "pipeline_adjustment_twh_d",
        "lng_sendout_twh_d",
        "lng_reference_twh_d",
        "lng_adjustment_twh_d",
        "baseline_net_injection_twh_d",
        "low_net_injection_twh_d",
        "high_net_injection_twh_d",
        "baseline_storage_twh",
        "low_storage_twh",
        "high_storage_twh",
        "baseline_full_pct",
        "low_full_pct",
        "high_full_pct",
        "target_90_storage_twh",
        "baseline_gap_to_90_twh",
    ]
    for column in numeric_columns:
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=["period"]).sort_values("period") if "period" in frame.columns else pd.DataFrame()
    if frame.empty:
        st.info("The EU operational forecast has no valid forecast dates. Rebuild it from the sidebar.")
        return

    horizon_rows = [_operational_horizon_row(frame, day) for day in (7, 14, 30)]
    final_row = _operational_horizon_row(frame, 30)
    columns = st.columns(5)
    for column, requested_day, row in zip(columns[:3], (7, 14, 30), horizon_rows):
        actual_day = int(_numeric_value(row.get("forecast_day"))) if not row.empty else 0
        column.metric(
            f"{requested_day}D Projection",
            _format_number(row.get("baseline_storage_twh"), " TWh"),
            f"{actual_day}D available | {_format_number(row.get('baseline_full_pct'), '% full')}",
            delta_color="off",
        )
    final_day = int(_numeric_value(final_row.get("forecast_day"))) if not final_row.empty else 0
    columns[3].metric(
        "Gap to 90%",
        _format_number(final_row.get("baseline_gap_to_90_twh"), " TWh"),
        f"At {final_day}D baseline",
        delta_color="off",
    )
    columns[4].metric(
        "Input Coverage",
        str(final_row.get("input_coverage_status", "not assessed")).title(),
        f"{final_day}D horizon",
        delta_color="off",
    )

    latest_actual = str(final_row.get("latest_actual_period", ""))[:10]
    st.caption(
        f"Latest actual: {latest_actual or 'not available'} at "
        f"{_format_number(final_row.get('latest_storage_twh'), ' TWh')}. "
        f"Forecast uses the nearest available row for each requested horizon."
    )

    target_value = pd.to_numeric(frame.get("target_90_storage_twh", pd.Series(dtype=float)), errors="coerce").dropna()
    target_value = float(target_value.iloc[-1]) if not target_value.empty else None
    target_gap = pd.to_numeric(frame.get("baseline_gap_to_90_twh", pd.Series(dtype=float)), errors="coerce").dropna()
    target_gap = float(target_gap.iloc[-1]) if not target_gap.empty else None
    y_range = _storage_scenario_y_range(frame)

    storage_columns = {
        "low_storage_twh": {"name": "Low", "color": "#d66a5f", "dash": "dash"},
        "high_storage_twh": {"name": "High", "color": "#7aa974", "dash": "dash"},
        "baseline_storage_twh": {"name": "Baseline", "color": "#3f7cac", "dash": "solid"},
    }
    fig = go.Figure()
    if {"low_storage_twh", "high_storage_twh"}.issubset(frame.columns):
        band_frame = frame.dropna(subset=["low_storage_twh", "high_storage_twh"])
        if not band_frame.empty:
            fig.add_trace(
                go.Scatter(
                    x=list(band_frame["period"]) + list(band_frame["period"])[::-1],
                    y=list(band_frame["high_storage_twh"]) + list(band_frame["low_storage_twh"])[::-1],
                    fill="toself",
                    fillcolor="rgba(116, 180, 235, 0.10)",
                    line={"color": "rgba(116, 180, 235, 0)"},
                    hoverinfo="skip",
                    name="Scenario range",
                    showlegend=False,
                )
            )
    for metric, config in storage_columns.items():
        if metric not in frame.columns or frame[metric].dropna().empty:
            continue
        fig.add_trace(
            go.Scatter(
                x=frame["period"],
                y=frame[metric],
                mode="lines",
                name=config["name"],
                line={"color": config["color"], "width": 2.6 if metric == "baseline_storage_twh" else 1.8, "dash": config["dash"]},
            )
        )
    if {"latest_actual_period", "latest_storage_twh"}.issubset(frame.columns):
        actual_period = frame["latest_actual_period"].dropna()
        actual_storage = frame["latest_storage_twh"].dropna()
        if not actual_period.empty and not actual_storage.empty:
            fig.add_trace(
                go.Scatter(
                    x=[actual_period.iloc[-1]],
                    y=[actual_storage.iloc[-1]],
                    mode="markers",
                    name="Latest actual",
                    marker={"color": "#f2f4f8", "size": 9, "line": {"color": "#30343b", "width": 1}},
                )
            )
    if target_value is not None and y_range and y_range[0] <= target_value <= y_range[1]:
        fig.add_hline(
            y=target_value,
            line_color="rgba(180, 184, 190, 0.75)",
            line_dash="dot",
            annotation_text="90% target",
            annotation_position="top left",
        )
    elif target_value is not None:
        gap_text = f"; 30D gap {_format_number(target_gap, ' TWh')}" if target_gap is not None else ""
        fig.add_annotation(
            xref="paper",
            yref="paper",
            x=0.01,
            y=1.08,
            showarrow=False,
            align="left",
            text=f"90% target {_format_number(target_value, ' TWh')} is above this zoomed operational range{gap_text}.",
            font={"size": 12, "color": "#c7cbd1"},
        )
    fig.update_layout(
        title=_chart_title(
            "Where can EU storage land over the next 30 days?",
            "Trading read: near-term scenarios show whether current operations close or widen the target gap",
            "Unit: TWh; source: AGSI + operational proxy forecast",
        ),
        xaxis={"title": "Forecast date"},
        yaxis={"title": "Storage (TWh)", "range": y_range},
        legend={"title": None, "orientation": "h", "y": 1.16, "x": 0},
        height=430,
        margin={"t": 105, "r": 20, "b": 55, "l": 70},
    )
    _plotly_chart(fig, width="stretch")

    driver_specs = [
        ("baseline_recent_injection_twh_d", "Recent injection baseline", "#7fb3d5"),
        ("weather_adjustment_twh_d", "Weather adjustment", "#e9a66f"),
        ("pipeline_adjustment_twh_d", "Pipeline adjustment", "#7aa974"),
        ("lng_adjustment_twh_d", "LNG adjustment", "#b39bc8"),
    ]
    driver_fig = go.Figure()
    for metric, label, color in driver_specs:
        if metric not in frame.columns or frame[metric].dropna().empty:
            continue
        driver_fig.add_trace(go.Bar(x=frame["period"], y=frame[metric], name=label, marker_color=color))
    if "baseline_net_injection_twh_d" in frame.columns and frame["baseline_net_injection_twh_d"].notna().any():
        driver_fig.add_trace(
            go.Scatter(
                x=frame["period"],
                y=frame["baseline_net_injection_twh_d"],
                mode="lines",
                name="Baseline net injection",
                line={"color": "#30343b", "width": 2.2},
            )
        )
    driver_fig.add_hline(y=0, line_color="rgba(120,120,120,0.5)", line_width=1)
    driver_fig.update_layout(
        title=_chart_title(
            "Which operational drivers change the daily injection forecast?",
            "Trading read: weather, pipeline, and LNG adjustments explain deviations from recent injection pace",
            "Unit: TWh/d; source: operational proxy forecast",
        ),
        xaxis={"title": "Forecast date"},
        yaxis={"title": "Contribution (TWh/d)"},
        barmode="relative",
        legend={"title": None, "orientation": "h", "y": 1.12, "x": 0},
        height=390,
        margin={"t": 95, "r": 20, "b": 55, "l": 70},
    )
    _plotly_chart(driver_fig, width="stretch")

    method_values = frame.get("method", pd.Series(dtype=object)).dropna().astype(str).unique()
    weather_values = frame.get("weather_basis", pd.Series(dtype=object)).dropna().astype(str).unique()
    if method_values.size:
        st.caption(f"Method: {method_values[0]}")
    if weather_values.size:
        st.caption(f"Weather basis: {', '.join(weather_values)}. Low/high cases shift daily net injection around the baseline.")

    with st.expander("Source rows", expanded=False):
        st.dataframe(frame.sort_values("period", ascending=False), width="stretch", hide_index=True)


def _operational_horizon_row(frame: pd.DataFrame, requested_day: int) -> pd.Series:
    if frame.empty or "forecast_day" not in frame.columns:
        return pd.Series(dtype=object)
    candidates = frame.dropna(subset=["forecast_day"]).sort_values("forecast_day")
    if candidates.empty:
        return pd.Series(dtype=object)
    at_or_before = candidates.loc[candidates["forecast_day"] <= requested_day]
    return at_or_before.iloc[-1] if not at_or_before.empty else candidates.iloc[0]


def _storage_scenario_y_range(frame: pd.DataFrame) -> list[float] | None:
    columns = [
        "low_storage_twh",
        "baseline_storage_twh",
        "high_storage_twh",
        "latest_storage_twh",
    ]
    values = []
    for column in columns:
        if column in frame.columns:
            values.extend(pd.to_numeric(frame[column], errors="coerce").dropna().tolist())
    if not values:
        return None
    low = min(values)
    high = max(values)
    padding = max((high - low) * 0.18, 15.0)
    return [max(low - padding, 0.0), high + padding]


def _render_refill_pace(refill_pace: pd.DataFrame) -> None:
    st.subheader("EU Injection Pace vs Required Pace")
    if refill_pace.empty:
        st.info("No EU refill pace file found. Use Rebuild EU refill pace in the sidebar.")
        return

    frame = refill_pace.copy().sort_values("period")
    for column in [
        "storage_twh",
        "full_pct",
        "net_injection_7d_twh_d",
        "net_injection_14d_twh_d",
        "net_injection_30d_twh_d",
        "normal_net_injection_twh_d",
        "required_90_twh_d",
        "required_95_twh_d",
        "days_to_90_at_30d_rate",
        "baseline_target_miss_probability",
        "low_case_target_miss_probability",
        "high_case_target_miss_probability",
    ]:
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")

    latest = _latest_row(frame, "period")
    cols = st.columns(6)
    cols[0].metric("7D Injection", _format_number(latest.get("net_injection_7d_twh_d"), " TWh/d"))
    cols[1].metric("14D Injection", _format_number(latest.get("net_injection_14d_twh_d"), " TWh/d"))
    cols[2].metric("30D Injection", _format_number(latest.get("net_injection_30d_twh_d"), " TWh/d"))
    cols[3].metric("Normal Pace", _format_number(latest.get("normal_net_injection_twh_d"), " TWh/d"))
    cols[4].metric("Required to 90%", _format_number(latest.get("required_90_twh_d"), " TWh/d"))
    cols[5].metric("Required to 95%", _format_number(latest.get("required_95_twh_d"), " TWh/d"))
    st.caption(
        f"Latest target status: 90% is {latest.get('target_90_status', 'not assessed')}; "
        f"95% is {latest.get('target_95_status', 'not assessed')}. "
        "Miss probabilities are simple scenario flags from current pace, not statistical price forecasts."
    )

    chart = frame.tail(365)
    pace_metrics = [
        "net_injection_7d_twh_d",
        "net_injection_14d_twh_d",
        "net_injection_30d_twh_d",
        "normal_net_injection_twh_d",
        "required_90_twh_d",
        "required_95_twh_d",
    ]
    selected = st.multiselect("Pace lines", pace_metrics, default=pace_metrics, key="refill_pace_lines", format_func=_metric_label)
    if selected:
        melted = chart.melt(id_vars=["period"], value_vars=selected, var_name="metric", value_name="twh_d").dropna(subset=["twh_d"])
        fig = px.line(
            melted,
            x="period",
            y="twh_d",
            color="metric",
            labels={"period": "Date", "twh_d": "Net injection pace (TWh/d)", "metric": "Metric"},
            title=_chart_title(
                "Is current EU injection pace enough for Nov 1 targets?",
                "Trading read: 30D injections must stay above required pace to reduce TTF winter refill risk",
                "Unit: TWh/d; source: AGSI-derived refill pace",
            ),
            color_discrete_map={
                "net_injection_7d_twh_d": "#7fb3d5",
                "net_injection_14d_twh_d": "#4f91c6",
                "net_injection_30d_twh_d": "#2f6f9f",
                "normal_net_injection_twh_d": "#9aa0a6",
                "required_90_twh_d": "#d9a441",
                "required_95_twh_d": "#d66a5f",
            },
        )
        fig.update_traces(line={"width": 2})
        _plotly_chart(fig, width="stretch")

    probability_rows = [
        {"case": "Baseline", "miss_probability": latest.get("baseline_target_miss_probability")},
        {"case": "Low injection", "miss_probability": latest.get("low_case_target_miss_probability")},
        {"case": "High injection", "miss_probability": latest.get("high_case_target_miss_probability")},
    ]
    probability = pd.DataFrame(probability_rows)
    probability["miss_probability"] = pd.to_numeric(probability["miss_probability"], errors="coerce")
    if probability["miss_probability"].notna().any():
        fig = px.bar(
            probability,
            x="case",
            y="miss_probability",
            labels={"case": "Scenario", "miss_probability": "Rule-based target miss flag"},
            title=_chart_title(
                "Which injection cases miss the 90% target rule?",
                "Trading read: rule flag from injection pace, not a calibrated statistical probability",
                "Unit: binary flag; source: derived scenario rule",
            ),
            color="case",
            color_discrete_map={"Baseline": "#7fb3d5", "Low injection": "#d66a5f", "High injection": "#7aa974"},
        )
        fig.update_yaxes(range=[0, 1], tickformat=".0%")
        _plotly_chart(fig, width="stretch")

    st.dataframe(frame.sort_values("period", ascending=False), width="stretch", hide_index=True)


def _render_price_context(price_context: pd.DataFrame) -> None:
    st.subheader("Price and Spread Context")
    if price_context.empty:
        st.info("No price context file found. Use Rebuild price context in the sidebar.")
        return

    frame = price_context.copy().sort_values("period")
    if "value_usd_mmbtu" in frame.columns:
        frame["value_usd_mmbtu"] = pd.to_numeric(frame["value_usd_mmbtu"], errors="coerce")
    latest_by_signal = {}
    if {"period", "signal"}.issubset(frame.columns):
        latest_signal_rows = frame.dropna(subset=["period"]).sort_values("period").groupby("signal", as_index=False).tail(1)
        latest_by_signal = {row["signal"]: row for _, row in latest_signal_rows.iterrows()}

    cards = [
        ("Henry Hub", "Henry Hub front-month"),
        ("HH Spot", "Henry Hub spot"),
        ("HH C4-C1", "Henry Hub C4-C1 spread"),
        ("TTF winter-front", "TTF winter-front spread"),
        ("JKM-TTF", "JKM vs TTF front-month"),
        ("TTF-HH", "TTF-HH front-month spread"),
    ]
    cols = st.columns(len(cards))
    for column, (label, signal) in zip(cols, cards):
        row = latest_by_signal.get(signal, {})
        column.metric(label, _format_number(row.get("value_usd_mmbtu"), " $/MMBtu"), str(row.get("period", ""))[:10])
    st.caption(
        "Market question: are TTF, JKM, and Henry Hub relationships pulling LNG toward Europe, Asia, or the US export chain? "
        "Public marks are sparse; replace with licensed desk marks for production trading use."
    )

    chart = frame.dropna(subset=["value_usd_mmbtu"]).copy()
    if not chart.empty:
        outright_signals = ["Henry Hub front-month", "Henry Hub spot", "TTF front-month", "TTF winter", "JKM front-month"]
        spread_signals = ["Henry Hub C4-C1 spread", "TTF winter-front spread", "JKM vs TTF front-month", "TTF-HH front-month spread"]
        outright = chart.loc[chart["signal"].astype(str).isin(outright_signals)]
        spreads = chart.loc[chart["signal"].astype(str).isin(spread_signals)]
        price_tab, spread_tab = st.tabs(["Outright Prices", "Spreads / Arb Signals"])
        with price_tab:
            selected_prices = st.multiselect(
                "Outright markers",
                [signal for signal in outright_signals if signal in set(outright["signal"].astype(str))],
                default=[signal for signal in ["Henry Hub front-month", "TTF front-month", "JKM front-month"] if signal in set(outright["signal"].astype(str))],
                key="price_context_outrights",
            )
            price_chart = outright.loc[outright["signal"].astype(str).isin(selected_prices)] if selected_prices else pd.DataFrame()
            if not price_chart.empty:
                fig = px.line(
                    price_chart,
                    x="period",
                    y="value_usd_mmbtu",
                    color="signal",
                    labels={"period": "Date", "value_usd_mmbtu": "Price ($/MMBtu)", "signal": "Marker"},
                    title=_chart_title(
                        "Where are outright gas prices setting regional pull?",
                        "Trading read: compare regional levels before interpreting LNG pull or storage-price risk",
                        "Unit: $/MMBtu; source: public/local marks",
                    ),
                )
                _plotly_chart(fig, width="stretch")
            else:
                st.info("No selected outright price markers are available.")
        with spread_tab:
            selected_spreads = st.multiselect(
                "Spread markers",
                [signal for signal in spread_signals if signal in set(spreads["signal"].astype(str))],
                default=[signal for signal in spread_signals if signal in set(spreads["signal"].astype(str))],
                key="price_context_spreads",
            )
            spread_chart = spreads.loc[spreads["signal"].astype(str).isin(selected_spreads)] if selected_spreads else pd.DataFrame()
            if not spread_chart.empty:
                fig = px.line(
                    spread_chart,
                    x="period",
                    y="value_usd_mmbtu",
                    color="signal",
                    labels={"period": "Date", "value_usd_mmbtu": "Spread ($/MMBtu)", "signal": "Spread"},
                    title=_chart_title(
                        "Are spreads pulling LNG toward Asia, Europe, or US exports?",
                        "Trading read: positive JKM-TTF favors Asia; wide TTF-HH supports US LNG economics before freight/fuel",
                        "Unit: $/MMBtu spread; source: derived public/local marks",
                    ),
                )
                fig.add_hline(y=0, line_color="rgba(150,150,150,0.55)", line_width=1)
                _plotly_chart(fig, width="stretch")
            else:
                st.info("No selected spread markers are available.")

        latest_spreads = spreads.dropna(subset=["period"]).sort_values("period").groupby("signal", as_index=False).tail(1)
        if not latest_spreads.empty:
            interpretation_rows = []
            for _, row in latest_spreads.iterrows():
                value = _numeric_value(row.get("value_usd_mmbtu"))
                signal = str(row.get("signal", ""))
                if signal == "JKM vs TTF front-month":
                    read = "Asia pull over Europe" if value > 0 else "Europe competitive with Asia"
                elif signal == "TTF-HH front-month spread":
                    read = "US LNG export economics supported before freight/fuel" if value > 0 else "Weak theoretical US-to-Europe arb"
                elif signal == "TTF winter-front spread":
                    read = "Winter discount to front" if value < 0 else "Winter premium to front"
                elif signal == "Henry Hub C4-C1 spread":
                    read = "US curve contango" if value > 0 else "US prompt tightness/backwardation"
                else:
                    read = "Monitor"
                interpretation_rows.append(
                    {
                        "spread": signal,
                        "latest_date": str(row.get("period", ""))[:10],
                        "value_usd_mmbtu": value,
                        "trading_read": read,
                        "source_notes": row.get("source_notes", ""),
                    }
                )
            st.dataframe(pd.DataFrame(interpretation_rows), width="stretch", hide_index=True)

    required_spreads = {"TTF winter-front spread", "JKM vs TTF front-month", "TTF-HH front-month spread"}
    available_spreads = set(frame.loc[frame["value_usd_mmbtu"].notna(), "signal"].astype(str)) if "signal" in frame.columns else set()
    missing_spreads = sorted(required_spreads - available_spreads)
    if missing_spreads:
        st.warning(
            "Missing spread inputs: "
            f"{', '.join(missing_spreads)}. Add or refresh `raw/global_gas_prices.csv` or licensed desk marks before using LNG arb signals."
        )
    st.dataframe(frame.sort_values("period", ascending=False), width="stretch", hide_index=True)


def _render_demand(demand: pd.DataFrame) -> None:
    st.subheader("Weather Demand Features")
    if demand.empty:
        st.info("No demand feature file found. Use Rebuild demand features in the sidebar.")
        return

    frame = demand.copy().sort_values("period")
    for column in [
        "hdd",
        "cdd",
        "weather_demand_index_twh_d",
        "supply_available_to_market_twh_d",
        "demand_residual_proxy_twh_d",
        "net_storage_injection_twh_d",
        "lng_sendout_twh_d",
    ]:
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")

    weather_metrics = [column for column in ["hdd", "cdd"] if column in frame.columns]
    balance_metrics = [
        column
        for column in [
            "weather_demand_index_twh_d",
            "supply_available_to_market_twh_d",
            "demand_residual_proxy_twh_d",
            "net_storage_injection_twh_d",
            "lng_sendout_twh_d",
        ]
        if column in frame.columns
    ]
    weather_tab, balance_tab = st.tabs(["Weather Load Proxy", "Demand / Balance Proxy"])
    with weather_tab:
        if weather_metrics:
            selected_weather = st.multiselect(
                "Weather metrics",
                weather_metrics,
                default=weather_metrics,
                key="weather_demand_weather_metrics",
                format_func=_metric_label,
            )
            if selected_weather:
                melted = frame.melt(id_vars=["period"], value_vars=selected_weather, var_name="metric", value_name="weather_value")
                fig = px.line(
                    melted.dropna(subset=["weather_value"]),
                    x="period",
                    y="weather_value",
                    color="metric",
                    labels={"period": "Date", "weather_value": "Degree days", "metric": "Weather metric"},
                    title=_chart_title(
                        "Is weather adding demand pressure to the EU balance?",
                        "Trading read: higher HDD raises heating demand and can reduce storage injection headroom",
                        "Unit: degree days; source: weather feature proxy",
                    ),
                )
                _plotly_chart(fig, width="stretch")
        else:
            st.info("No HDD/CDD weather metrics are available.")
    with balance_tab:
        if balance_metrics:
            selected_balance = st.multiselect(
                "Balance metrics",
                balance_metrics,
                default=balance_metrics[: min(4, len(balance_metrics))],
                key="weather_demand_balance_metrics",
                format_func=_metric_label,
            )
            if selected_balance:
                melted = frame.melt(id_vars=["period"], value_vars=selected_balance, var_name="metric", value_name="twh_d")
                fig = px.line(
                    melted.dropna(subset=["twh_d"]),
                    x="period",
                    y="twh_d",
                    color="metric",
                    labels={"period": "Date", "twh_d": "Daily rate (TWh/d)", "metric": "Metric"},
                    title=_chart_title(
                        "Are demand and supply proxies tightening EU storage injections?",
                        "Trading read: residual demand and injection pressure show whether weather/supply is tightening the balance",
                        "Unit: TWh/d; source: derived balance proxy",
                    ),
                )
                fig.add_hline(y=0, line_color="rgba(150,150,150,0.55)", line_width=1)
                _plotly_chart(fig, width="stretch")
        else:
            st.info("No TWh/d demand or balance proxy metrics are available.")
    st.dataframe(demand.sort_values("period", ascending=False), width="stretch", hide_index=True)


def _render_eia(consolidated: pd.DataFrame) -> None:
    st.subheader("EIA Natural Gas Context")
    if consolidated.empty:
        st.info("No consolidated EIA/GIE database found.")
        return

    eia = consolidated.loc[consolidated["source"].eq("EIA")].copy() if "source" in consolidated.columns else consolidated
    if eia.empty:
        st.info("No EIA rows found in the consolidated database.")
        return

    datasets = sorted(eia["dataset"].dropna().unique()) if "dataset" in eia.columns else []
    selected_dataset = st.selectbox("Dataset", datasets)
    subset = eia.loc[eia["dataset"].eq(selected_dataset)].copy()

    metrics = sorted(subset["metric_name"].dropna().unique()) if "metric_name" in subset.columns else []
    selected_metrics = st.multiselect("Series", metrics, default=metrics[: min(5, len(metrics))])
    if selected_metrics:
        subset = subset.loc[subset["metric_name"].isin(selected_metrics)]

    fig = px.line(
        subset.sort_values("period"),
        x="period",
        y="value",
        color="metric_name",
        labels={"period": "Period", "value": "Value"},
        title=_chart_title(
            f"What does the EIA {selected_dataset} series show?",
            "Trading read: source-series context supports US storage, production, and price interpretation",
            "Unit: source units; source: EIA",
        ),
    )
    _plotly_chart(fig, width="stretch")
    st.dataframe(subset.sort_values("period", ascending=False), width="stretch", hide_index=True)


def _render_unavailability(unavailability: pd.DataFrame) -> None:
    st.subheader("AGSI Unavailability")
    if unavailability.empty:
        st.info("No AGSI unavailability data available.")
        return

    filtered = unavailability.copy()
    if "country" in filtered.columns:
        countries = sorted(filtered["country"].dropna().astype(str).unique())
        selected = st.multiselect("Countries", countries, default=countries[: min(8, len(countries))])
        if selected:
            filtered = filtered.loc[filtered["country"].astype(str).isin(selected)]

    if "type" in filtered.columns and "volume_twh" in filtered.columns:
        volume = filtered.copy()
        volume["volume_twh"] = pd.to_numeric(volume["volume_twh"], errors="coerce").fillna(0)
        grouped = volume.groupby(["country", "type"], dropna=False, as_index=False)["volume_twh"].sum()
        fig = px.bar(
            grouped,
            x="country",
            y="volume_twh",
            color="type",
            labels={"volume_twh": "Unavailable volume (TWh)", "country": "Country"},
            title=_chart_title(
                "Where is unavailable storage capacity concentrated?",
                "Trading read: outages can restrict injections/withdrawals even when aggregate storage looks sufficient",
                "Unit: TWh unavailable; source: AGSI unavailability",
            ),
        )
        _plotly_chart(fig, width="stretch")

    st.dataframe(filtered.sort_values("start", ascending=False), width="stretch", hide_index=True)


def _render_global_lng_terminals(terminals: pd.DataFrame) -> None:
    st.subheader("Global LNG Terminals")
    if terminals.empty:
        st.info("No global LNG terminal summary found. Use Refresh GEM LNG terminals or Rebuild global LNG terminals in the sidebar.")
        return

    frame = pd.DataFrame(add_lng_flow_labels(terminals.to_dict("records")))
    numeric_columns = [
        "operating_mtpa",
        "idled_mtpa",
        "mothballed_mtpa",
        "retired_mtpa",
        "construction_mtpa",
        "proposed_mtpa",
        "in_development_mtpa",
        "existing_capacity_mtpa",
        "future_capacity_mtpa",
        "potential_capacity_mtpa",
    ]
    for column in numeric_columns:
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce").fillna(0)

    flow_labels = sorted(frame["flow_label"].dropna().astype(str).unique())
    selected_flows = st.multiselect("Terminal role", flow_labels, default=flow_labels, key="global_lng_terminal_flow")
    if selected_flows:
        frame = frame.loc[frame["flow_label"].astype(str).isin(selected_flows)]

    country_count = frame["country"].nunique() if "country" in frame.columns else 0
    operating = frame["operating_mtpa"].sum() if "operating_mtpa" in frame.columns else 0
    future = frame["future_capacity_mtpa"].sum() if "future_capacity_mtpa" in frame.columns else 0
    existing = frame["existing_capacity_mtpa"].sum() if "existing_capacity_mtpa" in frame.columns else 0
    cols = st.columns(4)
    cols[0].metric("Countries", f"{country_count:,}")
    cols[1].metric("Operating", _format_number(operating, " mtpa"))
    cols[2].metric("Existing incl. idle", _format_number(existing, " mtpa"))
    cols[3].metric("In development", _format_number(future, " mtpa"))
    st.caption("Regasification / import terminals receive LNG and turn it back into gas. Liquefaction / export terminals convert gas into LNG for shipping.")

    map_points = pd.DataFrame(build_key_lng_terminal_map_points(frame.to_dict("records")))
    if not map_points.empty:
        fig = px.scatter_geo(
            map_points,
            lat="lat",
            lon="lon",
            color="flow_label",
            size="capacity_basis_mtpa",
            hover_name="terminal_area",
            hover_data={
                "country": True,
                "flow_label": True,
                "operating_mtpa": ":.1f",
                "future_capacity_mtpa": ":.1f",
                "capacity_basis_mtpa": ":.1f",
                "map_note": True,
                "lat": False,
                "lon": False,
            },
            labels={
                "flow_label": "Terminal role",
                "operating_mtpa": "Operating capacity (mtpa)",
                "future_capacity_mtpa": "Future pipeline (mtpa)",
                "capacity_basis_mtpa": "Operating + future (mtpa)",
                "map_note": "Map note",
            },
            projection="natural earth",
            title=_chart_title(
                "Where are the key global LNG terminal areas?",
                "Trading read: geography highlights import/export chokepoints and future capacity clusters",
                "Unit: mtpa capacity; source: GEM summary",
            ),
            color_discrete_map={
                "Regasification / import": "#6aaed6",
                "Liquefaction / export": "#e9a66f",
            },
            size_max=34,
        )
        fig.update_geos(
            showframe=False,
            showland=True,
            landcolor="#f4f6f7",
            showcountries=True,
            countrycolor="#cfd8dc",
            showcoastlines=True,
            coastlinecolor="#9aa7ad",
            showocean=True,
            oceancolor="#edf6fb",
            lataxis_showgrid=False,
            lonaxis_showgrid=False,
        )
        fig.update_traces(marker={"line": {"width": 0.8, "color": "#1f2933"}, "opacity": 0.82})
        fig.update_layout(
            legend_title_text="Terminal role",
            margin={"l": 0, "r": 0, "t": 54, "b": 0},
            height=520,
        )
        _plotly_chart(fig, width="stretch")
        st.caption("Map markers are simplified reference terminal areas, sized by country-level operating plus future capacity from the GEM summary.")

    _render_qatar_energy_lng_focus()

    top_n = st.slider("Countries shown", 5, 30, 15, key="global_lng_terminal_top_n")
    ranked = (
        frame.assign(display_capacity=frame["operating_mtpa"] + frame["future_capacity_mtpa"])
        .sort_values("display_capacity", ascending=False)
        .head(top_n)
    )
    status_columns = {
        "Operating": "operating_mtpa",
        "Construction": "construction_mtpa",
        "Proposed": "proposed_mtpa",
        "Idled": "idled_mtpa",
        "Mothballed": "mothballed_mtpa",
    }
    status_frame = ranked.melt(
        id_vars=["country", "flow_label"],
        value_vars=[column for column in status_columns.values() if column in ranked.columns],
        var_name="status",
        value_name="capacity_mtpa",
    )
    status_frame["status"] = status_frame["status"].map({value: key for key, value in status_columns.items()})
    status_frame = status_frame.loc[status_frame["capacity_mtpa"] > 0]
    if not status_frame.empty:
        fig = px.bar(
            status_frame,
            y="country",
            x="capacity_mtpa",
            color="status",
            facet_col="flow_label",
            orientation="h",
            labels={"country": "Country", "capacity_mtpa": "Capacity (mtpa)", "status": "Status", "flow_label": "Terminal role"},
            title=_chart_title(
                "Which countries hold operating and future LNG terminal capacity?",
                "Trading read: capacity status identifies supply growth and regas flexibility by country",
                "Unit: mtpa; source: GEM summary",
            ),
            color_discrete_map={
                "Operating": "#7fb3d5",
                "Construction": "#a9dfbf",
                "Proposed": "#f9d5a7",
                "Idled": "#c7c7c7",
                "Mothballed": "#d7bde2",
            },
        )
        fig.update_layout(barmode="stack")
        _plotly_chart(fig, width="stretch")

    projection_frame = ranked.melt(
        id_vars=["country", "flow_label"],
        value_vars=["existing_capacity_mtpa", "future_capacity_mtpa"],
        var_name="capacity_stage",
        value_name="capacity_mtpa",
    )
    projection_frame["capacity_stage"] = projection_frame["capacity_stage"].map(
        {
            "existing_capacity_mtpa": "Existing capacity",
            "future_capacity_mtpa": "Future pipeline",
        }
    )
    projection_frame = projection_frame.loc[projection_frame["capacity_mtpa"] > 0]
    if not projection_frame.empty:
        fig = px.bar(
            projection_frame,
            x="country",
            y="capacity_mtpa",
            color="capacity_stage",
            facet_col="flow_label",
            labels={"country": "Country", "capacity_mtpa": "Capacity (mtpa)", "capacity_stage": "Stage", "flow_label": "Terminal role"},
            title=_chart_title(
                "How much LNG capability is operating versus future pipeline?",
                "Trading read: separates current import/export capability from expansion risk",
                "Unit: mtpa; source: GEM summary",
            ),
            color_discrete_map={"Existing capacity": "#8ecae6", "Future pipeline": "#ffb703"},
        )
        _plotly_chart(fig, width="stretch")

    operations_columns = [
        "country",
        "flow_label",
        "terminal_role",
        "operating_mtpa",
        "idled_mtpa",
        "mothballed_mtpa",
        "retired_mtpa",
        "construction_mtpa",
        "proposed_mtpa",
        "future_capacity_mtpa",
        "potential_capacity_mtpa",
    ]
    st.dataframe(
        frame[[column for column in operations_columns if column in frame.columns]]
        .sort_values("potential_capacity_mtpa", ascending=False),
        width="stretch",
        hide_index=True,
    )
    st.caption(
        "Source: Global Energy Monitor Global Gas Infrastructure Tracker LNG terminal country summary tables, September 2025 release. "
        "This page uses local CSV snapshots; it is not a live terminal operations feed."
    )


def _render_china_gas(china_gas: pd.DataFrame, china_flows: pd.DataFrame, china_hubs: pd.DataFrame) -> None:
    st.subheader("China Gas Infrastructure")
    if china_gas.empty:
        st.info("No China gas infrastructure summary found. Use Refresh China gas infrastructure or Rebuild China gas infrastructure in the sidebar.")
        return

    frame = china_gas.copy()
    frame["value"] = pd.to_numeric(frame.get("value"), errors="coerce").fillna(0)

    storage_capacity = _china_metric_value(frame, "Underground gas storage", "Storage capacity", "Operating", "Tcf")
    storage_additions = _china_metric_value(frame, "Underground gas storage", "Storage capacity additions by 2028", "Under construction", "Tcf")
    production = _china_metric_value(frame, "Domestic gas production", "Natural gas production", "Annual 2023", "Tcf/year")
    lng_capacity = _china_metric_value(frame, "LNG regasification terminals", "Terminal capacity", "Operating", "mtpa")
    pipeline_km = _china_metric_value(frame, "Gas transmission pipelines", "Pipeline length", "Operating", "km")
    cols = st.columns(5)
    cols[0].metric("UGS Capacity", _format_number(storage_capacity, " Tcf"))
    cols[1].metric("UGS Additions by 2028", _format_number(storage_additions, " Tcf"))
    cols[2].metric("Domestic Production", _format_number(production, " Tcf/y"))
    cols[3].metric("LNG Regas Capacity", _format_number(lng_capacity, " mtpa"))
    cols[4].metric("Operating Pipelines", _format_number(pipeline_km, " km"))
    st.caption("China storage metrics are public benchmark capacity references, not live gas-in-storage inventory. Terminal and pipeline capacity snapshots come from GEM public summary tables.")

    _render_china_gas_flows(china_flows)

    storage = frame.loc[
        (frame["category"] == "Underground gas storage")
        & (frame["unit"] == "Tcf")
        & frame["metric"].isin(["Storage capacity", "Storage capacity additions by 2028"])
    ].copy()
    if not storage.empty:
        storage["display_metric"] = storage["metric"].replace(
            {
                "Storage capacity": "Operating capacity",
                "Storage capacity additions by 2028": "Under-construction additions",
            }
        )
        fig = px.bar(
            storage,
            x="display_metric",
            y="value",
            color="status",
            labels={"display_metric": "Storage metric", "value": "Capacity (Tcf)", "status": "Status"},
            title=_chart_title(
                "How large is China's public storage-capacity reference?",
                "Trading read: capacity benchmark frames seasonal flexibility, not live inventory",
                "Unit: bcm; source: public infrastructure references",
            ),
            color_discrete_map={"Operating": "#7fb3d5", "Under construction": "#a9dfbf"},
        )
        _plotly_chart(fig, width="stretch")

    lng = frame.loc[
        (frame["category"] == "LNG regasification terminals")
        & (frame["metric"] == "Terminal capacity")
        & (frame["unit"] == "mtpa")
    ].copy()
    if not lng.empty:
        fig = px.bar(
            lng,
            x="status",
            y="value",
            color="status",
            labels={"status": "Status", "value": "Capacity (mtpa)"},
            title=_chart_title(
                "How much Chinese regas capacity is operating or under development?",
                "Trading read: regas growth shapes LNG import ceiling and coastal hub flexibility",
                "Unit: mtpa; source: public infrastructure references",
            ),
            color_discrete_map={
                "Operating": "#7fb3d5",
                "Construction": "#a9dfbf",
                "Proposed": "#f9d5a7",
                "In development": "#b8c0ff",
            },
        )
        _plotly_chart(fig, width="stretch")

    market_context = frame.loc[
        (frame["category"] == "LNG regasification terminals")
        & frame["metric"].isin(["Operating terminals", "Average terminal utilization", "Terminal capacity"])
        & frame["unit"].isin(["count", "percent", "Tcf/year"])
    ].copy()
    if not market_context.empty:
        st.dataframe(
            market_context[["metric", "status", "value", "unit", "release", "source"]],
            width="stretch",
            hide_index=True,
        )

    pipelines = frame.loc[
        (frame["category"] == "Gas transmission pipelines")
        & (frame["metric"] == "Pipeline length")
        & (frame["unit"] == "km")
    ].copy()
    if not pipelines.empty:
        pipelines = pipelines.sort_values("value", ascending=True)
        fig = px.bar(
            pipelines,
            y="status",
            x="value",
            color="status",
            orientation="h",
            labels={"status": "Status", "value": "Pipeline length (km)"},
            title=_chart_title(
                "Where does China pipeline buildout stand by status?",
                "Trading read: transmission buildout affects inland gas deliverability and hub connectivity",
                "Unit: km; source: public infrastructure references",
            ),
            color_discrete_map={
                "Operating": "#7fb3d5",
                "Construction": "#a9dfbf",
                "Proposed": "#f9d5a7",
                "In development": "#b8c0ff",
                "Shelved": "#c7c7c7",
                "Cancelled": "#f4b6a6",
                "Retired": "#d7bde2",
            },
        )
        _plotly_chart(fig, width="stretch")

    _render_china_gas_hubs(china_hubs)

    with st.expander("China infrastructure source rows"):
        st.dataframe(
            frame.sort_values(["category", "metric", "status", "unit"]),
            width="stretch",
            hide_index=True,
        )
    st.caption(
        "Sources: EIA China Country Analysis Brief, May 2025; Global Energy Monitor Global Gas Infrastructure Tracker "
        "pipeline summary tables, November 2025 release, and LNG terminal summary tables, September 2025 release."
    )


def _render_china_gas_flows(china_flows: pd.DataFrame) -> None:
    st.subheader("China Monthly Gas Flows")
    if china_flows.empty:
        st.info("No JODI China monthly gas flow data found. Use Refresh China gas flows or Rebuild China gas flows in the sidebar.")
        return

    flows = china_flows.copy()
    flows["value_bcm"] = pd.to_numeric(flows["value_bcm"], errors="coerce").fillna(0)
    chart_start = pd.Timestamp("2016-01-01")
    chart_flows = flows.loc[flows["period"] >= chart_start].copy()
    latest_by_flow = {flow: _latest_flow_value(flows, flow) for flow in ["Domestic production", "LNG imports", "Pipeline imports", "LNG exports"]}
    cols = st.columns(4)
    cols[0].metric("Latest JODI Production", _format_number(latest_by_flow["Domestic production"][1], " bcm"))
    cols[1].metric("Latest LNG Imports", _format_number(latest_by_flow["LNG imports"][1], " bcm"))
    cols[2].metric("Latest Pipeline Imports", _format_number(latest_by_flow["Pipeline imports"][1], " bcm"))
    cols[3].metric("Latest LNG Exports", _format_number(latest_by_flow["LNG exports"][1], " bcm"))
    latest_notes = []
    for flow, (period, value) in latest_by_flow.items():
        if period is None:
            latest_notes.append(f"{flow}: not reported")
        else:
            latest_notes.append(f"{flow}: {period:%Y-%m}")
    st.caption(
        "Latest available JODI months by flow: "
        + "; ".join(latest_notes)
        + ". Monthly values are natural gas in million cubic metres converted to bcm. "
        "When JODI reports total trade and pipeline trade but not the LNG split, LNG is derived as total minus pipeline. "
        "Charts show 2016 onward."
    )

    selected_flows = [
        "Domestic production",
        "LNG imports",
        "Pipeline imports",
        "LNG exports",
        "Pipeline exports",
        "Observed demand",
        "Closing stocks",
    ]
    flow_view = chart_flows.loc[chart_flows["flow_group"].isin(selected_flows)].copy()
    if not flow_view.empty:
        fig = px.line(
            flow_view,
            x="period",
            y="value_bcm",
            color="flow_group",
            labels={"period": "Month", "value_bcm": "Volume (bcm)", "flow_group": "Flow"},
            title=_chart_title(
                "How are China gas production, trade, demand, and stocks moving?",
                "Trading read: monthly flows explain whether China is tightening LNG demand or absorbing less supply",
                "Unit: bcm/month; source: JODI",
            ),
            color_discrete_map={
                "Domestic production": "#7fb3d5",
                "LNG imports": "#e9a66f",
                "Pipeline imports": "#a9dfbf",
                "LNG exports": "#f4b6a6",
                "Pipeline exports": "#d7bde2",
                "Observed demand": "#8e9aaf",
                "Closing stocks": "#b8c0ff",
            },
        )
        _plotly_chart(fig, width="stretch")

    supply_flows = ["Domestic production", "LNG imports", "Pipeline imports"]
    export_flows = ["LNG exports", "Pipeline exports"]
    stacked = chart_flows.loc[chart_flows["flow_group"].isin(supply_flows + export_flows)].copy()
    stacked.loc[stacked["flow_group"].isin(export_flows), "value_bcm"] *= -1
    if not stacked.empty:
        fig = px.bar(
            stacked,
            x="period",
            y="value_bcm",
            color="flow_group",
            labels={"period": "Month", "value_bcm": "Supply/import positive, export negative (bcm)", "flow_group": "Flow"},
            title=_chart_title(
                "Is China relying more on LNG or pipeline gas imports?",
                "Trading read: supply mix affects JKM sensitivity and pipeline-contract flexibility",
                "Unit: bcm/month; source: JODI",
            ),
            color_discrete_map={
                "Domestic production": "#7fb3d5",
                "LNG imports": "#e9a66f",
                "Pipeline imports": "#a9dfbf",
                "LNG exports": "#f4b6a6",
                "Pipeline exports": "#d7bde2",
            },
        )
        _plotly_chart(fig, width="stretch")


def _render_china_gas_hubs(china_hubs: pd.DataFrame) -> None:
    st.subheader("China Transportation and Storage Hubs")
    if china_hubs.empty:
        st.info("No China gas hub summary found. Use Rebuild China gas hubs in the sidebar.")
        return

    hub_counts = china_hubs.groupby("hub_type", as_index=False)["hub_name"].count().rename(columns={"hub_name": "hub_count"})
    fig = px.bar(
        hub_counts,
        x="hub_type",
        y="hub_count",
        color="hub_type",
        labels={"hub_type": "Hub type", "hub_count": "Reference hubs"},
        title=_chart_title(
            "Which Chinese gas hubs anchor transport and storage flexibility?",
            "Trading read: hub coverage shows where imports, storage, and pipeline corridors intersect",
            "Unit: hub count; source: dashboard reference table",
        ),
        color_discrete_map={
            "Pipeline import corridor": "#a9dfbf",
            "LNG coastal import hub": "#e9a66f",
            "Storage hub": "#7fb3d5",
        },
    )
    _plotly_chart(fig, width="stretch")
    st.dataframe(
        china_hubs[["hub_name", "hub_type", "region", "role", "linked_assets", "analyst_note"]],
        width="stretch",
        hide_index=True,
    )


def _latest_flow_value(flows: pd.DataFrame, flow_group: str) -> tuple[pd.Timestamp | None, float]:
    matches = flows.loc[flows["flow_group"] == flow_group, ["period", "value_bcm"]].copy()
    matches = matches.loc[matches["value_bcm"] != 0]
    if matches.empty:
        return None, 0.0
    matches = matches.sort_values("period")
    latest = matches.iloc[-1]
    return latest["period"], float(latest["value_bcm"])


def _latest_signal_row(analytics: pd.DataFrame, scope: str) -> pd.Series:
    if analytics.empty or "gas_day_start" not in analytics.columns:
        return pd.Series(dtype=object)
    frame = analytics.copy()
    if "scope" in frame.columns:
        frame = frame.loc[frame["scope"].astype(str).str.upper().eq(scope.upper())]
    if frame.empty:
        return pd.Series(dtype=object)
    return _latest_row(frame, "gas_day_start")


def _target_or_latest_outlook_row(outlook: pd.DataFrame) -> pd.Series:
    if outlook.empty or "period" not in outlook.columns:
        return pd.Series(dtype=object)
    frame = outlook.dropna(subset=["period"]).sort_values("period")
    if frame.empty:
        return pd.Series(dtype=object)
    nov_targets = frame.loc[(frame["period"].dt.month == 11) & (frame["period"].dt.day == 1)]
    if not nov_targets.empty:
        return nov_targets.iloc[0]
    return frame.iloc[-1]


def _country_target_risk(country_targets: pd.DataFrame) -> dict[str, str]:
    if country_targets.empty or "target_gap_twh" not in country_targets.columns:
        return {"status": "not assessed", "bias": "not assessed", "evidence": "No country target file loaded."}
    frame = country_targets.copy()
    if "is_current_year" in frame.columns:
        frame = frame.loc[frame["is_current_year"].astype(str).str.lower().eq("true")]
    if "period" in frame.columns:
        frame = frame.dropna(subset=["period"]).sort_values("period").groupby("country", as_index=False).tail(1)
    frame["target_gap_twh"] = pd.to_numeric(frame["target_gap_twh"], errors="coerce").fillna(0)
    gaps = frame.loc[frame["target_gap_twh"] > 0].sort_values("target_gap_twh", ascending=False)
    if gaps.empty:
        return {"status": "on target", "bias": "neutral storage signal", "evidence": "No current country is below the 90% target path."}
    largest = gaps.iloc[0]
    return {
        "status": "target gap",
        "bias": "bullish winter-risk flag" if float(largest["target_gap_twh"]) > 10 else "watchlist",
        "evidence": f"{len(gaps)} countries below target path; largest gap {largest.get('country', '')}: {_format_number(largest.get('target_gap_twh'), ' TWh')}",
    }


def _freshness_risk(quality: pd.DataFrame) -> dict[str, str]:
    if quality.empty or "latest_age_days" not in quality.columns:
        return {"status": "not assessed", "bias": "not assessed", "evidence": "No data quality report loaded."}
    frame = quality.copy()
    frame["latest_age_days"] = pd.to_numeric(frame["latest_age_days"], errors="coerce")
    stale = frame.dropna(subset=["latest_age_days"]).sort_values("latest_age_days", ascending=False)
    if stale.empty:
        return {"status": "not assessed", "bias": "not assessed", "evidence": "No freshness ages available."}
    row = stale.iloc[0]
    age = float(row["latest_age_days"])
    status = "stale" if age > 7 else "fresh"
    return {
        "status": status,
        "bias": "data confidence risk" if age > 7 else "data ok",
        "evidence": f"Stalest file {row.get('source_file', 'unknown')} is {_format_number(age, ' days')} old.",
    }


def _refill_status(row: pd.Series) -> str:
    gap = pd.to_numeric(pd.Series([row.get("target_90pct_gap_twh")]), errors="coerce").iloc[0] if not row.empty else None
    if pd.isna(gap):
        return "not assessed"
    if gap <= 0:
        return "ahead of target"
    if gap < 25:
        return "on track"
    return "requires injections"


def _refill_bias(row: pd.Series) -> str:
    status = _refill_status(row)
    if status == "ahead of target":
        return "bearish storage signal"
    if status == "requires injections":
        return "bullish winter-risk flag"
    if status == "on track":
        return "neutral storage signal"
    return "not assessed"


def _data_freshness_label(quality: pd.DataFrame) -> str:
    return _freshness_risk(quality)["status"].title()


def _latest_price_signal_value(price_context: pd.DataFrame, signal: str) -> object:
    row = _latest_price_signal_row(price_context, signal)
    return row.get("value_usd_mmbtu")


def _latest_price_signal_date(price_context: pd.DataFrame, signal: str) -> str:
    row = _latest_price_signal_row(price_context, signal)
    return _balance_period(row)


def _latest_price_signal_row(price_context: pd.DataFrame, signal: str) -> pd.Series:
    if price_context.empty or not {"signal", "period"}.issubset(price_context.columns):
        return pd.Series(dtype=object)
    frame = price_context.loc[price_context["signal"].astype(str).eq(signal)].copy()
    frame["value_usd_mmbtu"] = pd.to_numeric(frame.get("value_usd_mmbtu"), errors="coerce")
    frame = frame.dropna(subset=["period", "value_usd_mmbtu"])
    if frame.empty:
        return pd.Series(dtype=object)
    return frame.sort_values("period").iloc[-1]


def _latest_region_balance(regional_balance: pd.DataFrame, region: str) -> pd.Series:
    if regional_balance.empty or not {"region", "period"}.issubset(regional_balance.columns):
        return pd.Series(dtype=object)
    frame = regional_balance.loc[regional_balance["region"].astype(str).eq(region)].copy()
    if frame.empty:
        return pd.Series(dtype=object)
    return _latest_row(frame, "period")


def _first_forecast_row(operational_forecast: pd.DataFrame) -> pd.Series:
    if operational_forecast.empty or "period" not in operational_forecast.columns:
        return pd.Series(dtype=object)
    frame = operational_forecast.dropna(subset=["period"]).sort_values("period")
    if frame.empty:
        return pd.Series(dtype=object)
    return frame.iloc[0]


def _latest_us_storage_total(us_storage: pd.DataFrame) -> pd.Series:
    if us_storage.empty or "period" not in us_storage.columns:
        return pd.Series(dtype=object)
    frame = us_storage.copy()
    if "storage_type" in frame.columns:
        frame = frame.loc[frame["storage_type"].astype(str).str.lower().eq("total")]
    if "region_code" in frame.columns:
        lower48 = frame.loc[frame["region_code"].astype(str).eq("R48")]
        if not lower48.empty:
            frame = lower48
    if frame.empty:
        return pd.Series(dtype=object)
    return _latest_row(frame, "period")


def _latest_us_production(us_production: pd.DataFrame, scenario: str) -> pd.Series:
    if us_production.empty or "period" not in us_production.columns:
        return pd.Series(dtype=object)
    frame = us_production.copy()
    if "production_metric" in frame.columns:
        dry = frame.loc[frame["production_metric"].astype(str).str.contains("Dry Production", case=False, na=False)]
        if not dry.empty:
            frame = dry
    if "scenario" in frame.columns:
        matches = frame.loc[frame["scenario"].astype(str).str.lower().eq(scenario.lower())]
        if not matches.empty:
            frame = matches
    if frame.empty:
        return pd.Series(dtype=object)
    return _latest_row(frame, "period")


def _balance_period(row: pd.Series) -> str:
    if row.empty:
        return "n/a"
    value = row.get("period")
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    return str(value)[:10] if value not in (None, "") else "n/a"


def _date_label(value: object) -> str:
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    return str(value)[:10] if value not in (None, "") else "n/a"


def _page_confidence_label(quality: pd.DataFrame, stale: pd.DataFrame) -> str:
    if quality.empty:
        return "Low - no QA file"
    if stale.empty:
        return "High"
    if len(stale) <= 2:
        return "Medium"
    return "Low"


def _page_market_regime(
    page: str,
    analytics: pd.DataFrame,
    refill_pace: pd.DataFrame,
    price_context: pd.DataFrame,
) -> str:
    latest_analytics = _latest_signal_row(analytics, "EU")
    if page == "Price Context":
        jkm_ttf = _numeric_or_none(_latest_price_signal_value(price_context, "JKM vs TTF front-month"))
        if jkm_ttf is None:
            return "price marks incomplete"
        return "Asia pull" if jkm_ttf > 0 else "Europe bid competitive"
    if page in {"EU Refill Pace", "EU Forward Balance"}:
        latest_refill = _latest_row(refill_pace, "period")
        return str(latest_refill.get("target_90_status", "not assessed"))
    if page in {"Global LNG Terminals", "China Gas", "Data Quality & Sources"}:
        return "infrastructure / data view"
    return str(latest_analytics.get("storage_signal") or latest_analytics.get("market_bias") or "not assessed")


def _numeric_or_none(value: object) -> float | None:
    number = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
    return None if pd.isna(number) else float(number)


def _china_metric_value(frame: pd.DataFrame, category: str, metric: str, status: str, unit: str) -> float:
    matches = frame.loc[
        (frame["category"] == category)
        & (frame["metric"] == metric)
        & (frame["status"] == status)
        & (frame["unit"] == unit),
        "value",
    ]
    if matches.empty:
        return 0.0
    return float(matches.iloc[0])


def _render_qatar_energy_lng_focus() -> None:
    st.subheader("QatarEnergy LNG Focus")
    summary = pd.DataFrame(
        [
            {
                "status": "Operating",
                "train_scope": "Ras Laffan existing trains excluding reported damaged units",
                "trains": 12,
                "capacity_mtpa": 64.2,
                "focus": "Effective available legacy LNG capacity after reported Train 4 and Train 6 outage.",
            },
            {
                "status": "Repairing",
                "train_scope": "Reported damaged Trains 4 and 6",
                "trains": 2,
                "capacity_mtpa": 12.8,
                "focus": "Reported 3-5 year repair timeline and force majeure exposure on affected contracts.",
            },
            {
                "status": "Under construction",
                "train_scope": "North Field East",
                "trains": 4,
                "capacity_mtpa": 32.0,
                "focus": "Four new mega trains designed to lift Qatar capacity from 77 to 110 mtpa.",
            },
            {
                "status": "Under construction",
                "train_scope": "North Field South",
                "trains": 2,
                "capacity_mtpa": 16.0,
                "focus": "Two additional mega trains to lift Qatar capacity from 110 to 126 mtpa.",
            },
        ]
    )

    cols = st.columns(4)
    cols[0].metric("Operating Trains", "12", "64.2 mtpa")
    cols[1].metric("Repairing Trains", "2", "12.8 mtpa")
    cols[2].metric("Under Construction", "6", "48.0 mtpa")
    cols[3].metric("Target Capacity", "126 mtpa")

    fig = px.bar(
        summary,
        x="status",
        y="capacity_mtpa",
        color="status",
        hover_data=["train_scope", "trains", "focus"],
        labels={"status": "Status", "capacity_mtpa": "Capacity (mtpa)"},
        title=_chart_title(
            "How much QatarEnergy LNG train capacity is operating, disrupted, or expanding?",
            "Trading read: Qatar train status affects global LNG supply availability and JKM/TTF risk",
            "Unit: mtpa; source: public QatarEnergy and market reporting references",
        ),
        color_discrete_map={
            "Operating": "#7fb3d5",
            "Repairing": "#f4b6a6",
            "Under construction": "#a9dfbf",
        },
    )
    _plotly_chart(fig, width="stretch")

    portfolio = pd.DataFrame(
        [
            {"venture": "QatarEnergy LNG N(1)", "train_scope": "Trains 1-3", "status": "Installed legacy", "trains": 3, "capacity_mtpa": 9.9},
            {"venture": "QatarEnergy LNG N(2)", "train_scope": "Trains 4-5", "status": "Installed legacy", "trains": 2, "capacity_mtpa": 15.6},
            {"venture": "QatarEnergy LNG N(3)", "train_scope": "Train 6", "status": "Installed legacy", "trains": 1, "capacity_mtpa": 7.8},
            {"venture": "QatarEnergy LNG N(4)", "train_scope": "Train 7", "status": "Installed legacy", "trains": 1, "capacity_mtpa": 7.8},
            {"venture": "QatarEnergy LNG S(1)", "train_scope": "Trains 1-2", "status": "Installed legacy", "trains": 2, "capacity_mtpa": 6.6},
            {"venture": "QatarEnergy LNG S(2)", "train_scope": "Trains 3-5", "status": "Installed legacy", "trains": 3, "capacity_mtpa": 14.1},
            {"venture": "QatarEnergy LNG S(3)", "train_scope": "Trains 6-7", "status": "Installed legacy", "trains": 2, "capacity_mtpa": 16.0},
            {"venture": "North Field East", "train_scope": "4 new mega trains", "status": "Under construction", "trains": 4, "capacity_mtpa": 32.0},
            {"venture": "North Field South", "train_scope": "2 new mega trains", "status": "Under construction", "trains": 2, "capacity_mtpa": 16.0},
        ]
    )
    st.dataframe(portfolio, width="stretch", hide_index=True)
    st.dataframe(summary, width="stretch", hide_index=True)
    st.caption(
        "Sources: QatarEnergy LNG corporate structure and operations pages for installed and expansion trains; "
        "S&P Global/The Peninsula reporting for the 2026 Train 4 and Train 6 repair case. "
        "Repair rows are reported disruption estimates, not a live plant-status feed."
    )


def _render_data_quality(quality: pd.DataFrame) -> None:
    st.subheader("Data QA")
    if quality.empty:
        st.info("No data quality report found. Use Rebuild data quality in the sidebar.")
        return

    if {"source_file", "latest_age_days"}.issubset(quality.columns):
        age = quality.copy()
        age["latest_age_days"] = pd.to_numeric(age["latest_age_days"], errors="coerce")
        age["freshness_threshold_days"] = age["source_file"].astype(str).map(FRESHNESS_THRESHOLDS_DAYS).fillna(30)
        age["freshness_status"] = age.apply(
            lambda row: "stale" if pd.notna(row.get("latest_age_days")) and row.get("latest_age_days") > row.get("freshness_threshold_days") else "fresh",
            axis=1,
        )
        fig = px.bar(
            age.sort_values("latest_age_days", ascending=False),
            x="source_file",
            y="latest_age_days",
            color="freshness_status",
            hover_data=["freshness_threshold_days", "row_count", "missing_daily_periods", "duplicate_key_rows"],
            labels={"latest_age_days": "Latest age (days)", "source_file": "File", "freshness_status": "Freshness status"},
            title=_chart_title(
                "Which sources are stale versus analyst refresh thresholds?",
                "Trading read: stale critical sources should reduce confidence in storage, spread, and refill signals",
                "Unit: days since latest data; source: data quality profile",
            ),
            color_discrete_map={"fresh": "#7aa974", "stale": "#d66a5f"},
        )
        fig.add_hline(y=7, line_color="rgba(217,164,65,0.65)", line_dash="dot", annotation_text="Daily-source watch level")
        _plotly_chart(fig, width="stretch")
        stale = age.loc[age["freshness_status"].eq("stale")].sort_values("latest_age_days", ascending=False)
        if not stale.empty:
            st.warning(
                "Stale source files: "
                + "; ".join(
                    f"{row.source_file} ({_format_number(row.latest_age_days, ' days')} old; threshold {_format_number(row.freshness_threshold_days, ' days')})"
                    for row in stale.head(8).itertuples(index=False)
                )
            )

    refresh_runs = _read_csv(PROCESSED_DIR / "refresh_runs.csv")
    refresh_nodes = _read_csv(PROCESSED_DIR / "refresh_node_runs.csv")
    if not refresh_runs.empty:
        st.subheader("Refresh Runs")
        latest_runs = refresh_runs.tail(10).sort_values("started_at_utc", ascending=False)
        st.dataframe(
            latest_runs[
                [
                    column
                    for column in [
                        "started_at_utc",
                        "target",
                        "status",
                        "duration_seconds",
                        "node_count",
                        "failed_node",
                        "error",
                    ]
                    if column in latest_runs.columns
                ]
            ],
            width="stretch",
            hide_index=True,
        )
    if not refresh_nodes.empty:
        st.subheader("Latest Refresh Node Detail")
        latest_run_id = str(refresh_runs.iloc[-1]["run_id"]) if not refresh_runs.empty and "run_id" in refresh_runs.columns else ""
        node_detail = refresh_nodes.loc[refresh_nodes["run_id"].astype(str).eq(latest_run_id)] if latest_run_id else refresh_nodes.tail(20)
        st.dataframe(node_detail, width="stretch", hide_index=True)
    st.dataframe(quality, width="stretch", hide_index=True)


def _render_data_tables(
    storage: pd.DataFrame,
    country_storage: pd.DataFrame,
    lng: pd.DataFrame,
    unavailability: pd.DataFrame,
    consolidated: pd.DataFrame,
    analytics: pd.DataFrame,
    balance: pd.DataFrame,
    demand: pd.DataFrame,
    quality: pd.DataFrame,
    outlook: pd.DataFrame,
    country_targets: pd.DataFrame,
    us_storage: pd.DataFrame,
    us_production: pd.DataFrame,
    global_lng_terminals: pd.DataFrame,
    china_gas: pd.DataFrame,
    china_flows: pd.DataFrame,
    china_hubs: pd.DataFrame,
    regional_balance: pd.DataFrame,
    refill_pace: pd.DataFrame,
    price_context: pd.DataFrame,
) -> None:
    st.subheader("Data Files")
    tables = {
        "AGSI storage": storage,
        "AGSI country storage": country_storage,
        "ALSI LNG": lng,
        "AGSI unavailability": unavailability,
        "Consolidated gas database": consolidated,
        "Storage analytics": analytics,
        "EU gas balance": balance,
        "EU demand features": demand,
        "Data quality report": quality,
        "Storage outlook": outlook,
        "Country storage targets": country_targets,
        "US storage weekly": us_storage,
        "US production projection": us_production,
        "Global LNG terminal country summary": global_lng_terminals,
        "China gas infrastructure summary": china_gas,
        "China gas flows monthly": china_flows,
        "China gas hub summary": china_hubs,
        "Regional gas balance": regional_balance,
        "EU refill pace": refill_pace,
        "Gas price context": price_context,
    }
    selected = st.selectbox("Table", list(tables))
    frame = tables[selected]
    st.write(f"{len(frame):,} rows")
    st.dataframe(frame, width="stretch", hide_index=True)
    if not frame.empty:
        st.download_button(
            "Download CSV",
            frame.to_csv(index=False).encode("utf-8"),
            file_name=f"{selected.lower().replace(' ', '_')}.csv",
            mime="text/csv",
        )


def _refresh_controls(lookback_days: int, page: str) -> None:
    start = date.today() - timedelta(days=lookback_days)
    end = date.today()
    has_gie = bool(os.environ.get("GIE_API_KEY"))
    has_eia = bool(os.environ.get("EIA_API_KEY"))

    needs_gie = page in {"EU Storage"}
    needs_eia = page in {"US Production and Storage"}
    if needs_gie and not has_gie:
        st.caption("Add GIE_API_KEY in Streamlit secrets to enable GIE refresh.")
    if needs_eia and not has_eia:
        st.caption("Add EIA_API_KEY in Streamlit secrets to enable EIA refresh.")

    dag_target = REFRESH_TARGET_BY_PAGE.get(page)
    if dag_target and st.button("Refresh this page data (DAG)"):
        _run_refresh_dag(dag_target)
        _clear_and_rerun()

    with st.expander("Advanced data operations", expanded=False):
        _advanced_refresh_controls(page, start, end, has_gie, has_eia)


def _advanced_refresh_controls(page: str, start: date, end: date, has_gie: bool, has_eia: bool) -> None:
    if page == "Global Storage":
        if st.button("Rebuild storage outlook"):
            _run_pipeline(["build-storage-outlook"])
            _clear_and_rerun()
        if st.button("Rebuild consolidated database"):
            _run_pipeline(["build-consolidated"])
            _clear_and_rerun()
        if st.button("Rebuild data quality"):
            _run_pipeline(["build-data-quality"])
            _clear_and_rerun()
    elif page == "Storage-to-Price Risk":
        if st.button("Refresh public price marks"):
            _run_pipeline(["pull-public-price-marks"])
            _run_pipeline(["build-price-context"])
            _clear_and_rerun()
        if st.button("Rebuild analytics"):
            _run_pipeline(["build-analytics"])
            _clear_and_rerun()
        if st.button("Rebuild EU refill pace"):
            _run_pipeline(["build-refill-pace"])
            _clear_and_rerun()
        if st.button("Rebuild country targets"):
            _run_pipeline(["build-country-storage-targets"])
            _clear_and_rerun()
        if st.button("Rebuild price context"):
            _run_pipeline(["build-price-context"])
            _clear_and_rerun()
        if st.button("Rebuild data quality"):
            _run_pipeline(["build-data-quality"])
            _clear_and_rerun()
    elif page == "Regional Gas Balance":
        if st.button("Rebuild regional balance"):
            _run_pipeline(["build-regional-balance"])
            _clear_and_rerun()
        if st.button("Rebuild EU balance"):
            _run_pipeline(["build-balance"])
            _run_pipeline(["build-regional-balance"])
            _clear_and_rerun()
        if st.button("Rebuild US production"):
            _run_pipeline(["build-us-production"])
            _clear_and_rerun()
        if st.button("Rebuild China gas flows"):
            _run_pipeline(["build-china-gas-flows"])
            _clear_and_rerun()
        if st.button("Rebuild data quality"):
            _run_pipeline(["build-data-quality"])
            _clear_and_rerun()
    elif page == "EU Forward Balance":
        if st.button("Refresh ENTSOG flows"):
            _run_pipeline(["pull-entsog-flows", "--from", str(start), "--to", str(end)])
            _run_pipeline(["build-operational-forecast"])
            _run_pipeline(["build-data-quality"])
            _clear_and_rerun()
        if st.button("Refresh ECMWF weather forecast"):
            _run_pipeline(["pull-weather-forecast"])
            _run_pipeline(["build-operational-forecast"])
            _run_pipeline(["build-data-quality"])
            _clear_and_rerun()
        if st.button("Rebuild EU operational forecast"):
            _run_pipeline(["build-operational-forecast"])
            _run_pipeline(["build-data-quality"])
            _clear_and_rerun()
        if st.button("Rebuild EU balance"):
            _run_pipeline(["build-balance"])
            _run_pipeline(["build-regional-balance"])
            _clear_and_rerun()
    elif page == "EU Storage":
        if st.button("Refresh GIE EU storage", disabled=not has_gie):
            _run_pipeline(["pull-storage", "--type", "eu", "--from", str(start), "--to", str(end)])
            _clear_and_rerun()
        if st.button("Refresh GIE EU LNG", disabled=not has_gie):
            _run_pipeline(["pull-lng", "--type", "eu", "--from", str(start), "--to", str(end)])
            _clear_and_rerun()
        if st.button("Refresh GIE country storage", disabled=not has_gie):
            _run_pipeline(["pull-storage-countries", "--from", str(start), "--to", str(end)])
            _run_pipeline(["build-country-storage-targets"])
            _clear_and_rerun()
        if st.button("Rebuild analytics"):
            _run_pipeline(["build-analytics"])
            _clear_and_rerun()
        if st.button("Rebuild EU balance"):
            _run_pipeline(["build-balance"])
            _run_pipeline(["build-regional-balance"])
            _clear_and_rerun()
        if st.button("Rebuild demand features"):
            _run_pipeline(["build-demand-features"])
            _clear_and_rerun()
        if st.button("Import country storage"):
            _run_pipeline(["import-country-storage"])
            _clear_and_rerun()
        if st.button("Rebuild country targets"):
            _run_pipeline(["build-country-storage-targets"])
            _clear_and_rerun()
        if st.button("Rebuild data quality"):
            _run_pipeline(["build-data-quality"])
            _clear_and_rerun()
    elif page == "US Production and Storage":
        if st.button("Refresh EIA US production", disabled=not has_eia):
            start_month = f"{start.year}-{start.month:02d}"
            end_month = f"{end.year}-{end.month:02d}"
            _run_pipeline(
                [
                    "pull-eia",
                    "--route",
                    "natural-gas/prod/sum",
                    "--frequency",
                    "monthly",
                    "--from",
                    start_month,
                    "--to",
                    end_month,
                    "--out-name",
                    "eia_natural_gas_production_monthly.csv",
                ]
            )
            _run_pipeline(["build-us-production"])
            _clear_and_rerun()
        if st.button("Rebuild US storage"):
            _run_pipeline(["build-us-storage"])
            _clear_and_rerun()
        if st.button("Rebuild US production"):
            _run_pipeline(["build-us-production"])
            _clear_and_rerun()
        if st.button("Rebuild data quality"):
            _run_pipeline(["build-data-quality"])
            _clear_and_rerun()
    elif page == "EU Refill Pace":
        if st.button("Rebuild EU refill pace"):
            _run_pipeline(["build-refill-pace"])
            _clear_and_rerun()
        if st.button("Rebuild analytics"):
            _run_pipeline(["build-analytics"])
            _clear_and_rerun()
        if st.button("Rebuild data quality"):
            _run_pipeline(["build-data-quality"])
            _clear_and_rerun()
    elif page == "Price Context":
        if st.button("Refresh public price marks"):
            _run_pipeline(["pull-public-price-marks"])
            _run_pipeline(["build-price-context"])
            _clear_and_rerun()
        if st.button("Rebuild price context"):
            _run_pipeline(["build-price-context"])
            _clear_and_rerun()
        if st.button("Rebuild data quality"):
            _run_pipeline(["build-data-quality"])
            _clear_and_rerun()
    elif page == "Global LNG Terminals":
        if st.button("Refresh GEM LNG terminals"):
            _run_pipeline(["pull-global-lng-terminals"])
            _run_pipeline(["build-global-lng-terminals"])
            _clear_and_rerun()
        if st.button("Rebuild global LNG terminals"):
            _run_pipeline(["build-global-lng-terminals"])
            _clear_and_rerun()
        if st.button("Rebuild data quality"):
            _run_pipeline(["build-data-quality"])
            _clear_and_rerun()
    elif page == "China Gas":
        if st.button("Refresh China gas infrastructure"):
            _run_pipeline(["pull-china-gas-infrastructure"])
            _run_pipeline(["build-china-gas-infrastructure"])
            _clear_and_rerun()
        if st.button("Refresh China gas flows"):
            _run_pipeline(["pull-china-gas-flows"])
            _run_pipeline(["build-china-gas-flows"])
            _clear_and_rerun()
        if st.button("Rebuild China gas infrastructure"):
            _run_pipeline(["build-china-gas-infrastructure"])
            _clear_and_rerun()
        if st.button("Rebuild China gas flows"):
            _run_pipeline(["build-china-gas-flows"])
            _clear_and_rerun()
        if st.button("Rebuild China gas hubs"):
            _run_pipeline(["build-china-gas-hubs"])
            _clear_and_rerun()
        if st.button("Rebuild data quality"):
            _run_pipeline(["build-data-quality"])
            _clear_and_rerun()
    elif page == "Trading Signal Monitor":
        if st.button("Rebuild analytics"):
            _run_pipeline(["build-analytics"])
            _clear_and_rerun()
        if st.button("Rebuild storage outlook"):
            _run_pipeline(["build-storage-outlook"])
            _clear_and_rerun()
        if st.button("Rebuild country targets"):
            _run_pipeline(["build-country-storage-targets"])
            _clear_and_rerun()
        if st.button("Rebuild data quality"):
            _run_pipeline(["build-data-quality"])
            _clear_and_rerun()
    elif page == "Data Quality & Sources":
        if st.button("Rebuild data quality"):
            _run_pipeline(["build-data-quality"])
            _clear_and_rerun()


def _run_pipeline(args: list[str]) -> None:
    command = [
        sys.executable,
        "-m",
        "europe_gas_pipeline.cli",
        "--config",
        str(CONFIG_PATH),
        *args,
    ]
    with st.spinner("Running pipeline..."):
        result = subprocess.run(
            command,
            cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(SRC)},
            text=True,
            capture_output=True,
            check=False,
        )
    if result.returncode == 0:
        st.success(result.stdout.strip() or "Pipeline completed.")
    else:
        st.error(result.stderr.strip() or result.stdout.strip() or "Pipeline failed.")


def _run_refresh_dag(target: str) -> None:
    _run_pipeline(["refresh-dag", "--target", target])


def _clear_and_rerun() -> None:
    _read_csv.clear()
    st.rerun()


def _filter_by_scope_and_date(frame: pd.DataFrame, date_column: str, key_prefix: str) -> pd.DataFrame:
    filtered = frame.copy()
    if "scope" in filtered.columns:
        scopes = sorted(filtered["scope"].dropna().astype(str).unique())
        selected_scopes = st.multiselect(
            "Scope",
            scopes,
            default=scopes[: min(6, len(scopes))],
            key=f"{key_prefix}_scope",
        )
        if selected_scopes:
            filtered = filtered.loc[filtered["scope"].astype(str).isin(selected_scopes)]

    if date_column in filtered.columns and filtered[date_column].notna().any():
        min_date = filtered[date_column].min().date()
        max_date = filtered[date_column].max().date()
        selected_range = st.date_input(
            "Date range",
            value=(min_date, max_date),
            min_value=min_date,
            max_value=max_date,
            key=f"{key_prefix}_date_range",
        )
        if isinstance(selected_range, tuple) and len(selected_range) == 2:
            start, end = selected_range
            filtered = filtered.loc[
                (filtered[date_column] >= pd.Timestamp(start))
                & (filtered[date_column] <= pd.Timestamp(end))
            ]
    return filtered


def _latest_row(frame: pd.DataFrame, date_column: str) -> pd.Series:
    if frame.empty or date_column not in frame.columns:
        return pd.Series(dtype="object")
    ordered = frame.dropna(subset=[date_column]).sort_values(date_column)
    if ordered.empty:
        return pd.Series(dtype="object")
    return ordered.iloc[-1]


def _format_number(value: object, suffix: str = "") -> str:
    number = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
    if pd.isna(number):
        return "n/a"
    return f"{number:,.2f}{suffix}"


def _numeric_value(value: object) -> float:
    number = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
    return 0.0 if pd.isna(number) else float(number)


def _first_number(*values: object) -> object:
    for value in values:
        number = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
        if not pd.isna(number):
            return number
    return None


def _metric_label(metric: str) -> str:
    return METRIC_LABELS.get(metric, metric.replace("_", " ").title())


if __name__ == "__main__":
    main()
