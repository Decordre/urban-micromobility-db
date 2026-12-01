from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
import psycopg
from app.db import get_db

app = FastAPI(
    title="Atlanta E-Scooter & E-Bike Operations API",
    description="CSC 6710 Database Systems Prototype (GSU Service Zones)",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = Path(__file__).parent / "static"


# --- Request Schemas ---
class StartTripRequest(BaseModel):
    rider_id: int
    vehicle_id: int
    start_parking_area_id: int


class CompleteTripRequest(BaseModel):
    end_parking_area_id: int
    distance: float = Field(..., ge=0)
    end_battery_charge: int = Field(..., ge=0, le=100)


class BatterySwapRequest(BaseModel):
    vehicle_id: int
    removed_battery_id: int
    installed_battery_id: int
    technician_id: int


class CreateTicketRequest(BaseModel):
    vehicle_id: int
    technician_id: Optional[int] = None
    issue_description: str
    priority: str = Field(..., pattern="^(low|medium|high|critical)$")
    status: str = Field("open", pattern="^(open|in_progress)$")


class UpdateTicketRequest(BaseModel):
    technician_id: Optional[int] = None
    status: str = Field(..., pattern="^(open|in_progress|closed)$")
    resolution_notes: Optional[str] = None


class CreateRelocationRequest(BaseModel):
    vehicle_id: int
    origin_area_id: int
    destination_area_id: int
    technician_id: Optional[int] = None
    status: str = Field("in_progress", pattern="^(pending|in_progress)$")


# --- Demo UI & Health ---
@app.get("/", include_in_schema=False)
def serve_demo_ui():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health_check():
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 AS ok;")
            return {"status": "connected", "db": cur.fetchone()}


@app.get("/reference-data")
def get_reference_data():
    """Populates dropdowns and live database inspection tables in the Demo UI."""
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM provider ORDER BY provider_id;")
            providers = cur.fetchall()
            cur.execute("SELECT * FROM vehicle_type ORDER BY type_id;")
            vehicle_types = cur.fetchall()
            cur.execute("SELECT * FROM service_zone ORDER BY zone_id;")
            zones = cur.fetchall()
            cur.execute("SELECT * FROM parking_area ORDER BY parking_area_id;")
            parking_areas = cur.fetchall()
            cur.execute("SELECT * FROM rider ORDER BY rider_id;")
            riders = cur.fetchall()
            cur.execute("SELECT * FROM technician ORDER BY technician_id;")
            technicians = cur.fetchall()
            cur.execute("SELECT * FROM battery ORDER BY battery_id;")
            batteries = cur.fetchall()
            cur.execute("SELECT * FROM trip ORDER BY trip_id DESC LIMIT 20;")
            trips = cur.fetchall()
            cur.execute("SELECT * FROM maintenance_ticket ORDER BY ticket_id DESC;")
            tickets = cur.fetchall()
            cur.execute("SELECT * FROM relocation_task ORDER BY task_id DESC;")
            relocations = cur.fetchall()
            return {
                "providers": providers,
                "vehicle_types": vehicle_types,
                "zones": zones,
                "parking_areas": parking_areas,
                "riders": riders,
                "technicians": technicians,
                "batteries": batteries,
                "trips": trips,
                "tickets": tickets,
                "relocations": relocations,
            }


@app.get("/vehicles/all")
def list_all_vehicles():
    """Shows live status changes (available -> in_use -> maintenance) for the demo video."""
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT v.vehicle_id, p.provider_name, vt.type_name, v.operational_status,
                       v.current_latitude, v.current_longitude, b.battery_id, b.charge_percentage, b.service_status
                FROM vehicle v
                JOIN provider p ON v.provider_id = p.provider_id
                JOIN vehicle_type vt ON v.type_id = vt.type_id
                LEFT JOIN battery b ON v.installed_battery_id = b.battery_id
                ORDER BY v.vehicle_id;
            """)
            return cur.fetchall()


# FR1: Search Available Vehicles
@app.get("/vehicles/available")
def search_available_vehicles(
    provider_id: Optional[int] = None,
    type_id: Optional[int] = None,
    zone_id: Optional[int] = None,
):
    query = """
        -- FR1: Search Available Vehicles by provider, vehicle type, and service zone
        SELECT v.vehicle_id, p.provider_name, vt.type_name, sz.zone_name,
               v.current_latitude, v.current_longitude, b.charge_percentage
        FROM vehicle v
        JOIN provider p ON v.provider_id = p.provider_id
        JOIN vehicle_type vt ON v.type_id = vt.type_id
        JOIN battery b ON v.installed_battery_id = b.battery_id
        LEFT JOIN parking_area pa ON ROUND(v.current_latitude, 4) = ROUND(pa.center_latitude, 4)
                                 AND ROUND(v.current_longitude, 4) = ROUND(pa.center_longitude, 4)
        LEFT JOIN service_zone sz ON pa.zone_id = sz.zone_id
        WHERE v.operational_status = 'available'
          AND b.service_status = 'serviceable'
          AND b.charge_percentage >= 20
    """
    params = []
    if provider_id is not None:
        query += " AND v.provider_id = %s"
        params.append(provider_id)
    if type_id is not None:
        query += " AND v.type_id = %s"
        params.append(type_id)
    if zone_id is not None:
        query += " AND sz.zone_id = %s"
        params.append(zone_id)
    query += " ORDER BY v.vehicle_id;"

    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            return cur.fetchall()


# FR2: Start a Trip
@app.post("/trips/start", status_code=201)
def start_trip(payload: StartTripRequest):
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT zone_id, center_latitude, center_longitude FROM parking_area WHERE parking_area_id = %s;",
                    (payload.start_parking_area_id,),
                )
                park = cur.fetchone()
                if not park:
                    raise HTTPException(
                        status_code=404, detail="Start parking area not found."
                    )

                cur.execute(
                    """
                    -- FR2: Start a Trip (enforced atomically by trg_before_trip_insert)
                    INSERT INTO trip (
                        rider_id, vehicle_id, start_parking_area_id, start_zone_id,
                        start_latitude, start_longitude, trip_status
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, 'active')
                    RETURNING trip_id, rider_id, vehicle_id, start_time, trip_status;
                    """,
                    (
                        payload.rider_id,
                        payload.vehicle_id,
                        payload.start_parking_area_id,
                        park["zone_id"],
                        park["center_latitude"],
                        park["center_longitude"],
                    ),
                )
                return cur.fetchone()
    except psycopg.Error as e:
        raise HTTPException(status_code=400, detail=str(e.diag.message_primary or e))


# FR3: Complete a Trip
@app.patch("/trips/{trip_id}/complete")
def complete_trip(trip_id: int, payload: CompleteTripRequest):
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    -- FR3: Complete a Trip (updates vehicle location, battery & status via trigger)
                    UPDATE trip
                    SET end_time = CURRENT_TIMESTAMP,
                        end_parking_area_id = %s,
                        distance = %s,
                        end_battery_charge = %s,
                        trip_status = 'completed'
                    WHERE trip_id = %s AND trip_status = 'active'
                    RETURNING trip_id, vehicle_id, start_time, end_time,
                              ROUND(EXTRACT(EPOCH FROM (end_time - start_time)) / 60.0, 2) AS duration_minutes,
                              distance, end_battery_charge, trip_status;
                    """,
                    (
                        payload.end_parking_area_id,
                        payload.distance,
                        payload.end_battery_charge,
                        trip_id,
                    ),
                )
                row = cur.fetchone()
                if not row:
                    raise HTTPException(
                        status_code=404, detail="Active trip not found."
                    )
                return row
    except psycopg.Error as e:
        raise HTTPException(status_code=400, detail=str(e.diag.message_primary or e))


