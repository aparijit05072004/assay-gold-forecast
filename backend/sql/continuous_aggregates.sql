-- Optional: run after the API has created tables (psql -f sql/continuous_aggregates.sql)
CREATE MATERIALIZED VIEW IF NOT EXISTS market_prices_1w
WITH (timescaledb.continuous) AS
SELECT symbol,
       time_bucket('7 days', time) AS bucket,
       first(open, time) AS open,
       max(high)         AS high,
       min(low)          AS low,
       last(close, time) AS close,
       sum(volume)       AS volume
FROM market_prices
WHERE "interval" = '1d'
GROUP BY symbol, bucket
WITH NO DATA;

SELECT add_continuous_aggregate_policy('market_prices_1w',
  start_offset => INTERVAL '1 month', end_offset => INTERVAL '1 day',
  schedule_interval => INTERVAL '1 day');
