# Report query benchmark

- Commit: `4b9b4cc`
- Run at: 2026-12-01 18:24
- Server: PostgreSQL 16.16 on aarch64-unknown-linux-musl, compiled by gcc (Alpine 15.2.0) 15.2.0, 64-bit
- Method: `ANALYZE;` then, per query, 1 warm-up plus 5 runs of `EXPLAIN (ANALYZE, BUFFERS)` on the exact SQL in `db/queries.sql`.
- The date window is as written in the file (`2026-11-01` to `2026-12-03`).

## Table row counts

| Table | Rows |
|---|---|
| provider | 2 |
| vehicle_type | 2 |
| service_zone | 3 |
| parking_area | 3 |
| rider | 13 |
| technician | 4 |
| battery | 15 |
| vehicle | 10 |
| trip | 30 |
| battery_swap | 2 |
| maintenance_ticket | 8 |
| relocation_task | 4 |

## Summary

| Report | Rows returned | Scans used | Planning ms (median) | Execution ms (median) | Execution ms (min–max) |
|---|---|---|---|---|---|
| FR8 | 25 | Seq Scan on service_zone<br>Seq Scan on trip | 0.073 | 0.069 | 0.057–0.077 |
| FR9 | 4 | Seq Scan on provider<br>Seq Scan on trip<br>Seq Scan on vehicle<br>Seq Scan on vehicle_type | 0.160 | 0.096 | 0.083–0.115 |
| FR10 | 4 | Seq Scan on maintenance_ticket<br>Seq Scan on provider<br>Seq Scan on vehicle | 0.077 | 0.050 | 0.045–0.054 |
| FR10b | 1 | Seq Scan on maintenance_ticket<br>Seq Scan on provider<br>Seq Scan on vehicle | 0.079 | 0.050 | 0.041–0.053 |
| FR11 | 3 | Seq Scan on battery<br>Seq Scan on parking_area<br>Seq Scan on service_zone<br>Seq Scan on trip<br>Seq Scan on vehicle | 0.245 | 0.151 | 0.112–0.382 |

## Plans (one representative run each)

### FR8: Analyse Trip Demand (Trip counts & average duration by starting zone, date, and hour)

```sql
SELECT
    sz.zone_name AS starting_zone,
    DATE(t.start_time) AS trip_date,
    EXTRACT(HOUR FROM t.start_time) AS trip_hour,
    COUNT(t.trip_id) AS trip_count,
    ROUND(AVG(EXTRACT(EPOCH FROM (t.end_time - t.start_time)) / 60.0), 2) AS avg_duration_minutes
FROM trip t
JOIN service_zone sz ON t.start_zone_id = sz.zone_id
WHERE t.trip_status = 'completed'
  AND t.start_time BETWEEN '2026-11-01' AND '2026-12-03'
GROUP BY sz.zone_name, DATE(t.start_time), EXTRACT(HOUR FROM t.start_time)
ORDER BY trip_count DESC, trip_date DESC;
```

```
Sort  (cost=5.87..5.94 rows=30 width=108) (actual time=0.049..0.050 rows=25 loops=1)
  Sort Key: (count(t.trip_id)) DESC, (date(t.start_time)) DESC
  Sort Method: quicksort  Memory: 27kB
  Buffers: shared hit=3
  ->  HashAggregate  (cost=4.53..5.13 rows=30 width=108) (actual time=0.036..0.042 rows=25 loops=1)
        Group Key: sz.zone_name, date(t.start_time), EXTRACT(hour FROM t.start_time)
        Batches: 1  Memory Usage: 32kB
        Buffers: shared hit=3
        ->  Hash Join  (cost=1.07..3.93 rows=30 width=88) (actual time=0.017..0.025 rows=30 loops=1)
              Hash Cond: (t.start_zone_id = sz.zone_id)
              Buffers: shared hit=3
              ->  Seq Scan on trip t  (cost=0.00..2.52 rows=30 width=24) (actual time=0.004..0.007 rows=30 loops=1)
                    Filter: ((start_time >= '2026-11-01 00:00:00'::timestamp without time zone) AND (start_time <= '2026-12-03 00:00:00'::timestamp without time zone) AND ((trip_status)::text = 'completed'::text))
                    Buffers: shared hit=2
              ->  Hash  (cost=1.03..1.03 rows=3 width=36) (actual time=0.003..0.003 rows=3 loops=1)
                    Buckets: 1024  Batches: 1  Memory Usage: 9kB
                    Buffers: shared hit=1
                    ->  Seq Scan on service_zone sz  (cost=0.00..1.03 rows=3 width=36) (actual time=0.001..0.001 rows=3 loops=1)
                          Buffers: shared hit=1
Planning:
  Buffers: shared hit=4
Planning Time: 0.135 ms
Execution Time: 0.068 ms
```

