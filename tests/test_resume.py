import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.main import app, get_client
from app.resume import find_facts, read_resume
from tests.fake_gemini import FakeGemini, GeminiError

RESUME = """Asha Example
asha@example.com | +91 98765 43210 | linkedin.com/in/asha
B.Tech in Computer Science, CGPA: 8.7/10
Library API
• Built a tested API for
lending books, 30% faster.
Languages: Python, C, SQL"""


def fact(**changes):
    return {"type": "project", "name": "Library API", "skills": ["Python"], "link": "",
            "lines": ["Built a tested API for lending books, 30% faster."], **changes}


def gemini(*facts):
    return FakeGemini(json.dumps({"facts": facts}))


def word_file(*paragraphs):
    space = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as package:
        package.writestr("word/document.xml",
                         f'<w:document xmlns:w="{space}"><w:body>{body}</w:body></w:document>')
    return data.getvalue()


def test_contact_details_and_marks_are_removed():
    text = read_resume(RESUME.encode())
    for private in ["asha@", "98765", "linkedin", "8.7", "CGPA"]:
        assert private not in text
    assert "B.Tech in Computer Science" in text
    assert "30% faster" in text


def test_word_file():
    assert read_resume(word_file("Library API", "Python")) == "Library API\nPython"


@pytest.mark.parametrize("data", [b"%PDF-broken", b"PK broken", b"\xff\xfe\x00", b"  "])
def test_unreadable_file_gives_a_clear_error(data):
    with pytest.raises(ValueError, match="text"):
        read_resume(data)


def test_facts_in_the_resume_are_kept():
    found = find_facts(gemini(fact()), RESUME)
    assert found["left_out"] == []
    assert found["facts"][0].details == "Built a tested API for lending books, 30% faster."


def test_made_up_parts_are_left_out():
    client = gemini(fact(skills=["Python", "Rust", "R", "C"], link="https://made.up",
                         lines=["Used by 5,000 people."]), fact(name="Moon Rover"))
    found = find_facts(client, RESUME)
    assert len(found["facts"]) == 1
    kept = found["facts"][0]
    assert (kept.skills, kept.details, kept.link) == (["Python", "C"], "", "")
    assert found["left_out"] == ["Used by 5,000 people.", "Rust", "R", "Moon Rover"]


@pytest.fixture
def api():
    yield TestClient(app)
    app.dependency_overrides.clear()


def suggest(api, client):
    app.dependency_overrides[get_client] = lambda: client
    return api.post("/resume/facts", json={"text": RESUME})


def test_file_endpoint(api):
    headers = {"Content-Type": "application/octet-stream"}
    reply = api.post("/resume/text", content=word_file("Library API"), headers=headers)
    assert reply.json() == {"text": "Library API"}
    assert api.post("/resume/text", content=b"%PDF-x", headers=headers).status_code == 400
    assert api.post("/resume/text", content=b"x" * 5_000_001, headers=headers).status_code == 413


def test_suggest_endpoint(api):
    assert suggest(api, gemini(fact())).json()["facts"][0]["name"] == "Library API"
    assert suggest(api, None).status_code == 503
    limit = suggest(api, FakeGemini(GeminiError(429)))
    assert (limit.status_code, "limit" in limit.json()["detail"]) == (502, True)
    assert suggest(api, FakeGemini("not json")).status_code == 502
