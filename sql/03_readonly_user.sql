-- Optional extra safety layer: a MySQL user that can only read.
-- Put this user into .env (MYSQL_USER / MYSQL_PASSWORD) for the agent and the app,
-- then even a query that slips past is_safe_sql() cannot change data.
CREATE USER IF NOT EXISTS 'agent_reader'@'localhost' IDENTIFIED BY 'change_me';
GRANT SELECT, EXECUTE, SHOW VIEW ON detroit_911_db.* TO 'agent_reader'@'localhost';
FLUSH PRIVILEGES;
