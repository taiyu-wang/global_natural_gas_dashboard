from __future__ import annotations

import json
from typing import Any


STORAGE_FIELDS = [
    "scope",
    "country",
    "company_eic",
    "facility_eic",
    "name",
    "code",
    "type",
    "gas_day_start",
    "updated_at",
    "gas_in_storage_twh",
    "consumption_twh",
    "consumption_full_pct",
    "injection_gwh_d",
    "withdrawal_gwh_d",
    "net_withdrawal_gwh_d",
    "working_gas_volume_twh",
    "injection_capacity_gwh_d",
    "withdrawal_capacity_gwh_d",
    "contracted_capacity_twh",
    "available_capacity_twh",
    "covered_capacity_pct",
    "full_pct",
    "status",
    "trend",
    "info_json",
]

LNG_FIELDS = [
    "scope",
    "country",
    "company_eic",
    "facility_eic",
    "name",
    "code",
    "type",
    "gas_day_start",
    "updated_at",
    "inventory_lng_1000_m3",
    "inventory_gwh",
    "sendout_gwh_d",
    "dtmi_lng_1000_m3",
    "dtmi_gwh",
    "dtrs_gwh_d",
    "contracted_capacity_gwh_d",
    "available_capacity_gwh_d",
    "covered_capacity_pct",
    "status",
    "info_json",
]

UNAVAILABILITY_FIELDS = [
    "dataset",
    "published",
    "country",
    "company_name",
    "company_eic",
    "facility_name",
    "facility_eic",
    "start",
    "end",
    "volume_twh",
    "injection_gwh_d",
    "withdrawal_gwh_d",
    "capacity_gwh_d",
    "description",
    "end_flag",
    "type",
]

IIP_FIELDS = [
    "submitted",
    "published",
    "message_id",
    "message_type",
    "report_type",
    "unavailability_type",
    "status",
    "from",
    "to",
    "duration",
    "reporting_entity_name",
    "reporting_entity_code",
    "reporting_entity_type",
    "market_participant_name",
    "market_participant_code",
    "asset_name",
    "asset_code",
    "direction",
    "unavailable_capacity",
    "unavailable_unit",
    "available_capacity",
    "available_unit",
    "technical_capacity",
    "technical_unit",
    "balancing_zone_name",
    "balancing_zone_code",
    "unavailability_reason",
    "remarks",
]

NEWS_FIELDS = ["url", "start_at", "end_at", "title", "summary", "details", "entities_json"]
ABOUT_FIELDS = [
    "platform",
    "record_type",
    "country",
    "company_type",
    "company_eic",
    "company_name",
    "company_short_name",
    "facility_type",
    "facility_eic",
    "facility_name",
    "facility_country",
    "operational_start_date",
    "operational_end_date",
    "url",
]