### FR9: Compare Provider and Vehicle-Type Usage

```sql
SELECT
    p.provider_name,
    vt.type_name,
    COUNT(t.trip_id) AS completed_trips,
    COALESCE(SUM(t.distance), 0) AS total_distance_km,
    ROUND(AVG(EXTRACT(EPOCH FROM (t.end_time - t.start_time)) / 60.0), 2) AS avg_duration_minutes
FROM trip t
JOIN vehicle v ON t.vehicle_id = v.vehicle_id
JOIN provider p ON v.provider_id = p.provider_id
JOIN vehicle_type vt ON v.type_id = vt.type_id
WHERE t.trip_status = 'completed'
  AND t.start_time BETWEEN '2026-11-01' AND '2026-12-03'
GROUP BY p.provider_name, vt.type_name
ORDER BY completed_trips DESC;
```

```
Sort  (cost=7.15..7.16 rows=4 width=94) (actual time=0.069..0.070 rows=4 loops=1)
  Sort Key: (count(t.trip_id)) DESC
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=5
  ->  HashAggregate  (cost=7.04..7.11 rows=4 width=94) (actual time=0.064..0.066 rows=4 loops=1)
        Group Key: p.provider_name, vt.type_name
        Batches: 1  Memory Usage: 24kB
        Buffers: shared hit=5
        ->  Hash Join  (cost=3.31..6.44 rows=30 width=48) (actual time=0.026..0.052 rows=30 loops=1)
              Hash Cond: (v.type_id = vt.type_id)
              Buffers: shared hit=5
              ->  Hash Join  (cost=2.27..5.15 rows=30 width=44) (actual time=0.014..0.024 rows=30 loops=1)
                    Hash Cond: (v.provider_id = p.provider_id)
                    Buffers: shared hit=4
                    ->  Hash Join  (cost=1.23..3.86 rows=30 width=34) (actual time=0.008..0.015 rows=30 loops=1)
                          Hash Cond: (t.vehicle_id = v.vehicle_id)
                          Buffers: shared hit=3
                          ->  Seq Scan on trip t  (cost=0.00..2.52 rows=30 width=30) (actual time=0.001..0.005 rows=30 loops=1)
                                Filter: ((start_time >= '2026-11-01 00:00:00'::timestamp without time zone) AND (start_time <= '2026-12-03 00:00:00'::timestamp without time zone) AND ((trip_status)::text = 'completed'::text))
                                Buffers: shared hit=2
                          ->  Hash  (cost=1.10..1.10 rows=10 width=12) (actual time=0.004..0.004 rows=10 loops=1)
                                Buckets: 1024  Batches: 1  Memory Usage: 9kB
                                Buffers: shared hit=1
                                ->  Seq Scan on vehicle v  (cost=0.00..1.10 rows=10 width=12) (actual time=0.001..0.001 rows=10 loops=1)
                                      Buffers: shared hit=1
                    ->  Hash  (cost=1.02..1.02 rows=2 width=18) (actual time=0.003..0.003 rows=2 loops=1)
                          Buckets: 1024  Batches: 1  Memory Usage: 9kB
                          Buffers: shared hit=1
                          ->  Seq Scan on provider p  (cost=0.00..1.02 rows=2 width=18) (actual time=0.000..0.001 rows=2 loops=1)
                                Buffers: shared hit=1
              ->  Hash  (cost=1.02..1.02 rows=2 width=12) (actual time=0.004..0.004 rows=2 loops=1)
                    Buckets: 1024  Batches: 1  Memory Usage: 9kB
                    Buffers: shared hit=1
                    ->  Seq Scan on vehicle_type vt  (cost=0.00..1.02 rows=2 width=12) (actual time=0.001..0.001 rows=2 loops=1)
                          Buffers: shared hit=1
Planning:
  Buffers: shared hit=22
Planning Time: 0.159 ms
Execution Time: 0.099 ms
```

### FR10: Evaluate Maintenance Performance (Unresolved age, avg resolution time, repeat-issue vehicles)

```sql
SELECT
    p.provider_name,
    mt.priority,
    COUNT(*) FILTER (WHERE mt.status <> 'closed') AS unresolved_tickets,
    ROUND(AVG(EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - mt.opening_time)) / 3600.0)
          FILTER (WHERE mt.status <> 'closed'), 2) AS avg_open_age_hours,
    ROUND(AVG(EXTRACT(EPOCH FROM (mt.completion_time - mt.opening_time)) / 3600.0)
          FILTER (WHERE mt.status = 'closed'), 2) AS avg_resolution_hours
FROM maintenance_ticket mt
JOIN vehicle v ON mt.vehicle_id = v.vehicle_id
JOIN provider p ON v.provider_id = p.provider_id
GROUP BY p.provider_name, mt.priority
ORDER BY p.provider_name, mt.priority;
```

