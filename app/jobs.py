"""Saving and starting jobs. Used by the web server and the scripts."""
import json

from app.scam_check import find_scam_signs


def create_job(conn, company, role, posting_text):
    """Save a new job with its scam signs and return its id."""
    with conn:
        return conn.execute(
            "INSERT INTO jobs (company, role, posting_text, scam_signs) VALUES (?, ?, ?, ?)",
            (company, role, posting_text, json.dumps(find_scam_signs(posting_text))),
        ).lastrowid


def reset_job(conn, job_id):
    """Clear what a failed run left behind, so the job can run again.

    Returns False if the job is not in a state that can be run again.
    """
    with conn:
        started = conn.execute(
            "UPDATE jobs SET status = 'running', message = '', score = NULL, verdict = NULL,"
            " blockers = '[]' WHERE id = ? AND status IN ('failed', 'needs_person')"
            " AND NOT EXISTS (SELECT 1 FROM cover_notes"
            "   WHERE job_id = jobs.id AND status != 'waiting')",
            (job_id,),
        ).rowcount
        if started:
            for table in ("requirements", "questions", "cover_notes", "agent_log"):
                conn.execute(f"DELETE FROM {table} WHERE job_id = ?", (job_id,))
    return bool(started)
