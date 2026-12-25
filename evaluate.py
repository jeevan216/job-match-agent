"""Compare the agent's verdicts with my own on 20 real postings.

    python evaluate.py tuning --label before    postings 01 to 10
    python evaluate.py tuning --label after     the same ten, after a fix
    python evaluate.py final                    postings 11 to 20, once

If the free limit is reached, run the same command again to continue.
"""
import argparse
import csv
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

from app.agent import MODEL
from app.db import connect
from app.gemini import make_client
from app.jobs import create_job
from app.profile import load_profile
from app.service import BAD_KEY, LIMIT_REACHED, NO_KEY, assess_job

ROOT = Path(__file__).parent
SETS = {"tuning": range(1, 11), "final": range(11, 21)}
VERDICTS = ["apply", "skip", "check_first"]
PAUSE_SECONDS = 20

RUNS_TABLE = """
CREATE TABLE IF NOT EXISTS runs (
    label TEXT NOT NULL,
    file TEXT NOT NULL,
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    seconds REAL NOT NULL,
    day TEXT NOT NULL,
    model TEXT NOT NULL,
    PRIMARY KEY (label, file)
)"""


# --- Reading my answers ---

def file_names(set_name):
    return [f"{number:02}.txt" for number in SETS[set_name]]


def read_my_verdicts(path):
    """Return {file: {"verdict": ..., "reason": ...}} or raise a clear error."""
    with open(path, encoding="utf-8-sig", newline="") as source:
        rows = {row["file"].strip(): row for row in csv.DictReader(source)}
    for name, row in rows.items():
        row["verdict"] = row["verdict"].strip()
        if row["verdict"] not in VERDICTS:
            raise ValueError(f"{name}: verdict must be one of {', '.join(VERDICTS)}")
    return rows


def check_files(root, names, mine):
    missing = [n for n in names if not (root / "postings" / n).exists()]
    if missing:
        raise ValueError(f"Missing from postings/: {', '.join(missing)}")
    unjudged = [n for n in names if n not in mine]
    if unjudged:
        raise ValueError(f"No verdict in my_verdicts.csv for: {', '.join(unjudged)}")


# --- Running the agent ---

def finished_files(conn, label):
    """Files that need no new run. Failed runs are tried again."""
    rows = conn.execute(
        "SELECT file FROM runs JOIN jobs ON jobs.id = runs.job_id"
        " WHERE label = ? AND status != 'failed'", (label,))
    return {row["file"] for row in rows}


def run_one(conn, label, name, posting, profile, client):
    job_id = create_job(conn, "Not given", "Not given", posting)
    start = time.monotonic()
    result = assess_job(job_id, conn, profile, client)
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO runs VALUES (?, ?, ?, ?, ?, ?)",
            (label, name, job_id, time.monotonic() - start, date.today().isoformat(), MODEL))
    return result


def run_set(conn, label, names, root, profile, client, pause=PAUSE_SECONDS):
    """Run what is left. Returns False if it had to stop early."""
    done = finished_files(conn, label)
    todo = [name for name in names if name not in done]
    for position, name in enumerate(todo):
        if position:
            time.sleep(pause)
        posting = (root / "postings" / name).read_text(encoding="utf-8-sig")
        result = run_one(conn, label, name, posting, profile, client)
        print(f"{name}: {result['status']}")
        if result["message"] in (LIMIT_REACHED, NO_KEY, BAD_KEY):
            print(f"Stopped. {result['message']}")
            return False
    return True


# --- Reporting ---

def load_runs(conn, label):
    return [dict(row) for row in conn.execute(
        "SELECT runs.*, status, verdict, message,"
        " (SELECT COUNT(*) FROM agent_log WHERE agent_log.job_id = jobs.id) AS tool_calls"
        " FROM runs JOIN jobs ON jobs.id = runs.job_id WHERE label = ? ORDER BY file",
        (label,))]


def agent_verdict(run):
    return run["verdict"] if run["status"] == "finished" else "no verdict"


def summarise(runs, mine):
    """The numbers for one label. A run without a verdict counts as wrong."""
    pairs = [(mine[run["file"]]["verdict"], agent_verdict(run)) for run in runs]
    return {
        "total": len(runs),
        "matches": sum(my == agent for my, agent in pairs),
        "always_apply": sum(my == "apply" for my, _ in pairs),
        "failed": sum(run["status"] == "failed" for run in runs),
        "stopped": sum(run["status"] == "needs_person" for run in runs),
        "tool_calls": sum(run["tool_calls"] for run in runs) / len(runs),
        "seconds": sum(run["seconds"] for run in runs) / len(runs),
        "table": Counter(pairs),
    }


