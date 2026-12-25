import json
import sqlite3

import pytest
from pydantic import ValidationError

from app.profile import load_profile


def write(tmp_path, facts):
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(facts), encoding="utf-8")
    return path


def test_the_real_profile_is_valid():
    load_profile()


def test_good_profile_loads(tmp_path):
    facts = load_profile(write(tmp_path, [{"fact_id": "a", "type": "skill", "name": "Python"}]))
    assert facts[0].name == "Python"


def test_duplicate_fact_ids_are_rejected(tmp_path):
    fact = {"fact_id": "a", "type": "skill", "name": "Python"}
    with pytest.raises(ValidationError, match="Duplicate fact_id: a"):
        load_profile(write(tmp_path, [fact, fact]))


def test_unknown_type_is_rejected(tmp_path):
    with pytest.raises(ValidationError):
        load_profile(write(tmp_path, [{"fact_id": "a", "type": "hobby", "name": "Chess"}]))


def test_requirement_needs_a_real_job(conn):
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        conn.execute(
            "INSERT INTO requirements (job_id, name, importance, status)"
            " VALUES (999, 'Python', 'must', 'missing')"
        )
