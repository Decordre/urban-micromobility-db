-- ============================================================================
-- CSC 6710: Atlanta E-Scooters and E-bike Operations
-- File: 02_triggers.sql
-- Purpose: Automated Business Rule & Functional Requirement Enforcement
-- ============================================================================

-- FR2 & Rules 2, 3, 4, 10: Validate and start a trip
CREATE OR REPLACE FUNCTION fn_before_trip_insert()
RETURNS TRIGGER AS $$
DECLARE
    v_status VARCHAR(30);
    v_bat_id INT;
    v_bat_charge INT;
    v_bat_status VARCHAR(30);
    v_active_reloc INT;
    v_rack_zone INT;
BEGIN
    -- Rule 8: a rack belongs to exactly one zone, so the start zone must be the
    -- start rack's zone. Fill it in when omitted; reject a contradiction.
    SELECT zone_id INTO v_rack_zone
    FROM parking_area
    WHERE parking_area_id = NEW.start_parking_area_id;

    IF NEW.start_zone_id IS NULL THEN
        NEW.start_zone_id := v_rack_zone;
    ELSIF NEW.start_zone_id IS DISTINCT FROM v_rack_zone THEN
        RAISE EXCEPTION 'Trip blocked (Rule 8): start zone % does not contain parking area % (zone %).',
            NEW.start_zone_id, NEW.start_parking_area_id, v_rack_zone;
    END IF;

    -- Lock vehicle row to prevent simultaneous rental race conditions (FR2)
    SELECT operational_status, installed_battery_id
    INTO v_status, v_bat_id
    FROM vehicle
    WHERE vehicle_id = NEW.vehicle_id
    FOR UPDATE;

    IF v_status IS NULL THEN
        RAISE EXCEPTION 'Vehicle % does not exist.', NEW.vehicle_id;
    END IF;

    -- Rule 3 & Rule 10: Must be available (not in_use, maintenance, relocating, or retired)
    IF v_status <> 'available' THEN
        RAISE EXCEPTION 'Trip blocked (Rule 3/10): Vehicle % is currently %.', NEW.vehicle_id, v_status;
    END IF;

    -- Rule 11: Cannot undergo active trip and active relocation simultaneously
    SELECT COUNT(*) INTO v_active_reloc
    FROM relocation_task
    WHERE vehicle_id = NEW.vehicle_id AND status IN ('pending', 'in_progress');

    IF v_active_reloc > 0 THEN
        RAISE EXCEPTION 'Trip blocked (Rule 11): Vehicle % has an active relocation task.', NEW.vehicle_id;
    END IF;

    -- Rule 3: Must have a serviceable battery with >= 20% charge
    IF v_bat_id IS NULL THEN
        RAISE EXCEPTION 'Trip blocked (Rule 3): Vehicle % has no installed battery.', NEW.vehicle_id;
    END IF;

    SELECT charge_percentage, service_status
    INTO v_bat_charge, v_bat_status
    FROM battery
    WHERE battery_id = v_bat_id;

    IF v_bat_status <> 'serviceable' OR v_bat_charge < 20 THEN
        RAISE EXCEPTION 'Trip blocked (Rule 3): Battery % is % at % percent (minimum 20%% required).', v_bat_id, v_bat_status, v_bat_charge;
    END IF;

    -- Rule 4: Mark vehicle as in_use
    UPDATE vehicle SET operational_status = 'in_use' WHERE vehicle_id = NEW.vehicle_id;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_before_trip_insert
BEFORE INSERT ON trip
FOR EACH ROW
EXECUTE FUNCTION fn_before_trip_insert();

-- FR3 & Rules 4, 8, 12: Complete a trip, update battery/location, and evaluate availability
CREATE OR REPLACE FUNCTION fn_after_trip_complete()
RETURNS TRIGGER AS $$
DECLARE
    v_bat_id INT;
    v_open_tickets INT;
    v_park_zone INT;
    v_park_lat DECIMAL(9, 6);
    v_park_lon DECIMAL(9, 6);
    v_final_charge INT;
