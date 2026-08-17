# Data-quality rules

No source record is silently discarded. Failed rules are written to `fact_quality_issue` with run, entity, source field/value, severity and explanation.

| Rule | Scope | Severity | Rationale |
|---|---|---:|---|
| `MISSING_STATION_ID` | Ladeeinrichtung | Critical | Stable source identification is required |
| `DUPLICATE_STATION_ID` | Ladeeinrichtung | Critical | Published ID must be unique per run |
| `POSSIBLE_DUPLICATE_STATION` | Ladeeinrichtung | Warning | All compared station, location and point attributes match another row, but IDs differ |
| `MISSING_OPERATOR` | Ladeeinrichtung | Error | Operator analysis requires the published operator |
| `MALFORMED_POSTAL_CODE` | Ladeeinrichtung | Error | German PLZ must be exactly five digits |
| `INVALID_COORDINATE` | Ladeeinrichtung | Error | Missing, unparsable or invalid global range |
| `OUTSIDE_GERMANY_BBOX` | Ladeeinrichtung | Warning | Broad screening box catches obvious outliers |
| `INVALID_STATION_POWER` | Ladeeinrichtung | Error | Nominal power must be numeric and positive |
| `MISSING_COMMISSIONING_DATE` | Ladeeinrichtung | Error | Growth analysis needs the published date |
| `INVALID_COMMISSIONING_DATE` | Ladeeinrichtung | Error | Value must be a valid `DD.MM.YYYY` date |
| `FUTURE_COMMISSIONING_DATE` | Ladeeinrichtung | Error | Publication says listed units are in operation |
| `INVALID_POINT_COUNT` | Ladeeinrichtung | Critical | CSV source layout supports 1–6 point groups |
| `POINT_COUNT_MISMATCH` | Ladeeinrichtung | Critical | Declared point count must match populated point groups |
| `INVALID_BUNDESLAND` | Ladeeinrichtung | Error | Must match one of Germany’s 16 Bundesländer |
| `UNKNOWN_CONNECTOR` | Ladepunkt | Error/Warning | Connector missing or cannot be classified from source terminology |
| `INVALID_POINT_POWER` | Ladepunkt | Error | Point power must be numeric and positive |
| `DUPLICATE_POINT_NATURAL_KEY` | Ladepunkt | Critical | Station + numbered position must be unique |
| `DUPLICATE_EVSE_ID` | Ladepunkt | Error | Non-empty normalized EVSE-ID should not identify multiple points |

The `POSSIBLE_DUPLICATE_STATION` rule compares the published station, address, coordinate, commissioning and all numbered point attributes while excluding `Ladeeinrichtungs-ID`. It remains a warning because separately identified but identically configured Ladeeinrichtungen can be legitimate. The Germany bounding box is also a screening rule, not a precise border polygon.
