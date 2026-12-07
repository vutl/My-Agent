"""Render a CV from the career profile and a plan, with Typst, and check the PDF.

The plan says what to show and in which order; every word printed comes either from the profile
(names, organisations, roles, dates, original bullets) or from a plan text that the tailoring
validator already tied to profile facts. The renderer never invents content.

Layout follows the user's own resume: centred name and headline, a contact line, section titles
in bold capitals over a rule, bold organisation with right-aligned dates, italic role, bullets.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

import pymupdf
from pydantic import BaseModel, Field

from app.agents.research_report_math import typst_string as s
from app.career.profile import Fact, Profile

SECTION_TITLES = {
    "summary": "Interest & Objective", "publications": "Publications", "education": "Education",
    "experience": "Work Experience", "projects": "Projects", "certifications": "Certifications",
    "skills": "Skills",
}
FONT = ("Times New Roman", "Libertinus Serif")


class Bullet(BaseModel):
    """A printed bullet: the text and the profile facts it rests on."""
    text: str
    fact_ids: list[str] = Field(default_factory=list)


class ProjectPlan(BaseModel):
    id: str
    bullets: list[Bullet] | None = None          # None: the profile's bullets as written


class JobPlan(BaseModel):
    id: str
    bullets: list[Bullet] | None = None
    projects: list[ProjectPlan] | None = None    # None: every usable project, as written


class CVPlan(BaseModel):
    """What one CV shows. ``None`` everywhere means 'the master CV': everything usable, in order."""
    headline: str | None = None
    summary: Bullet | None = None
    section_order: list[str] | None = None
    publications: list[str] | None = None
    education: list[str] | None = None
    experience: list[JobPlan] | None = None
    projects: list[ProjectPlan] | None = None
    certifications: list[str] | None = None
    skills: dict[str, list[str]] | None = None    # group -> items, in print order


@dataclass
class Rendered:
    pdf: Path
    source: Path
    pages: int
    text: str
    sha256: str
    trimmed: list[str] = field(default_factory=list)


class RenderError(RuntimeError):
    pass


def _bullets(facts: list[Fact]) -> list[Bullet]:
    return [Bullet(text=f.text, fact_ids=[f.id]) for f in facts if f.usable]


def resolve(profile: Profile, plan: CVPlan) -> dict:
    """The concrete content of the CV: plan choices applied to the profile, unknown ids ignored."""
    usable_summaries = [f for f in profile.summaries if f.usable]
    summary = plan.summary or (Bullet(text=usable_summaries[0].text, fact_ids=[usable_summaries[0].id])
                               if usable_summaries else None)
    publications = {p.id: p for p in profile.publications if p.status != "suggested"}
    schools = {e.id: e for e in profile.education if e.status != "suggested"}
    jobs = {j.id: j for j in profile.experience if j.status != "suggested"}
    standalone = {p.id: p for p in profile.projects if p.status != "suggested"}
    certifications = {c.id: c for c in profile.certifications if c.usable}

    def pick(ids, table):
        return [table[i] for i in (ids if ids is not None else list(table)) if i in table]

    def project_content(project, project_plan):
        bullets = project_plan.bullets if project_plan and project_plan.bullets is not None else _bullets(project.bullets)
        return dict(name=project.name, summary=project.summary, bullets=bullets)

    experience = []
    for job_plan in (plan.experience if plan.experience is not None else [JobPlan(id=j) for j in jobs]):
        job = jobs.get(job_plan.id)
        if job is None:
            continue
        projects = {p.id: p for p in job.projects if p.status != "suggested"}
        chosen = job_plan.projects if job_plan.projects is not None else [ProjectPlan(id=p) for p in projects]
        experience.append(dict(
            org=job.org, role=job.role, dates=_dates(job.start, job.end), summary=job.summary,
            bullets=job_plan.bullets if job_plan.bullets is not None else _bullets(job.bullets),
            projects=[project_content(projects[p.id], p) for p in chosen if p.id in projects]))
    project_plans = plan.projects if plan.projects is not None else [ProjectPlan(id=p) for p in standalone]
    skills = plan.skills if plan.skills is not None else {g.group: g.items for g in profile.skills}
    return dict(
        name=profile.identity.name, headline=plan.headline or profile.identity.headline,
        contact=profile.contact, summary=summary,
        publications=pick(plan.publications, publications), education=pick(plan.education, schools),
        experience=experience,
        projects=[project_content(standalone[p.id], p) for p in project_plans if p.id in standalone],
        certifications=pick(plan.certifications, certifications),
        skills={group: items for group, items in skills.items() if items},
        order=[x for x in (plan.section_order or profile.section_order) if x in SECTION_TITLES])


def _dates(start: str, end: str) -> str:
    return " - ".join(x for x in (start, end) if x)


PREAMBLE = """#set page(paper: "us-letter", margin: (x: 0.5in, top: 0.4in, bottom: 0.45in))
#set text(font: (%s), size: 10pt, lang: "en")
#set par(leading: 0.5em, spacing: 0.45em, justify: false)
#let section(title) = block(width: 100%%, above: 0.85em, below: 0.5em, stroke: (bottom: 0.6pt), inset: (bottom: 2.5pt),
  text(size: 12pt, weight: "bold", upper(title)))