def report(label, runs, mine):
    """One section of results.md. It never includes reasons, which may name a company."""
    s = summarise(runs, mine)
    expected = len(SETS["final" if label == "final" else "tuning"])
    days = " to ".join(sorted({runs[0]["day"], runs[-1]["day"]}))
    lines = [
        f"## {label}", "",
        f"Run on {days} with {', '.join(sorted({r['model'] for r in runs}))}.", "",
    ]
    if s["total"] < expected:
        lines += [f"**Not complete: {s['total']} of {expected} postings run so far.**", ""]
    lines += [
        f"- Verdicts that match mine: {s['matches']} of {s['total']}",
        f"- A rule that always says apply: {s['always_apply']} of {s['total']}",
        f"- Failed runs: {s['failed']}",
        f"- Stopped before finishing: {s['stopped']}",
        f"- Average tool calls: {s['tool_calls']:.1f}",
        f"- Average time: {s['seconds']:.0f} seconds", "",
        "| Mine | Agent: apply | Agent: skip | Agent: check_first | No verdict |",
        "|---|---|---|---|---|",
    ]
    for my in VERDICTS:
        counts = [str(s["table"][my, agent]) for agent in [*VERDICTS, "no verdict"]]
        lines.append(f"| {my} | {' | '.join(counts)} |")
    wrong = [f"- {r['file']}: mine {mine[r['file']]['verdict']}, agent {agent_verdict(r)}"
             for r in runs if agent_verdict(r) != mine[r["file"]]["verdict"]]
    return "\n".join([*lines, "", "Disagreements:", "", *(wrong or ["- None"]), ""])


def disagreements(label, runs, mine):
    """The full reasons, for reading on this computer only."""
    lines = [f"## {label}", ""]
    for run in runs:
        my = mine[run["file"]]
        if agent_verdict(run) != my["verdict"]:
            lines += [f"### {run['file']}", "",
                      f"- Mine: {my['verdict']}. {my['reason']}",
                      f"- Agent: {agent_verdict(run)}. {run['message']}", ""]
    return "\n".join(lines if len(lines) > 2 else [*lines, "None", ""])


def write_reports(conn, mine, root):
    labels = [row["label"] for row in conn.execute(
        "SELECT label FROM runs GROUP BY label ORDER BY label = 'final', MIN(job_id)")]
    results = ["# Results", ""]
    reasons = ["# Disagreements (private, not in Git)", ""]
    for label in labels:
        runs = load_runs(conn, label)
        results.append(report(label, runs, mine))
        reasons.append(disagreements(label, runs, mine))
    (root / "results.md").write_text("\n".join(results), encoding="utf-8")
    (root / "eval_disagreements.md").write_text("\n".join(reasons), encoding="utf-8")


def parse_args():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("set", choices=SETS)
    parser.add_argument("--label", help="a name for this tuning run, such as before or after")
    args = parser.parse_args()
    if args.set == "final":
        if args.label:
            parser.error("the final test has no label, because it is run once")
        args.label = "final"
    elif not args.label or args.label == "final":
        parser.error("give the tuning run a label, such as --label before")
    return args


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = parse_args()
    names = file_names(args.set)
    try:
        mine = read_my_verdicts(ROOT / "my_verdicts.csv")
        check_files(ROOT, names, mine)
    except FileNotFoundError:
        sys.exit("Make my_verdicts.csv first, with the columns file, verdict and reason.")
    except ValueError as error:
        sys.exit(str(error))
    profile = load_profile()
    if not profile:
        sys.exit("profile.json is empty. Add your facts first.")
    conn = connect(ROOT / "evaluation.db")
    conn.execute(RUNS_TABLE)
    complete = run_set(conn, args.label, names, ROOT, profile, make_client())
    runs = load_runs(conn, args.label)
    write_reports(conn, mine, ROOT)
    print("\n" + disagreements(args.label, runs, mine))
    print(report(args.label, runs, mine))
    print("Saved results.md and eval_disagreements.md.")
    if not complete:
        sys.exit("Not finished. Run the same command again later to continue.")


if __name__ == "__main__":
    main()
