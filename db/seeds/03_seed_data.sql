-- =============================================================================
-- Synthetic Seed Data for Atlanta GSU E-Scooter & E-Bike Operations
-- File: 03_seed_data.sql
-- Column lists match db/01_schema.sql. All people and contact details are
-- fictional (example.com / 555 numbers).
-- =============================================================================

-- 1. Providers
INSERT INTO provider (provider_name, contact_information) VALUES
('Lime Atlanta',   'ops-atl@lime.example.com | 404-555-0101'),
('Bird GSU Fleet', 'gsu-support@bird.example.com | 404-555-0102');

-- 2. Vehicle Types
INSERT INTO vehicle_type (type_name) VALUES
('e-scooter'),
('e-bike');

-- 3. GSU Service Zones (Downtown Atlanta)
INSERT INTO service_zone (zone_name, geographical_boundaries) VALUES
('GSU Central Core (Gilmer & Hurt Park)', 'Library North, Kell Hall, and Hurt Park plaza'),
('GSU Student Center & Rec Hub',          '44 Courtland St SE & 101 Piedmont Ave SE corridor'),
('GSU Piedmont North & Commons',          '141 Piedmont Ave NE student housing perimeter');

-- 4. Designated Parking Areas
INSERT INTO parking_area (zone_id, name, center_latitude, center_longitude) VALUES
(1, 'Gilmer St / Library North Rack',   33.752800, -84.386100),
(2, 'Student Center Courtland Plaza',   33.754500, -84.384900),
(3, 'University Commons Piedmont Rack', 33.757800, -84.382400);

-- 5. Synthetic Riders (no real student PII)
INSERT INTO rider (name, email_address) VALUES
('Jordan Vance',  'jvance99@example.edu'),
('Taylor Brooks', 'tbrooks42@example.edu'),
('Casey Morgan',  'cmorgan15@example.edu');

-- 6. Technicians (provider-scoped, Rule 10)
INSERT INTO technician (provider_id, name, contact_information) VALUES
(1, 'Marcus Sterling', 'm.sterling@lime.example.com'),
(2, 'Elena Rostova',   'e.rostova@bird.example.com');

-- 7. Batteries (#3 is below 20% to test the rental block; #5/#6 are charged spares for FR5)
INSERT INTO battery (provider_id, charge_percentage, service_status) VALUES
(1,  88, 'serviceable'),
(1,  64, 'serviceable'),
(1,  14, 'serviceable'),   -- Low battery (<20%)
(2,  92, 'serviceable'),
(1, 100, 'serviceable'),   -- Spare Lime battery for FR5
(2,  98, 'serviceable');   -- Spare Bird battery for FR5

-- 8. Vehicles, each parked at a designated rack's coordinates
INSERT INTO vehicle (provider_id, type_id, installed_battery_id, operational_status, current_latitude, current_longitude) VALUES
(1, 1, 1, 'available', 33.752800, -84.386100),  -- Lime scooter @ Library North
(1, 2, 2, 'available', 33.754500, -84.384900),  -- Lime e-bike  @ Student Center
(1, 1, 3, 'available', 33.752800, -84.386100),  -- Lime scooter, 14% battery: FR2 trigger blocks rental
(2, 1, 4, 'available', 33.757800, -84.382400);  -- Bird scooter @ University Commons

-- 9. Historical trips (FR8, FR9, FR11)
-- Each trip is inserted as 'active' (fires the FR2 start trigger) and then
-- updated to 'completed' (fires the FR3 completion trigger), so vehicle
-- location, battery charge and availability stay consistent.
DO $$
DECLARE
    v_trip_id INT;
BEGIN
    -- Trip 1: Jordan, Lime scooter #1, Library North -> Student Center
    INSERT INTO trip (rider_id, vehicle_id, start_parking_area_id, start_zone_id,
                      start_latitude, start_longitude, start_time, trip_status)
    VALUES (1, 1, 1, 1, 33.752800, -84.386100, NOW() - INTERVAL '2 days 3 hours', 'active')
    RETURNING trip_id INTO v_trip_id;
    UPDATE trip SET end_parking_area_id = 2,
                    end_time = NOW() - INTERVAL '2 days 2 hours 48 minutes',
                    distance = 1.4, end_battery_charge = 88, trip_status = 'completed'
    WHERE trip_id = v_trip_id;

    -- Trip 2: Taylor, Lime e-bike #2, Student Center -> University Commons
    -- (the original seed started this at Commons, but vehicle #2 is parked
    --  at Student Center, so the trip now starts there)
    INSERT INTO trip (rider_id, vehicle_id, start_parking_area_id, start_zone_id,
                      start_latitude, start_longitude, start_time, trip_status)
    VALUES (2, 2, 2, 2, 33.754500, -84.384900, NOW() - INTERVAL '1 day 5 hours', 'active')
    RETURNING trip_id INTO v_trip_id;
    UPDATE trip SET end_parking_area_id = 3,
                    end_time = NOW() - INTERVAL '1 day 4 hours 42 minutes',
                    distance = 2.1, end_battery_charge = 64, trip_status = 'completed'
    WHERE trip_id = v_trip_id;

    -- Trip 3: Jordan, Bird scooter #4, University Commons -> Student Center
    INSERT INTO trip (rider_id, vehicle_id, start_parking_area_id, start_zone_id,
                      start_latitude, start_longitude, start_time, trip_status)
    VALUES (1, 4, 3, 3, 33.757800, -84.382400, NOW() - INTERVAL '4 hours', 'active')
    RETURNING trip_id INTO v_trip_id;
    UPDATE trip SET end_parking_area_id = 2,
                    end_time = NOW() - INTERVAL '3 hours 45 minutes',
                    distance = 1.8, end_battery_charge = 92, trip_status = 'completed'
    WHERE trip_id = v_trip_id;
END $$;

-- 10. Maintenance tickets (two closed tickets on vehicle 2 for the FR10 repeat-issue report)
INSERT INTO maintenance_ticket (vehicle_id, technician_id, issue_description, priority, status, opening_time, completion_time, resolution_notes) VALUES
(2, 1, 'Front tire pressure low', 'low',    'closed', NOW() - INTERVAL '5 days', NOW() - INTERVAL '4 days 20 hours', 'Inflated to 50 PSI and checked valve'),
(2, 1, 'Kickstand spring worn',   'medium', 'closed', NOW() - INTERVAL '3 days', NOW() - INTERVAL '2 days 18 hours', 'Replaced kickstand spring assembly');
