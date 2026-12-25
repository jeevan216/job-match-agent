"""Loads and checks profile.json, the only source of facts about the student."""
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator

PROFILE_PATH = Path(__file__).resolve().parent.parent / "profile.json"


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact_id: str = Field(min_length=1)
    type: Literal["skill", "project", "education", "certificate"]
    name: str = Field(min_length=1)
    details: str = ""
    skills: list[str] = []
    link: str = ""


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
