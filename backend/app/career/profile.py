"""Career profile: the single source of truth for every CV and application answer.

The profile is personal data. It lives under ``<data_dir>/career/profile.json`` (``data/`` is
git-ignored and backed up encrypted), never in the repository.

Every fact a CV can show (a bullet, a publication, a certification, a summary) has an ``id``,
the document it came from (``source``) and a ``status``:

- ``from_cv``: copied from a CV the user wrote, so it is the user's own claim;
- ``confirmed``: the user confirmed it in Aya;
- ``suggested``: proposed by Aya (from memory, a repository, a paper) and not yet confirmed.

Only ``from_cv`` and ``confirmed`` facts may appear in a generated CV or answer. A suggested fact
becomes usable only after the user confirms it; Aya never promotes one by itself.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Status = Literal["from_cv", "confirmed", "suggested"]
USABLE = {"from_cv", "confirmed"}
ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class Fact(BaseModel):
    id: str
    text: str
    skills: list[str] = Field(default_factory=list)
    # Phrases of ``text`` the printed CV shows in bold (key results). Text stays plain everywhere else.
    emphasis: list[str] = Field(default_factory=list)
    source: str = ""
    status: Status = "from_cv"

    @property
    def usable(self) -> bool:
        return self.status in USABLE


class Link(BaseModel):
    label: str
    url: str


class Contact(BaseModel):
    email: str = ""
    phone: str = ""
    location: str = ""                 # as printed on the CV (may hold several addresses)
    city: str = ""                     # current city and country, for application forms
    country: str = ""
    links: list[Link] = Field(default_factory=list)


class Identity(BaseModel):
    name: str
    headline: str = ""
    # Name parts for forms with separate fields (the order of ``name`` is not parsed: Vietnamese and
    # Korean names put the family name first). "Given name" fields get middle + first.
    first_name: str = ""
    middle_name: str = ""
    last_name: str = ""
    native_name: str = ""          # the name in its own script, for Vietnamese forms ("Họ và tên")
    nationality: str = ""


class Education(BaseModel):
    id: str
    school: str
    degree: str = ""
    start: str = ""
    end: str = ""
    # Expected graduation ("Aug 2028") while end is "Present": forms without a Present option ask for it.
    expected_end: str = ""
    notes: list[Fact] = Field(default_factory=list)
    source: str = ""
    status: Status = "from_cv"


class Project(BaseModel):
    """A named project inside a job (or standalone, under ``Profile.projects``)."""
    id: str
    name: str
    summary: str = ""
    role: str = ""
    start: str = ""
    end: str = ""
    url: str = ""
    bullets: list[Fact] = Field(default_factory=list)
    status: Status = "from_cv"


class Experience(BaseModel):
    id: str
    org: str
    kind: Literal["work", "research"] = "work"
    role: str = ""
    start: str = ""
    end: str = ""
    summary: str = ""
    bullets: list[Fact] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    source: str = ""
    status: Status = "from_cv"


class Publication(BaseModel):
    id: str
    title: str
    venue: str = ""
    date: str = ""
    role: str = ""
    summary: str = ""
    source: str = ""
    status: Status = "from_cv"


class SkillGroup(BaseModel):
    group: str
    items: list[str]


class Question(BaseModel):
    """Something Aya noticed and the user should settle (two CVs disagree, a field is missing)."""
    id: str
    text: str
    options: list[str] = Field(default_factory=list)


class Language(BaseModel):
    name: str
    level: Literal["", "A1", "A2", "B1", "B2", "C1", "C2", "native"] = ""
    evidence: str = ""
    source: str = ""
    status: Status = "from_cv"


class SelfId(BaseModel):
    gender: str = ""
    ethnicity: str = ""
    disability: str = ""
    veteran: str = ""


class Profile(BaseModel):
    version: int = 1
    identity: Identity
    contact: Contact = Field(default_factory=Contact)
    summaries: list[Fact] = Field(default_factory=list)
    publications: list[Publication] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    experience: list[Experience] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    certifications: list[Fact] = Field(default_factory=list)
    skills: list[SkillGroup] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)
    self_id: SelfId = Field(default_factory=SelfId)
    study_mode: str = ""
    work_authorization: list[Fact] = Field(default_factory=list)
    preferences: dict[str, str] = Field(default_factory=dict)
    questions: list[Question] = Field(default_factory=list)
    section_order: list[str] = Field(default_factory=lambda: [
        "summary", "education", "skills", "experience", "research", "projects", "publications", "certifications"])

    @model_validator(mode="after")
    def _unique_ids(self):
        seen = set()
        for item_id in all_ids(self):
            if not ID.match(item_id):
                raise ValueError(f"invalid id {item_id!r}: lowercase letters, digits, '-' and '_'")
            if item_id in seen:
                raise ValueError(f"duplicate id {item_id!r}")
            seen.add(item_id)
        return self

    def facts(self, *, usable_only: bool = True) -> dict[str, Fact]:
        """Every bullet-like fact by id (summaries, notes, job and project bullets, certifications)."""
        found: dict[str, Fact] = {}
        groups = [self.summaries, self.certifications, self.work_authorization]
        groups += [e.notes for e in self.education]
        for job in self.experience:
            groups.append(job.bullets)
            groups += [p.bullets for p in job.projects]
        groups += [p.bullets for p in self.projects]
        for group in groups:
            for fact in group:
                if fact.usable or not usable_only:
                    found[fact.id] = fact
        return found

    def skill_names(self) -> set[str]:
        return {item.casefold() for group in self.skills for item in group.items}


def all_ids(profile: Profile) -> list[str]:
    ids = [f.id for f in profile.summaries + profile.certifications + profile.work_authorization]
    ids += [p.id for p in profile.publications]
    for school in profile.education:
        ids.append(school.id)
        ids += [n.id for n in school.notes]
    for job in profile.experience:
        ids.append(job.id)
        ids += [b.id for b in job.bullets]
        for project in job.projects:
            ids.append(project.id)
            ids += [b.id for b in project.bullets]
    for project in profile.projects:
        ids.append(project.id)
        ids += [b.id for b in project.bullets]
    ids += [q.id for q in profile.questions]
    return ids


def profile_path(data_dir: Path) -> Path:
    return Path(data_dir) / "career" / "profile.json"


def load_profile(data_dir: Path) -> Profile | None:
    path = profile_path(data_dir)
    if not path.is_file():
        return None
    return Profile.model_validate_json(path.read_text(encoding="utf-8"))


def save_profile(data_dir: Path, profile: Profile) -> Path:
    """Write atomically, owner-readable only; bump nothing (callers decide on version changes)."""
    path = profile_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".profile-", suffix=".json")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(profile.model_dump(), stream, ensure_ascii=False, indent=2)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return path
