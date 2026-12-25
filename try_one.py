"""Run one posting with the real Gemini API: python try_one.py postings/01.txt"""
import sys
from pathlib import Path

from app.db import connect
from app.gemini import make_client
from app.jobs import create_job
from app.profile import load_profile
from app.service import assess_job


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        sys.exit("Use: python try_one.py postings/01.txt")
    profile = load_profile()
    if not profile:
        sys.exit("profile.json is empty. Add your facts first.")
    conn = connect(":memory:")
    posting = Path(sys.argv[1]).read_text(encoding="utf-8-sig")
    job_id = create_job(conn, "Not given", "Not given", posting)
    result = assess_job(job_id, conn, profile, make_client())
    for row in conn.execute("SELECT * FROM agent_log ORDER BY id"):
        print(f"{row['step']}. {row['tool_name']} {row['arguments']}\n   -> {row['result']}")
    job = conn.execute("SELECT score, verdict FROM jobs").fetchone()
    print(f"\n{result['status']}: verdict {job['verdict']}, score {job['score']}")
    print(result["message"])


if __name__ == "__main__":
    main()
