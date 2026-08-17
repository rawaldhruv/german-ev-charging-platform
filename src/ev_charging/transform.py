"""Transform source Ladeeinrichtungen into a charging-point star schema."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta
from statistics import median
from typing import Any

from .config import PipelineConfig
from .extract import SourceMetadata
from .utils import clean, natural_key, parse_decimal, parse_german_date, parse_int, parse_power_profile
from .validate import make_issue, point_issues, station_issues


def connector_current_type(connector: str) -> str:
    tokens = [token.strip().upper() for token in clean(connector).split(";") if token.strip()]
    has_ac = any(token.startswith("AC ") for token in tokens)
    has_dc = any(token.startswith("DC ") for token in tokens)
    if has_ac and has_dc:
        return "AC/DC"
    if has_dc:
        return "DC"
    if has_ac:
        return "AC"
    return "Unknown"


def connector_flags(connector: str) -> dict[str, int]:
    value = clean(connector).casefold()
    return {
        "has_ccs": int("combo 2" in value or "ccs" in value),
        "has_chademo": int("chademo" in value),
        "has_type_2": int("typ 2" in value),
        "has_schuko": int("schuko" in value),
        "has_mcs": int("megawatt charging system" in value or "(mcs)" in value),
    }


@dataclass
class TransformResult:
    tables: dict[str, list[dict[str, Any]]]
    analytics: dict[str, list[dict[str, Any]]]
    reconciliation: dict[str, Any]


def _location_tuple(row: dict[str, str]) -> tuple[str, ...]:
    return tuple(
        clean(row.get(field))
        for field in (
            "Bundesland",
            "Kreis/kreisfreie Stadt",
            "Postleitzahl",
            "Ort",
            "Straße",
            "Hausnummer",
            "Adresszusatz",
            "Breitengrad",
            "Längengrad",
            "Standortbezeichnung",
        )
    )


def transform_rows(
    rows: Iterable[dict[str, str]],
    metadata: SourceMetadata,
    config: PipelineConfig,
    run_id: str,
) -> TransformResult:
    station_records: list[dict[str, Any]] = []
    raw_points: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    station_ids: set[str] = set()
    station_natural_keys: dict[str, str] = {}
    evse_ids: dict[str, tuple[str, int]] = {}
    point_natural_keys: set[str] = set()
    source_station_rows = 0
    declared_point_count = 0
    invalid_station_ids = 0
    sequence = 1

    for row in rows:
        source_station_rows += 1
        station_id = clean(row.get("Ladeeinrichtungs-ID"))
        declared = parse_int(row.get("Anzahl Ladepunkte")) or 0
        declared_point_count += declared

        found = station_issues(row, config, run_id, sequence, metadata.update_date)
        sequence += len(found)
        issues.extend(issue.to_dict() for issue in found)

        if not station_id:
            invalid_station_ids += 1
        elif station_id in station_ids:
            issue = make_issue(
                run_id,
                sequence,
                "Ladeeinrichtung",
                station_id,
                "",
                "DUPLICATE_STATION_ID",
                "critical",
                "Ladeeinrichtungs-ID",
                station_id,
                "Source station identifier occurs more than once.",
            )
            sequence += 1
            issues.append(issue.to_dict())
        station_ids.add(station_id)

        station_signature_fields = [
            "Betreiber",
            "Anzeigename (Karte)",
            "Status",
            "Art der Ladeeinrichtung",
            "Anzahl Ladepunkte",
            "Nennleistung Ladeeinrichtung [kW]",
            "Inbetriebnahmedatum",
            "Straße",
            "Hausnummer",
            "Adresszusatz",
            "Postleitzahl",
            "Ort",
            "Kreis/kreisfreie Stadt",
            "Bundesland",
            "Breitengrad",
            "Längengrad",
            "Standortbezeichnung",
        ]
        station_signature = [row.get(field) for field in station_signature_fields]
        for point_position in range(1, 7):
            station_signature.extend(
                row.get(f"{field}{point_position}") for field in ("Steckertypen", "Nennleistung Stecker", "EVSE-ID", "Public Key")
            )
        station_nk = natural_key(*station_signature)
        previous_station = station_natural_keys.get(station_nk)
        if previous_station and previous_station != station_id:
            issue = make_issue(
                run_id,
                sequence,
                "Ladeeinrichtung",
                station_id,
                "",
                "POSSIBLE_DUPLICATE_STATION",
                "warning",
                "natural_key",
                station_nk,
                f"All compared published station attributes match station {previous_station}; only the station ID differs.",
            )
            sequence += 1
            issues.append(issue.to_dict())
        else:
            station_natural_keys[station_nk] = station_id

        station_records.append(
            {
                "station_id": station_id,
                "operator_name": clean(row.get("Betreiber")) or "Unknown",
                "location_tuple": _location_tuple(row),
                "commissioning_date": parse_german_date(row.get("Inbetriebnahmedatum")),
                "status": clean(row.get("Status")),
                "station_type": clean(row.get("Art der Ladeeinrichtung")),
                "declared_point_count": declared,
                "station_nominal_power_kw": parse_decimal(row.get("Nennleistung Ladeeinrichtung [kW]")),
                "display_name": clean(row.get("Anzeigename (Karte)")),
                "parking_information": clean(row.get("Informationen zum Parkraum")),
                "payment_systems": clean(row.get("Bezahlsysteme")),
                "opening_hours": clean(row.get("Öffnungszeiten")),
                "station_natural_key": station_nk,
            }
        )

        populated_positions: list[int] = []
        for position in range(1, 7):
            connector = clean(row.get(f"Steckertypen{position}"))
            power_raw = clean(row.get(f"Nennleistung Stecker{position}"))
            evse_id = clean(row.get(f"EVSE-ID{position}"))
            public_key = clean(row.get(f"Public Key{position}"))
            if not any((connector, power_raw, evse_id, public_key)):
                continue
            populated_positions.append(position)
            found = point_issues(row, position, run_id, sequence)
            sequence += len(found)
            issues.extend(issue.to_dict() for issue in found)
            point_nk = natural_key(station_id, position)
            if point_nk in point_natural_keys:
                issue = make_issue(
                    run_id,
                    sequence,
                    "Ladepunkt",
                    station_id,
                    position,
                    "DUPLICATE_POINT_NATURAL_KEY",
                    "critical",
                    "station_id|position",
                    point_nk,
                    "Charging-point natural key occurs more than once.",
                )
                sequence += 1
                issues.append(issue.to_dict())
            point_natural_keys.add(point_nk)
            normalized_evse = "".join(evse_id.split()).upper()
            if normalized_evse:
                if normalized_evse in evse_ids:
                    other_station, other_position = evse_ids[normalized_evse]
                    issue = make_issue(
                        run_id,
                        sequence,
                        "Ladepunkt",
                        station_id,
                        position,
                        "DUPLICATE_EVSE_ID",
                        "error",
                        f"EVSE-ID{position}",
                        evse_id,
                        f"EVSE-ID also occurs at {other_station}/{other_position}.",
                    )
                    sequence += 1
                    issues.append(issue.to_dict())
                else:
                    evse_ids[normalized_evse] = (station_id, position)
            raw_points.append(
                {
                    "station_id": station_id,
                    "charging_point_position": position,
                    "operator_name": clean(row.get("Betreiber")) or "Unknown",
                    "location_tuple": _location_tuple(row),
                    "commissioning_date": parse_german_date(row.get("Inbetriebnahmedatum")),
                    "connector_name": connector or "Unknown",
                    "point_power_profile": power_raw,
                    "point_nominal_power_kw": max(parse_power_profile(power_raw), default=None),
                    "evse_id": evse_id,
                    "public_key": public_key,
                    "status": clean(row.get("Status")),
                    "station_type": clean(row.get("Art der Ladeeinrichtung")),
                    "station_nominal_power_kw": parse_decimal(row.get("Nennleistung Ladeeinrichtung [kW]")),
                    "point_natural_key": point_nk,
                }
            )
        if len(populated_positions) != declared:
            issue = make_issue(
                run_id,
                sequence,
                "Ladeeinrichtung",
                station_id,
                "",
                "POINT_COUNT_MISMATCH",
                "critical",
                "Anzahl Ladepunkte",
                declared,
                f"Declared {declared}; found {len(populated_positions)} populated point groups.",
            )
            sequence += 1
            issues.append(issue.to_dict())

    operator_frequency = Counter(record["operator_name"] for record in station_records)
    operator_groups: dict[str, list[str]] = defaultdict(list)
    for name in operator_frequency:
        operator_groups[natural_key(name)].append(name)
    canonical_operators = []
    for key_hash, variants in operator_groups.items():
        display_name = min(
            variants,
            key=lambda name: (-operator_frequency[name], name.casefold(), name),
        )
        canonical_operators.append((key_hash, display_name, variants))
    canonical_operators.sort(key=lambda item: (item[1].casefold(), item[1]))
    operator_key: dict[str, int] = {}
    dim_operator: list[dict[str, Any]] = []
    for index, (key_hash, display_name, variants) in enumerate(canonical_operators, start=1):
        dim_operator.append(
            {
                "operator_key": index,
                "operator_natural_key": key_hash,
                "operator_name": display_name,
            }
        )
        for variant in variants:
            operator_key[variant] = index

    location_frequency = Counter(record["location_tuple"] for record in station_records)
    location_groups: dict[str, list[tuple[str, ...]]] = defaultdict(list)
    for value in location_frequency:
        location_groups[natural_key(*value)].append(value)
    canonical_locations = []
    for key_hash, variants in location_groups.items():
        display_value = min(
            variants,
            key=lambda value: (
                -location_frequency[value],
                tuple(part.casefold() for part in value),
                value,
            ),
        )
        canonical_locations.append((key_hash, display_value, variants))
    canonical_locations.sort(key=lambda item: (tuple(part.casefold() for part in item[1]), item[1]))
    location_key: dict[tuple[str, ...], int] = {}
    dim_location: list[dict[str, Any]] = []
    for index, (key_hash, value, variants) in enumerate(canonical_locations, start=1):
        for variant in variants:
            location_key[variant] = index
        bundesland, district, postal_code, city, street, house_number, address_addition, lat_raw, lon_raw, location_name = value
        dim_location.append(
            {
                "location_key": index,
                "location_natural_key": key_hash,
                "bundesland": bundesland,
                "district": district,
                "postal_code": postal_code,
                "city": city,
                "street": street,
                "house_number": house_number,
                "address_addition": address_addition,
                "latitude": parse_decimal(lat_raw),
                "longitude": parse_decimal(lon_raw),
                "location_name": location_name,
            }
        )

    connectors = sorted({point["connector_name"] for point in raw_points}, key=str.casefold)
    connector_key = {name: index + 1 for index, name in enumerate(connectors)}
    dim_connector: list[dict[str, Any]] = []
    for name in connectors:
        flags = connector_flags(name)
        dim_connector.append(
            {
                "connector_key": connector_key[name],
                "connector_natural_key": natural_key(name),
                "connector_name": name,
                "current_type": connector_current_type(name),
                "connector_elements": len([part for part in name.split(";") if part.strip()]),
                **flags,
            }
        )

    valid_dates = [record["commissioning_date"] for record in station_records if record["commissioning_date"]]
    dim_date: list[dict[str, Any]] = []
    if valid_dates:
        current = min(valid_dates)
        maximum = max(valid_dates)
        while current <= maximum:
            iso = current.isocalendar()
            dim_date.append(
                {
                    "date_key": int(current.strftime("%Y%m%d")),
                    "date": current.isoformat(),
                    "year": current.year,
                    "quarter": f"Q{((current.month - 1) // 3) + 1}",
                    "month_number": current.month,
                    "month_name": current.strftime("%B"),
                    "year_month": current.strftime("%Y-%m"),
                    "iso_week": iso.week,
                }
            )
            current += timedelta(days=1)

    fact_points: list[dict[str, Any]] = []
    for point_sk, record in enumerate(raw_points, start=1):
        power = record["point_nominal_power_kw"]
        current_type = connector_current_type(record["connector_name"])
        fact_points.append(
            {
                "charging_point_key": point_sk,
                "point_natural_key": record["point_natural_key"],
                "station_id": record["station_id"],
                "charging_point_position": record["charging_point_position"],
                "operator_key": operator_key[record["operator_name"]],
                "location_key": location_key[record["location_tuple"]],
                "connector_key": connector_key[record["connector_name"]],
                "commissioning_date_key": int(record["commissioning_date"].strftime("%Y%m%d")) if record["commissioning_date"] else "",
                "status": record["status"],
                "station_type": record["station_type"],
                "station_nominal_power_kw": record["station_nominal_power_kw"],
                "point_nominal_power_kw": power,
                "point_power_profile": record["point_power_profile"],
                "current_type": current_type,
                "is_fast": int(power is not None and power > 22),
                "is_hpc": int(power is not None and power >= config.hpc_threshold_kw),
                "evse_id": record["evse_id"],
                "public_key": record["public_key"],
                "run_id": run_id,
            }
        )

    station_summary = _station_summary(station_records, fact_points, location_key, operator_key)
    analytics = build_analytics(station_summary, fact_points, dim_operator, dim_location, dim_connector, dim_date)
    reconciliation = {
        "source_file": metadata.source_path,
        "source_sha256": metadata.sha256,
        "source_update_date": metadata.update_date.isoformat() if metadata.update_date else None,
        "source_station_rows": source_station_rows,
        "unique_station_ids": len(station_ids - {""}),
        "missing_station_ids": invalid_station_ids,
        "declared_charging_points": declared_point_count,
        "exploded_fact_charging_points": len(fact_points),
        "charging_point_reconciliation_delta": len(fact_points) - declared_point_count,
        "operators": len(dim_operator),
        "locations": len(dim_location),
        "connector_profiles": len(dim_connector),
        "quality_issues": len(issues),
        "quality_issues_by_rule": dict(sorted(Counter(issue["rule_code"] for issue in issues).items())),
        "quality_issues_by_severity": dict(sorted(Counter(issue["severity"] for issue in issues).items())),
        "hpc_threshold_kw_project_definition": config.hpc_threshold_kw,
    }
    pipeline_run = [
        {
            "run_id": run_id,
            "source_file": metadata.source_path,
            "source_url": config.source_url,
            "source_sha256": metadata.sha256,
            "source_update_date": metadata.update_date.isoformat() if metadata.update_date else "",
            "station_rows_read": source_station_rows,
            "charging_points_loaded": len(fact_points),
            "quality_issues_logged": len(issues),
            "reconciliation_delta": len(fact_points) - declared_point_count,
            "status": "SUCCEEDED" if len(fact_points) == declared_point_count else "SUCCEEDED_WITH_RECONCILIATION_WARNING",
        }
    ]
    return TransformResult(
        tables={
            "dim_operator": dim_operator,
            "dim_location": dim_location,
            "dim_connector": dim_connector,
            "dim_date": dim_date,
            "fact_charging_point": fact_points,
            "fact_quality_issue": issues,
            "pipeline_run": pipeline_run,
        },
        analytics={"station_summary": station_summary, **analytics},
        reconciliation=reconciliation,
    )


def _station_summary(
    stations: list[dict[str, Any]], facts: list[dict[str, Any]], location_keys: dict[tuple[str, ...], int], operator_keys: dict[str, int]
) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for fact in facts:
        grouped[fact["station_id"]].append(fact)
    output: list[dict[str, Any]] = []
    for station in stations:
        points = grouped.get(station["station_id"], [])
        powers = [point["point_nominal_power_kw"] for point in points if point["point_nominal_power_kw"] is not None]
        output.append(
            {
                "station_id": station["station_id"],
                "operator_key": operator_keys[station["operator_name"]],
                "location_key": location_keys[station["location_tuple"]],
                "commissioning_date": station["commissioning_date"].isoformat() if station["commissioning_date"] else "",
                "status": station["status"],
                "station_type": station["station_type"],
                "declared_point_count": station["declared_point_count"],
                "station_nominal_power_kw": station["station_nominal_power_kw"],
                "ac_points": sum(point["current_type"] in {"AC", "AC/DC"} for point in points),
                "dc_points": sum(point["current_type"] in {"DC", "AC/DC"} for point in points),
                "fast_points": sum(point["is_fast"] for point in points),
                "hpc_points": sum(point["is_hpc"] for point in points),
                "average_point_power_kw": round(sum(powers) / len(powers), 3) if powers else "",
                "median_point_power_kw": median(powers) if powers else "",
            }
        )
    return output


def build_analytics(
    stations: list[dict[str, Any]],
    facts: list[dict[str, Any]],
    operators: list[dict[str, Any]],
    locations: list[dict[str, Any]],
    connectors: list[dict[str, Any]],
    dates: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    operator_lookup = {row["operator_key"]: row["operator_name"] for row in operators}
    location_lookup = {row["location_key"]: row for row in locations}
    connector_lookup = {row["connector_key"]: row for row in connectors}

    def aggregate(key_fn: Any, name_fields: tuple[str, ...]) -> list[dict[str, Any]]:
        groups: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
        for fact in facts:
            groups[key_fn(fact)].append(fact)
        station_by_group: dict[tuple[Any, ...], set[str]] = defaultdict(set)
        for fact in facts:
            station_by_group[key_fn(fact)].add(fact["station_id"])
        result = []
        for key, group in sorted(groups.items(), key=lambda item: tuple(str(x).casefold() for x in item[0])):
            powers = [row["point_nominal_power_kw"] for row in group if row["point_nominal_power_kw"] is not None]
            result.append(
                {
                    **dict(zip(name_fields, key, strict=True)),
                    "stations": len(station_by_group[key]),
                    "charging_points": len(group),
                    "ac_points": sum(row["current_type"] in {"AC", "AC/DC"} for row in group),
                    "dc_points": sum(row["current_type"] in {"DC", "AC/DC"} for row in group),
                    "fast_points": sum(row["is_fast"] for row in group),
                    "hpc_points": sum(row["is_hpc"] for row in group),
                    "average_power_kw": round(sum(powers) / len(powers), 3) if powers else "",
                    "median_power_kw": median(powers) if powers else "",
                }
            )
        return result

    bundesland = aggregate(lambda f: (location_lookup[f["location_key"]]["bundesland"],), ("bundesland",))
    operator = aggregate(lambda f: (operator_lookup[f["operator_key"]],), ("operator_name",))
    city = aggregate(
        lambda f: (location_lookup[f["location_key"]]["bundesland"], location_lookup[f["location_key"]]["city"]), ("bundesland", "city")
    )
    connector = aggregate(
        lambda f: (connector_lookup[f["connector_key"]]["connector_name"], connector_lookup[f["connector_key"]]["current_type"]),
        ("connector_name", "current_type"),
    )

    month_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for fact in facts:
        key = str(fact["commissioning_date_key"])
        if key:
            month_groups[f"{key[:4]}-{key[4:6]}"].append(fact)
    monthly_growth: list[dict[str, Any]] = []
    cumulative = 0
    for year_month, group in sorted(month_groups.items()):
        cumulative += len(group)
        monthly_growth.append(
            {
                "year_month": year_month,
                "new_charging_points": len(group),
                "new_fast_points": sum(row["is_fast"] for row in group),
                "new_hpc_points": sum(row["is_hpc"] for row in group),
                "cumulative_charging_points": cumulative,
            }
        )
    return {
        "bundesland_metrics": bundesland,
        "operator_metrics": operator,
        "city_metrics": city,
        "connector_mix": connector,
        "monthly_growth": monthly_growth,
    }