```
GroupAggregate  (cost=3.57..4.07 rows=8 width=91) (actual time=0.033..0.039 rows=4 loops=1)
  Group Key: p.provider_name, mt.priority
  Buffers: shared hit=3
  ->  Sort  (cost=3.57..3.59 rows=8 width=42) (actual time=0.029..0.030 rows=8 loops=1)
        Sort Key: p.provider_name, mt.priority
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=3
        ->  Hash Join  (cost=2.27..3.45 rows=8 width=42) (actual time=0.022..0.024 rows=8 loops=1)
              Hash Cond: (v.provider_id = p.provider_id)
              Buffers: shared hit=3
              ->  Hash Join  (cost=1.23..2.34 rows=8 width=32) (actual time=0.013..0.015 rows=8 loops=1)
                    Hash Cond: (mt.vehicle_id = v.vehicle_id)
                    Buffers: shared hit=2
                    ->  Seq Scan on maintenance_ticket mt  (cost=0.00..1.08 rows=8 width=32) (actual time=0.001..0.001 rows=8 loops=1)
                          Buffers: shared hit=1
                    ->  Hash  (cost=1.10..1.10 rows=10 width=8) (actual time=0.005..0.005 rows=10 loops=1)
                          Buckets: 1024  Batches: 1  Memory Usage: 9kB
                          Buffers: shared hit=1
                          ->  Seq Scan on vehicle v  (cost=0.00..1.10 rows=10 width=8) (actual time=0.001..0.001 rows=10 loops=1)
                                Buffers: shared hit=1
              ->  Hash  (cost=1.02..1.02 rows=2 width=18) (actual time=0.004..0.004 rows=2 loops=1)
                    Buckets: 1024  Batches: 1  Memory Usage: 9kB
                    Buffers: shared hit=1
                    ->  Seq Scan on provider p  (cost=0.00..1.02 rows=2 width=18) (actual time=0.001..0.002 rows=2 loops=1)
                          Buffers: shared hit=1
Planning:
  Buffers: shared hit=14
Planning Time: 0.102 ms
Execution Time: 0.064 ms
```

### FR10b: Identify Vehicles with Repeated Maintenance Issues (>= 2 tickets)

```sql
SELECT
    v.vehicle_id,
    p.provider_name,
    COUNT(mt.ticket_id) AS total_tickets
FROM vehicle v
JOIN provider p ON v.provider_id = p.provider_id
JOIN maintenance_ticket mt ON v.vehicle_id = mt.vehicle_id
GROUP BY v.vehicle_id, p.provider_name
HAVING COUNT(mt.ticket_id) >= 2
ORDER BY total_tickets DESC;
```

```
Sort  (cost=3.63..3.64 rows=3 width=26) (actual time=0.025..0.025 rows=1 loops=1)
  Sort Key: (count(mt.ticket_id)) DESC
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=3
  ->  HashAggregate  (cost=3.51..3.61 rows=3 width=26) (actual time=0.022..0.023 rows=1 loops=1)
        Group Key: v.vehicle_id, p.provider_name
        Filter: (count(mt.ticket_id) >= 2)
        Batches: 1  Memory Usage: 24kB
        Rows Removed by Filter: 5
        Buffers: shared hit=3
        ->  Hash Join  (cost=2.27..3.45 rows=8 width=22) (actual time=0.018..0.021 rows=8 loops=1)
              Hash Cond: (v.provider_id = p.provider_id)
              Buffers: shared hit=3
              ->  Hash Join  (cost=1.23..2.34 rows=8 width=12) (actual time=0.011..0.013 rows=8 loops=1)
                    Hash Cond: (mt.vehicle_id = v.vehicle_id)
                    Buffers: shared hit=2
                    ->  Seq Scan on maintenance_ticket mt  (cost=0.00..1.08 rows=8 width=8) (actual time=0.001..0.001 rows=8 loops=1)
                          Buffers: shared hit=1
                    ->  Hash  (cost=1.10..1.10 rows=10 width=8) (actual time=0.008..0.008 rows=10 loops=1)
                          Buckets: 1024  Batches: 1  Memory Usage: 9kB
                          Buffers: shared hit=1
                          ->  Seq Scan on vehicle v  (cost=0.00..1.10 rows=10 width=8) (actual time=0.001..0.001 rows=10 loops=1)
                                Buffers: shared hit=1
              ->  Hash  (cost=1.02..1.02 rows=2 width=18) (actual time=0.004..0.004 rows=2 loops=1)
                    Buckets: 1024  Batches: 1  Memory Usage: 9kB
                    Buffers: shared hit=1
                    ->  Seq Scan on provider p  (cost=0.00..1.02 rows=2 width=18) (actual time=0.001..0.001 rows=2 loops=1)
                          Buffers: shared hit=1
Planning:
  Buffers: shared hit=14
Planning Time: 0.072 ms
Execution Time: 0.047 ms
```

