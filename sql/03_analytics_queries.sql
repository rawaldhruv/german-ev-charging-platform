-- 1. Bundesland ranking by charging points and fast-charger share.
SELECT
    bundesland,
    charging_points,
    fast_points,
    ROUND(100.0 * fast_points / NULLIF(charging_points, 0), 2) AS fast_share_pct,
    average_power_kw,
    median_power_kw
FROM ev_charging.v_bundesland_kpis
ORDER BY charging_points DESC;

-- 2. Top operators, including market share and HPC availability.
SELECT *
FROM ev_charging.v_operator_share
ORDER BY charging_points DESC
LIMIT 20;

-- 3. AC/DC mix from preserved Bundesnetzagentur connector terminology.
SELECT
    c.current_type,
    COUNT(*) AS charging_points,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS share_pct
FROM ev_charging.fact_charging_point f
JOIN ev_charging.dim_connector c USING (connector_key)
GROUP BY c.current_type
ORDER BY charging_points DESC;

-- 4. Connector profile mix. A profile may contain multiple semicolon-separated elements.
SELECT
    c.connector_name,
    c.current_type,
    COUNT(*) AS charging_points
FROM ev_charging.fact_charging_point f
JOIN ev_charging.dim_connector c USING (connector_key)
GROUP BY c.connector_name, c.current_type
ORDER BY charging_points DESC;

-- 5. Growth by commissioning month.
SELECT *
FROM ev_charging.v_monthly_growth
ORDER BY year_month;

-- 6. Cities with the most HPC charging points (project threshold: >= 150 kW).
SELECT *
FROM ev_charging.v_city_coverage
WHERE hpc_points > 0
ORDER BY hpc_points DESC, charging_points DESC
LIMIT 50;

-- 7. Geographic-coverage screening: points outside the documented Germany bbox.
SELECT
    l.bundesland,
    l.city,
    l.latitude,
    l.longitude,
    COUNT(*) AS charging_points
FROM ev_charging.fact_charging_point f
JOIN ev_charging.dim_location l USING (location_key)
WHERE l.latitude NOT BETWEEN 47.2 AND 55.2
   OR l.longitude NOT BETWEEN 5.8 AND 15.1
GROUP BY l.bundesland, l.city, l.latitude, l.longitude;

-- 8. Latest run reconciliation and issue profile.
SELECT *
FROM ev_charging.pipeline_run
ORDER BY source_update_date DESC, run_id DESC
LIMIT 1;

SELECT *
FROM ev_charging.v_quality_summary
ORDER BY issue_count DESC;