# FR4: Identify Low-Battery Vehicles
@app.get("/reports/low-battery")
def low_battery_vehicles(threshold: int = Query(25, ge=1, le=100)):
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                -- FR4: Identify Low-Battery Vehicles below selected threshold
                SELECT p.provider_name,
                       COALESCE(sz.zone_name, 'In Transit / Unzoned') AS service_zone,
                       v.vehicle_id, b.battery_id, b.charge_percentage
                FROM vehicle v
                JOIN provider p ON v.provider_id = p.provider_id
                JOIN battery b ON v.installed_battery_id = b.battery_id
                LEFT JOIN parking_area pa ON ROUND(v.current_latitude, 4) = ROUND(pa.center_latitude, 4)
                                         AND ROUND(v.current_longitude, 4) = ROUND(pa.center_longitude, 4)
                LEFT JOIN service_zone sz ON pa.zone_id = sz.zone_id
                WHERE b.charge_percentage < %s
                ORDER BY b.charge_percentage ASC;
                """,
                (threshold,),
            )
            return cur.fetchall()


# FR5: Record a Battery Replacement
@app.post("/battery-swaps", status_code=201)
def record_battery_swap(payload: BatterySwapRequest):
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    -- FR5: Record a Battery Replacement (validated via trg_before_battery_swap)
                    INSERT INTO battery_swap (vehicle_id, removed_battery_id, installed_battery_id, technician_id)
                    VALUES (%s, %s, %s, %s)
                    RETURNING swap_id, vehicle_id, removed_battery_id, installed_battery_id, replacement_timestamp;
                    """,
                    (
                        payload.vehicle_id,
                        payload.removed_battery_id,
                        payload.installed_battery_id,
                        payload.technician_id,
                    ),
                )
                return cur.fetchone()
    except psycopg.Error as e:
        raise HTTPException(status_code=400, detail=str(e.diag.message_primary or e))


