CREATE OR REPLACE VIEW vw_call_summary AS
SELECT c.call_no, s.call_date + c.call_time AS call_datetime, s.call_date, s.call_hour,
       dayname(s.call_date) AS day_of_week,
       CASE WHEN s.call_hour BETWEEN 6 AND 13 THEN 'Morning' WHEN s.call_hour BETWEEN 14 AND 21 THEN 'Afternoon' ELSE 'Night' END AS shift_period,
       c.agency, c.priority, FLOOR(c.priority / 10) AS priority_level, t.category, c.call_description, c.officer_initiated,
       a.incident_address, l.precinct_sca, u.unit_code, d.disposition,
       m.dispatch_time, m.travel_time, m.tot_response_time, m.time_on_scene, m.total_time
FROM emergency_calls c
JOIN dispatch_shifts s ON s.shift_id = c.shift_id
JOIN call_types t ON t.call_code = c.call_code
JOIN locations l ON l.location_id = c.location_id
JOIN incident_addresses a ON a.address_id = l.address_id
LEFT JOIN response_metrics m ON m.call_no = c.call_no
LEFT JOIN call_dispositions d ON d.call_no = c.call_no
LEFT JOIN responding_units u ON u.unit_id = d.unit_id;
CREATE OR REPLACE VIEW v_response_by_precinct AS
SELECT l.precinct_sca, FLOOR(c.priority / 10) AS priority_level, COUNT(*) AS calls,
       ROUND(AVG(m.dispatch_time), 1) AS avg_dispatch_min, ROUND(AVG(m.travel_time), 1) AS avg_travel_min,
       ROUND(AVG(m.tot_response_time), 1) AS avg_response_min
FROM emergency_calls c JOIN locations l ON l.location_id = c.location_id JOIN response_metrics m ON m.call_no = c.call_no
WHERE c.officer_initiated = 0 AND m.tot_response_time > 0 AND l.precinct_sca IS NOT NULL
GROUP BY l.precinct_sca, FLOOR(c.priority / 10);
CREATE OR REPLACE VIEW v_calls_by_hour_weekday AS
SELECT dayname(s.call_date) AS day_of_week, dayofweek(s.call_date) + 1 AS day_num, s.call_hour, COUNT(*) AS calls
FROM emergency_calls c JOIN dispatch_shifts s ON s.shift_id = c.shift_id
GROUP BY dayname(s.call_date), dayofweek(s.call_date) + 1, s.call_hour;
CREATE OR REPLACE VIEW v_outcome_by_category AS
SELECT t.category, d.disposition, COUNT(*) AS calls
FROM emergency_calls c JOIN call_types t ON t.call_code = c.call_code JOIN call_dispositions d ON d.call_no = c.call_no
WHERE d.disposition IS NOT NULL GROUP BY t.category, d.disposition;
CREATE OR REPLACE VIEW v_repeat_addresses AS
SELECT a.address_id, a.incident_address, COUNT(*) AS calls
FROM emergency_calls c JOIN locations l ON l.location_id = c.location_id JOIN incident_addresses a ON a.address_id = l.address_id
WHERE c.officer_initiated = 0 GROUP BY a.address_id, a.incident_address;