### FR11: Support Relocation Decisions (Compare departures vs. arrivals by zone + current rentable vehicles, same rule as FR1)

```sql
WITH departures AS (
    SELECT start_zone_id AS zone_id, COUNT(*) AS departure_count
    FROM trip
    WHERE start_time BETWEEN '2026-11-01' AND '2026-12-03'
    GROUP BY start_zone_id
),
arrivals AS (
    SELECT end_zone_id AS zone_id, COUNT(*) AS arrival_count
    FROM trip
    WHERE trip_status = 'completed' AND end_time BETWEEN '2026-11-01' AND '2026-12-03'
    GROUP BY end_zone_id
),
available_now AS (
    SELECT pa.zone_id, COUNT(v.vehicle_id) AS available_vehicles
    FROM parking_area pa
    LEFT JOIN vehicle v ON ROUND(v.current_latitude, 4) = ROUND(pa.center_latitude, 4)
                       AND ROUND(v.current_longitude, 4) = ROUND(pa.center_longitude, 4)
                       AND v.operational_status = 'available'
                       -- Same rule as FR1 and the trip trigger: serviceable battery at 20% or more
                       AND EXISTS (SELECT 1 FROM battery b
                                   WHERE b.battery_id = v.installed_battery_id
                                     AND b.service_status = 'serviceable'
                                     AND b.charge_percentage >= 20)
    GROUP BY pa.zone_id
)
SELECT
    sz.zone_name,
    COALESCE(d.departure_count, 0) AS departures,
    COALESCE(a.arrival_count, 0) AS arrivals,
    (COALESCE(a.arrival_count, 0) - COALESCE(d.departure_count, 0)) AS net_flow,
    COALESCE(av.available_vehicles, 0) AS current_available_vehicles
FROM service_zone sz
LEFT JOIN departures d ON sz.zone_id = d.zone_id
LEFT JOIN arrivals a ON sz.zone_id = a.zone_id
LEFT JOIN available_now av ON sz.zone_id = av.zone_id
ORDER BY current_available_vehicles ASC, net_flow ASC;
```

