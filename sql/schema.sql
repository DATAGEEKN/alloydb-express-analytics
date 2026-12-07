-- Target tables for the benchmark.
-- Money columns are numeric(10,2); every type here is supported by the AlloyDB columnar engine.
-- No indexes on yellow_trips on purpose: the comparison is full-scan row store vs column store.

DROP TABLE IF EXISTS yellow_trips;
CREATE TABLE yellow_trips (
    vendor_id            smallint,
    pickup_at            timestamp NOT NULL,
    dropoff_at           timestamp NOT NULL,
    passenger_count      smallint,
    trip_distance        double precision,
    rate_code_id         smallint,
    pickup_zone_id       smallint,
    dropoff_zone_id      smallint,
    payment_type         smallint,
    fare_amount          numeric(10,2),
    tip_amount           numeric(10,2),
    tolls_amount         numeric(10,2),
    total_amount         numeric(10,2),
    congestion_surcharge numeric(10,2),
    airport_fee          numeric(10,2)
);

DROP TABLE IF EXISTS taxi_zones;
CREATE TABLE taxi_zones (
    zone_id      smallint PRIMARY KEY,
    borough      text,
    zone         text,
    service_zone text
);
