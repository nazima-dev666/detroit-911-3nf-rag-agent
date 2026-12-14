"""Copies detroit_911_db from MySQL/MariaDB into one DuckDB file (same tables, keys and views)."""
import sys, duckdb, pandas as pd, pymysql
out = sys.argv[1]
my = pymysql.connect(host="localhost", user="app", password="app", database="detroit_911_db")
DDL = """
CREATE TABLE incident_addresses (address_id INTEGER PRIMARY KEY, incident_address VARCHAR NOT NULL UNIQUE);
CREATE TABLE locations (location_id INTEGER PRIMARY KEY, address_id INTEGER NOT NULL REFERENCES incident_addresses(address_id),
  precinct_sca VARCHAR, latitude DOUBLE, longitude DOUBLE);
CREATE TABLE dispatch_shifts (shift_id INTEGER PRIMARY KEY, call_date DATE NOT NULL, call_hour INTEGER NOT NULL, UNIQUE(call_date, call_hour));
CREATE TABLE responding_units (unit_id INTEGER PRIMARY KEY, unit_code VARCHAR NOT NULL UNIQUE, primary_agency VARCHAR NOT NULL);
CREATE TABLE call_types (call_code VARCHAR PRIMARY KEY, category VARCHAR NOT NULL);
CREATE TABLE emergency_calls (call_no VARCHAR PRIMARY KEY, location_id INTEGER NOT NULL REFERENCES locations(location_id),
  shift_id INTEGER NOT NULL REFERENCES dispatch_shifts(shift_id), call_code VARCHAR NOT NULL REFERENCES call_types(call_code),
  agency VARCHAR NOT NULL, priority INTEGER NOT NULL, call_description VARCHAR NOT NULL, call_time TIME NOT NULL,
  officer_initiated INTEGER NOT NULL);
CREATE TABLE call_dispositions (disposition_id INTEGER PRIMARY KEY, call_no VARCHAR NOT NULL UNIQUE REFERENCES emergency_calls(call_no),
  unit_id INTEGER REFERENCES responding_units(unit_id), disposition VARCHAR);
CREATE TABLE response_metrics (metric_id INTEGER PRIMARY KEY, call_no VARCHAR NOT NULL UNIQUE REFERENCES emergency_calls(call_no),
  intake_time DOUBLE, dispatch_time DOUBLE, travel_time DOUBLE, tot_response_time DOUBLE, time_on_scene DOUBLE, total_time DOUBLE);
"""
ORDER = ["incident_addresses", "locations", "dispatch_shifts", "responding_units", "call_types",
         "emergency_calls", "call_dispositions", "response_metrics"]
db = duckdb.connect(out)
db.execute(DDL).fetchall()
for t in ORDER:
    df = pd.read_sql(f"SELECT * FROM {t}", my)
    if t == "emergency_calls":
        df["call_time"] = df["call_time"].apply(lambda x: str(x).split(" days ")[-1] if pd.notna(x) else None)
    for c in df.columns:
        if df[c].dtype == object and t in ("locations", "response_metrics") and c not in ("call_no", "precinct_sca"):
            df[c] = pd.to_numeric(df[c])
    db.register("df", df)
    db.execute(f"INSERT INTO {t} SELECT * FROM df").fetchall()
    db.unregister("df")
    print(t, db.execute(f"SELECT COUNT(*) FROM {t}").fetchall()[0][0])
db.execute(open(sys.argv[2]).read()).fetchall()
db.execute("CHECKPOINT").fetchall()
db.close()
