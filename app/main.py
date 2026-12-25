"""The web server: endpoints for jobs and cover notes, and the web page."""
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Body, Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import db, gemini
from app.jobs import create_job, reset_job
from app.profile import PROFILE_PATH, Fact, NewFact, load_profile, make_fact_id, save_profile
from app.resume import find_facts, read_resume
from app.service import NO_KEY, assess_job, explain_error

STATIC = Path(__file__).parent / "static"
INTERRUPTED = "The app was closed before this check finished. Try again."
EMPTY_PROFILE = "Your profile is empty. Add your skills and projects on the Profile page first."
MAX_FILE_BYTES = 5_000_000
BAD_PROFILE = "profile.json is not valid. Fix it, or restore the last version from Git."


@asynccontextmanager
async def lifespan(app):
    """Check the profile and tidy up unfinished jobs when the app starts."""
    load_profile()
    conn = db.connect()
    with conn:
        conn.execute(
            "UPDATE jobs SET status = 'failed', message = ? WHERE status = 'running'",
            (INTERRUPTED,),
        )
    conn.close()
    yield


app = FastAPI(title="job-match-agent", lifespan=lifespan)
# Only answer to this computer's own names, so other websites cannot read the data.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


# --- What each endpoint needs. Tests replace these with fakes. ---

def get_conn():
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


def get_profile_path():
    return PROFILE_PATH


def get_profile(path: Annotated[Path, Depends(get_profile_path)]):
    """Read the file for each request, so an edit works without a restart."""
    try:
        return load_profile(path)
    except (OSError, ValueError):
        raise HTTPException(500, BAD_PROFILE)


def has_gemini_key():
    return bool(gemini.read_key())


def get_client():
    return gemini.make_client()


Conn = Annotated[object, Depends(get_conn)]
Profile = Annotated[list, Depends(get_profile)]
Client = Annotated[object, Depends(get_client)]
ProfilePath = Annotated[Path, Depends(get_profile_path)]
HasKey = Annotated[bool, Depends(has_gemini_key)]


# --- What the page sends and receives ---

def text(limit):
    return Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=limit)
    ]


class NewJob(BaseModel):
    company: text(200)
    role: text(200)
    posting_text: text(20_000)


class NoteEdit(BaseModel):
    text: text(5_000)


class Answer(BaseModel):
    answer: text(1_000)


class ResumeText(BaseModel):
    text: text(30_000)


class ResumeFacts(BaseModel):
    facts: list[NewFact]
    left_out: list[str]


class Setup(BaseModel):
    facts: int
    has_key: bool


class JobSummary(BaseModel):
    id: int
    company: str
    role: str
    score: int | None
    verdict: str | None
    status: str
    created_at: str


class Requirement(BaseModel):
    name: str
    importance: str
    status: str
    fact_id: str | None
    fact_name: str | None


class Question(BaseModel):
    id: int
    question: str
    answer: str | None


class CoverNote(BaseModel):
    id: int
    job_id: int
    text: str
    fact_ids: list[str]
    status: str


class LogEntry(BaseModel):
    step: int
    tool_name: str
    arguments: object
    result: object


class JobDetail(JobSummary):
    posting_text: str
    message: str
    scam_signs: list[str]
    blockers: list[str]
    requirements: list[Requirement]
    questions: list[Question]
    cover_note: CoverNote | None
    agent_log: list[LogEntry]


# --- Reading from the database ---

def find_row(conn, table, row_id, label):
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"{label} not found")
    return dict(row)


def rows_for_job(conn, table, job_id):
    rows = conn.execute(f"SELECT * FROM {table} WHERE job_id = ? ORDER BY id", (job_id,))
    return [dict(row) for row in rows]


def read_note(row):
    return {**row, "fact_ids": json.loads(row["fact_ids"])}


def read_job(conn, job_id, profile):
    job = find_row(conn, "jobs", job_id, "Job")
    names = {fact.fact_id: fact.name for fact in profile}
    notes = rows_for_job(conn, "cover_notes", job_id)
    return {
        **job,
        "scam_signs": json.loads(job["scam_signs"]),
        "blockers": json.loads(job["blockers"]),
        "requirements": [
            {**r, "fact_name": names.get(r["fact_id"])}
            for r in rows_for_job(conn, "requirements", job_id)
        ],
        "questions": rows_for_job(conn, "questions", job_id),
        "cover_note": read_note(notes[-1]) if notes else None,
        "agent_log": [
            {**e, "arguments": json.loads(e["arguments"]), "result": json.loads(e["result"])}
            for e in rows_for_job(conn, "agent_log", job_id)
        ],
    }


def require_facts(profile):
    if not profile:
        raise HTTPException(503, EMPTY_PROFILE)


# --- Endpoints ---

@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/jobs", status_code=201, response_model=JobDetail)
def check_new_job(new: NewJob, conn: Conn, profile: Profile, client: Client):
    require_facts(profile)
    job_id = create_job(conn, new.company, new.role, new.posting_text)
    assess_job(job_id, conn, profile, client)
    return read_job(conn, job_id, profile)


@app.get("/jobs", response_model=list[JobSummary])
def list_jobs(conn: Conn):
    rows = conn.execute("SELECT * FROM jobs ORDER BY score IS NULL, score DESC, id DESC")
    return [dict(row) for row in rows]


