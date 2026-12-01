"""
Pytest fixtures for business-rule tests against a real PostgreSQL database.

A throwaway database (default name: micromobility_test) is created once per
test session from db/01_schema.sql and db/02_triggers.sql, with no seed data,
so the demo database is never touched. Each test runs inside one transaction
that is rolled back afterwards.

Requires the Docker database to be running (docker compose up -d) and
DATABASE_URL in the repository's .env file.
"""

import os
import uuid
from dataclasses import dataclass
from pathlib import Path

import psycopg
import pytest
from dotenv import load_dotenv
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row

REPO = Path(__file__).resolve().parents[2]
load_dotenv(REPO / ".env")

TEST_DB = os.getenv("TEST_DB_NAME", "micromobility_test")


def _admin_and_test_conninfo() -> tuple[str, str]:
    base = os.getenv("DATABASE_URL")
    if not base:
        pytest.exit("DATABASE_URL is not set; copy .env.example to .env", returncode=2)
    params = conninfo_to_dict(base)
    admin = make_conninfo(**{**params, "dbname": "postgres"})
    test = make_conninfo(**{**params, "dbname": TEST_DB})
    return admin, test


@pytest.fixture(scope="session")
def test_dsn() -> str:
    """Create a fresh test database with the project schema and triggers."""
    admin, test = _admin_and_test_conninfo()
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)')
        c.execute(f'CREATE DATABASE "{TEST_DB}"')
    with psycopg.connect(test, autocommit=True) as c:
        c.execute((REPO / "db" / "01_schema.sql").read_text())
        c.execute((REPO / "db" / "02_triggers.sql").read_text())
    yield test
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)')


@pytest.fixture
def conn(test_dsn):
    """One connection per test; everything it does is rolled back."""
    with psycopg.connect(test_dsn, row_factory=dict_row) as c:
        yield c
        c.rollback()


@dataclass
class World:
    """IDs of a small, self-contained fleet created for one test."""
    lime: int
    bird: int
    scooter: int
    zone_a: int
    zone_b: int
    rack_a: int          # in zone_a
    rack_b: int          # in zone_b
    rack_b_lat: float
    rack_b_lon: float
    rider1: int
    rider2: int
    lime_tech: int
    bird_tech: int


def _one(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()


def build_world(conn) -> World:
    """Reference data with unique names, so tests never collide."""
    s = uuid.uuid4().hex[:8]
    q = lambda sql, p=(): next(iter(_one(conn, sql, p).values()))  # noqa: E731
    lime = q("INSERT INTO provider (provider_name, contact_information) VALUES (%s, 'x') RETURNING provider_id", (f"Lime-{s}",))
    bird = q("INSERT INTO provider (provider_name, contact_information) VALUES (%s, 'x') RETURNING provider_id", (f"Bird-{s}",))
    scooter = q("INSERT INTO vehicle_type (type_name) VALUES (%s) RETURNING type_id", (f"scooter-{s}",))
    zone_a = q("INSERT INTO service_zone (zone_name, geographical_boundaries) VALUES (%s, 'a') RETURNING zone_id", (f"A-{s}",))
    zone_b = q("INSERT INTO service_zone (zone_name, geographical_boundaries) VALUES (%s, 'b') RETURNING zone_id", (f"B-{s}",))
    rack_a = q("INSERT INTO parking_area (zone_id, name, center_latitude, center_longitude) "
               "VALUES (%s, 'Rack A', 33.752800, -84.386100) RETURNING parking_area_id", (zone_a,))
    rack_b = q("INSERT INTO parking_area (zone_id, name, center_latitude, center_longitude) "
               "VALUES (%s, 'Rack B', 33.757800, -84.382400) RETURNING parking_area_id", (zone_b,))
    rider1 = q("INSERT INTO rider (name, email_address) VALUES ('R1', %s) RETURNING rider_id", (f"r1-{s}@example.edu",))
    rider2 = q("INSERT INTO rider (name, email_address) VALUES ('R2', %s) RETURNING rider_id", (f"r2-{s}@example.edu",))
    lime_tech = q("INSERT INTO technician (provider_id, name, contact_information) VALUES (%s, 'LT', 'x') RETURNING technician_id", (lime,))
    bird_tech = q("INSERT INTO technician (provider_id, name, contact_information) VALUES (%s, 'BT', 'x') RETURNING technician_id", (bird,))
    return World(lime, bird, scooter, zone_a, zone_b, rack_a, rack_b, 33.757800, -84.382400,
                 rider1, rider2, lime_tech, bird_tech)


@pytest.fixture
def world(conn) -> World:
    return build_world(conn)
