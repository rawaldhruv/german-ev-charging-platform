# Data dictionary

## Model grain

| Table | Grain |
|---|---|
| `dim_operator` | One case-insensitive canonical operator entity |
| `dim_location` | One case-insensitive canonical address/coordinate entity |
| `dim_connector` | One exact published connector-profile string |
| `dim_date` | One calendar day between minimum and maximum valid commissioning date |
| `fact_charging_point` | One numbered Ladepunkt within one published Ladeeinrichtung |
| `fact_quality_issue` | One failed DQ rule for one station or point in one run |
| `pipeline_run` | One ETL execution |

## Fact charging point

| Field | Meaning / derivation |
|---|---|
| `charging_point_key` | Sequential surrogate key within the export |
| `point_natural_key` | SHA-256 of `station_id + charging_point_position` |
| `station_id` | Preserved `Ladeeinrichtungs-ID` |
| `charging_point_position` | Source point group 1–6 |
| `operator_key` | FK to the canonical operator entity |
| `location_key` | FK to the canonical address/coordinate entity |
| `connector_key` | FK to the exact `SteckertypenN` string |
| `commissioning_date_key` | Integer `YYYYMMDD`; derived from `Inbetriebnahmedatum` |
| `status` | Preserved source status, such as `In Betrieb` or `In Wartung` |
| `station_type` | Preserved `Art der Ladeeinrichtung` |
| `station_nominal_power_kw` | Parsed `Nennleistung Ladeeinrichtung [kW]` |
| `point_nominal_power_kw` | Maximum parsed value from `Nennleistung SteckerN`; a source field can publish one value per connector element |
| `point_power_profile` | Exact published `Nennleistung SteckerN` string, including semicolon-separated values |
| `current_type` | AC, DC, AC/DC or Unknown, derived from published connector text |
| `is_fast` | 1 when point power is greater than 22 kW |
| `is_hpc` | 1 when point power is at least the configured 150 kW project threshold |
| `evse_id` | Preserved optional `EVSE-IDN` |
| `public_key` | Preserved optional published `Public KeyN` |
| `run_id` | FK to the pipeline audit record |

## Location

Source terminology is mapped as follows: `Bundesland → bundesland`, `Kreis/kreisfreie Stadt → district`, `Postleitzahl → postal_code`, `Ort → city`, `Straße → street`, `Hausnummer → house_number`, `Adresszusatz → address_addition`, `Breitengrad/Längengrad → latitude/longitude`, and `Standortbezeichnung → location_name`.

Operator and location natural keys are generated from trimmed, case-insensitive source values. If source rows differ only by letter case, the pipeline merges them into one entity and retains the most frequent exact source spelling as its display value. The raw CSV is never modified.

## Connector flags

Flags are deterministic text classifications over the exact connector profile: `has_ccs`, `has_chademo`, `has_type_2`, `has_schuko`, and `has_mcs`. They indicate presence in the profile, not a fabricated count of physical sockets/couplers.
