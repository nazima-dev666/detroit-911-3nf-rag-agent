-- Detroit 911 Calls for Service: recommended 3NF schema (MySQL 8)
-- Based on the ER model in EER-Diagram.mwb, with the audit fixes applied
-- (see audit/ER_audit.md). Every table except call_types has >= 1,000 real rows.

DROP DATABASE IF EXISTS detroit_911_db;
CREATE DATABASE detroit_911_db CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
USE detroit_911_db;

-- 1. Unique street addresses / intersections (~56k rows)
CREATE TABLE incident_addresses (
    address_id        INT          NOT NULL AUTO_INCREMENT,
    incident_address  VARCHAR(255) NOT NULL,
    PRIMARY KEY (address_id),
    UNIQUE KEY uq_address (incident_address)
);

-- 2. Geocoded points: an address + coordinates + police scout car area (~113k rows)
CREATE TABLE locations (
    location_id   INT          NOT NULL AUTO_INCREMENT,
    address_id    INT          NOT NULL,
    precinct_sca  VARCHAR(10)  NULL,
    latitude      DECIMAL(9,6) NULL,
    longitude     DECIMAL(9,6) NULL,
    PRIMARY KEY (location_id),
    KEY idx_locations_precinct (precinct_sca),
    CONSTRAINT fk_locations_address FOREIGN KEY (address_id)
        REFERENCES incident_addresses (address_id)
);

-- 3. One row per calendar date + hour of the day (180 days x 24 h = 4,320 rows)
CREATE TABLE dispatch_shifts (
    shift_id   INT      NOT NULL AUTO_INCREMENT,
    call_date  DATE     NOT NULL,
    call_hour  TINYINT  NOT NULL,
    PRIMARY KEY (shift_id),
    UNIQUE KEY uq_shift (call_date, call_hour)
);

-- 4. Police units that responded (1,749 rows)
CREATE TABLE responding_units (
    unit_id         INT          NOT NULL AUTO_INCREMENT,
    unit_code       VARCHAR(50)  NOT NULL,
    primary_agency  VARCHAR(20)  NOT NULL,
    PRIMARY KEY (unit_id),
    UNIQUE KEY uq_unit_code (unit_code)
);

-- 5. Call code lookup (293 rows). Needed for 3NF: call_code -> category.
--    It is an extra table, not one of the five tables that must have 1,000+ rows.
CREATE TABLE call_types (
    call_code  VARCHAR(30)  NOT NULL,
    category   VARCHAR(100) NOT NULL,
    PRIMARY KEY (call_code),
    KEY idx_call_types_category (category)
);

-- 6. Fact table: one row per 911 call (~466k rows)
CREATE TABLE emergency_calls (
    call_no            VARCHAR(30)  NOT NULL,
    location_id        INT          NOT NULL,
    shift_id           INT          NOT NULL,
    call_code          VARCHAR(30)  NOT NULL,
    agency             VARCHAR(20)  NOT NULL,
    priority           INT          NOT NULL,
    call_description   VARCHAR(255) NOT NULL,
    call_time          TIME         NOT NULL,
    officer_initiated  TINYINT(1)   NOT NULL,
    PRIMARY KEY (call_no),
    KEY idx_calls_priority (priority),
    KEY idx_calls_agency (agency),
    CONSTRAINT fk_calls_location FOREIGN KEY (location_id) REFERENCES locations (location_id),
    CONSTRAINT fk_calls_shift    FOREIGN KEY (shift_id)    REFERENCES dispatch_shifts (shift_id),
    CONSTRAINT fk_calls_type     FOREIGN KEY (call_code)   REFERENCES call_types (call_code)
);

-- 7. Outcome of a call and the unit that handled it (~266k rows, only calls that have one)
CREATE TABLE call_dispositions (
    disposition_id  INT          NOT NULL AUTO_INCREMENT,
    call_no         VARCHAR(30)  NOT NULL,
    unit_id         INT          NULL,
    disposition     VARCHAR(150) NULL,
    PRIMARY KEY (disposition_id),
    UNIQUE KEY uq_dispositions_call (call_no),
    KEY idx_dispositions_status (disposition),
    CONSTRAINT fk_dispositions_call FOREIGN KEY (call_no) REFERENCES emergency_calls (call_no),
    CONSTRAINT fk_dispositions_unit FOREIGN KEY (unit_id) REFERENCES responding_units (unit_id)
);

-- 8. Timing of each call in minutes (1:1 with emergency_calls, ~466k rows)
CREATE TABLE response_metrics (
    metric_id          INT          NOT NULL AUTO_INCREMENT,
    call_no            VARCHAR(30)  NOT NULL,
    intake_time        DECIMAL(7,1) NULL,
    dispatch_time      DECIMAL(7,1) NULL,
    travel_time        DECIMAL(7,1) NULL,
    tot_response_time  DECIMAL(7,1) NULL,
    time_on_scene      DECIMAL(7,1) NULL,
    total_time         DECIMAL(7,1) NULL,
    PRIMARY KEY (metric_id),
    UNIQUE KEY uq_metrics_call_no (call_no),
    CONSTRAINT fk_metrics_call FOREIGN KEY (call_no) REFERENCES emergency_calls (call_no)
);
