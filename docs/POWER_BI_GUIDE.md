# Power BI dashboard build guide

No PBIX is included or claimed. Import the seven CSV files from `data/powerbi/`, apply `powerbi/theme.json`, and follow this specification.

## Model relationships

Create single-direction, one-to-many relationships:

| One side | Key | Many side | Key | Active |
|---|---|---|---|---|
| `dim_operator` | `operator_key` | `fact_charging_point` | `operator_key` | Yes |
| `dim_location` | `location_key` | `fact_charging_point` | `location_key` | Yes |
| `dim_connector` | `connector_key` | `fact_charging_point` | `connector_key` | Yes |
| `dim_date` | `date_key` | `fact_charging_point` | `commissioning_date_key` | Yes |
| `pipeline_run` | `run_id` | `fact_charging_point` | `run_id` | Yes |
| `pipeline_run` | `run_id` | `fact_quality_issue` | `run_id` | Yes |

Mark `dim_date[date]` as the date table. Hide all surrogate/natural keys, `public_key`, and `run_id` from report view. Set `dim_location[latitude]` and `[longitude]` data categories to Latitude and Longitude; set both to “Do not summarize.”

## DAX measures

Create a display table named `_Measures` and add:

```DAX
Charging Points =
COUNTROWS ( fact_charging_point )

Stations =
DISTINCTCOUNT ( fact_charging_point[station_id] )

Operators =
DISTINCTCOUNT ( fact_charging_point[operator_key] )

Total Nominal Power (MW) =
DIVIDE ( SUM ( fact_charging_point[point_nominal_power_kw] ), 1000 )

Average Power (kW) =
AVERAGE ( fact_charging_point[point_nominal_power_kw] )

Median Power (kW) =
MEDIAN ( fact_charging_point[point_nominal_power_kw] )

Fast Points =
CALCULATE ( [Charging Points], fact_charging_point[is_fast] = 1 )

Fast Share % =
DIVIDE ( [Fast Points], [Charging Points] )

HPC Points =
CALCULATE ( [Charging Points], fact_charging_point[is_hpc] = 1 )

HPC Share % =
DIVIDE ( [HPC Points], [Charging Points] )

AC-capable Points =
CALCULATE (
    [Charging Points],
    fact_charging_point[current_type] IN { "AC", "AC/DC" }
)

DC-capable Points =
CALCULATE (
    [Charging Points],
    fact_charging_point[current_type] IN { "DC", "AC/DC" }
)

Operator Share % =
DIVIDE (
    [Charging Points],
    CALCULATE ( [Charging Points], REMOVEFILTERS ( dim_operator ) )
)

New Charging Points =
[Charging Points]

Cumulative Charging Points =
VAR MaxVisibleDate = MAX ( dim_date[date] )
RETURN
    CALCULATE (
        [Charging Points],
        FILTER ( ALL ( dim_date[date] ), dim_date[date] <= MaxVisibleDate )
    )

Quality Issues =
COUNTROWS ( fact_quality_issue )

Critical Issues =
CALCULATE (
    [Quality Issues],
    fact_quality_issue[severity] = "critical"
)

Affected Stations =
DISTINCTCOUNT ( fact_quality_issue[station_id] )

DQ Issue Rate per 1,000 Points =
DIVIDE ( [Quality Issues] * 1000, [Charging Points] )
```

Format shares as `0.0%`, MW as `#,0.0`, and kW as `#,0.0`.

## Visual system

- Canvas: 16:9, 1366 × 768
- Background: `#F5F7FA`; cards: `#FFFFFF`; primary ink: `#102A43`
- Accent: electric teal `#00A6A6`; DC/fast: amber `#FFB000`; HPC: coral `#F45B69`; quality errors: `#D64545`
- Typography: Segoe UI Semibold for titles, Segoe UI for labels
- Card radius: 12 px; subtle shadow; 24 px outer margins; 16 px gutters
- Keep slicers in a consistent top strip: Bundesland, operator, commissioning year, current type, station type

## Page 1 — Executive overview

Title: **Germany’s Public EV Charging Network**. Subtitle shows source update date and “Source: bundesnetzagentur.de · CC BY 4.0.”

1. KPI row: Charging Points, Stations, Operators, Total Nominal Power (MW), Fast Share %, HPC Points.
2. Azure Maps or Map visual: latitude/longitude from `dim_location`, bubble size `[Charging Points]`, legend `fact_charging_point[current_type]`, tooltips Bundesland, city, operator, points, average power, fast/HPC counts.
3. Horizontal bar: charging points by Bundesland, descending; conditional teal gradient.
4. Donut: exact `current_type` categories AC, DC, AC/DC, Unknown.
5. Line: cumulative charging points by `dim_date[year_month]`.

The map shows register locations, not a completeness claim. Add the caveat as an info tooltip.

## Page 2 — Regional coverage

1. Filled Germany map by Bundesland with `[Charging Points]` color intensity.
2. Ranking matrix: Bundesland, Stations, Charging Points, Fast Points, HPC Points, Average Power, Median Power.
3. City bubble/scatter: x = Stations, y = Charging Points, size = HPC Points, legend = Bundesland.
4. Top-25 city bar chart; drill through to a location detail table.
5. Decomposition tree: Bundesland → district → city → operator.

## Page 3 — Operators and connector mix

1. Top-20 operator bar with `[Charging Points]` and `[Operator Share %]` tooltip.
2. Operator matrix: stations, points, fast share, HPC share, average/median power.
3. 100% stacked bar: operator by `current_type` for top operators.
4. Connector-profile treemap using exact `dim_connector[connector_name]`.
5. Small KPI cards for CCS, CHAdeMO, Type 2 and MCS using connector flags as visual filters.

## Page 4 — Fast and HPC network

1. KPI row: Fast Points, Fast Share %, HPC Points, HPC Share %, Average Power.
2. Map filtered to `is_fast = 1`; use `is_hpc` as legend.
3. Bundesland ranking by HPC Points.
4. Power-band calculated column (optional): `<=22`, `>22–49`, `50–149`, `150–349`, `350+ kW`.
5. Operator vs Bundesland heat matrix with `[HPC Points]`.

## Page 5 — Infrastructure growth

1. Combo chart: new charging points (columns) and cumulative points (line) by commissioning month.
2. Small multiples by Bundesland.
3. New fast vs new HPC trend.
4. Year-over-year cards; explicitly label this as commissioning-date history of the current register snapshot, not historical snapshots of additions/removals.

## Page 6 — Data quality

1. KPI row: Quality Issues, Critical Issues, Affected Stations, DQ Issue Rate per 1,000 Points.
2. Bar by `rule_code`, colored by severity.
3. Issue trend by source run if multiple snapshots are loaded.
4. Bundesland issue matrix. Because quality issues intentionally remain a separate fact, use station ID in a dedicated detail table rather than creating an ambiguous fact-to-fact relationship.
5. Drill-through detail: entity scope, station ID, point position, field, source value, description.

## Publish checklist

- Confirm all model relationships are one-to-many and single-direction.
- Confirm `Charging Points` equals the reconciliation report’s exploded point count.
- Confirm no default aggregation is applied to latitude/longitude or keys.
- Add dataset refresh credentials only after replacing local CSV paths with a governed storage location.
- Display the source date, attribution, register non-exhaustiveness caveat, and HPC threshold on an About tooltip/page.
