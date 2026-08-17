"""Data-quality rules for station and charging-point records."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from .config import VALID_BUNDESLAENDER, PipelineConfig
from .utils import clean, parse_decimal, parse_german_date, parse_int


@dataclass(frozen=True)
class QualityIssue:
    run_id: str
    issue_id: str
    entity_scope: str
    station_id: str
    charging_point_position: int | str
    rule_code: str
    severity: str
    source_field: str
    source_value: str
    description: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def make_issue(
    run_id: str,
    sequence: int,
    scope: str,
    station_id: str,
    position: int | str,
    rule: str,
    severity: str,
    field: str,
    value: Any,
    description: str,
) -> QualityIssue:
    return QualityIssue(
        run_id=run_id,
        issue_id=f"{run_id}-{sequence:09d}",
        entity_scope=scope,
        station_id=station_id,
        charging_point_position=position,
        rule_code=rule,
        severity=severity,
        source_field=field,
        source_value=clean(value)[:500],
        description=description,
    )


def station_issues(
    row: dict[str, str],
    config: PipelineConfig,
    run_id: str,
    start_sequence: int,
    source_update_date: date | None,
) -> list[QualityIssue]:
    station_id = clean(row.get("Ladeeinrichtungs-ID"))
    findings: list[tuple[str, str, str, Any, str]] = []
    operator = clean(row.get("Betreiber"))
    postcode = clean(row.get("Postleitzahl"))
    lat = parse_decimal(row.get("Breitengrad"))
    lon = parse_decimal(row.get("Längengrad"))
    station_power = parse_decimal(row.get("Nennleistung Ladeeinrichtung [kW]"))
    commissioned = parse_german_date(row.get("Inbetriebnahmedatum"))
    point_count = parse_int(row.get("Anzahl Ladepunkte"))

    if not station_id:
        findings.append(("MISSING_STATION_ID", "critical", "Ladeeinrichtungs-ID", "", "Missing source station identifier."))
    if not operator:
        findings.append(("MISSING_OPERATOR", "error", "Betreiber", "", "Operator is required for operator-level analysis."))
    if not re.fullmatch(r"\d{5}", postcode):
        findings.append(
            ("MALFORMED_POSTAL_CODE", "error", "Postleitzahl", postcode, "German postal code must contain exactly five digits.")
        )
    if lat is None or lon is None:
        findings.append(
            (
                "INVALID_COORDINATE",
                "error",
                "Breitengrad/Längengrad",
                f"{row.get('Breitengrad')}|{row.get('Längengrad')}",
                "Coordinates are missing or cannot be parsed.",
            )
        )
    elif not (-90 <= lat <= 90 and -180 <= lon <= 180):
        findings.append(
            ("INVALID_COORDINATE", "error", "Breitengrad/Längengrad", f"{lat}|{lon}", "Coordinates are outside valid global ranges.")
        )
    elif not (config.germany_lat_min <= lat <= config.germany_lat_max and config.germany_lon_min <= lon <= config.germany_lon_max):
        findings.append(
            (
                "OUTSIDE_GERMANY_BBOX",
                "warning",
                "Breitengrad/Längengrad",
                f"{lat}|{lon}",
                "Coordinates fall outside the documented Germany screening bounding box.",
            )
        )
    if station_power is None or station_power <= 0:
        findings.append(
            (
                "INVALID_STATION_POWER",
                "error",
                "Nennleistung Ladeeinrichtung [kW]",
                row.get("Nennleistung Ladeeinrichtung [kW]"),
                "Station nominal power must be numeric and positive.",
            )
        )
    if commissioned is None:
        code = "MISSING_COMMISSIONING_DATE" if not clean(row.get("Inbetriebnahmedatum")) else "INVALID_COMMISSIONING_DATE"
        findings.append(
            (
                code,
                "error",
                "Inbetriebnahmedatum",
                row.get("Inbetriebnahmedatum"),
                "Commissioning date is missing or does not use DD.MM.YYYY.",
            )
        )
    elif source_update_date and commissioned > source_update_date:
        findings.append(
            (
                "FUTURE_COMMISSIONING_DATE",
                "error",
                "Inbetriebnahmedatum",
                row.get("Inbetriebnahmedatum"),
                "Commissioning date is later than the publication update date.",
            )
        )
    if point_count is None or point_count < 1 or point_count > 6:
        findings.append(
            (
                "INVALID_POINT_COUNT",
                "critical",
                "Anzahl Ladepunkte",
                row.get("Anzahl Ladepunkte"),
                "Source layout supports one to six charging points per station row.",
            )
        )
    if clean(row.get("Bundesland")) not in VALID_BUNDESLAENDER:
        findings.append(
            ("INVALID_BUNDESLAND", "error", "Bundesland", row.get("Bundesland"), "Value is not one of Germany's 16 Bundesländer.")
        )

    return [
        make_issue(run_id, start_sequence + offset, "Ladeeinrichtung", station_id, "", *finding) for offset, finding in enumerate(findings)
    ]


def point_issues(
    row: dict[str, str],
    position: int,
    run_id: str,
    start_sequence: int,
) -> list[QualityIssue]:
    station_id = clean(row.get("Ladeeinrichtungs-ID"))
    connector = clean(row.get(f"Steckertypen{position}"))
    power_text = clean(row.get(f"Nennleistung Stecker{position}"))
    power_parts = [parse_decimal(value) for value in power_text.split(";") if value.strip()]
    findings: list[tuple[str, str, str, Any, str]] = []
    if not connector:
        findings.append(
            ("UNKNOWN_CONNECTOR", "error", f"Steckertypen{position}", connector, "Charging point has no published connector terminology.")
        )
    elif not any(token in connector.upper() for token in ("AC ", "DC ")):
        findings.append(
            ("UNKNOWN_CONNECTOR", "warning", f"Steckertypen{position}", connector, "Connector value cannot be classified as AC or DC.")
        )
    if not power_parts or any(power is None or power <= 0 for power in power_parts):
        findings.append(
            (
                "INVALID_POINT_POWER",
                "error",
                f"Nennleistung Stecker{position}",
                row.get(f"Nennleistung Stecker{position}"),
                "Charging-point nominal power must be numeric and positive.",
            )
        )
    return [
        make_issue(run_id, start_sequence + offset, "Ladepunkt", station_id, position, *finding) for offset, finding in enumerate(findings)
    ]