BEGIN
    IF NEW.trip_status = 'completed' AND OLD.trip_status = 'active' THEN
        -- Rule 8: Trips must end in a designated parking area
        IF NEW.end_parking_area_id IS NULL OR NEW.end_time IS NULL OR NEW.distance IS NULL THEN
            RAISE EXCEPTION 'Trip completion blocked (Rule 5/8): end_parking_area_id, end_time, and distance are required.';
        END IF;

        SELECT zone_id, center_latitude, center_longitude
        INTO v_park_zone, v_park_lat, v_park_lon
        FROM parking_area
        WHERE parking_area_id = NEW.end_parking_area_id;

        -- Sync ending zone and coordinates from designated parking area
        UPDATE trip
        SET end_zone_id = v_park_zone,
            end_latitude = COALESCE(NEW.end_latitude, v_park_lat),
            end_longitude = COALESCE(NEW.end_longitude, v_park_lon)
        WHERE trip_id = NEW.trip_id;

        SELECT installed_battery_id INTO v_bat_id FROM vehicle WHERE vehicle_id = NEW.vehicle_id;

        IF NEW.end_battery_charge IS NOT NULL AND v_bat_id IS NOT NULL THEN
            UPDATE battery SET charge_percentage = NEW.end_battery_charge WHERE battery_id = v_bat_id;
            v_final_charge := NEW.end_battery_charge;
        ELSE
            SELECT charge_percentage INTO v_final_charge FROM battery WHERE battery_id = v_bat_id;
        END IF;

        -- Rule 12 & FR3: Check open maintenance tickets and 20% battery threshold
        SELECT COUNT(*) INTO v_open_tickets
        FROM maintenance_ticket
        WHERE vehicle_id = NEW.vehicle_id AND status IN ('open', 'in_progress');

        IF v_open_tickets > 0 OR v_final_charge < 20 THEN
            UPDATE vehicle
            SET operational_status = 'maintenance',
                current_latitude = COALESCE(NEW.end_latitude, v_park_lat),
                current_longitude = COALESCE(NEW.end_longitude, v_park_lon)
            WHERE vehicle_id = NEW.vehicle_id;
        ELSE
            UPDATE vehicle
            SET operational_status = 'available',
                current_latitude = COALESCE(NEW.end_latitude, v_park_lat),
                current_longitude = COALESCE(NEW.end_longitude, v_park_lon)
            WHERE vehicle_id = NEW.vehicle_id;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_after_trip_complete
AFTER UPDATE ON trip
FOR EACH ROW
EXECUTE FUNCTION fn_after_trip_complete();

-- FR5 & Rules 7, 10, 12: Validate and execute battery swap
CREATE OR REPLACE FUNCTION fn_before_battery_swap()
RETURNS TRIGGER AS $$
DECLARE
    v_prov_id INT;
    v_curr_bat_id INT;
    v_tech_prov_id INT;
    v_new_bat_prov_id INT;
    v_new_bat_status VARCHAR(30);
    v_new_bat_charge INT;
    v_mounted_elsewhere INT;
    v_open_tickets INT;
BEGIN
    SELECT provider_id, installed_battery_id INTO v_prov_id, v_curr_bat_id
    FROM vehicle WHERE vehicle_id = NEW.vehicle_id FOR UPDATE;

    -- Rule 7: Removed battery must be the one currently installed
    IF v_curr_bat_id IS DISTINCT FROM NEW.removed_battery_id THEN
        RAISE EXCEPTION 'Battery swap blocked (Rule 7): Battery % is not currently installed in vehicle %.', NEW.removed_battery_id, NEW.vehicle_id;
    END IF;

    -- Rule 10: Technician must belong to same provider
    SELECT provider_id INTO v_tech_prov_id FROM technician WHERE technician_id = NEW.technician_id;
    IF v_tech_prov_id <> v_prov_id THEN
        RAISE EXCEPTION 'Battery swap blocked (Rule 10): Technician % belongs to a different provider.', NEW.technician_id;
    END IF;

    -- Rule 7: Replacement battery must be serviceable, uninstalled, and same provider
    SELECT provider_id, service_status, charge_percentage
    INTO v_new_bat_prov_id, v_new_bat_status, v_new_bat_charge
    FROM battery WHERE battery_id = NEW.installed_battery_id;

    IF v_new_bat_prov_id <> v_prov_id OR v_new_bat_status <> 'serviceable' THEN
        RAISE EXCEPTION 'Battery swap blocked (Rule 7): Replacement battery % must be serviceable and owned by provider %.', NEW.installed_battery_id, v_prov_id;
    END IF;

    SELECT COUNT(*) INTO v_mounted_elsewhere FROM vehicle WHERE installed_battery_id = NEW.installed_battery_id;
    IF v_mounted_elsewhere > 0 THEN
        RAISE EXCEPTION 'Battery swap blocked (Rule 6/7): Battery % is already installed in another vehicle.', NEW.installed_battery_id;
    END IF;

    -- Perform swap and reevaluate vehicle availability (FR5 & Rule 12)
    UPDATE vehicle SET installed_battery_id = NEW.installed_battery_id WHERE vehicle_id = NEW.vehicle_id;

    SELECT COUNT(*) INTO v_open_tickets
    FROM maintenance_ticket WHERE vehicle_id = NEW.vehicle_id AND status IN ('open', 'in_progress');

    IF v_open_tickets = 0 AND v_new_bat_charge >= 20 THEN
        UPDATE vehicle SET operational_status = 'available'
        WHERE vehicle_id = NEW.vehicle_id AND operational_status = 'maintenance';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_before_battery_swap
BEFORE INSERT ON battery_swap
FOR EACH ROW
EXECUTE FUNCTION fn_before_battery_swap();

