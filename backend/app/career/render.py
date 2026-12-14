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
import re
from pathlib import Path
import subprocess
import tempfile

import pymupdf
from pydantic import BaseModel, Field

from app.agents.research_report_math import typst_string as s
from app.career.profile import Fact, Profile

SECTION_TITLES = {
    "summary": "Summary", "publications": "Publications", "education": "Education",
    "experience": "Experience", "research": "Research Experience", "projects": "Projects",
    "certifications": "Certifications", "skills": "Technical Skills",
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
        return dict(name=project.name, role=project.role, dates=_dates(project.start, project.end),
                    summary=project.summary, url=project.url, bullets=bullets)

    experience = []
    for job_plan in (plan.experience if plan.experience is not None else [JobPlan(id=j) for j in jobs]):
        job = jobs.get(job_plan.id)
        if job is None:
            continue
        projects = {p.id: p for p in job.projects if p.status != "suggested"}
        chosen = job_plan.projects if job_plan.projects is not None else [ProjectPlan(id=p) for p in projects]
        experience.append(dict(
            org=job.org, kind=job.kind, role=job.role, dates=_dates(job.start, job.end), summary=job.summary,
            bullets=job_plan.bullets if job_plan.bullets is not None else _bullets(job.bullets),
            projects=[project_content(projects[p.id], p) for p in chosen if p.id in projects]))
    project_plans = plan.projects if plan.projects is not None else [ProjectPlan(id=p) for p in standalone]
    skills = plan.skills if plan.skills is not None else {g.group: g.items for g in profile.skills}
    return dict(
        emphasis={i: f.emphasis for i, f in profile.facts().items() if f.emphasis},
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


PREAMBLE = """#set page(paper: "us-letter", margin: (x: 0.6in, y: 0.5in))
#set text(font: (%s), size: 10pt, lang: "en")
#let leading = 0.62em
#let paragraph-gap = 0.6em
#let bullet-gap = 0.9em
#let section-gap = 1.3em
#let rule-gap = 0.45em
#let entry-gap = 1.15em
#set par(leading: leading, spacing: paragraph-gap, justify: false)
#set list(marker: [•], indent: 0em, body-indent: 0.55em, spacing: bullet-gap)
#set block(spacing: paragraph-gap)
#let section(title) = block(width: 100%%, above: section-gap, below: rule-gap, sticky: true,
  stroke: (bottom: 0.6pt), inset: (bottom: 2.5pt),
  text(size: 12pt, weight: "bold", upper(title)))
#let entry(left, right, above: entry-gap) = block(width: 100%%, above: above, below: 0.35em, sticky: true,
  [#text(weight: "bold", size: 10.5pt, left)#h(1fr)#text(right)])
#let role(body) = block(above: 0.35em, below: 0.4em, sticky: true, text(style: "italic", body))
#let project(body) = block(above: entry-gap, below: 0.4em, sticky: true, text(weight: "bold", body))
#let bullets(..items) = block(above: 0.4em, below: 0.4em, list(..items))
"""

# A bounded fallback: keep the font, margins and every word; tighten only whitespace.
COMPACT_SPACING = {
    "leading = 0.62em": "leading = 0.56em",
    "paragraph-gap = 0.6em": "paragraph-gap = 0.5em",
    "bullet-gap = 0.9em": "bullet-gap = 0.75em",
    "section-gap = 1.3em": "section-gap = 1.1em",
    "rule-gap = 0.45em": "rule-gap = 0.4em",
    "entry-gap = 1.15em": "entry-gap = 0.95em",
}


def rich(text: str, emphasis: list[str] | tuple[str, ...] = ()) -> str:
    """Typst content for profile text with the given phrases in bold (first occurrence of each)."""
    spans: list[tuple[int, int]] = []
    for phrase in sorted({p for p in emphasis if p}, key=len, reverse=True):
        start = text.find(phrase)
        if start >= 0 and all(start >= e or start + len(phrase) <= b for b, e in spans):
            spans.append((start, start + len(phrase)))
    out, cursor = [], 0
    for start, end in sorted(spans):
        if start > cursor:
            out.append(f"#{s(text[cursor:start])}")
        out.append(f"#strong({s(text[start:end])})")
        cursor = end
    if cursor < len(text):
        out.append(f"#{s(text[cursor:])}")
    return "[" + "".join(out) + "]"


def typst_source(content: dict, *, compact: bool = False) -> str:
    preamble = PREAMBLE
    if compact:
        for normal, tighter in COMPACT_SPACING.items():
            preamble = preamble.replace(normal, tighter)
    out = [preamble % ", ".join(s(f) for f in FONT)]
    out.append(f'#align(center, stack(spacing: 0.5em, text(size: 24pt, weight: "bold", {s(content["name"])}),')
    if content["headline"]:
        out.append(f'text(size: 10.5pt, {s(content["headline"])}),')
    contact = content["contact"]
    grey = 'fill: luma(35%)'
    if contact.location:
        out.append(f"text(size: 9.5pt, {grey}, {s(contact.location)}),")
    parts = [s(contact.phone)] if contact.phone else []
    if contact.email:
        parts.append(f'link("mailto:" + {s(contact.email)}, {s(contact.email)})')
    parts += [f"link({s(l.url)}, {s(l.label)})" for l in contact.links]
    if parts:
        out.append(f"text(size: 9.5pt, {grey}, (" + ", ".join(parts) + ').join(h(0.5em) + [|] + h(0.5em))),')
    out.append("))")

    emphasis = content.get("emphasis", {})

    def bullets(items):
        return ("#bullets(" + ", ".join(rich(b.text, [p for i in b.fact_ids for p in emphasis.get(i, [])])
                                        for b in items) + ")\n") if items else ""

    def project_role(project, *, include_dates=False):
        detail = " · ".join(filter(None, [project["role"], project["dates"] if include_dates else ""]))
        parts = [f"#{s(detail)}"] if detail else []
        if project["url"]:
            label = re.sub(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", "", project["url"]).rstrip("/")
            parts.append(f"#link({s(project['url'])}, {s(label)})")
        return "#role([" + '#" | "'.join(parts) + "])" if parts else ""

    for section in content["order"]:
        if section == "summary" and content["summary"]:
            out.append(f'#section("{SECTION_TITLES[section]}")\n#{rich(content["summary"].text)}')
        elif section == "publications" and content["publications"]:
            out.append(f'#section("{SECTION_TITLES[section]}")')
            for p in content["publications"]:
                head = [f"#strong({s(p.role)})"] if p.role else []
                head += [f"#{s(p.title)}"] if p.title else []
                head += [f"#strong({s(p.venue)})"] if p.venue else []
                line = '#" - "'.join(head) + (f'#" "#emph({s(p.date)})' if p.date else "")
                out.append(f"#par[{line}]")
        elif section == "education" and content["education"]:
            out.append(f'#section("{SECTION_TITLES[section]}")')
            for e in content["education"]:
                out.append(f"#entry({s(e.school)}, {s(_dates(e.start, e.end))})")
                if e.degree:
                    out.append(f"#role({s(e.degree)})")
                out.append(bullets(_bullets(e.notes)))
        elif section in ("experience", "research") and any(
            job["kind"] == ("work" if section == "experience" else "research") for job in content["experience"]
        ):
            out.append(f'#section("{SECTION_TITLES[section]}")')
            for job in (j for j in content["experience"] if j["kind"] == ("work" if section == "experience" else "research")):
                out.append(f"#entry({s(job['org'])}, {s(job['dates'])})")
                if job["role"]:
                    out.append(f"#role({s(job['role'])})")
                if job["summary"]:
                    out.append(f"#block(above: 0.4em, below: 0.4em, {rich(job['summary'])})")
                out.append(bullets(job["bullets"]))
                for project in job["projects"]:
                    out.append(f"#project({s(project['name'])})")
                    out.append(project_role(project, include_dates=True))
                    if project["summary"]:
                        out.append(f"#block(above: 0.4em, below: 0.4em, {rich(project['summary'])})")
                    out.append(bullets(project["bullets"]))
        elif section == "projects" and content["projects"]:
            out.append(f'#section("{SECTION_TITLES[section]}")')
            for project in content["projects"]:
                out.append(f"#entry({s(project['name'])}, {s(project['dates'])})")
                out.append(project_role(project))
                if project["summary"]:
                    out.append(f"#block(above: 0.4em, below: 0.4em, {rich(project['summary'])})")
                out.append(bullets(project["bullets"]))
        elif section == "certifications" and content["certifications"]:
            out.append(f'#section("{SECTION_TITLES[section]}")')
            out.append("#par[" + '#" | "'.join(rich(c.text, c.emphasis)[1:-1] for c in content["certifications"]) + "]")
        elif section == "skills" and content["skills"]:
            out.append(f'#section("{SECTION_TITLES[section]}")')
            for group, items in content["skills"].items():
                out.append(f'#par[#strong({s(group)}): #{s(", ".join(items))}]')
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
    """Compile with the normal layout, then the compact spacing; only if the CV is still longer than
    ``max_pages`` drop the least important bullet (the last one of the longest list) and compile again.
    Every dropped bullet is reported in ``trimmed``. Checks that the PDF's text can be extracted."""
    content = resolve(profile, plan)
    trimmed: list[str] = []
    attempts = [False, True] + [True] * 40
    for index, compact in enumerate(attempts):
        if index >= 2 and (dropped := _trim_one(content)) is None:
            break
        if index >= 2:
            trimmed.append(dropped)
        source = typst_source(content, compact=compact)
        with tempfile.TemporaryDirectory() as staging:
            typ, pdf = compile_typst(source, Path(staging), binary=binary)
            document = pymupdf.open(pdf)
            pages = document.page_count
            text = "\n".join(page.get_text() for page in document)
            document.close()
            if content["name"].split()[0] not in text:
                raise RenderError("rendered PDF has no extractable text")
            if pages <= max_pages:
                out_dir.mkdir(parents=True, exist_ok=True)
                final_pdf, final_typ = out_dir / "resume.pdf", out_dir / "resume.typ"
                final_pdf.write_bytes(pdf.read_bytes())
                final_typ.write_text(source, encoding="utf-8")
                break
    else:
        raise RenderError(f"CV needs {pages} pages (limit {max_pages})")
    if pages > max_pages:
        raise RenderError(f"CV needs {pages} pages (limit {max_pages}) and nothing more can be trimmed")
    return Rendered(pdf=final_pdf, source=final_typ, pages=pages, text=text,
                    sha256=hashlib.sha256(final_pdf.read_bytes()).hexdigest(), trimmed=trimmed)
