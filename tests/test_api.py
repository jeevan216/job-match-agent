import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app, get_client, get_conn, get_profile
from tests.conftest import POSTING, add_job
from tests.fake_gemini import FakeGemini, GeminiError, assessment, call

NEW_JOB = {"company": "Acme", "role": "Backend intern", "posting_text": POSTING}
GOOD_RUN = [[assessment()], [call("save_cover_note", text="Hello", fact_ids=["p1"])], "Apply."]


@pytest.fixture
def api(tmp_path, profile):
    """The app with a test database, a test profile and a fake Gemini."""
    path = tmp_path / "api.db"

    def test_conn():
        conn = db.connect(path)
        yield conn
        conn.close()

    app.dependency_overrides[get_conn] = test_conn
    app.dependency_overrides[get_profile] = lambda: profile
    client = TestClient(app)
    client.db_path = path
    yield client
    app.dependency_overrides.clear()


def use_gemini(*replies):
    fake = FakeGemini(*replies)
    app.dependency_overrides[get_client] = lambda: fake


def make_job(api, *replies):
    use_gemini(*(replies or GOOD_RUN))
    reply = api.post("/jobs", json=NEW_JOB)
    assert reply.status_code == 201
    return reply.json()


def test_check_a_new_job(api):
    job = make_job(api)
    assert (job["status"], job["verdict"], job["score"]) == ("finished", "apply", 100)
    assert job["requirements"][0]["fact_name"] == "Library API"
    assert job["cover_note"]["status"] == "waiting"
    assert [entry["tool_name"] for entry in job["agent_log"]] == [
        "save_assessment", "save_cover_note"]


def test_scam_signs_are_saved(api):
    use_gemini([assessment()], "Check it.")
    risky = {**NEW_JOB, "posting_text": "Python intern. Pay a registration fee of 500."}
    job = api.post("/jobs", json=risky).json()
    assert job["scam_signs"] == ["Pay a registration fee of 500."]
    assert job["verdict"] == "check_first"


@pytest.mark.parametrize("change", [
    {"posting_text": "x" * 20_001}, {"posting_text": "  "}, {"company": ""}])
def test_bad_input_is_refused(api, change):
    use_gemini()
    assert api.post("/jobs", json={**NEW_JOB, **change}).status_code == 422


def test_empty_profile_is_refused(api):
    use_gemini()
    app.dependency_overrides[get_profile] = lambda: []
    assert api.post("/jobs", json=NEW_JOB).status_code == 503


def test_list_is_best_score_first(api):
    failed = make_job(api, GeminiError(503))["id"]
    low = make_job(api, [assessment(None, status="missing")], "Skip.")["id"]
    high = make_job(api)["id"]
    assert [job["id"] for job in api.get("/jobs").json()] == [high, low, failed]


def test_show_one_job(api):
    job = make_job(api)
    assert api.get(f"/jobs/{job['id']}").json() == job
    assert api.get("/jobs/999").status_code == 404


def test_retry_a_failed_job(api):
    job = make_job(api, [call("ask_person", question="Pay?")], GeminiError(429))
    assert job["status"] == "failed"
    use_gemini(*GOOD_RUN)
    again = api.post(f"/jobs/{job['id']}/retry").json()
    assert (again["status"], again["questions"]) == ("finished", [])
    assert len(again["agent_log"]) == 2


def test_check_again_uses_the_answers(api):
    job = make_job(api, [call("ask_person", question="Pay?"), call("ask_person", question="City?"),
                         assessment()], "Apply.")
    question = job["questions"][0]["id"]
    assert api.put(f"/questions/{question}", json={"answer": "20,000"}).status_code == 200
    fake = FakeGemini(*GOOD_RUN)
    app.dependency_overrides[get_client] = lambda: fake
    again = api.post(f"/jobs/{job['id']}/retry").json()
    assert "Pay? Answer: 20,000" in fake.requests[0]["input"]
    assert "City?" not in fake.requests[0]["input"]
    assert [q["answer"] for q in again["questions"]] == ["20,000"]


def test_answer_must_have_text_and_a_question(api):
    assert api.put("/questions/999", json={"answer": "x"}).status_code == 404
    assert api.put("/questions/999", json={"answer": " "}).status_code == 422


def test_retry_is_refused_after_a_decision(api):
    noted, applied = make_job(api), make_job(api)
    api.post(f"/cover-notes/{noted['cover_note']['id']}/approve")
    api.post(f"/jobs/{applied['id']}/applied")
    for job in (noted, applied):
        assert api.post(f"/jobs/{job['id']}/retry").status_code == 409
    assert api.post("/jobs/999/retry").status_code == 404


def test_edit_then_approve(api):
    note = make_job(api)["cover_note"]
    url = f"/cover-notes/{note['id']}"
    assert api.put(url, json={"text": "Better"}).json()["text"] == "Better"
    assert api.post(f"{url}/approve").json()["status"] == "approved"
    assert api.put(url, json={"text": "Too late"}).status_code == 409


def test_rejected_note_cannot_be_approved(api):
    note = make_job(api)["cover_note"]
    url = f"/cover-notes/{note['id']}"
    assert api.post(f"{url}/reject").json()["status"] == "rejected"
    assert api.post(f"{url}/approve").status_code == 409


def test_missing_note_is_404(api):
    assert api.put("/cover-notes/999", json={"text": "x"}).status_code == 404
    assert api.post("/cover-notes/999/approve").status_code == 404
    assert api.post("/cover-notes/999/reject").status_code == 404


def test_applied(api):
    job = make_job(api)
    assert api.post(f"/jobs/{job['id']}/applied").json()["status"] == "applied"
    assert api.post("/jobs/999/applied").status_code == 404


def test_running_job_cannot_be_applied_or_retried(api):
    conn = db.connect(api.db_path)
    job_id = add_job(conn, status="running")
    conn.close()
    use_gemini()
    assert api.post(f"/jobs/{job_id}/applied").status_code == 409
    assert api.post(f"/jobs/{job_id}/retry").status_code == 409


def test_startup_marks_interrupted_jobs_as_failed(tmp_path, monkeypatch):
    path = tmp_path / "start.db"
    conn = db.connect(path)
    job_id = add_job(conn, status="running")
    connect = db.connect
    monkeypatch.setattr(db, "connect", lambda: connect(path))
    with TestClient(app) as api:
        assert api.get(f"/jobs/{job_id}").json()["status"] == "failed"
    conn.close()
