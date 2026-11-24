-- =============================================================================
-- Synthetic Seed Data for Atlanta GSU E-Scooter & E-Bike Operations
-- =============================================================================

-- 1. Providers
INSERT INTO provider (provider_name, contact_email, support_phone, active_status) VALUES
('Lime Atlanta', 'ops-atl@li.me', '404-555-0101', TRUE),
('Bird GSU Fleet', 'gsu-support@bird.co', '404-555-0102', TRUE);

-- 2. Vehicle Types
INSERT INTO vehicle_type (type_name, max_speed_kmh, description) VALUES
('e-scooter', 24.0, 'Standing electric kick-scooter for short campus hops'),
('e-bike', 32.0, 'Pedal-assist electric bicycle with cargo basket');

-- 3. GSU Service Zones (Downtown Atlanta)
INSERT INTO service_zone (zone_name, boundary_description, speed_limit_kmh) VALUES
('GSU Central Core (Gilmer & Hurt Park)', 'Library North, Kell Hall, and Hurt Park plaza', 20.0),
('GSU Student Center & Rec Hub', '44 Courtland St SE & 101 Piedmont Ave SE corridor', 24.0),
('GSU Piedmont North & Commons', '141 Piedmont Ave NE student housing perimeter', 24.0);

-- 4. Designated Parking Areas
INSERT INTO parking_area (zone_id, area_name, center_latitude, center_longitude, max_capacity) VALUES
(1, 'Gilmer St / Library North Rack', 33.752800, -84.386100, 20),
(2, 'Student Center Courtland Plaza', 33.754500, -84.384900, 25),
(3, 'University Commons Piedmont Rack', 33.757800, -84.382400, 30);

-- 5. Synthetic Riders (No real student PII)
INSERT INTO rider (full_name, email, phone_number, account_status) VALUES
('Jordan Vance', 'jvance99@example.edu', '404-555-0201', 'active'),
('Taylor Brooks', 'tbrooks42@example.edu', '404-555-0202', 'active'),
('Casey Morgan', 'cmorgan15@example.edu', '404-555-0203', 'suspended');

-- 6. Technicians (Provider-scoped for Rule 7 & Rule 8)
INSERT INTO technician (provider_id, full_name, email, certification_level, active_status) VALUES
(1, 'Marcus Sterling', 'm.sterling@li.me', 'Senior EV Tech', TRUE),
(2, 'Elena Rostova', 'e.rostova@bird.co', 'Lead Fleet Specialist', TRUE);

-- 7. Batteries (Includes <20% battery #3 to test low-battery rental blocks & #5/#6 as charged spares)
INSERT INTO battery (provider_id, serial_number, charge_percentage, cycle_count, service_status) VALUES
(1, 'LIME-BAT-1001', 88, 45, 'serviceable'),
(1, 'LIME-BAT-1002', 64, 110, 'serviceable'),
(1, 'LIME-BAT-1003', 14, 210, 'serviceable'),   -- Low battery (<20%)
(2, 'BIRD-BAT-2001', 92, 30, 'serviceable'),
(1, 'LIME-BAT-1004', 100, 12, 'serviceable'),  -- Spare charged Lime battery for FR5
(2, 'BIRD-BAT-2002', 98, 18, 'serviceable');   -- Spare charged Bird battery for FR5

-- 8. Vehicles (Note: Triggers enforce operational_status & battery matching)
INSERT INTO vehicle (provider_id, type_id, installed_battery_id, serial_number, current_latitude, current_longitude, operational_status) VALUES
(1, 1, 1, 'LIME-SC-01', 33.752800, -84.386100, 'available'),
(1, 2, 2, 'LIME-EB-02', 33.754500, -84.384900, 'available'),
(1, 1, 3, 'LIME-SC-03', 33.752800, -84.386100, 'available'), -- Blocked from rental due to 14% charge
(2, 1, 4, 'BIRD-SC-01', 33.757800, -84.382400, 'available');

-- 9. Historical Completed Trips (Populates FR8, FR9, and FR11 analytical reports)
INSERT INTO trip (rider_id, vehicle_id, start_parking_area_id, end_parking_area_id, start_zone_id, end_zone_id, start_latitude, start_longitude, end_latitude, end_longitude, start_time, end_time, distance, end_battery_charge, trip_status) VALUES
(1, 1, 1, 2, 1, 2, 33.752800, -84.386100, 33.754500, -84.384900, NOW() - INTERVAL '2 days 3 hours', NOW() - INTERVAL '2 days 2 hours 48 minutes', 1.4, 88, 'completed'),
(2, 2, 3, 2, 3, 2, 33.757800, -84.382400, 33.754500, -84.384900, NOW() - INTERVAL '1 day 5 hours', NOW() - INTERVAL '1 day 4 hours 42 minutes', 2.1, 64, 'completed'),
(1, 4, 2, 3, 2, 3, 33.754500, -84.384900, 33.757800, -84.382400, NOW() - INTERVAL '4 hours', NOW() - INTERVAL '3 hours 45 minutes', 1.8, 92, 'completed');

-- 10. Maintenance Tickets (Includes 2 tickets on Vehicle 2 to test FR10 repeat-issue report)
INSERT INTO maintenance_ticket (vehicle_id, technician_id, issue_description, priority, status, opening_time, completion_time, resolution_notes) VALUES
(2, 1, 'Front tire pressure low', 'low', 'closed', NOW() - INTERVAL '5 days', NOW() - INTERVAL '4 days 20 hours', 'Inflated to 50 PSI and checked valve'),
(2, 1, 'Kickstand spring worn', 'medium', 'closed', NOW() - INTERVAL '3 days', NOW() - INTERVAL '2 days 18 hours', 'Replaced kickstand spring assembly');