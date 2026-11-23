-- ============================================================================
-- CSC 6710: Atlanta E-Scooters and E-bike Operations
-- File: 01_schema.sql
-- Purpose: Normalized 3NF Relational Schema, Constraints, and Indexes
-- ============================================================================

CREATE TABLE provider (
    provider_id SERIAL PRIMARY KEY,
    provider_name VARCHAR(100) NOT NULL UNIQUE,
    contact_information VARCHAR(255) NOT NULL
);

CREATE TABLE vehicle_type (
    type_id SERIAL PRIMARY KEY,
    type_name VARCHAR(50) NOT NULL UNIQUE
);

CREATE TABLE service_zone (
    zone_id SERIAL PRIMARY KEY,
    zone_name VARCHAR(100) NOT NULL UNIQUE,
    geographical_boundaries TEXT NOT NULL
);

-- Rule 8: Every parking area must belong to exactly one service zone
CREATE TABLE parking_area (
    parking_area_id SERIAL PRIMARY KEY,
    zone_id INT NOT NULL REFERENCES service_zone(zone_id) ON DELETE RESTRICT,
    name VARCHAR(100) NOT NULL,
    center_latitude DECIMAL(9, 6) NOT NULL,
    center_longitude DECIMAL(9, 6) NOT NULL
);

-- Synthetic rider profiles only
CREATE TABLE rider (
    rider_id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    email_address VARCHAR(150) NOT NULL UNIQUE
);

-- Rule 6: Battery charge must be between 0% and 100%
CREATE TABLE battery (
    battery_id SERIAL PRIMARY KEY,
    provider_id INT NOT NULL REFERENCES provider(provider_id) ON DELETE RESTRICT,
    charge_percentage INT NOT NULL CHECK (charge_percentage BETWEEN 0 AND 100),
    service_status VARCHAR(30) NOT NULL CHECK (service_status IN ('serviceable', 'charging', 'damaged', 'retired'))
);

-- Rule 1: Exactly one provider and one vehicle type
-- Rule 6: At most one installed battery per vehicle, and one vehicle per battery (UNIQUE)
-- Rule 13: ON DELETE RESTRICT preserves historical records when retired
CREATE TABLE vehicle (
    vehicle_id SERIAL PRIMARY KEY,
    provider_id INT NOT NULL REFERENCES provider(provider_id) ON DELETE RESTRICT,
    type_id INT NOT NULL REFERENCES vehicle_type(type_id) ON DELETE RESTRICT,
    installed_battery_id INT UNIQUE REFERENCES battery(battery_id) ON DELETE RESTRICT,
    operational_status VARCHAR(30) NOT NULL CHECK (operational_status IN ('available', 'in_use', 'maintenance', 'relocating', 'retired')),
    current_latitude DECIMAL(9, 6) NOT NULL,
    current_longitude DECIMAL(9, 6) NOT NULL
);

CREATE TABLE technician (
    technician_id SERIAL PRIMARY KEY,
    provider_id INT NOT NULL REFERENCES provider(provider_id) ON DELETE RESTRICT,
    name VARCHAR(100) NOT NULL,
    contact_information VARCHAR(255) NOT NULL
);

-- Rule 2, 4, 5, 8 & FR2, FR3: Trip tracking with nullable end fields while active
CREATE TABLE trip (
    trip_id SERIAL PRIMARY KEY,
    rider_id INT NOT NULL REFERENCES rider(rider_id) ON DELETE RESTRICT,
    vehicle_id INT NOT NULL REFERENCES vehicle(vehicle_id) ON DELETE RESTRICT,
    start_parking_area_id INT NOT NULL REFERENCES parking_area(parking_area_id) ON DELETE RESTRICT,
    end_parking_area_id INT REFERENCES parking_area(parking_area_id) ON DELETE RESTRICT,
    start_zone_id INT NOT NULL REFERENCES service_zone(zone_id) ON DELETE RESTRICT,
    end_zone_id INT REFERENCES service_zone(zone_id) ON DELETE RESTRICT,
    start_time TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    end_time TIMESTAMP,
    start_latitude DECIMAL(9, 6) NOT NULL,
    start_longitude DECIMAL(9, 6) NOT NULL,
    end_latitude DECIMAL(9, 6),
    end_longitude DECIMAL(9, 6),
    distance DECIMAL(10, 2) CHECK (distance IS NULL OR distance >= 0),
    end_battery_charge INT CHECK (end_battery_charge IS NULL OR end_battery_charge BETWEEN 0 AND 100),
    trip_status VARCHAR(20) NOT NULL CHECK (trip_status IN ('active', 'completed', 'cancelled')),
    CHECK (end_time IS NULL OR end_time > start_time)
);