#let entry(left, right) = block(above: 0.55em, below: 0.38em, grid(columns: (1fr, auto),
  text(weight: "bold", size: 10.5pt, left), text(weight: "bold", size: 10.5pt, right)))
#let role(body) = block(above: 0em, below: 0.38em, text(style: "italic", body))
#let project(body) = block(above: 0.5em, below: 0.38em, text(style: "italic", body))
#let item(body) = block(above: 0.4em, below: 0.4em, grid(columns: (0.75em, 1fr), [•], body))
"""


def typst_source(content: dict) -> str:
    out = [PREAMBLE % ", ".join(s(f) for f in FONT)]
    out.append(f'#align(center, stack(spacing: 0.45em, text(size: 24pt, {s(content["name"])}),')
    if content["headline"]:
        out.append(f'text(size: 9.5pt, {s(content["headline"])}),')
    contact = content["contact"]
    parts = [s(x) for x in (contact.location, contact.phone) if x]
    if contact.email:
        parts.append(f'link("mailto:" + {s(contact.email)}, underline({s(contact.email)}))')
    parts += [f"link({s(l.url)}, underline({s(l.label)}))" for l in contact.links]
    if parts:
        out.append("text(size: 9pt, (" + ", ".join(parts) + ').join(" | ")),')
    out.append("))")

    def bullets(items):
        return "".join(f"#item({s(b.text)})\n" for b in items)

    for section in content["order"]:
        if section == "summary" and content["summary"]:
            out.append(f'#section("{SECTION_TITLES[section]}")\n#text({s(content["summary"].text)})')
        elif section == "publications" and content["publications"]:
            out.append(f'#section("{SECTION_TITLES[section]}")')
            for p in content["publications"]:
                head = " - ".join(x for x in (p.role, p.title, p.venue) if x)
                out.append(f"#item[#text({s(head)})#text(style: \"italic\", {s(' ' + p.date if p.date else '')})"
                           + (f" \\ #text(style: \"italic\", {s(p.summary)})" if p.summary else "") + "]")
        elif section == "education" and content["education"]:
            out.append(f'#section("{SECTION_TITLES[section]}")')
            for e in content["education"]:
                out.append(f"#entry({s(e.school)}, {s(_dates(e.start, e.end))})")
                if e.degree:
                    out.append(f"#role({s(e.degree)})")
                out.append(bullets(_bullets(e.notes)))
        elif section == "experience" and content["experience"]:
            out.append(f'#section("{SECTION_TITLES[section]}")')
            for job in content["experience"]:
                out.append(f"#entry({s(job['org'])}, {s(job['dates'])})")
                if job["role"]:
                    out.append(f"#role({s(job['role'])})")
                if job["summary"]:
                    out.append(f"#block(above: 0em, below: 0.38em, text({s(job['summary'])}))")
                out.append(bullets(job["bullets"]))
                for project in job["projects"]:
                    out.append(f"#project({s(project['name'])})")
                    if project["summary"]:
                        out.append(f"#block(above: 0em, below: 0.38em, text({s(project['summary'])}))")
                    out.append(bullets(project["bullets"]))
        elif section == "projects" and content["projects"]:
            out.append(f'#section("{SECTION_TITLES[section]}")')
            for project in content["projects"]:
                out.append(f"#entry({s(project['name'])}, [])")
                if project["summary"]:
                    out.append(f"#block(above: 0em, below: 0.38em, text({s(project['summary'])}))")
                out.append(bullets(project["bullets"]))
        elif section == "certifications" and content["certifications"]:
            out.append(f'#section("{SECTION_TITLES[section]}")')
            out.append(bullets(_bullets(content["certifications"])))
        elif section == "skills" and content["skills"]:
            out.append(f'#section("{SECTION_TITLES[section]}")')
            for group, items in content["skills"].items():
                out.append(f'#item[#text(weight: "bold", {s(group)}): #text({s(", ".join(items))})]')
    return "\n".join(out) + "\n"


def compile_typst(source: str, out_dir: Path, *, binary: str = "typst", timeout: float = 30) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    typ, pdf = out_dir / "resume.typ", out_dir / "resume.pdf"
    typ.write_text(source, encoding="utf-8")
    environment = {k: v for k, v in os.environ.items() if not k.startswith("TYPST_")}
    try:
        done = subprocess.run([binary, "compile", "--root", str(out_dir), str(typ), str(pdf)], cwd=out_dir,
                              env=environment, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError as exc:
        raise RenderError("typst is not installed") from exc
    except subprocess.TimeoutExpired as exc:
        raise RenderError("typst timed out") from exc
    if done.returncode or not pdf.is_file() or pdf.read_bytes()[:4] != b"%PDF":
        raise RenderError("typst failed: " + (done.stderr or "").strip()[-600:])
    return typ, pdf


def _trim_one(content: dict) -> str | None:
    """Drop the last bullet of the longest bullet list that keeps at least one bullet."""
    lists = []
    for job in content["experience"]:
        lists.append((job["org"], job["bullets"]))
        lists += [(f"{job['org']} / {p['name']}", p["bullets"]) for p in job["projects"]]
    lists += [(p["name"], p["bullets"]) for p in content["projects"]]
    candidates = [(len(items), name, items) for name, items in lists if len(items) > 1]
    if not candidates:
        return None
    _, name, items = max(candidates, key=lambda c: c[0])
    dropped = items.pop()
    return f"{name}: {dropped.text[:80]}"


def render(profile: Profile, plan: CVPlan, out_dir: Path, *, max_pages: int = 2, binary: str = "typst") -> Rendered:
    """Compile; while the CV is longer than ``max_pages``, drop the least important bullet (the last
    one of the longest list) and compile again. Checks that the PDF's text can be extracted."""
    content = resolve(profile, plan)
    trimmed: list[str] = []
    for _ in range(40):
        source = typst_source(content)
        with tempfile.TemporaryDirectory() as staging:
            typ, pdf = compile_typst(source, Path(staging), binary=binary)
            document = pymupdf.open(pdf)
            pages = document.page_count
            text = "\n".join(page.get_text() for page in document)
            document.close()
            if pages <= max_pages or (dropped := _trim_one(content)) is None:
                out_dir.mkdir(parents=True, exist_ok=True)
                final_pdf, final_typ = out_dir / "resume.pdf", out_dir / "resume.typ"
                final_pdf.write_bytes(pdf.read_bytes())
                final_typ.write_text(source, encoding="utf-8")
                break
        trimmed.append(dropped)
    if content["name"].split()[0] not in text:
        raise RenderError("rendered PDF has no extractable text")
    return Rendered(pdf=final_pdf, source=final_typ, pages=pages, text=text,
                    sha256=hashlib.sha256(final_pdf.read_bytes()).hexdigest(), trimmed=trimmed)
