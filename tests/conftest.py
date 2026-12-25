"""Shared test data. The facts here are made up and belong to nobody."""
import pytest

from app.db import connect
from app.profile import Fact

POSTING = """Backend intern at Acme.
You must know Python and PostgreSQL.
Docker is a plus.
Open to 2026 graduates only."""


@pytest.fixture
def profile():
    return [
        Fact(fact_id="p1", type="project", name="Library API",
             details="A test API for lending books.", skills=["Python", "PostgreSQL"]),
        Fact(fact_id="s1", type="skill", name="JavaScript", skills=["JavaScript"]),
    ]


@pytest.fixture
def conn(tmp_path):
    connection = connect(tmp_path / "test.db")
    yield connection
    connection.close()


def add_job(conn, company="Acme", posting=POSTING, scam_signs="[]", status="running"):
    with conn:
        return conn.execute(
            "INSERT INTO jobs (company, role, posting_text, scam_signs, status)"
            " VALUES (?, 'Intern', ?, ?, ?)",
            (company, posting, scam_signs, status),
        ).lastrowid


@pytest.fixture
def job_id(conn):
    return add_job(conn)