-- FR6 & Rules 9, 10, 12: Manage maintenance ticket provider rule & vehicle status
CREATE OR REPLACE FUNCTION fn_maintenance_lifecycle()
RETURNS TRIGGER AS $$
DECLARE
    v_prov_id INT;
    v_tech_prov_id INT;
    v_open_tickets INT;
    v_bat_charge INT;
BEGIN
    SELECT provider_id INTO v_prov_id FROM vehicle WHERE vehicle_id = NEW.vehicle_id;

    -- Rule 10: Assigned technician must belong to the vehicle's provider
    IF NEW.technician_id IS NOT NULL THEN
        SELECT provider_id INTO v_tech_prov_id FROM technician WHERE technician_id = NEW.technician_id;
        IF v_tech_prov_id <> v_prov_id THEN
            RAISE EXCEPTION 'Maintenance blocked (Rule 10): Technician % does not work for vehicle provider %.', NEW.technician_id, v_prov_id;
        END IF;
    END IF;

    -- FR6: Mark vehicle unavailable while ticket is open/in_progress
    IF NEW.status IN ('open', 'in_progress') THEN
        UPDATE vehicle SET operational_status = 'maintenance'
        WHERE vehicle_id = NEW.vehicle_id AND operational_status = 'available';
    ELSIF NEW.status = 'closed' THEN
        -- Rule 12: Return to available only if no other open tickets and battery >= 20%
        SELECT COUNT(*) INTO v_open_tickets
        FROM maintenance_ticket
        WHERE vehicle_id = NEW.vehicle_id AND ticket_id <> NEW.ticket_id AND status IN ('open', 'in_progress');

        SELECT b.charge_percentage INTO v_bat_charge
        FROM vehicle v JOIN battery b ON v.installed_battery_id = b.battery_id
        WHERE v.vehicle_id = NEW.vehicle_id;

        -- Only release a vehicle that is being held for maintenance: an in-use
        -- vehicle is released by trip completion, and a retired one stays retired.
        IF v_open_tickets = 0 AND COALESCE(v_bat_charge, 0) >= 20 THEN
            UPDATE vehicle SET operational_status = 'available'
            WHERE vehicle_id = NEW.vehicle_id AND operational_status = 'maintenance';
        END IF;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_maintenance_lifecycle
AFTER INSERT OR UPDATE ON maintenance_ticket
FOR EACH ROW
EXECUTE FUNCTION fn_maintenance_lifecycle();

-- FR7 & Rules 10, 11, 12: Manage relocation tasks
CREATE OR REPLACE FUNCTION fn_relocation_lifecycle()
RETURNS TRIGGER AS $$
DECLARE
    v_prov_id INT;
    v_veh_status VARCHAR(30);
    v_tech_prov_id INT;
    v_dest_lat DECIMAL(9, 6);
    v_dest_lon DECIMAL(9, 6);
    v_bat_charge INT;
    v_open_tickets INT;
BEGIN
    SELECT provider_id, operational_status INTO v_prov_id, v_veh_status
    FROM vehicle WHERE vehicle_id = NEW.vehicle_id FOR UPDATE;

    IF NEW.technician_id IS NOT NULL THEN
        SELECT provider_id INTO v_tech_prov_id FROM technician WHERE technician_id = NEW.technician_id;
        IF v_tech_prov_id <> v_prov_id THEN
            RAISE EXCEPTION 'Relocation blocked (Rule 10): Technician % belongs to a different provider.', NEW.technician_id;
        END IF;
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF v_veh_status = 'in_use' THEN
            RAISE EXCEPTION 'Relocation blocked (Rule 11): Vehicle % is currently on an active trip.', NEW.vehicle_id;
        END IF;
        UPDATE vehicle SET operational_status = 'relocating' WHERE vehicle_id = NEW.vehicle_id;
    ELSIF TG_OP = 'UPDATE' AND NEW.status = 'completed' AND OLD.status <> 'completed' THEN
        SELECT center_latitude, center_longitude INTO v_dest_lat, v_dest_lon
        FROM parking_area WHERE parking_area_id = NEW.destination_area_id;

        SELECT b.charge_percentage INTO v_bat_charge
        FROM vehicle v LEFT JOIN battery b ON v.installed_battery_id = b.battery_id
        WHERE v.vehicle_id = NEW.vehicle_id;

        SELECT COUNT(*) INTO v_open_tickets
        FROM maintenance_ticket WHERE vehicle_id = NEW.vehicle_id AND status IN ('open', 'in_progress');

        UPDATE vehicle
        SET current_latitude = v_dest_lat,
            current_longitude = v_dest_lon,
            operational_status = CASE WHEN v_open_tickets = 0 AND COALESCE(v_bat_charge, 0) >= 20 THEN 'available' ELSE 'maintenance' END
        WHERE vehicle_id = NEW.vehicle_id;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_relocation_lifecycle
BEFORE INSERT OR UPDATE ON relocation_task
FOR EACH ROW
EXECUTE FUNCTION fn_relocation_lifecycle();