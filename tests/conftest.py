"""Test fixtures: a freshly built and seeded database for the whole session.

KAVERI_OWNER_DSN  a role that owns the schema (a superuser in development and CI)
KAVERI_DSN        the restricted kaveri_app role the server uses

Both must point at a database you are happy to wipe.
"""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
import pytest

from kaveri_mcp import seed as seeder
from kaveri_mcp.tools import Tenant

ROOT = Path(__file__).resolve().parents[1]
OWNER_DSN = os.environ.get("KAVERI_OWNER_DSN", "postgresql://postgres@localhost:5432/kaveri_test")
APP_DSN = os.environ.get("KAVERI_DSN", "postgresql://kaveri_app:kaveri_app_dev@localhost:5432/kaveri_test")
STUDENTS_PER_COLLEGE = 300


@pytest.fixture(scope="session", autouse=True)
def database() -> None:
    with psycopg.connect(OWNER_DSN, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS public CASCADE")
        conn.execute("CREATE SCHEMA public")
        for sql in sorted((ROOT / "db").glob("*.sql")):
            conn.execute(sql.read_text())
    seeder.seed(OWNER_DSN, STUDENTS_PER_COLLEGE, seed_value=7)


@pytest.fixture()
def owner():
    with psycopg.connect(OWNER_DSN, autocommit=True) as conn:
        yield conn


@pytest.fixture()
def app_conn():
    with psycopg.connect(APP_DSN, autocommit=True) as conn:
        yield conn


@pytest.fixture()
def kce(app_conn) -> Tenant:
    return Tenant.from_api_key(app_conn, seeder.dev_key("KCE"))


@pytest.fixture()
def kas(app_conn) -> Tenant:
    return Tenant.from_api_key(app_conn, seeder.dev_key("KAS"))


def college_id(owner, code: str) -> int:
    return owner.execute("SELECT id FROM colleges WHERE code = %s", (code,)).fetchone()[0]
