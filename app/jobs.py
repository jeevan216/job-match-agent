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
    """Clear the last run, so the job can be checked again. Answers are kept.

    Returns False if it is running, applied for, or has a decided cover note.
    """
    with conn:
        started = conn.execute(
            "UPDATE jobs SET status = 'running', message = '', score = NULL, verdict = NULL,"
            " blockers = '[]' WHERE id = ? AND status IN ('finished', 'failed', 'needs_person')"
            " AND NOT EXISTS (SELECT 1 FROM cover_notes"
            "   WHERE job_id = jobs.id AND status != 'waiting')",
            (job_id,),
        ).rowcount
        if started:
            for table in ("requirements", "cover_notes", "agent_log"):
                conn.execute(f"DELETE FROM {table} WHERE job_id = ?", (job_id,))
            conn.execute("DELETE FROM questions WHERE job_id = ? AND answer IS NULL", (job_id,))
    return bool(started)