@app.get("/jobs/{job_id}", response_model=JobDetail)
def show_job(job_id: int, conn: Conn, profile: Profile):
    return read_job(conn, job_id, profile)


@app.post("/jobs/{job_id}/retry", response_model=JobDetail)
def retry_job(job_id: int, conn: Conn, profile: Profile, client: Client):
    require_facts(profile)
    find_row(conn, "jobs", job_id, "Job")
    if not reset_job(conn, job_id):
        raise HTTPException(409, "This job is running, applied for, or has a decided cover note")
    assess_job(job_id, conn, profile, client)
    return read_job(conn, job_id, profile)


@app.post("/jobs/{job_id}/applied", response_model=JobDetail)
def mark_applied(job_id: int, conn: Conn, profile: Profile):
    """Only records that the person applied. The app never applies."""
    find_row(conn, "jobs", job_id, "Job")
    with conn:
        changed = conn.execute(
            "UPDATE jobs SET status = 'applied' WHERE id = ? AND status != 'running'",
            (job_id,),
        ).rowcount
    if not changed:
        raise HTTPException(409, "This job is still being checked")
    return read_job(conn, job_id, profile)


@app.put("/questions/{question_id}", response_model=Question)
def answer_question(question_id: int, new: Answer, conn: Conn):
    """Save an answer. The agent sees it the next time the job is checked."""
    find_row(conn, "questions", question_id, "Question")
    with conn:
        conn.execute("UPDATE questions SET answer = ? WHERE id = ?", (new.answer, question_id))
    return find_row(conn, "questions", question_id, "Question")


def change_waiting_note(conn, note_id, column, value):
    """Change a note only while it is waiting, in one statement."""
    find_row(conn, "cover_notes", note_id, "Cover note")
    with conn:
        changed = conn.execute(
            f"UPDATE cover_notes SET {column} = ? WHERE id = ? AND status = 'waiting'",
            (value, note_id),
        ).rowcount
    note = read_note(find_row(conn, "cover_notes", note_id, "Cover note"))
    if not changed:
        raise HTTPException(409, f"This cover note is already {note['status']}")
    return note


@app.put("/cover-notes/{note_id}", response_model=CoverNote)
def edit_note(note_id: int, edit: NoteEdit, conn: Conn):
    return change_waiting_note(conn, note_id, "text", edit.text)


@app.post("/cover-notes/{note_id}/approve", response_model=CoverNote)
def approve_note(note_id: int, conn: Conn):
    return change_waiting_note(conn, note_id, "status", "approved")


@app.post("/cover-notes/{note_id}/reject", response_model=CoverNote)
def reject_note(note_id: int, conn: Conn):
    return change_waiting_note(conn, note_id, "status", "rejected")


# --- The profile and setup ---

@app.get("/setup", response_model=Setup)
def show_setup(profile: Profile, has_key: HasKey):
    """Says whether there is a key, but never what it is."""
    return {"facts": len(profile), "has_key": has_key}


@app.get("/profile", response_model=list[Fact])
def show_profile(profile: Profile):
    return profile


def without_fact(profile, fact_id):
    others = [fact for fact in profile if fact.fact_id != fact_id]
    if len(others) == len(profile):
        raise HTTPException(404, "Fact not found")
    return others


@app.post("/profile", status_code=201, response_model=Fact)
def add_fact(new: NewFact, profile: Profile, path: ProfilePath):
    fact = Fact(fact_id=make_fact_id(new.name, profile), **new.model_dump())
    save_profile([*profile, fact], path)
    return fact


@app.put("/profile/{fact_id}", response_model=Fact)
def edit_fact(fact_id: str, new: NewFact, profile: Profile, path: ProfilePath):
    without_fact(profile, fact_id)
    fact = Fact(fact_id=fact_id, **new.model_dump())
    save_profile([fact if f.fact_id == fact_id else f for f in profile], path)
    return fact


@app.delete("/profile/{fact_id}", status_code=204)
def delete_fact(fact_id: str, profile: Profile, path: ProfilePath):
    save_profile(without_fact(profile, fact_id), path)


# --- Filling the profile from a resume. Neither endpoint saves anything. ---

@app.post("/resume/text", response_model=ResumeText)
def read_resume_file(data: Annotated[bytes, Body(media_type="application/octet-stream")]):
    """Read the file on this computer. Gemini is not used."""
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(413, "This file is over 5 MB. Paste the text instead.")
    try:
        return {"text": read_resume(data)[:30_000]}
    except ValueError as error:
        raise HTTPException(400, str(error))


@app.post("/resume/facts", response_model=ResumeFacts)
def suggest_facts(resume: ResumeText, client: Client):
    """Ask Gemini for draft facts. The person picks which ones to save."""
    if client is None:
        raise HTTPException(503, NO_KEY)
    try:
        return find_facts(client, resume.text)
    except ValueError:
        raise HTTPException(502, "Gemini sent an answer the app could not read. Try again.")
    except Exception as error:
        logging.getLogger("uvicorn.error").warning("Resume import: %s", type(error).__name__)
        raise HTTPException(502, explain_error(error))


app.mount("/", StaticFiles(directory=STATIC, html=True), name="page")
