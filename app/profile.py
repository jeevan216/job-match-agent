"""Loads, checks and saves profile.json, the only source of facts about the student."""
import json
import os
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator

PROFILE_PATH = Path(__file__).resolve().parent.parent / "profile.json"


# Facts are sent to Gemini, so contact details must stay out of them.
CONTACT = re.compile(r"[\w.+-]+@[\w-]+\.\w+|(?<!\d)(\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")


class NewFact(BaseModel):
    """A fact as typed on the Profile page, before it has a fact_id."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    type: Literal["skill", "project", "education", "certificate"]
    name: str = Field(min_length=1)
    details: str = ""
    skills: list[str] = []
    link: str = ""

    @model_validator(mode="after")
    def no_contact_details(self):
        if CONTACT.search(" ".join([self.name, self.details, *self.skills])):
            raise ValueError("Leave out email addresses and phone numbers")
        return self


class Fact(NewFact):
    fact_id: str = Field(min_length=1)


class Profile(RootModel[list[Fact]]):
    @model_validator(mode="after")
    def no_duplicate_ids(self):
        ids = [fact.fact_id for fact in self.root]
        repeated = sorted({i for i in ids if ids.count(i) > 1})
        if repeated:
            raise ValueError(f"Duplicate fact_id: {', '.join(repeated)}")
        return self


def load_profile(path=PROFILE_PATH):
    """Return the list of facts, or raise an error if the file is not valid."""
    return Profile.model_validate_json(Path(path).read_text(encoding="utf-8")).root


def save_profile(facts, path=PROFILE_PATH):
    """Check the facts, then replace the file in one move so it is never half written."""
    checked = Profile([fact.model_dump() for fact in facts])
    text = json.dumps(checked.model_dump(), indent=2, ensure_ascii=False)
    temporary = Path(path).with_suffix(".tmp")
    temporary.write_text(text + "\n", encoding="utf-8")
    os.replace(temporary, path)


def make_fact_id(name, facts):
    """Turn "Library API" into library_api, or library_api_2 if that is taken."""
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "fact"
    taken = {fact.fact_id for fact in facts}
    fact_id, number = base, 2
    while fact_id in taken:
        fact_id, number = f"{base}_{number}", number + 1
    return fact_id