# FR6: Manage Maintenance
@app.post("/maintenance-tickets", status_code=201)
def create_maintenance_ticket(payload: CreateTicketRequest):
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    -- FR6: Create Maintenance Ticket
                    INSERT INTO maintenance_ticket (vehicle_id, technician_id, issue_description, priority, status)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING ticket_id, vehicle_id, technician_id, priority, status, opening_time;
                    """,
                    (
                        payload.vehicle_id,
                        payload.technician_id,
                        payload.issue_description,
                        payload.priority,
                        payload.status,
                    ),
                )
                return cur.fetchone()
    except psycopg.Error as e:
        raise HTTPException(status_code=400, detail=str(e.diag.message_primary or e))


@app.patch("/maintenance-tickets/{ticket_id}")
def update_maintenance_ticket(ticket_id: int, payload: UpdateTicketRequest):
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    -- FR6: Update or Close Maintenance Ticket
                    UPDATE maintenance_ticket
                    SET technician_id = COALESCE(%s, technician_id),
                        status = %s,
                        resolution_notes = COALESCE(%s, resolution_notes),
                        completion_time = CASE WHEN %s = 'closed' THEN CURRENT_TIMESTAMP ELSE completion_time END
                    WHERE ticket_id = %s
                    RETURNING ticket_id, vehicle_id, technician_id, status, completion_time, resolution_notes;
                    """,
                    (
                        payload.technician_id,
                        payload.status,
                        payload.resolution_notes,
                        payload.status,
                        ticket_id,
                    ),
                )
                row = cur.fetchone()
                if not row:
                    raise HTTPException(
                        status_code=404, detail="Maintenance ticket not found."
                    )
                return row
    except psycopg.Error as e:
        raise HTTPException(status_code=400, detail=str(e.diag.message_primary or e))


# FR7: Manage Vehicle Relocation
@app.post("/relocation-tasks", status_code=201)
def create_relocation_task(payload: CreateRelocationRequest):
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    -- FR7: Create Vehicle Relocation Task
                    INSERT INTO relocation_task (vehicle_id, origin_area_id, destination_area_id, technician_id, status)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING task_id, vehicle_id, origin_area_id, destination_area_id, status, creation_time;
                    """,
                    (
                        payload.vehicle_id,
                        payload.origin_area_id,
                        payload.destination_area_id,
                        payload.technician_id,
                        payload.status,
                    ),
                )
                return cur.fetchone()
    except psycopg.Error as e:
        raise HTTPException(status_code=400, detail=str(e.diag.message_primary or e))


@app.patch("/relocation-tasks/{task_id}/complete")
def complete_relocation_task(task_id: int):
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    -- FR7: Complete Vehicle Relocation Task (updates vehicle coordinates & availability)
                    UPDATE relocation_task
                    SET status = 'completed',
                        completion_time = CURRENT_TIMESTAMP
                    WHERE task_id = %s AND status IN ('pending', 'in_progress')
                    RETURNING task_id, vehicle_id, destination_area_id, status, completion_time;
                    """,
                    (task_id,),
                )
                row = cur.fetchone()
                if not row:
                    raise HTTPException(
                        status_code=404, detail="Active relocation task not found."
                    )
                return row
    except psycopg.Error as e:
        raise HTTPException(status_code=400, detail=str(e.diag.message_primary or e))