def normalize_storage(rows: list[dict[str, Any]], scope: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for row in rows:
        normalized.append(
            {
                "scope": scope,
                "country": params.get("country") or row.get("country") or "",
                "company_eic": params.get("company") or "",
                "facility_eic": params.get("facility") or "",
                "name": row.get("name", ""),
                "code": row.get("code", ""),
                "type": row.get("type", ""),
                "gas_day_start": row.get("gasDayStart", ""),
                "updated_at": row.get("updatedAt", ""),
                "gas_in_storage_twh": row.get("gasInStorage", ""),
                "consumption_twh": row.get("consumption", ""),
                "consumption_full_pct": row.get("consumptionFull", ""),
                "injection_gwh_d": row.get("injection", ""),
                "withdrawal_gwh_d": row.get("withdrawal", ""),
                "net_withdrawal_gwh_d": row.get("netWithdrawal", ""),
                "working_gas_volume_twh": row.get("workingGasVolume", ""),
                "injection_capacity_gwh_d": row.get("injectionCapacity", ""),
                "withdrawal_capacity_gwh_d": row.get("withdrawalCapacity", ""),
                "contracted_capacity_twh": row.get("contractedCapacity", ""),
                "available_capacity_twh": row.get("availableCapacity", ""),
                "covered_capacity_pct": row.get("coveredCapacity", ""),
                "full_pct": row.get("full", ""),
                "status": row.get("status", ""),
                "trend": row.get("trend", ""),
                "info_json": _json(row.get("info")),
            }
        )
    return normalized


def normalize_lng(rows: list[dict[str, Any]], scope: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for row in rows:
        inventory = row.get("inventory") if isinstance(row.get("inventory"), dict) else {}
        dtmi = row.get("dtmi") if isinstance(row.get("dtmi"), dict) else {}
        normalized.append(
            {
                "scope": scope,
                "country": params.get("country") or row.get("country") or "",
                "company_eic": params.get("company") or "",
                "facility_eic": params.get("facility") or "",
                "name": row.get("name", ""),
                "code": row.get("code", ""),
                "type": row.get("type", ""),
                "gas_day_start": row.get("gasDayStart", ""),
                "updated_at": row.get("updatedAt", ""),
                "inventory_lng_1000_m3": inventory.get("lng", ""),
                "inventory_gwh": inventory.get("gwh", ""),
                "sendout_gwh_d": row.get("sendOut", ""),
                "dtmi_lng_1000_m3": dtmi.get("lng", ""),
                "dtmi_gwh": dtmi.get("gwh", ""),
                "dtrs_gwh_d": row.get("dtrs", ""),
                "contracted_capacity_gwh_d": row.get("contractedCapacity", ""),
                "available_capacity_gwh_d": row.get("availableCapacity", ""),
                "covered_capacity_pct": row.get("coveredCapacity", ""),
                "status": row.get("status", ""),
                "info_json": _json(row.get("info")),
            }
        )
    return normalized


def normalize_unavailability(rows: list[dict[str, Any]], dataset: str) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for row in rows:
        country = row.get("country") if isinstance(row.get("country"), dict) else {}
        company = row.get("company") if isinstance(row.get("company"), dict) else {}
        facility = row.get("facility") if isinstance(row.get("facility"), dict) else {}
        normalized.append(
            {
                "dataset": dataset,
                "published": row.get("published", ""),
                "country": country.get("code", ""),
                "company_name": company.get("name", ""),
                "company_eic": company.get("eic", ""),
                "facility_name": facility.get("name", ""),
                "facility_eic": facility.get("eic", ""),
                "start": row.get("start", ""),
                "end": row.get("end", ""),
                "volume_twh": row.get("volume", ""),
                "injection_gwh_d": row.get("injection", ""),
                "withdrawal_gwh_d": row.get("withdrawal", ""),
                "capacity_gwh_d": row.get("capacity", ""),
                "description": row.get("description", ""),
                "end_flag": row.get("end_flag", ""),
                "type": row.get("type", ""),
            }
        )
    return normalized


def normalize_iip(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for row in rows:
        reporting = _dict(row.get("reportingEntity"))
        message = _dict(row.get("message"))
        participant = _dict(row.get("marketParticipant"))
        asset = _dict(row.get("asset"))
        unavailable = _dict(row.get("unavailable"))
        available = _dict(row.get("available"))
        technical = _dict(row.get("technical"))
        zone = _dict(row.get("balancingZone"))
        normalized.append(
            {
                "submitted": row.get("submitted", ""),
                "published": row.get("published", row.get("Published", "")),
                "message_id": message.get("messageId", ""),
                "message_type": message.get("messageType", ""),
                "report_type": message.get("reportType", ""),
                "unavailability_type": message.get("unavailabilityType", ""),
                "status": row.get("status", ""),
                "from": row.get("from", ""),
                "to": row.get("to", ""),
                "duration": row.get("duration", ""),
                "reporting_entity_name": reporting.get("name", ""),
                "reporting_entity_code": reporting.get("code", ""),
                "reporting_entity_type": reporting.get("type", ""),
                "market_participant_name": participant.get("name", ""),
                "market_participant_code": participant.get("code", ""),
                "asset_name": asset.get("name", ""),
                "asset_code": asset.get("code", ""),
                "direction": row.get("direction", ""),
                "unavailable_capacity": unavailable.get("capacity", ""),
                "unavailable_unit": unavailable.get("unit", ""),
                "available_capacity": available.get("capacity", ""),
                "available_unit": available.get("unit", ""),
                "technical_capacity": technical.get("capacity", ""),
                "technical_unit": technical.get("unit", ""),
                "balancing_zone_name": zone.get("name", ""),
                "balancing_zone_code": zone.get("code", ""),
                "unavailability_reason": row.get("unavailabilityReason", ""),
                "remarks": row.get("remarks", ""),
            }
        )
    return normalized


def normalize_news(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "url": row.get("url", ""),
            "start_at": row.get("start_at", ""),
            "end_at": row.get("end_at", ""),
            "title": row.get("title", ""),
            "summary": row.get("summary", ""),
            "details": row.get("details", ""),
            "entities_json": _json(row.get("entities")),
        }
        for row in rows
    ]


def normalize_about_listing(rows: list[dict[str, Any]], platform: str) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for row in rows:
        company = {
            "platform": platform,
            "record_type": "company",
            "country": row.get("country", ""),
            "company_type": row.get("type", ""),
            "company_eic": row.get("eic", ""),
            "company_name": row.get("name", ""),
            "company_short_name": row.get("short_name", ""),
            "facility_type": "",
            "facility_eic": "",
            "facility_name": "",
            "facility_country": "",
            "operational_start_date": "",
            "operational_end_date": "",
            "url": row.get("url", ""),
        }
        normalized.append(company)
        facilities = row.get("facilities") if isinstance(row.get("facilities"), list) else []
        for facility in facilities:
            if not isinstance(facility, dict):
                continue
            normalized.append(
                {
                    "platform": platform,
                    "record_type": "facility",
                    "country": row.get("country", ""),
                    "company_type": row.get("type", ""),
                    "company_eic": row.get("eic", ""),
                    "company_name": row.get("name", ""),
                    "company_short_name": row.get("short_name", ""),
                    "facility_type": facility.get("type", ""),
                    "facility_eic": facility.get("eic", ""),
                    "facility_name": facility.get("name", ""),
                    "facility_country": facility.get("country", ""),
                    "operational_start_date": facility.get("operational_start_date", ""),
                    "operational_end_date": facility.get("operational_end_date", ""),
                    "url": facility.get("url", ""),
                }
            )
    return normalized


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _json(value: Any) -> str:
    return json.dumps(value or [], ensure_ascii=True, sort_keys=True)
