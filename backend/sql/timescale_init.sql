-- Runs automatically in the TimescaleDB container on first start.
-- The API creates tables on boot and promotes market_prices to a hypertable;
-- this file adds the continuous aggregate used for fast weekly OHLCV queries.
CREATE EXTENSION IF NOT EXISTS timescaledb;
