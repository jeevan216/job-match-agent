import json

import pytest

from app.profile import Fact
from app.tools import TOOL_SPECS, JobTools
from tests.conftest import add_job

GOOD = [{"name": "Python", "importance": "must", "status": "met", "fact_id": "p1"}]


@pytest.fixture
def tools(conn, job_id, profile):
    return JobTools(conn, job_id, profile)


def ids(facts):
    return [fact["fact_id"] for fact in facts]


@pytest.mark.parametrize("skill", ["python", "PYTHON", "Postgres", "Python programming"])
def test_search_finds_the_project(tools, skill):
    assert ids(tools.search_profile(skill)) == ["p1"]


@pytest.mark.parametrize("skill", ["Java", "Rust", "C", "", "  "])
def test_search_returns_nothing_without_a_match(tools, skill):
    assert tools.search_profile(skill) == []


def test_search_uses_synonyms(tools):
    assert ids(tools.search_profile("JS")) == ["s1"]


def test_ordinary_words_in_details_are_not_skills(conn, job_id):
    fact = Fact(fact_id="x", type="project", name="Shop", details="Go to the rest.")
    tools = JobTools(conn, job_id, [fact])
    assert tools.search_profile("Go") == tools.search_profile("REST API") == []


def test_get_project(tools):
    assert tools.get_project("p1")["name"] == "Library API"
    with pytest.raises(ValueError, match="made_up"):
        tools.get_project("made_up")


def test_past_applications_skip_this_job_and_unapplied_jobs(conn, profile):
    current = add_job(conn, status="applied")
    earlier = add_job(conn, company="ACME ", status="applied")
    add_job(conn, status="finished")
    add_job(conn, company="Other", status="applied")
    found = JobTools(conn, current, profile).find_past_applications("acme")
    assert [job["id"] for job in found] == [earlier]


def test_ask_person(tools, conn):
    assert tools.ask_person("What is the pay?") == "saved"
    assert conn.execute("SELECT question FROM questions").fetchone()[0] == "What is the pay?"


def test_save_assessment_replaces_the_earlier_one(tools, conn, job_id):
    tools.save_assessment(GOOD, [])
    missing = [{"name": "Go", "importance": "must", "status": "missing"}]
    assert tools.save_assessment(missing, []) == {"score": 0, "verdict": "skip"}
    rows = conn.execute("SELECT name FROM requirements").fetchall()
    assert [row["name"] for row in rows] == ["Go"]
    assert conn.execute("SELECT score FROM jobs WHERE id = ?", (job_id,)).fetchone()[0] == 0


def test_made_up_fact_id_is_rejected_and_nothing_changes(tools, conn):
    tools.save_assessment(GOOD, [])
    with pytest.raises(ValueError, match="Unknown fact_id 'made_up'"):
        tools.save_assessment([{**GOOD[0], "fact_id": "made_up"}], [])
    assert conn.execute("SELECT fact_id FROM requirements").fetchone()[0] == "p1"


@pytest.mark.parametrize("change", [
    {"fact_id": None}, {"status": "great"}, {"importance": "maybe"}, {"name": ""}])
def test_bad_requirement_is_rejected(tools, change):
    with pytest.raises(ValueError):
        tools.save_assessment([{**GOOD[0], **change}], [])


def test_blocker_must_be_in_the_posting(tools):
    assert tools.save_assessment(GOOD, ["2026 graduates only"])["verdict"] == "skip"
    for quote in ["2020 graduates only", ""]:
        with pytest.raises(ValueError, match="not in the posting"):
            tools.save_assessment(GOOD, [quote])


def test_saved_scam_signs_are_used(conn, profile):
    job = add_job(conn, scam_signs=json.dumps(["Pay a fee."]))
    assert JobTools(conn, job, profile).save_assessment(GOOD, [])["verdict"] == "check_first"


def test_cover_note_needs_an_apply_verdict(tools):
    with pytest.raises(ValueError, match="only allowed"):
        tools.save_cover_note("Hello", ["p1"])


def test_cover_note_is_saved_as_waiting(tools, conn):
    tools.save_assessment(GOOD, [])
    tools.save_cover_note("First", ["p1"])
    tools.save_cover_note("Second", ["p1"])
    notes = conn.execute("SELECT text, status FROM cover_notes").fetchall()
    assert [tuple(note) for note in notes] == [("Second", "waiting")]


def test_cover_note_limits(tools):
    tools.save_assessment(GOOD, [])
    with pytest.raises(ValueError, match="Unknown fact_ids"):
        tools.save_cover_note("Hello", ["made_up"])
    with pytest.raises(ValueError, match="181 words"):
        tools.save_cover_note("word " * 181, ["p1"])


def test_waiting_note_is_removed_if_the_verdict_changes(tools, conn):
    tools.save_assessment(GOOD, [])
    tools.save_cover_note("Hello", ["p1"])
    tools.save_assessment(GOOD, ["2026 graduates only"])
    assert conn.execute("SELECT COUNT(*) FROM cover_notes").fetchone()[0] == 0


def test_every_spec_has_a_method_and_there_are_only_six(tools):
    names = [spec["name"] for spec in TOOL_SPECS]
    assert len(names) == 6
    assert all(callable(getattr(tools, name)) for name in names)
