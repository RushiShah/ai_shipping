-- Local development credentials only. Deployed environments supply their own.
CREATE ROLE logistics_owner LOGIN PASSWORD 'owner_dev';
CREATE ROLE logistics_app LOGIN PASSWORD 'app_dev' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE logistics_worker LOGIN PASSWORD 'worker_dev' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE logistics OWNER logistics_owner;
CREATE DATABASE logistics_test OWNER logistics_owner;
\connect logistics
GRANT USAGE ON SCHEMA public TO logistics_app;
\connect logistics_test
GRANT USAGE ON SCHEMA public TO logistics_app;
