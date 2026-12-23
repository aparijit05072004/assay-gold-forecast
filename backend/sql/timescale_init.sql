-- Runs automatically in the TimescaleDB container on first start.
-- The API then creates its tables on boot and promotes market_prices to a hypertable.
-- The optional weekly aggregate lives in continuous_aggregates.sql.
CREATE EXTENSION IF NOT EXISTS timescaledb;