# FR8: Analyse Trip Demand
@app.get("/reports/trip-demand")
def analyse_trip_demand():
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                -- FR8: Analyse Trip Demand by starting zone, date, and hour
                SELECT sz.zone_name AS starting_zone,
                       DATE(t.start_time) AS trip_date,
                       EXTRACT(HOUR FROM t.start_time) AS trip_hour,
                       COUNT(t.trip_id) AS trip_count,
                       ROUND(AVG(EXTRACT(EPOCH FROM (t.end_time - t.start_time)) / 60.0), 2) AS avg_duration_minutes
                FROM trip t
                JOIN service_zone sz ON t.start_zone_id = sz.zone_id
                WHERE t.trip_status = 'completed'
                GROUP BY sz.zone_name, DATE(t.start_time), EXTRACT(HOUR FROM t.start_time)
                ORDER BY trip_count DESC, trip_date DESC;
            """)
            return cur.fetchall()


# FR9: Compare Provider and Vehicle-Type Usage
@app.get("/reports/provider-usage")
def compare_provider_usage():
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                -- FR9: Compare Provider and Vehicle-Type Usage
                SELECT p.provider_name, vt.type_name,
                       COUNT(t.trip_id) AS completed_trips,
                       COALESCE(SUM(t.distance), 0) AS total_distance_km,
                       ROUND(AVG(EXTRACT(EPOCH FROM (t.end_time - t.start_time)) / 60.0), 2) AS avg_duration_minutes
                FROM trip t
                JOIN vehicle v ON t.vehicle_id = v.vehicle_id
                JOIN provider p ON v.provider_id = p.provider_id
                JOIN vehicle_type vt ON v.type_id = vt.type_id
                WHERE t.trip_status = 'completed'
                GROUP BY p.provider_name, vt.type_name
                ORDER BY completed_trips DESC;
            """)
            return cur.fetchall()


# FR10: Evaluate Maintenance Performance
@app.get("/reports/maintenance-performance")
def evaluate_maintenance_performance():
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                -- FR10: Evaluate Maintenance Performance (unresolved count, open age, resolution time)
                SELECT p.provider_name,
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
            """)
            summary = cur.fetchall()
            cur.execute("""
                -- FR10b: Vehicles with repeated maintenance issues (>= 2 tickets)
                SELECT v.vehicle_id, p.provider_name, COUNT(mt.ticket_id) AS total_tickets
                FROM vehicle v
                JOIN provider p ON v.provider_id = p.provider_id
                JOIN maintenance_ticket mt ON v.vehicle_id = mt.vehicle_id
                GROUP BY v.vehicle_id, p.provider_name
                HAVING COUNT(mt.ticket_id) >= 2
                ORDER BY total_tickets DESC;
            """)
            repeat_vehicles = cur.fetchall()
            return {"summary": summary, "repeat_vehicles": repeat_vehicles}


# FR11: Support Relocation Decisions
@app.get("/reports/relocation-decisions")
def support_relocation_decisions():
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                -- FR11: Compare trip departures vs arrivals by zone with current available counts
                WITH departures AS (
                    SELECT start_zone_id AS zone_id, COUNT(*) AS departure_count
                    FROM trip GROUP BY start_zone_id
                ),
                arrivals AS (
                    SELECT end_zone_id AS zone_id, COUNT(*) AS arrival_count
                    FROM trip WHERE trip_status = 'completed' GROUP BY end_zone_id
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
                SELECT sz.zone_name,
                       COALESCE(d.departure_count, 0) AS departures,
                       COALESCE(a.arrival_count, 0) AS arrivals,
                       (COALESCE(a.arrival_count, 0) - COALESCE(d.departure_count, 0)) AS net_flow,
                       COALESCE(av.available_vehicles, 0) AS current_available_vehicles
                FROM service_zone sz
                LEFT JOIN departures d ON sz.zone_id = d.zone_id
                LEFT JOIN arrivals a ON sz.zone_id = a.zone_id
                LEFT JOIN available_now av ON sz.zone_id = av.zone_id
                ORDER BY current_available_vehicles ASC, net_flow ASC;
            """)
            return cur.fetchall()
