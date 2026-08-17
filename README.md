# German EV Charging Data Platform

A reproducible Python data pipeline for the German public EV charging register published by the Bundesnetzagentur. It validates the source, expands station records to charging-point grain, creates an analytical star schema, optionally loads PostgreSQL, and serves a lightweight exploration dashboard.

## Objective

The monthly source publishes one row per `Ladeeinrichtung` with up to six numbered `Ladepunkt` groups. The project converts that layout into a traceable model with one fact row per charging point while preserving source values, recording data-quality findings, and reconciling every declared point.

## Official data source

The verified run uses the Bundesnetzagentur CSV dated **28 July 2026**:

- [Official download page](https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/E-Mobilitaet/DownloadundKontakt.html)
- [CSV used by this project](https://data.bundesnetzagentur.de/Bundesnetzagentur/DE/Fachthemen/ElektrizitaetundGas/E-Mobilitaet/Ladesaeulenregister_BNetzA_2026-07-28.csv)
- [Official FAQ and terminology](https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/E-Mobilitaet/FAQ/start.html)

The register is not an exhaustive census. It contains public charging infrastructure that meets the authority's publication criteria at the stated publication date. See [source, scope and licensing](docs/SOURCE_AND_LICENSE.md).

## Architecture

```mermaid
flowchart LR
    A["Bundesnetzagentur CSV"] --> B["Extract metadata and SHA-256"]
    B --> C["Validate stations and points"]
    C --> D["Transform to charging-point grain"]
    D --> E["CSV star schema and analytics"]
    D --> F["PostgreSQL snapshot"]
    C --> G["Quality-issue fact"]
    E --> H["Static dashboard data"]
    F --> I["Read-only dashboard API"]
    H --> J["Exploration dashboard"]
    I --> J
```

### ETL stages

1. **Extract** — reads the semicolon-delimited UTF-8 CSV, parses its metadata preamble, and records a SHA-256 source fingerprint.
2. **Validate** — applies station- and point-level rules without changing the raw file. Findings are written to `fact_quality_issue`.
3. **Transform** — expands the six possible point groups, canonicalizes case-only operator/location variants, builds dimensions, and derives documented AC/DC, fast, and HPC attributes.
4. **Load** — writes model and analytical CSVs; with `--postgres`, atomically replaces the PostgreSQL snapshot and refreshes views.
5. **Reconcile** — checks source stations, declared points, fact rows, keys, foreign keys, summaries, and source fingerprint.

## Data model

```mermaid
erDiagram
    DIM_OPERATOR ||--o{ FACT_CHARGING_POINT : operator_key
    DIM_LOCATION ||--o{ FACT_CHARGING_POINT : location_key
    DIM_CONNECTOR ||--o{ FACT_CHARGING_POINT : connector_key
    DIM_DATE ||--o{ FACT_CHARGING_POINT : commissioning_date_key
    PIPELINE_RUN ||--o{ FACT_CHARGING_POINT : run_id
    PIPELINE_RUN ||--o{ FACT_QUALITY_ISSUE : run_id
```

Connector and power profiles remain at their published point grain. Semicolon-separated values are preserved; the maximum valid connector power is used as the point's analytical nominal power. Full field definitions are in the [data dictionary](docs/DATA_DICTIONARY.md).

## Data-quality framework

The validator checks required identifiers, dates, numeric parsing, charging-point counts, connector/power completeness, coordinate ranges, Germany bounding-box outliers, duplicate EVSE IDs, and possible duplicate stations. Rules, severity, and scope are documented in [DQ rules](docs/DQ_RULES.md).

### Verified full-data results

Run ID: `bnetza_20260728`

| Check | Result |
|---|---:|
| Source stations | 115,435 |
| Unique station IDs | 115,435 |
| Declared charging points | 207,225 |
| Loaded fact rows | 207,225 |
| Reconciliation difference | **0** |
| Canonical operators | 11,878 |
| Canonical locations | 82,082 |
| Connector profiles | 62 |
| Logged DQ findings | 16,778 |
| Invalid foreign keys | **0** |

Source SHA-256: `18e10299d7af901854a043b03595263dd2beb67cb9d66a8a0be0101ce47780d5`

The checked-in [reconciliation report](data/reports/reconciliation.json) and [static validation report](data/reports/static_validation.json) contain the machine-readable evidence. The 52 MB source and large reproducible exports stay local and are excluded by `.gitignore`.

## Repository structure

```text
src/             ETL, validation, PostgreSQL loader, CLI and dashboard API
sql/             Schema, views and analytical queries
tests/           Automated tests and a small public fixture
scripts/         Export validation and dashboard-data generation
dashboard/       Lightweight UI and compact static fallback data
docs/            Data dictionary, DQ rules, source notes and optional BI guide
data/reports/    Checked-in reconciliation evidence
powerbi/         Optional report theme
```

## Installation

Python 3.11 or newer is required. PostgreSQL is optional unless `--postgres` or live dashboard mode is used.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e . -r requirements-dev.txt
ev-charging --help
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`.

## Run the ETL and validation

Download the official publication once:

```bash
ev-charging download \
  --destination data/raw/Ladesaeulenregister_BNetzA_2026-07-28.csv
```

Generate the local model and analytics exports:

```bash
ev-charging run \
  --source data/raw/Ladesaeulenregister_BNetzA_2026-07-28.csv \
  --output data \
  --run-id bnetza_20260728

python scripts/verify_exports.py --data-dir data
```

Run the code checks:

```bash
make check
```

## PostgreSQL

Use the neutral local configuration with Docker, or point `DATABASE_URL` at an existing PostgreSQL instance:

```bash
cp .env.example .env
docker compose up -d postgres
set -a; source .env; set +a

ev-charging run \
  --source data/raw/Ladesaeulenregister_BNetzA_2026-07-28.csv \
  --output data \
  --run-id bnetza_20260728 \
  --postgres
```

The browser never receives database credentials. Live dashboard reads use server-side parameterized aggregate queries; `DASHBOARD_DATABASE_URL` may provide a separate SELECT-only role.

## Dashboard

The dashboard is a lightweight presentation and exploration layer, not the core pipeline or a production web application. It supports Bundesland zoom, lazy city loading, city selection, KPI and metric controls, live database revision checks, and a generated static fallback.

Live database mode:

```bash
ev-charging serve-dashboard --host 127.0.0.1 --port 8000
```

Static fallback mode:

```bash
python3 -m http.server 8000 --directory dashboard
```

Open `http://localhost:8000`. Rebuild the compact static files after an ETL refresh with:

```bash
python scripts/generate_dashboard_city_data.py
```

## Optional Power BI workflow

The ETL writes seven model CSVs under the ignored `data/powerbi/` directory. [POWER_BI_GUIDE.md](docs/POWER_BI_GUIDE.md) documents their relationships, measures, import steps, and the included theme. No `.pbix` file is included or claimed.

## Analytical definitions

- **Fast charging point:** nominal point power greater than 22 kW, following the official FAQ definition.
- **HPC:** nominal point power at least 150 kW. This is a configurable project threshold, not a published source category.
- **AC/DC:** derived only from published connector terminology; mixed profiles are classified as `AC/DC`.
- **Geographic screening:** uses valid global coordinates plus a broad Germany bounding box (47.2–55.2 latitude, 5.8–15.1 longitude). It is a quality screen, not a legal boundary test.

## License and attribution

Project code and documentation are released under the [MIT License](LICENSE). Bundesnetzagentur register data and derived data retain their original [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) terms and required attribution to **bundesnetzagentur.de**.

## Author

Dhruv Rawal
