# ER model and 3NF audit (detroit_911_db)

The model was checked on the real data after loading the cleaned CSV with `sql/01_schema.sql`.

## Row counts after cleaning

| Table | Rows | 1,000+? |
|---|---|---|
| emergency_calls | 466,101 | yes |
| response_metrics | 466,101 | yes |
| call_dispositions | 273,342 | yes |
| locations | 113,013 | yes |
| incident_addresses | 56,494 | yes |
| dispatch_shifts | 4,286 | yes |
| responding_units | 1,749 | yes |
| call_types | 293 | no: a small lookup table, needed only for 3NF |

Seven tables have more than 1,000 rows. `call_types` is the exception: a small lookup table, kept because without it `category` would break 3NF.

## Changes from the first model and why

### 1. `category` moved out of emergency_calls
On the data, `call_code → category` holds for all 293 codes without exception. So category depends on call_code, not on the key call_no: a transitive dependency.
**Fix:** a lookup table `call_types(call_code PK, category)`; emergency_calls keeps call_code as a foreign key.
`call_description` stays in emergency_calls: 66 codes have several different descriptions, so the description depends on the call itself.

### 2. Partial dependencies in dispatch_shifts
The natural key is (call_date, call_hour). But `day_of_week` and `is_weekend` depend only on call_date, and `shift_period` only on call_hour. That breaks 2NF (and therefore 3NF).
**Fix:** these three columns were removed and compute them in queries and views: `DAYNAME(call_date)`, `DAYOFWEEK(call_date) IN (1,7)`. Added `UNIQUE (call_date, call_hour)`.

### 3. Date and hour stored twice
emergency_calls had both `call_datetime` and `shift_id`, and the shift is fully determined by call_datetime: a transitive dependency `call_no → call_datetime → shift_id`.
**Fix:** emergency_calls stores only `call_time TIME`; the date comes from dispatch_shifts.

### 4. Data types and uniqueness
- `locations.precinct_sca`: DOUBLE → `VARCHAR(10)`. It is an area code ('612', '1601'), not a number to calculate with.
- Times in response_metrics: DOUBLE → `DECIMAL(7,1)` (minutes with one decimal, as in the CSV).
- UNIQUE keys added: `incident_addresses.incident_address`, `responding_units.unit_code`, `call_dispositions.call_no`, `response_metrics.call_no`.
- Keys and indexes are created by SQL before loading; pandas only appends rows, so they are not lost.

## Relationships (ER diagram)

| Relationship | Type |
|---|---|
| incident_addresses → locations | 1 : N (one address can have several geocoded points and precinct areas) |
| locations → emergency_calls | 1 : N |
| dispatch_shifts → emergency_calls | 1 : N |
| call_types → emergency_calls | 1 : N |
| emergency_calls → response_metrics | 1 : 1 (UNIQUE call_no) |
| emergency_calls → call_dispositions | 1 : 0..1 (UNIQUE call_no; not every call has an outcome) |
| responding_units → call_dispositions | 1 : N (unit_id can be NULL) |

`docs/er_diagram.png` is drawn by `sql/make_er_diagram.py` straight from the live database (`information_schema`), so it always matches the schema. Crow's foot notation: `||` one, `>|` one or many, `o|` zero or one, `>o` zero or many. `EER-Diagram.mwb` is the same model for MySQL Workbench.

## Data problems and how they were handled

| Problem | How many | Fix |
|---|---|---|
| Exact duplicate rows | 40 | removed |
| Repeated callno with different data | 119 | kept the first record |
| Coordinates (0,0), swapped lat/lon or outside Detroit | 62,328 rows | set to NULL (kept only lat 42–43, lon −84…−82) |
| Negative values in time columns | 552 values | set to NULL |
| Empty `incident_address` | 2,892 | address taken from the `location` column, which is always filled |
| Missing `precinctsca` | 16% of calls | left NULL |
| Same address written two ways ('11000 MANNING ST' and '11000 MANNING S') | a few | noted as a limitation |
| Categories 'TS' and 'T' both mean TRAFFIC STOP; numeric categories '31', '90', '93', '99' | — | described in the RAG notes |

## Integrity checks that passed

- No orphan rows: every call_no in response_metrics and call_dispositions exists in emergency_calls.
- No duplicate primary keys after cleaning.
- No negative times, no zero coordinates, no "UNKNOWN" addresses.
- `call_code → category` holds for every code.
- All 41 reference SQL queries (30 examples + 11 hold-out) run on this schema, on MySQL 8.0, MariaDB and the DuckDB copy, with the same results.
