from __future__ import annotations

from typing import Any

from europe_gas_pipeline.io import parse_float


RISK_SIGNAL_FIELDS = [
    "signal",
    "status",
    "bias",
    "risk_score",
    "evidence",
    "interpretation",
    "data_type",
    "confidence",
]


def build_storage_price_risk_signals(
    analytics_rows: list[dict[str, Any]],
    refill_rows: list[dict[str, Any]],
    country_target_rows: list[dict[str, Any]],
    price_context_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    storage = _storage_regime_signal(analytics_rows)
    refill = _refill_signal(refill_rows)
    country = _country_stress_signal(country_target_rows)
    price = _price_pull_signal(price_context_rows)
    score = sum(parse_float(row.get("risk_score")) or 0.0 for row in [storage, refill, country, price])
    final = _final_signal(score, [storage, refill, country, price])
    return [storage, refill, country, price, final]


def _storage_regime_signal(rows: list[dict[str, Any]]) -> dict[str, Any]:
    row = _latest_row([item for item in rows if str(item.get("scope", "")).upper() == "EU"], "gas_day_start")
    status = str(row.get("storage_signal", "not assessed"))
    bias = str(row.get("market_bias", "not assessed")).replace("storage signal", "TTF risk")
    score = 0.0
    if "below seasonal" in status:
        score = 1.5
    elif "above seasonal" in status:
        score = -1.5
    elif "comfortable" in status:
        score = -0.5
    evidence = (
        f"{_fmt(row.get('gas_in_storage_vs_seasonal_twh'))} TWh vs 5Y avg; "
        f"{_fmt(row.get('storage_percentile_rank'))} percentile"
    )
    return _signal(
        "EU storage regime",
        status,
        bias,
        score,
        evidence,
        row.get("trading_implication", "Storage position is the core winter-risk anchor for TTF."),
        "Actual + derived seasonal",
        "high" if row else "low",
    )


def _refill_signal(rows: list[dict[str, Any]]) -> dict[str, Any]:
    row = _latest_row(rows, "period")
    status = str(row.get("target_90_status", "not assessed"))
    miss_probability = parse_float(row.get("baseline_target_miss_probability"))
    score = 0.0
    if status == "requires faster injections":
        score = 1.25
    elif status == "on track":
        score = -0.5
    elif status == "target met":
        score = -1.0
    if miss_probability is not None:
        score += max(min(miss_probability, 1.0), 0.0)
    evidence = (
        f"30D pace {_fmt(row.get('net_injection_30d_twh_d'))} TWh/d vs "
        f"{_fmt(row.get('required_90_twh_d'))} TWh/d required to 90%"
    )
    return _signal(
        "EU refill trajectory",
        status,
        "bullish TTF risk" if score > 0.5 else "bearish TTF risk" if score < -0.5 else "neutral",
        round(score, 2),
        evidence,
        "Weak refill pace raises sensitivity to LNG diversion, outages, and early winter demand.",
        "Derived target rule",
        "medium" if row else "low",
    )


def _country_stress_signal(rows: list[dict[str, Any]]) -> dict[str, Any]:
    current = [row for row in rows if str(row.get("is_current_year", "")).lower() == "true"]
    latest = _latest_by_group(current, "country", "period")
    ranked = sorted(latest, key=lambda row: parse_float(row.get("country_risk_score")) or 0.0, reverse=True)
    high_risk = [row for row in ranked if str(row.get("country_refill_status")) == "high refill risk"]
    top = ranked[:3]
    total_gap = sum(parse_float(row.get("target_gap_twh")) or 0.0 for row in top)
    score = min(len(high_risk) * 0.5 + total_gap / 100, 1.75) if top else 0.0
    names = ", ".join(str(row.get("name") or row.get("country")) for row in top) if top else "not assessed"
    status = "high country stress" if high_risk else "watch" if top else "not assessed"
    return _signal(
        "Country storage stress",
        status,
        "bullish TTF risk" if score > 0.75 else "neutral",
        round(score, 2),
        f"Highest contributors: {names}; top-3 gap {_fmt(total_gap)} TWh",
        "Country gaps show where refill pressure can become policy, infrastructure, or regional balancing pressure.",
        "Actual + target rule",
        "medium" if top else "low",
    )


def _price_pull_signal(rows: list[dict[str, Any]]) -> dict[str, Any]:
    latest = _latest_by_group(rows, "signal", "period")
    values = {str(row.get("signal")): parse_float(row.get("value_usd_mmbtu")) for row in latest}
    ttf_hh = values.get("TTF-HH front-month spread")
    jkm_ttf = values.get("JKM vs TTF front-month")
    score = 0.0
    status = "price marks incomplete"
    evidence_parts = []
    if ttf_hh is not None:
        evidence_parts.append(f"TTF-HH {_fmt(ttf_hh)} $/MMBtu")
        if ttf_hh < 4:
            score += 0.75
            status = "weak Europe LNG pull"
        elif ttf_hh > 7:
            score -= 0.5
            status = "Europe LNG pull supportive"
    if jkm_ttf is not None:
        evidence_parts.append(f"JKM-TTF {_fmt(jkm_ttf)} $/MMBtu")
        if jkm_ttf > 1:
            score += 1.0
            status = "Asia premium / Europe competition"
        elif jkm_ttf < -1:
            score -= 0.5
            status = "Europe premium / LNG pull"
    return _signal(
        "LNG price pull",
        status,
        "bullish TTF risk" if score > 0.5 else "bearish TTF risk" if score < -0.5 else "neutral",
        round(score, 2),
        "; ".join(evidence_parts) if evidence_parts else "TTF/JKM optional marks unavailable; Henry Hub alone cannot define LNG arb.",
        "Price spreads contextualize whether Europe is likely to attract flexible LNG or compete with Asia.",
        "Market price context",
        "medium" if evidence_parts else "low",
    )


def _final_signal(score: float, components: list[dict[str, Any]]) -> dict[str, Any]:
    if score >= 3:
        status = "high bullish risk"
        bias = "bullish TTF winter risk"
    elif score >= 1:
        status = "watch bullish risk"
        bias = "modestly bullish TTF risk"
    elif score <= -2:
        status = "bearish storage/price risk"
        bias = "bearish TTF risk"
    else:
        status = "balanced"
        bias = "neutral"
    evidence = "; ".join(f"{row['signal']}: {row['status']}" for row in components)
    return _signal(
        "TTF winter risk read",
        status,
        bias,
        round(score, 2),
        evidence,
        "Composite read from storage, refill trajectory, country stress, and LNG price-pull context. It is directional market risk, not a price forecast.",
        "Interpretation",
        "medium",
    )


def _signal(
    signal: str,
    status: str,
    bias: str,
    risk_score: float,
    evidence: str,
    interpretation: str,
    data_type: str,
    confidence: str,
) -> dict[str, Any]:
    return {
        "signal": signal,
        "status": status,
        "bias": bias,
        "risk_score": risk_score,
        "evidence": evidence,
        "interpretation": interpretation,
        "data_type": data_type,
        "confidence": confidence,
    }


def _latest_row(rows: list[dict[str, Any]], date_field: str) -> dict[str, Any]:
    rows = [row for row in rows if row.get(date_field)]
    return sorted(rows, key=lambda row: str(row.get(date_field)))[-1] if rows else {}


def _latest_by_group(rows: list[dict[str, Any]], group_field: str, date_field: str) -> list[dict[str, Any]]:
    output: dict[str, dict[str, Any]] = {}
    for row in sorted(rows, key=lambda item: str(item.get(date_field, ""))):
        key = str(row.get(group_field, ""))
        if key:
            output[key] = row
    return list(output.values())


def _fmt(value: Any) -> str:
    parsed = parse_float(value)
    return "n/a" if parsed is None else f"{parsed:.2f}"