-- Rule 2: Prevent a rider or vehicle from having more than one active trip simultaneously
CREATE UNIQUE INDEX idx_one_active_trip_per_rider ON trip(rider_id) WHERE trip_status = 'active';
CREATE UNIQUE INDEX idx_one_active_trip_per_vehicle ON trip(vehicle_id) WHERE trip_status = 'active';

-- Rule 7 & FR5: Battery replacement log
CREATE TABLE battery_swap (
    swap_id SERIAL PRIMARY KEY,
    vehicle_id INT NOT NULL REFERENCES vehicle(vehicle_id) ON DELETE RESTRICT,
    removed_battery_id INT NOT NULL REFERENCES battery(battery_id) ON DELETE RESTRICT,
    installed_battery_id INT NOT NULL REFERENCES battery(battery_id) ON DELETE RESTRICT,
    technician_id INT NOT NULL REFERENCES technician(technician_id) ON DELETE RESTRICT,
    replacement_timestamp TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (removed_battery_id <> installed_battery_id)
);

-- Rule 9 & FR6: Maintenance ticket lifecycle
CREATE TABLE maintenance_ticket (
    ticket_id SERIAL PRIMARY KEY,
    vehicle_id INT NOT NULL REFERENCES vehicle(vehicle_id) ON DELETE RESTRICT,
    technician_id INT REFERENCES technician(technician_id) ON DELETE RESTRICT,
    issue_description TEXT NOT NULL,
    priority VARCHAR(20) NOT NULL CHECK (priority IN ('low', 'medium', 'high', 'critical')),
    status VARCHAR(20) NOT NULL CHECK (status IN ('open', 'in_progress', 'closed')),
    opening_time TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completion_time TIMESTAMP,
    resolution_notes TEXT,
    CHECK (status <> 'in_progress' OR technician_id IS NOT NULL),
    CHECK (status <> 'closed' OR (completion_time IS NOT NULL AND resolution_notes IS NOT NULL AND technician_id IS NOT NULL))
);

-- Rule 11 & FR7: Vehicle relocation tasks
CREATE TABLE relocation_task (
    task_id SERIAL PRIMARY KEY,
    vehicle_id INT NOT NULL REFERENCES vehicle(vehicle_id) ON DELETE RESTRICT,
    origin_area_id INT NOT NULL REFERENCES parking_area(parking_area_id) ON DELETE RESTRICT,
    destination_area_id INT NOT NULL REFERENCES parking_area(parking_area_id) ON DELETE RESTRICT,
    technician_id INT REFERENCES technician(technician_id) ON DELETE RESTRICT,
    status VARCHAR(20) NOT NULL CHECK (status IN ('pending', 'in_progress', 'completed', 'cancelled')),
    creation_time TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completion_time TIMESTAMP,
    CHECK (origin_area_id <> destination_area_id)
);

-- Performance Indexes for FR1, FR4, FR8, FR9, FR10, FR11
CREATE INDEX idx_vehicle_status_provider_type ON vehicle(operational_status, provider_id, type_id);
CREATE INDEX idx_battery_charge_status ON battery(charge_percentage, service_status);
CREATE INDEX idx_trip_start_zone_time ON trip(start_zone_id, start_time);
CREATE INDEX idx_trip_end_zone_time ON trip(end_zone_id, end_time);
CREATE INDEX idx_maint_status_priority ON maintenance_ticket(status, priority);