"""Finds risky sentences in a posting with plain patterns. No AI."""
import re

# A new sentence starts after . ! ? (but not after "Rs.") or on a new line.
# A line that starts with a small letter carries on the sentence above it.
SENTENCE_BREAK = re.compile(r"(?<=[.!?])(?<!\brs\.)\s+|\n\s*(?=[^a-z\s])", re.IGNORECASE)
LINE_WRAP = re.compile(r"\n[ \t]*(?=[a-z])")
CLAUSE_BREAK = re.compile(r"[,;:]|\bbut\b|\bhowever\b", re.IGNORECASE)

NOT_BEFORE = re.compile(
    r"\b(no|not|never|without|zero|beware|cannot)\b|n['’]t\b", re.IGNORECASE
)
NOT_AFTER = re.compile(
    r"^\W*(is|are|will be)?\s*(not|never)\s+(be\s+)?(required|needed|charged|asked|collected)",
    re.IGNORECASE,
)

THING = r"(registration|training|laptop|security|joining|onboarding|application|processing)"
SECRET = (
    r"(bank\s+(account\s+)?(details?|number|information)|account\s+number|ifsc"
    r"|aa?dh?aa?r|otp(?![- ]?(based|login|service|verification|auth|flow|api|system|messages?)))"
)

# These are fine when the clause says "no" or "never" first.
RISKY = [
    rf"\b{THING}\s+(\w+\s+)?(fees?|deposit|charges)\b",
    r"\b(registration|training|laptop|security)\s+(kit\s+)?(payment|amount)\b",
    rf"\b(must|should|have to|need to|required to|please|kindly|you)\s+(\w+\s+)?"
    rf"(pay|deposit|transfer)\b.{{0,60}}\b{THING}\b",
    rf"^\W*(pay|deposit|transfer)\b.{{0,60}}\b{THING}\b",
    r"\brefundable\s+(\w+\s+)?(fee|deposit|amount|payment)\b",
    rf"\b(share|send|provide|submit|give|enter|email|whatsapp|need|require)\b"
    rf".{{0,60}}\b{SECRET}\b",
    rf"\b{SECRET}\b.{{0,30}}\b(required|needed|mandatory)\b",
]

# Here "no" and "without" are the warning sign, so only "not" or "never" clears them.
NO_INTERVIEW = re.compile(
    r"\bwithout\s+(any\s+|an\s+)?interviews?\b"
    r"|\bno\s+interviews?(\s+(is\s+|are\s+)?(needed|required|necessary|process|rounds?)|\s*[-!.,]|\s*$)"
    r"|\binterviews?\s+(is\s+|are\s+)?not\s+(needed|required|necessary)\b",
    re.IGNORECASE,
)
# "You cannot join without paying the training fee" is a demand, not a denial.
MUST_PAY = re.compile(
    rf"\b(without|unless|until)\b.{{0,20}}\b(pay|paying|paid|deposit)\b.{{0,60}}\b{THING}\b",
    re.IGNORECASE,
)
RISKY = [re.compile(pattern, re.IGNORECASE) for pattern in RISKY]


def split_sentences(text):
    text = LINE_WRAP.sub(" ", text.replace("\r\n", "\n"))
    return [" ".join(s.split()) for s in SENTENCE_BREAK.split(text) if s and s.strip()]


def promises_no_interview(sentence):
    match = NO_INTERVIEW.search(sentence)
    return bool(match) and not re.search(
        r"\b(not|never|cannot)\b", sentence[: match.start()], re.IGNORECASE
    )


def clause_is_risky(clause):
    for pattern in RISKY:
        for match in pattern.finditer(clause):
            denied = NOT_BEFORE.search(clause[: match.start()]) or NOT_AFTER.search(
                clause[match.end():]
            )
            if not denied:
                return True
    return False


def is_risky(sentence):
    if promises_no_interview(sentence) or MUST_PAY.search(sentence):
        return True
    return any(clause_is_risky(clause) for clause in CLAUSE_BREAK.split(sentence))


def find_scam_signs(posting_text):
    """Return the exact sentences that look risky, without repeats."""
    return list(dict.fromkeys(s for s in split_sentences(posting_text) if is_risky(s)))
