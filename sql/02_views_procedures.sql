-- Views and stored procedures for the 4 business problems (MySQL 8)
-- Run after 01_schema.sql and after the data is loaded (notebook 01).
USE detroit_911_db;

-- General reporting view (kept from the team's original model, adapted to the 3NF schema):
-- one denormalized row per call with place, time, type, outcome and timings.
CREATE OR REPLACE VIEW vw_call_summary AS
SELECT c.call_no,
       TIMESTAMP(s.call_date, c.call_time)        AS call_datetime,
       s.call_date,
       s.call_hour,
       DAYNAME(s.call_date)                        AS day_of_week,
       CASE WHEN s.call_hour BETWEEN 6 AND 13 THEN 'Morning'
            WHEN s.call_hour BETWEEN 14 AND 21 THEN 'Afternoon'
            ELSE 'Night' END                       AS shift_period,
       c.agency,
       c.priority,
       FLOOR(c.priority / 10)                      AS priority_level,
       t.category,
       c.call_description,
       c.officer_initiated,
       a.incident_address,
       l.precinct_sca,
       u.unit_code,
       d.disposition,
       m.dispatch_time,
       m.travel_time,
       m.tot_response_time,
       m.time_on_scene,
       m.total_time
FROM emergency_calls c
JOIN dispatch_shifts s     ON s.shift_id = c.shift_id
JOIN call_types t          ON t.call_code = c.call_code
JOIN locations l           ON l.location_id = c.location_id
JOIN incident_addresses a  ON a.address_id = l.address_id
LEFT JOIN response_metrics m  ON m.call_no = c.call_no
LEFT JOIN call_dispositions d ON d.call_no = c.call_no
LEFT JOIN responding_units u  ON u.unit_id = d.unit_id;

-- BP1. Response speed by precinct area and priority level (citizen calls that got a unit)
CREATE OR REPLACE VIEW v_response_by_precinct AS
SELECT l.precinct_sca,
       FLOOR(c.priority / 10)                 AS priority_level,
       COUNT(*)                               AS calls,
       ROUND(AVG(m.dispatch_time), 1)         AS avg_dispatch_min,
       ROUND(AVG(m.travel_time), 1)           AS avg_travel_min,
       ROUND(AVG(m.tot_response_time), 1)     AS avg_response_min
FROM emergency_calls c
JOIN locations l        ON l.location_id = c.location_id
JOIN response_metrics m ON m.call_no = c.call_no
WHERE c.officer_initiated = 0 AND m.tot_response_time > 0 AND l.precinct_sca IS NOT NULL
GROUP BY l.precinct_sca, FLOOR(c.priority / 10);

-- BP2. Demand by weekday and hour
CREATE OR REPLACE VIEW v_calls_by_hour_weekday AS
SELECT DAYNAME(s.call_date)  AS day_of_week,
       DAYOFWEEK(s.call_date) AS day_num,
       s.call_hour,
       COUNT(*)               AS calls
FROM emergency_calls c
JOIN dispatch_shifts s ON s.shift_id = c.shift_id
GROUP BY DAYNAME(s.call_date), DAYOFWEEK(s.call_date), s.call_hour;

-- BP3. Outcomes by call category
CREATE OR REPLACE VIEW v_outcome_by_category AS
SELECT t.category, d.disposition, COUNT(*) AS calls
FROM emergency_calls c
JOIN call_types t        ON t.call_code = c.call_code
JOIN call_dispositions d ON d.call_no = c.call_no
WHERE d.disposition IS NOT NULL
GROUP BY t.category, d.disposition;

-- BP4. Repeat-call addresses (citizen calls only)
CREATE OR REPLACE VIEW v_repeat_addresses AS
SELECT a.address_id, a.incident_address, COUNT(*) AS calls
FROM emergency_calls c
JOIN locations l          ON l.location_id = c.location_id
JOIN incident_addresses a ON a.address_id = l.address_id
WHERE c.officer_initiated = 0
GROUP BY a.address_id, a.incident_address;

DROP PROCEDURE IF EXISTS sp_slowest_areas;
DROP PROCEDURE IF EXISTS sp_hourly_load;
DROP PROCEDURE IF EXISTS sp_category_outcomes;
DROP PROCEDURE IF EXISTS sp_hotspots;
DROP PROCEDURE IF EXISTS sp_get_category_performance;

DELIMITER //

-- BP1: slowest precinct areas for a priority level, e.g. CALL sp_slowest_areas(1, 10);
CREATE PROCEDURE sp_slowest_areas(IN p_priority_level INT, IN p_top INT)
BEGIN
    SELECT precinct_sca, calls, avg_dispatch_min, avg_travel_min, avg_response_min
    FROM v_response_by_precinct
    WHERE priority_level = p_priority_level AND calls >= 50
    ORDER BY avg_response_min DESC
    LIMIT p_top;
END //

-- BP2: calls per hour for one category, or all calls if NULL, e.g. CALL sp_hourly_load('ASSAULT');
CREATE PROCEDURE sp_hourly_load(IN p_category VARCHAR(100))
BEGIN
    SELECT s.call_hour, COUNT(*) AS calls
    FROM emergency_calls c
    JOIN dispatch_shifts s ON s.shift_id = c.shift_id
    JOIN call_types t      ON t.call_code = c.call_code
    WHERE p_category IS NULL OR t.category = p_category
    GROUP BY s.call_hour
    ORDER BY s.call_hour;
END //

-- BP3: outcome mix of one category, e.g. CALL sp_category_outcomes('DISORDERLY PERSON');
CREATE PROCEDURE sp_category_outcomes(IN p_category VARCHAR(100))
BEGIN
    SELECT disposition, calls,
           ROUND(100 * calls / SUM(calls) OVER (), 1) AS pct
    FROM v_outcome_by_category
    WHERE category = p_category
    ORDER BY calls DESC;
END //

-- BP4: addresses with at least p_min_calls calls of a category (NULL = all), e.g. CALL sp_hotspots('FAMILY TROUBLE', 30);
CREATE PROCEDURE sp_hotspots(IN p_category VARCHAR(100), IN p_min_calls INT)
BEGIN
    SELECT a.incident_address, COUNT(*) AS calls
    FROM emergency_calls c
    JOIN call_types t         ON t.call_code = c.call_code
    JOIN locations l          ON l.location_id = c.location_id
    JOIN incident_addresses a ON a.address_id = l.address_id
    WHERE c.officer_initiated = 0 AND (p_category IS NULL OR t.category = p_category)
    GROUP BY a.address_id, a.incident_address
    HAVING COUNT(*) >= p_min_calls
    ORDER BY calls DESC
    LIMIT 20;
END //

-- Kept from the team's original model: calls and response times of one category by shift period,
-- e.g. CALL sp_get_category_performance('ASSAULT');
CREATE PROCEDURE sp_get_category_performance(IN p_category VARCHAR(100))
BEGIN
    SELECT t.category,
           CASE WHEN s.call_hour BETWEEN 6 AND 13 THEN 'Morning'
                WHEN s.call_hour BETWEEN 14 AND 21 THEN 'Afternoon'
                ELSE 'Night' END AS shift_period,
           COUNT(*) AS total_calls,
           ROUND(AVG(m.dispatch_time), 2)     AS avg_dispatch_min,
           ROUND(AVG(m.travel_time), 2)       AS avg_travel_min,
           ROUND(AVG(m.tot_response_time), 2) AS avg_total_response_min
    FROM emergency_calls c
    JOIN call_types t       ON t.call_code = c.call_code
    JOIN dispatch_shifts s  ON s.shift_id = c.shift_id
    JOIN response_metrics m ON m.call_no = c.call_no
    WHERE t.category = p_category AND c.officer_initiated = 0 AND m.tot_response_time > 0
    GROUP BY t.category, shift_period
    ORDER BY total_calls DESC;
END //

DELIMITER ;
