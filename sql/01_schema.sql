CREATE SCHEMA IF NOT EXISTS ev_charging;

CREATE TABLE IF NOT EXISTS ev_charging.pipeline_run (
    run_id text PRIMARY KEY,
    source_file text NOT NULL,
    source_url text NOT NULL,
    source_sha256 char(64) NOT NULL,
    source_update_date date,
    station_rows_read integer NOT NULL CHECK (station_rows_read >= 0),
    charging_points_loaded integer NOT NULL CHECK (charging_points_loaded >= 0),
    quality_issues_logged integer NOT NULL CHECK (quality_issues_logged >= 0),
    reconciliation_delta integer NOT NULL,
    dashboard_revision bigint NOT NULL DEFAULT 1 CHECK (dashboard_revision >= 1),
    status text NOT NULL
);

ALTER TABLE ev_charging.pipeline_run
    ADD COLUMN IF NOT EXISTS dashboard_revision bigint NOT NULL DEFAULT 1;

CREATE TABLE IF NOT EXISTS ev_charging.dim_operator (
    operator_key integer PRIMARY KEY,
    operator_natural_key char(64) NOT NULL UNIQUE,
    operator_name text NOT NULL
);

CREATE TABLE IF NOT EXISTS ev_charging.dim_location (
    location_key integer PRIMARY KEY,
    location_natural_key char(64) NOT NULL UNIQUE,
    bundesland text NOT NULL,
    district text,
    postal_code varchar(5),
    city text,
    street text,
    house_number text,
    address_addition text,
    latitude numeric(10, 7),
    longitude numeric(10, 7),
    location_name text
);

CREATE TABLE IF NOT EXISTS ev_charging.dim_connector (
    connector_key integer PRIMARY KEY,
    connector_natural_key char(64) NOT NULL UNIQUE,
    connector_name text NOT NULL,
    current_type varchar(7) NOT NULL CHECK (current_type IN ('AC', 'DC', 'AC/DC', 'Unknown')),
    connector_elements smallint NOT NULL CHECK (connector_elements >= 0),
    has_ccs smallint NOT NULL CHECK (has_ccs IN (0, 1)),
    has_chademo smallint NOT NULL CHECK (has_chademo IN (0, 1)),
    has_type_2 smallint NOT NULL CHECK (has_type_2 IN (0, 1)),
    has_schuko smallint NOT NULL CHECK (has_schuko IN (0, 1)),
    has_mcs smallint NOT NULL CHECK (has_mcs IN (0, 1))
);

CREATE TABLE IF NOT EXISTS ev_charging.dim_date (
    date_key integer PRIMARY KEY,
    date date NOT NULL UNIQUE,
    year smallint NOT NULL,
    quarter char(2) NOT NULL,
    month_number smallint NOT NULL CHECK (month_number BETWEEN 1 AND 12),
    month_name varchar(12) NOT NULL,
    year_month char(7) NOT NULL,
    iso_week smallint NOT NULL CHECK (iso_week BETWEEN 1 AND 53)
);

CREATE TABLE IF NOT EXISTS ev_charging.fact_charging_point (
    charging_point_key bigint PRIMARY KEY,
    point_natural_key char(64) NOT NULL UNIQUE,
    station_id text NOT NULL,
    charging_point_position smallint NOT NULL CHECK (charging_point_position BETWEEN 1 AND 6),
    operator_key integer NOT NULL REFERENCES ev_charging.dim_operator(operator_key),
    location_key integer NOT NULL REFERENCES ev_charging.dim_location(location_key),
    connector_key integer NOT NULL REFERENCES ev_charging.dim_connector(connector_key),
    commissioning_date_key integer REFERENCES ev_charging.dim_date(date_key),
    status text,
    station_type text,
    station_nominal_power_kw numeric(12, 3),
    point_nominal_power_kw numeric(12, 3),
    point_power_profile text,
    current_type varchar(7) NOT NULL,
    is_fast smallint NOT NULL CHECK (is_fast IN (0, 1)),
    is_hpc smallint NOT NULL CHECK (is_hpc IN (0, 1)),
    evse_id text,
    public_key text,
    run_id text NOT NULL REFERENCES ev_charging.pipeline_run(run_id),
    UNIQUE (station_id, charging_point_position, run_id)
);

CREATE TABLE IF NOT EXISTS ev_charging.fact_quality_issue (
    run_id text NOT NULL REFERENCES ev_charging.pipeline_run(run_id),
    issue_id text PRIMARY KEY,
    entity_scope text NOT NULL,
    station_id text,
    charging_point_position smallint,
    rule_code text NOT NULL,
    severity text NOT NULL CHECK (severity IN ('warning', 'error', 'critical')),
    source_field text,
    source_value text,
    description text NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_fact_point_operator ON ev_charging.fact_charging_point(operator_key);
CREATE INDEX IF NOT EXISTS idx_fact_point_location ON ev_charging.fact_charging_point(location_key);
CREATE INDEX IF NOT EXISTS idx_fact_point_connector ON ev_charging.fact_charging_point(connector_key);
CREATE INDEX IF NOT EXISTS idx_fact_point_date ON ev_charging.fact_charging_point(commissioning_date_key);
CREATE INDEX IF NOT EXISTS idx_fact_point_station ON ev_charging.fact_charging_point(station_id);
CREATE INDEX IF NOT EXISTS idx_location_region_city ON ev_charging.dim_location(bundesland, city);
CREATE INDEX IF NOT EXISTS idx_quality_rule ON ev_charging.fact_quality_issue(rule_code, severity);
