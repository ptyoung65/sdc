-- Initialize SDC Database
-- Create additional database for testing if needed
CREATE DATABASE sdc_test_db;

-- Create schemas
CREATE SCHEMA IF NOT EXISTS auth;
CREATE SCHEMA IF NOT EXISTS chat;
CREATE SCHEMA IF NOT EXISTS documents;
CREATE SCHEMA IF NOT EXISTS monitoring;

-- Create extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";
CREATE EXTENSION IF NOT EXISTS "btree_gin";

-- Grant permissions
GRANT ALL PRIVILEGES ON DATABASE sdc_db TO sdc_user;
GRANT ALL PRIVILEGES ON DATABASE sdc_test_db TO sdc_user;
GRANT USAGE ON SCHEMA auth TO sdc_user;
GRANT USAGE ON SCHEMA chat TO sdc_user;
GRANT USAGE ON SCHEMA documents TO sdc_user;
GRANT USAGE ON SCHEMA monitoring TO sdc_user;