"""The six tools the agent can use. None of them can apply or send anything."""
import json
import re

from app.scoring import POINTS, WEIGHT, score_match

MAX_NOTE_WORDS = 180
DETAIL_LENGTH = 200

# Words in the same group mean the same skill.
SYNONYMS = [
    {"postgres", "postgresql"},
    {"javascript", "js"},
    {"typescript", "ts"},
    {"node", "node.js", "nodejs"},
    {"react", "react.js", "reactjs"},
    {"machine learning", "ml"},
    {"artificial intelligence", "ai"},
    {"natural language processing", "nlp"},
    {"large language model", "large language models", "llm", "llms"},
    {"rest", "rest api", "rest apis", "restful api", "restful apis"},
    {"c++", "cpp"},
    {"c#", "csharp"},
    {"golang", "go"},
    {"kubernetes", "k8s"},
    {"amazon web services", "aws"},
    {"google cloud", "google cloud platform", "gcp"},
    {"scikit-learn", "sklearn"},
]
# These are also ordinary words or letters, so they must not match in prose.
AMBIGUOUS = {"go", "rest", "c", "r", "react", "node"}


def tidy(text):
    """Small letters and single spaces, so text is easy to compare."""
    return " ".join(text.lower().split())


def contains(text, term):
    """True if term is in text as a whole word, so Java is not found in JavaScript."""
    return re.search(rf"(?<![\w+#]){re.escape(term)}(?![\w+#])", text) is not None


def same_skill(term):
    return next((group for group in SYNONYMS if term in group), {term})


def fact_matches(fact, wanted):
    label = tidy(" | ".join([fact.name, *fact.skills]))
    details = tidy(fact.details)
    for term in same_skill(wanted):
        if contains(label, term):
            return True
        if term not in AMBIGUOUS and contains(details, term):
            return True
    # "Python programming" should also find a fact whose skill is "Python".
    skills = [tidy(skill) for skill in fact.skills if skill.strip()]
    return any(contains(wanted, term) for skill in skills for term in same_skill(skill))


class JobTools:
    def __init__(self, conn, job_id, profile):
        self.conn = conn
        self.job_id = job_id
        self.facts = {fact.fact_id: fact for fact in profile}

    def _job(self):
        return self.conn.execute(
            "SELECT * FROM jobs WHERE id = ?", (self.job_id,)
        ).fetchone()

    def search_profile(self, skill):
        wanted = tidy(skill)
        if not wanted:
            return []
        return [
            {"fact_id": f.fact_id, "name": f.name, "detail": f.details[:DETAIL_LENGTH]}
            for f in self.facts.values()
            if fact_matches(f, wanted)
        ]

    def get_project(self, fact_id):
        if fact_id not in self.facts:
            raise ValueError(f"No fact with fact_id {fact_id!r}")
        return self.facts[fact_id].model_dump()

    def find_past_applications(self, company):
        rows = self.conn.execute(
            "SELECT id, company, role, created_at FROM jobs"
            " WHERE status = 'applied' AND id != ?",
            (self.job_id,),
        )
        return [dict(row) for row in rows if tidy(row["company"]) == tidy(company)]

    def ask_person(self, question):
        if not question.strip():
            raise ValueError("The question is empty")
        with self.conn:
            self.conn.execute(
                "INSERT INTO questions (job_id, question) VALUES (?, ?)",
                (self.job_id, question.strip()),
            )
        return "saved"

    def save_assessment(self, requirements, blockers):
        job = self._job()
        requirements = [clean_requirement(r) for r in requirements]
        for quote in blockers:
            check_quote(quote, job["posting_text"])
        result = score_match(
            requirements, blockers, json.loads(job["scam_signs"]), self.facts
        )
        with self.conn:  # one transaction: everything is saved, or nothing is
            self._replace_requirements(requirements)
            self.conn.execute(
                "UPDATE jobs SET score = ?, verdict = ?, blockers = ? WHERE id = ?",
                (result["score"], result["verdict"], json.dumps(blockers), self.job_id),
            )
            if result["verdict"] != "apply":
                self._delete_waiting_note()
        return result

    def _replace_requirements(self, requirements):
        self.conn.execute("DELETE FROM requirements WHERE job_id = ?", (self.job_id,))
        self.conn.executemany(
            "INSERT INTO requirements (job_id, name, importance, status, fact_id)"
            " VALUES (?, ?, ?, ?, ?)",
            [(self.job_id, r["name"], r["importance"], r["status"], r["fact_id"])
             for r in requirements],
        )

    def _delete_waiting_note(self):
        self.conn.execute(
            "DELETE FROM cover_notes WHERE job_id = ? AND status = 'waiting'",
            (self.job_id,),
        )

    def save_cover_note(self, text, fact_ids):
        if self._job()["verdict"] != "apply":
            raise ValueError("A cover note is only allowed when the verdict is apply")
        unknown = [i for i in fact_ids if i not in self.facts]
        if unknown:
            raise ValueError(f"Unknown fact_ids: {unknown}")
        words = len(text.split())
        if not 1 <= words <= MAX_NOTE_WORDS:
            raise ValueError(f"The note has {words} words; use 1 to {MAX_NOTE_WORDS}")
        with self.conn:
            self._delete_waiting_note()
            self.conn.execute(
                "INSERT INTO cover_notes (job_id, text, fact_ids, status)"
                " VALUES (?, ?, ?, 'waiting')",
                (self.job_id, text, json.dumps(fact_ids)),
            )
        return "saved, waiting for approval"


