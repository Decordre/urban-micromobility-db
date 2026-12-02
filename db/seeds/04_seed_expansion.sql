BEGIN;

-- ============================================================================
-- Expansion: >= 5 Vehicles in Every Operational Status (25 Extra Vehicles)
-- ============================================================================

-- Extra Riders
INSERT INTO rider (name, email_address) VALUES
('Maya Lin', 'mlin28@example.edu'),
('Devon Brooks', 'dbrooks19@example.edu'),
('Aaliyah Patel', 'apatel74@example.edu'),
('Noah Gallagher', 'ngallagher31@example.edu'),
('Sofia Morales', 'smorales88@example.edu'),
('Caleb Simmons', 'csimmons11@example.edu'),
('Hannah Kim', 'hkim62@example.edu')
ON CONFLICT (email_address) DO NOTHING;

-- Extra Technicians
INSERT INTO technician (provider_id, name, contact_information) VALUES
(1, 'Devon Carter', 'd.carter@lime.example.com | 404-555-0103'),
(2, 'Trevor Hayes', 't.hayes@bird.example.com | 404-555-0105');

-- 25 Batteries for the 25 additional vehicles
INSERT INTO battery (provider_id, charge_percentage, service_status) VALUES
-- 5 for 'available'
(1, 97, 'serviceable'),
(1, 88, 'serviceable'),
(2, 93, 'serviceable'),
(2, 79, 'serviceable'),
(1, 84, 'serviceable'),
-- 5 for 'in_use'
(1, 91, 'serviceable'),
(2, 86, 'serviceable'),
(1, 77, 'serviceable'),
(2, 82, 'serviceable'),
(1, 95, 'serviceable'),
-- 5 for 'maintenance'
(1, 16, 'serviceable'),
(2, 14, 'serviceable'),
(1, 45, 'serviceable'),
(2, 52, 'serviceable'),
(1, 30, 'serviceable'),
-- 5 for 'relocating'
(1, 89, 'serviceable'),
(2, 76, 'serviceable'),
(1, 92, 'serviceable'),
(2, 85, 'serviceable'),
(1, 74, 'serviceable'),
-- 5 for 'retired'
(1, 12, 'retired'),
(2, 8,  'retired'),
(1, 5,  'retired'),
(2, 10, 'retired'),
(1, 0,  'retired');

-- Create 25 vehicles with temporary 'available' status so any status triggers fire cleanly
WITH new_batteries AS (
    SELECT battery_id, provider_id, ROW_NUMBER() OVER (ORDER BY battery_id) AS rn
    FROM battery
    WHERE battery_id > 15
    ORDER BY battery_id
    LIMIT 25
)
INSERT INTO vehicle (provider_id, type_id, installed_battery_id, operational_status, current_latitude, current_longitude)
SELECT
    nb.provider_id,
    CASE WHEN nb.rn % 2 = 1 THEN 1 ELSE 2 END AS type_id,
    nb.battery_id,
    'available',
    CASE ((nb.rn - 1) % 3)
        WHEN 0 THEN 33.752800
        WHEN 1 THEN 33.754500
        ELSE 33.757800
    END AS current_latitude,
    CASE ((nb.rn - 1) % 3)
        WHEN 0 THEN -84.386100
        WHEN 1 THEN -84.384900
        ELSE -84.382400
    END AS current_longitude
FROM new_batteries nb;

-- Lock down exact IDs of the 25 newly inserted vehicles (rn 1..5 = available, 6..10 = in_use,
-- 11..15 = maintenance, 16..20 = relocating, 21..25 = retired)
CREATE TEMP TABLE expanded_vehicles AS
SELECT
    vehicle_id,
    provider_id,
    ROW_NUMBER() OVER (ORDER BY vehicle_id) AS slot
FROM (
    SELECT vehicle_id, provider_id
    FROM vehicle
    ORDER BY vehicle_id DESC
    LIMIT 25
) sub;

-- 5 vehicles -> 'in_use' via active trips
INSERT INTO trip (
    rider_id, vehicle_id, start_parking_area_id, start_zone_id,
    start_latitude, start_longitude, start_time, trip_status
)
SELECT
    (13 + ev.slot - 5),
    ev.vehicle_id,
    ((ev.slot - 6) % 3) + 1,
    ((ev.slot - 6) % 3) + 1,
    33.752800,
    -84.386100,
    CURRENT_TIMESTAMP - (INTERVAL '8 minutes' * (ev.slot - 5)),
    'active'
FROM expanded_vehicles ev
WHERE ev.slot BETWEEN 6 AND 10;

-- 5 vehicles -> 'maintenance' (2 unassigned 'open' tickets so workers can claim them,
-- 3 already 'in_progress' with technicians)
INSERT INTO maintenance_ticket (vehicle_id, technician_id, issue_description, priority, status)
SELECT
    ev.vehicle_id,
    CASE
        WHEN ev.slot IN (11, 12) THEN NULL
        WHEN ev.slot = 13 THEN 1
        WHEN ev.slot = 14 THEN 2
        ELSE 5
    END,
    CASE ev.slot
        WHEN 11 THEN 'Battery pack voltage drop + rear fender rattle'
        WHEN 12 THEN 'Front disc brake rubbing under load'
        WHEN 13 THEN 'Loose handlebar stem clamp'
        WHEN 14 THEN 'GPS telemetry module intermittent'
        ELSE 'Error code E04 on motor controller'
    END,
    CASE ev.slot
        WHEN 11 THEN 'high'
        WHEN 12 THEN 'medium'
        WHEN 13 THEN 'high'
        WHEN 14 THEN 'low'
        ELSE 'critical'
    END,
    CASE
        WHEN ev.slot IN (11, 12) THEN 'open'
        ELSE 'in_progress'
    END
FROM expanded_vehicles ev
WHERE ev.slot BETWEEN 11 AND 15;

-- 5 vehicles -> 'relocating' via active relocation tasks
INSERT INTO relocation_task (vehicle_id, origin_area_id, destination_area_id, technician_id, status)
SELECT
    ev.vehicle_id,
    ((ev.slot - 16) % 3) + 1,
    (((ev.slot - 16) + 1) % 3) + 1,
    CASE WHEN ev.slot % 2 = 0 THEN 2 ELSE 1 END,
    'in_progress'
FROM expanded_vehicles ev
WHERE ev.slot BETWEEN 16 AND 20;

-- 5 vehicles -> 'retired'
UPDATE vehicle v
SET operational_status = 'retired'
FROM expanded_vehicles ev
WHERE v.vehicle_id = ev.vehicle_id
  AND ev.slot BETWEEN 21 AND 25;

DROP TABLE expanded_vehicles;

COMMIT;