```
Sort  (cost=10.50..10.51 rows=3 width=64) (actual time=0.061..0.069 rows=3 loops=1)
  Sort Key: (COALESCE(av.available_vehicles, '0'::bigint)), ((COALESCE(a.arrival_count, '0'::bigint) - COALESCE(d.departure_count, '0'::bigint)))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=8
  ->  Nested Loop Left Join  (cost=9.04..10.48 rows=3 width=64) (actual time=0.054..0.064 rows=3 loops=1)
        Join Filter: (sz.zone_id = av.zone_id)
        Rows Removed by Join Filter: 3
        Buffers: shared hit=8
        ->  Nested Loop Left Join  (cost=5.37..6.60 rows=3 width=52) (actual time=0.022..0.031 rows=3 loops=1)
              Join Filter: (sz.zone_id = a.zone_id)
              Rows Removed by Join Filter: 3
              Buffers: shared hit=5
              ->  Hash Left Join  (cost=2.70..3.75 rows=3 width=44) (actual time=0.014..0.015 rows=3 loops=1)
                    Hash Cond: (sz.zone_id = d.zone_id)
                    Buffers: shared hit=3
                    ->  Seq Scan on service_zone sz  (cost=0.00..1.03 rows=3 width=36) (actual time=0.001..0.001 rows=3 loops=1)
                          Buffers: shared hit=1
                    ->  Hash  (cost=2.66..2.66 rows=3 width=12) (actual time=0.009..0.009 rows=3 loops=1)
                          Buckets: 1024  Batches: 1  Memory Usage: 9kB
                          Buffers: shared hit=2
                          ->  Subquery Scan on d  (cost=2.60..2.66 rows=3 width=12) (actual time=0.006..0.007 rows=3 loops=1)
                                Buffers: shared hit=2
                                ->  HashAggregate  (cost=2.60..2.63 rows=3 width=12) (actual time=0.006..0.007 rows=3 loops=1)
                                      Group Key: trip.start_zone_id
                                      Batches: 1  Memory Usage: 24kB
                                      Buffers: shared hit=2
                                      ->  Seq Scan on trip  (cost=0.00..2.45 rows=30 width=4) (actual time=0.001..0.003 rows=30 loops=1)
                                            Filter: ((start_time >= '2026-11-01 00:00:00'::timestamp without time zone) AND (start_time <= '2026-12-03 00:00:00'::timestamp without time zone))
                                            Buffers: shared hit=2
              ->  Materialize  (cost=2.68..2.75 rows=3 width=12) (actual time=0.003..0.005 rows=2 loops=3)
                    Buffers: shared hit=2
                    ->  Subquery Scan on a  (cost=2.68..2.73 rows=3 width=12) (actual time=0.006..0.012 rows=3 loops=1)
                          Buffers: shared hit=2
                          ->  HashAggregate  (cost=2.68..2.71 rows=3 width=12) (actual time=0.006..0.006 rows=3 loops=1)
                                Group Key: trip_1.end_zone_id
                                Batches: 1  Memory Usage: 24kB
                                Buffers: shared hit=2
                                ->  Seq Scan on trip trip_1  (cost=0.00..2.52 rows=30 width=4) (actual time=0.001..0.004 rows=30 loops=1)
                                      Filter: ((end_time >= '2026-11-01 00:00:00'::timestamp without time zone) AND (end_time <= '2026-12-03 00:00:00'::timestamp without time zone) AND ((trip_status)::text = 'completed'::text))
                                      Buffers: shared hit=2
        ->  Materialize  (cost=3.66..3.76 rows=3 width=12) (actual time=0.010..0.011 rows=2 loops=3)
              Buffers: shared hit=3
              ->  Subquery Scan on av  (cost=3.66..3.75 rows=3 width=12) (actual time=0.030..0.031 rows=3 loops=1)
                    Buffers: shared hit=3
                    ->  GroupAggregate  (cost=3.66..3.72 rows=3 width=12) (actual time=0.029..0.030 rows=3 loops=1)
                          Group Key: pa.zone_id
                          Buffers: shared hit=3
                          ->  Sort  (cost=3.66..3.67 rows=3 width=8) (actual time=0.028..0.029 rows=6 loops=1)
                                Sort Key: pa.zone_id
                                Sort Method: quicksort  Memory: 25kB
                                Buffers: shared hit=3
                                ->  Hash Right Join  (cost=2.29..3.64 rows=3 width=8) (actual time=0.021..0.025 rows=6 loops=1)
                                      Hash Cond: ((round(v.current_latitude, 4) = round(pa.center_latitude, 4)) AND (round(v.current_longitude, 4) = round(pa.center_longitude, 4)))
                                      Buffers: shared hit=3
                                      ->  Hash Join  (cost=1.21..2.48 rows=6 width=18) (actual time=0.013..0.014 rows=6 loops=1)
                                            Hash Cond: (b.battery_id = v.installed_battery_id)
                                            Buffers: shared hit=2
                                            ->  Seq Scan on battery b  (cost=0.00..1.23 rows=12 width=4) (actual time=0.001..0.002 rows=11 loops=1)
                                                  Filter: ((charge_percentage >= 20) AND ((service_status)::text = 'serviceable'::text))
                                                  Rows Removed by Filter: 4
                                                  Buffers: shared hit=1
                                            ->  Hash  (cost=1.12..1.12 rows=7 width=22) (actual time=0.005..0.005 rows=7 loops=1)
                                                  Buckets: 1024  Batches: 1  Memory Usage: 9kB
                                                  Buffers: shared hit=1
                                                  ->  Seq Scan on vehicle v  (cost=0.00..1.12 rows=7 width=22) (actual time=0.001..0.003 rows=7 loops=1)
                                                        Filter: ((operational_status)::text = 'available'::text)
                                                        Rows Removed by Filter: 3
                                                        Buffers: shared hit=1
                                      ->  Hash  (cost=1.03..1.03 rows=3 width=18) (actual time=0.004..0.004 rows=3 loops=1)
                                            Buckets: 1024  Batches: 1  Memory Usage: 9kB
                                            Buffers: shared hit=1
                                            ->  Seq Scan on parking_area pa  (cost=0.00..1.03 rows=3 width=18) (actual time=0.001..0.001 rows=3 loops=1)
                                                  Buffers: shared hit=1
Planning:
  Buffers: shared hit=12
Planning Time: 0.178 ms
Execution Time: 0.125 ms
```

