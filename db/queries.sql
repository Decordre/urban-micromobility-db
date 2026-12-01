-- ============================================================================
-- CSC 6710: Atlanta E-Scooters and E-bike Operations
-- File: queries.sql
-- Purpose: SQL Queries mapped directly to Functional Requirements FR1 - FR11
-- ============================================================================

-- FR1: Search Available Vehicles by provider, vehicle type, and service zone
SELECT
    v.vehicle_id,
    p.provider_name,
    vt.type_name,
    sz.zone_name,
    v.current_latitude,
    v.current_longitude,
    b.charge_percentage
FROM vehicle v
JOIN provider p ON v.provider_id = p.provider_id
JOIN vehicle_type vt ON v.type_id = vt.type_id
JOIN battery b ON v.installed_battery_id = b.battery_id
JOIN parking_area pa ON ROUND(v.current_latitude, 4) = ROUND(pa.center_latitude, 4)
                    AND ROUND(v.current_longitude, 4) = ROUND(pa.center_longitude, 4)
JOIN service_zone sz ON pa.zone_id = sz.zone_id
WHERE v.operational_status = 'available'
  AND b.service_status = 'serviceable'
  AND b.charge_percentage >= 20;

-- FR2: Start a Trip (Validation handled atomically by trg_before_trip_insert)
INSERT INTO trip (rider_id, vehicle_id, start_parking_area_id, start_zone_id, start_latitude, start_longitude, trip_status)
VALUES (1, 1, 1, 1, 33.753746, -84.386330, 'active')
RETURNING trip_id, start_time, trip_status;

-- FR3: Complete a Trip & Calculate Duration (Updates vehicle location/status via trg_after_trip_complete)
UPDATE trip
SET end_time = CURRENT_TIMESTAMP,
    end_parking_area_id = 2,
    distance = 1.45,
    end_battery_charge = 18,
    trip_status = 'completed'
WHERE trip_id = 1 AND trip_status = 'active'
RETURNING trip_id, ROUND(EXTRACT(EPOCH FROM (end_time - start_time)) / 60.0, 2) AS duration_minutes, distance;

-- FR4: Identify Low-Battery Vehicles below threshold (e.g., < 25%) summarized by provider & zone
SELECT
    p.provider_name,
    COALESCE(sz.zone_name, 'In Transit / Unzoned') AS service_zone,
    v.vehicle_id,
    b.battery_id,
    b.charge_percentage,
    COUNT(*) OVER (PARTITION BY p.provider_name, sz.zone_name) AS low_battery_count_in_zone
FROM vehicle v
JOIN provider p ON v.provider_id = p.provider_id
JOIN battery b ON v.installed_battery_id = b.battery_id
LEFT JOIN parking_area pa ON ROUND(v.current_latitude, 4) = ROUND(pa.center_latitude, 4)
                         AND ROUND(v.current_longitude, 4) = ROUND(pa.center_longitude, 4)
LEFT JOIN service_zone sz ON pa.zone_id = sz.zone_id
WHERE b.charge_percentage < 25
ORDER BY b.charge_percentage ASC;

-- FR5: Record a Battery Replacement (Validated & synced via trg_before_battery_swap)
INSERT INTO battery_swap (vehicle_id, removed_battery_id, installed_battery_id, technician_id)
VALUES (1, 1, 5, 1)
RETURNING swap_id, replacement_timestamp;

-- FR6: Manage Maintenance (Create ticket, assign technician, and close resolved ticket)
INSERT INTO maintenance_ticket (vehicle_id, technician_id, issue_description, priority, status)
VALUES (2, 1, 'Rear brake cable tension low', 'high', 'in_progress')
RETURNING ticket_id, status;

-- FR7: Manage Vehicle Relocation (Create & complete relocation task)
INSERT INTO relocation_task (vehicle_id, origin_area_id, destination_area_id, technician_id, status)
VALUES (3, 1, 2, 1, 'in_progress')
RETURNING task_id, status;

-- FR8: Analyse Trip Demand (Trip counts & average duration by starting zone, date, and hour)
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

-- FR9: Compare Provider and Vehicle-Type Usage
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

-- FR10: Evaluate Maintenance Performance (Unresolved age, avg resolution time, repeat-issue vehicles)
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

-- FR10b: Identify Vehicles with Repeated Maintenance Issues (>= 2 tickets)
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

-- FR11: Support Relocation Decisions (Compare departures vs. arrivals by zone + current rentable vehicles, same rule as FR1)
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