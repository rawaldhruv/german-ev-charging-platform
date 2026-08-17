CREATE OR REPLACE VIEW ev_charging.v_bundesland_kpis AS
SELECT
    l.bundesland,
    COUNT(DISTINCT f.station_id) AS stations,
    COUNT(*) AS charging_points,
    COUNT(*) FILTER (WHERE f.current_type IN ('AC', 'AC/DC')) AS ac_points,
    COUNT(*) FILTER (WHERE f.current_type IN ('DC', 'AC/DC')) AS dc_points,
    SUM(f.is_fast) AS fast_points,
    SUM(f.is_hpc) AS hpc_points,
    ROUND(AVG(f.point_nominal_power_kw), 2) AS average_power_kw,
    PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY f.point_nominal_power_kw) AS median_power_kw
FROM ev_charging.fact_charging_point f
JOIN ev_charging.dim_location l USING (location_key)
GROUP BY l.bundesland;

CREATE OR REPLACE VIEW ev_charging.v_operator_share AS
SELECT
    o.operator_name,
    COUNT(DISTINCT f.station_id) AS stations,
    COUNT(*) AS charging_points,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS charging_point_share_pct,
    SUM(f.is_fast) AS fast_points,
    SUM(f.is_hpc) AS hpc_points
FROM ev_charging.fact_charging_point f
JOIN ev_charging.dim_operator o USING (operator_key)
GROUP BY o.operator_name;

CREATE OR REPLACE VIEW ev_charging.v_city_coverage AS
SELECT
    l.bundesland,
    l.city,
    COUNT(DISTINCT f.station_id) AS stations,
    COUNT(*) AS charging_points,
    SUM(f.is_fast) AS fast_points,
    SUM(f.is_hpc) AS hpc_points,
    ROUND(AVG(f.point_nominal_power_kw), 2) AS average_power_kw
FROM ev_charging.fact_charging_point f
JOIN ev_charging.dim_location l USING (location_key)
GROUP BY l.bundesland, l.city;

CREATE OR REPLACE VIEW ev_charging.v_monthly_growth AS
SELECT
    d.year_month,
    COUNT(*) AS new_charging_points,
    SUM(f.is_fast) AS new_fast_points,
    SUM(f.is_hpc) AS new_hpc_points,
    SUM(COUNT(*)) OVER (ORDER BY d.year_month) AS cumulative_charging_points
FROM ev_charging.fact_charging_point f
JOIN ev_charging.dim_date d ON d.date_key = f.commissioning_date_key
GROUP BY d.year_month;

CREATE OR REPLACE VIEW ev_charging.v_quality_summary AS
SELECT
    run_id,
    severity,
    rule_code,
    COUNT(*) AS issue_count,
    COUNT(DISTINCT station_id) AS affected_stations
FROM ev_charging.fact_quality_issue
GROUP BY run_id, severity, rule_code;
