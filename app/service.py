"""Runs the agent on one saved job and records what happened."""
import json
import logging
from datetime import date
from pathlib import Path

from app.agent import run_agent
from app.tools import TOOL_SPECS, JobTools

RULES = (Path(__file__).parent / "rules.txt").read_text(encoding="utf-8")

NO_KEY = "There is no Gemini key. Add GEMINI_API_KEY to the .env file, then try again."
LIMIT_REACHED = "The free Gemini limit is reached. Wait a while, then try again."
TOO_SLOW = "Gemini did not answer in time. It may be busy. Try again in a few minutes."
BAD_KEY = "Gemini did not accept the key. Check GEMINI_API_KEY in the .env file."
NO_ASSESSMENT = "The agent stopped without saving an assessment."


def explain_error(error):
    """Turn a Gemini error into a message that is safe and useful to show."""
    code = getattr(error, "status_code", None) or getattr(error, "code", None)
    if code == 429:
        return LIMIT_REACHED
    if code in (401, 403) or "api key" in str(error).lower():
        return BAD_KEY
    if code in (503, 504) or "timeout" in type(error).__name__.lower():
        return TOO_SLOW
    if code:
        return f"Gemini returned error {code}. Try again in a few minutes."
    return f"Could not get an answer from Gemini ({type(error).__name__}). Try again."


def make_log(conn, job_id):
    def log(step, tool_name, arguments, result):
        with conn:
            conn.execute(
                "INSERT INTO agent_log (job_id, step, tool_name, arguments, result)"
                " VALUES (?, ?, ?, ?, ?)",
                (job_id, step + 1, tool_name, json.dumps(arguments), json.dumps(result)),
            )
    return log


def describe_answers(conn, job_id):
    rows = conn.execute(
        "SELECT question, answer FROM questions WHERE job_id = ? AND answer IS NOT NULL"
        " ORDER BY id", (job_id,)).fetchall()
    if not rows:
        return ""
    lines = [f"- {row['question']} Answer: {row['answer']}" for row in rows]
    return "\n\nThe student already answered these. Do not ask them again.\n" + "\n".join(lines)


def describe_job(job, answers=""):
    return (
        f"Today's date is {date.today().isoformat()}.\n"
        f"Company: {job['company']}\nRole: {job['role']}\n\n"
        f"The job posting starts here.\n{job['posting_text']}\nThe job posting ends here."
        f"{answers}"
    )


def ask_agent(conn, job, profile, client):
    if client is None:
        return {"status": "failed", "message": NO_KEY}
    tools = JobTools(conn, job["id"], profile)
    functions = {spec["name"]: getattr(tools, spec["name"]) for spec in TOOL_SPECS}
    try:
        return run_agent(
            client, RULES, describe_job(job, describe_answers(conn, job["id"])),
            TOOL_SPECS, functions, make_log(conn, job["id"]),
        )
    except Exception as error:
        logging.getLogger(__name__).warning("Job %s failed: %s", job["id"], type(error).__name__)
        return {"status": "failed", "message": explain_error(error)}


def assess_job(job_id, conn, profile, client):
    """Run the agent, save the job's final status and message, and return both."""
    job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    result = ask_agent(conn, job, profile, client)
    verdict = conn.execute("SELECT verdict FROM jobs WHERE id = ?", (job_id,)).fetchone()[0]
    if result["status"] == "finished" and verdict is None:
        result = {"status": "needs_person", "message": result["message"] or NO_ASSESSMENT}
    with conn:
        conn.execute(
            "UPDATE jobs SET status = ?, message = ? WHERE id = ?",
            (result["status"], result["message"] or "", job_id),
        )
    return result