def clean_requirement(requirement):
    """Check the model's values and keep only the fields we store."""
    name = str(requirement.get("name") or "").strip()
    importance = requirement.get("importance")
    status = requirement.get("status")
    if not name:
        raise ValueError("Every requirement needs a name")
    if importance not in WEIGHT:
        raise ValueError(f"importance must be must or nice for {name}")
    if status not in POINTS:
        raise ValueError(f"status must be met, partial or missing for {name}")
    fact_id = None if status == "missing" else requirement.get("fact_id")
    return {"name": name, "importance": importance, "status": status, "fact_id": fact_id}


def check_quote(quote, posting_text):
    """Line breaks may differ, but the words must match exactly."""
    words = " ".join(quote.split())
    if not words or words not in " ".join(posting_text.split()):
        raise ValueError(f"This blocker is not in the posting: {quote!r}")


def _tool(name, description, properties, required):
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required},
    }


_TEXT = {"type": "string"}
_TEXT_LIST = {"type": "array", "items": _TEXT}
_REQUIREMENT = {
    "type": "object",
    "properties": {
        "name": _TEXT,
        "importance": {"type": "string", "enum": ["must", "nice"]},
        "status": {"type": "string", "enum": ["met", "partial", "missing"]},
        "fact_id": {
            "type": "string",
            "description": "The fact that proves it. Leave out when status is missing.",
        },
    },
    "required": ["name", "importance", "status"],
}

TOOL_SPECS = [
    _tool("search_profile",
          "Search the student's profile for one skill. An empty list means no proof.",
          {"skill": _TEXT}, ["skill"]),
    _tool("get_project", "Get the full details of one fact from the profile.",
          {"fact_id": _TEXT}, ["fact_id"]),
    _tool("find_past_applications",
          "List jobs at this company that the student already applied for.",
          {"company": _TEXT}, ["company"]),
    _tool("ask_person",
          "Save a question for the student when the posting leaves out something"
          " important. The answer does not come back during this run.",
          {"question": _TEXT}, ["question"]),
    _tool("save_assessment",
          "Save the judged requirements and blockers. Returns the score and verdict.",
          {
              "requirements": {"type": "array", "items": _REQUIREMENT},
              "blockers": {**_TEXT_LIST, "description": "Exact quotes from the posting."},
          },
          ["requirements", "blockers"]),
    _tool("save_cover_note",
          "Save a draft cover note for the student to review. Only for an apply verdict.",
          {"text": _TEXT, "fact_ids": _TEXT_LIST}, ["text", "fact_ids"]),
]
