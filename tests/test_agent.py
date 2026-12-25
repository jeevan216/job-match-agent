import json
from datetime import date

import pytest

from app.agent import MAX_STEPS
from app.service import LIMIT_REACHED, NO_ASSESSMENT, NO_KEY, TOO_SLOW, assess_job
from tests.fake_gemini import FakeGemini, GeminiError, assessment, call


@pytest.fixture
def run(conn, job_id, profile):
    """Run the agent with scripted replies; return the client and the saved job."""
    def _run(*replies):
        client = FakeGemini(*replies)
        assess_job(job_id, conn, profile, client)
        return client, conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return _run


def results_sent(client, request_number):
    return [json.loads(r["result"]) for r in client.requests[request_number]["input"]]


def test_normal_job(run, conn):
    client, job = run(
        [call("search_profile", skill="Python")], [assessment()],
        [call("save_cover_note", text="Hello", fact_ids=["p1"])], "Good match. Apply.")
    assert (job["status"], job["verdict"], job["score"]) == ("finished", "apply", 100)
    assert job["message"] == "Good match. Apply."
    log = conn.execute("SELECT step, tool_name FROM agent_log ORDER BY id").fetchall()
    assert [tuple(row) for row in log] == [
        (1, "search_profile"), (2, "save_assessment"), (3, "save_cover_note")]


def test_first_message_has_the_date_and_posting_and_replies_are_linked(run):
    client, job = run([assessment()], "Done.")
    assert date.today().isoformat() in client.requests[0]["input"]
    assert job["posting_text"] in client.requests[0]["input"]
    assert client.requests[1]["previous_interaction_id"] == "reply-1"


def test_two_calls_in_one_reply(run):
    client, _ = run(
        [call("search_profile", skill="Python"), call("search_profile", skill="Rust")],
        [assessment()], "Done.")
    first, second = results_sent(client, 1)
    assert first[0]["fact_id"] == "p1"
    assert second == []


def test_made_up_fact_id_is_corrected(run):
    client, job = run([assessment("made_up")], [assessment("p1")], "Done.")
    assert "Unknown fact_id 'made_up'" in results_sent(client, 1)[0]["error"]
    assert (job["status"], job["score"]) == ("finished", 100)


def test_unknown_tool_name(run):
    client, job = run([call("apply_for_job")], [assessment()], "Done.")
    assert "apply_for_job" in results_sent(client, 1)[0]["error"]
    assert job["status"] == "finished"


def test_step_limit(run):
    client, job = run(*[[call("search_profile", skill="Python")]] * (MAX_STEPS + 1))
    assert len(client.requests) == MAX_STEPS
    assert (job["status"], job["message"]) == ("needs_person", "Stopped: too many steps.")


@pytest.mark.parametrize("text, message", [("I am not sure.", "I am not sure."),
                                           ("", NO_ASSESSMENT)])
def test_finish_without_an_assessment(run, text, message):
    _, job = run(text)
    assert (job["status"], job["message"]) == ("needs_person", message)


@pytest.mark.parametrize("error, words", [
    (GeminiError(429), LIMIT_REACHED), (GeminiError(500), "error 500"),
    (GeminiError(503), TOO_SLOW), (TimeoutError(), TOO_SLOW)])
def test_gemini_error(run, error, words):
    _, job = run([call("search_profile", skill="Python")], error)
    assert job["status"] == "failed"
    assert words in job["message"]
    assert "secret" not in job["message"]


def test_missing_key(conn, job_id, profile):
    assert assess_job(job_id, conn, profile, None) == {"status": "failed", "message": NO_KEY}
