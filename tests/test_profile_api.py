import json

import pytest
from fastapi.testclient import TestClient

from app.main import app, get_profile_path, has_gemini_key

FACT = {"type": "project", "name": "Library API", "details": "Lends books.",
        "skills": ["Python"], "link": ""}


@pytest.fixture
def path(tmp_path):
    file = tmp_path / "profile.json"
    file.write_text("[]", encoding="utf-8")
    return file


@pytest.fixture
def api(path):
    app.dependency_overrides[get_profile_path] = lambda: path
    app.dependency_overrides[has_gemini_key] = lambda: False
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_add_edit_and_delete(api, path):
    assert api.post("/profile", json=FACT).json()["fact_id"] == "library_api"
    assert api.post("/profile", json=FACT).json()["fact_id"] == "library_api_2"
    edited = api.put("/profile/library_api", json={**FACT, "name": "Book API"})
    assert edited.json()["fact_id"] == "library_api"
    assert [fact["name"] for fact in api.get("/profile").json()] == ["Book API", "Library API"]
    assert api.delete("/profile/library_api").status_code == 204
    assert [f["fact_id"] for f in json.loads(path.read_text("utf-8"))] == ["library_api_2"]


@pytest.mark.parametrize("change", [
    {"name": " "}, {"type": "hobby"}, {"details": "Mail me at someone@example.com"},
    {"details": "Call +91 98765 43210"}])
def test_bad_facts_are_refused(api, change):
    assert api.post("/profile", json={**FACT, **change}).status_code == 422
    assert api.get("/profile").json() == []


def test_unknown_fact_is_404(api):
    assert api.put("/profile/nope", json=FACT).status_code == 404
    assert api.delete("/profile/nope").status_code == 404


def test_setup_says_what_is_missing(api):
    assert api.get("/setup").json() == {"facts": 0, "has_key": False}


def test_broken_file_gives_a_clear_error(api, path):
    path.write_text("not json", encoding="utf-8")
    reply = api.get("/profile")
    assert reply.status_code == 500
    assert "profile.json" in reply.json()["detail"]


def test_other_host_names_are_refused(api):
    assert api.get("/profile", headers={"host": "evil.example"}).status_code == 400
