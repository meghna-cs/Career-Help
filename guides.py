#!/usr/bin/env python3
"""
The product: a Launch Kit per role = an interactive workbook (HTML) + a printable PDF, in one ZIP.
It is built from your approved research AND the job-listing sample in the database.

  python guides.py generate                 write kit content for all approved roles (data/guides/*.json)
  python guides.py generate --only "Data Analyst" --refresh
  python guides.py build                    make kits/<role>.html, guides/<role>.pdf and deliver/<role>-launch-kit.zip
  python guides.py build --only "Data Analyst"

Upload the ZIP from deliver/ to Instamojo. READ EVERY KIT FIRST: AI-written text can contain mistakes.
Edit data/guides/<role>.json, then run `build` again. Needs:  pip install reportlab
"""
import argparse
import json
import os
import re
import sys
import zipfile
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

import agent

GUIDE_DIR, PDF_DIR, KIT_DIR, ZIP_DIR = Path("data/guides"), Path("guides"), Path("kits"), Path("deliver")

PLAN_PROMPT = """You are an experienced mentor writing a paid, practical kit for college students in India who want to
become a "{ROLE}". Use the facts below and do not contradict them. Be specific and honest. No hype, no promises about
salary or jobs, no invented statistics. NEVER invent URLs: name free resources only by platform and topic
(for example "freeCodeCamp: Responsive Web Design"), and only well-known ones.

FACTS
{FACTS}

Reply with ONLY one JSON object in exactly this shape:
{
 "intro": "2-3 sentences on how to use the kit",
 "modules": [{"title": "", "hours": 12, "skills": ["SQL"], "tasks": ["3-4 concrete tasks"],
              "done_when": ["2 checks that prove the module is finished"], "resources": ["1-3 free resources"]}],
 "projects": [{"title": "", "brief": "2 sentences", "skills_shown": ["SQL"], "acceptance": ["4-5 checkable criteria"],
               "recruiter_checks": ["3 things a recruiter looks at"], "stretch": "one extension idea",
               "readme_outline": ["5-6 README section names"]}],
 "common_mistakes": ["4 short items"]
}
Exactly: modules = 6 in learning order, each 8-20 hours, tagged with skills; projects = 3 of rising difficulty.
Tag module and project skills with the exact names from MARKET SKILLS when they apply; otherwise use short names."""

PRACTICE_PROMPT = """You are preparing a student in India for "{ROLE}" interviews. Use the facts below.
No invented statistics.

FACTS
{FACTS}

Reply with ONLY one JSON object in exactly this shape:
{
 "questions": [{"q": "", "topic": "one or two words", "level": "basic|intermediate|advanced", "outline": "what a strong answer includes, under 40 words"}],
 "resume_points": ["6 bullet templates with [placeholders] the student fills with real work"]
}
Exactly 25 questions: about 10 fundamentals, 10 practical or scenario questions, 5 behavioural. Reuse 5-6 topic names
so questions can be grouped."""


def facts(r):
    s = r.get("salary_lpa") or {}
    pay = "; ".join(f"{k} {s[k]['min']}-{s[k]['max']} LPA" for k in agent.LEVELS if k in s)
    out = [f"Role: {r['role']}", f"What it is: {r.get('summary', '')}", f"Who it suits: {r.get('who_its_for', '')}",
           f"Education: {'; '.join(r.get('education') or [])}",
           f"Must-have skills: {', '.join(r.get('must_have_skills') or [])}",
           f"Nice to have: {', '.join(r.get('nice_to_have_skills') or [])}",
           f"Career path: {' > '.join(r.get('career_path') or [])}",
           f"Pay (estimates, never promise): {pay}"]
    m = r.get("market")
    if m and m["n_listings"] >= 5:
        out.append(f"MARKET SKILLS (asked for in {m['n_with_skills']} of {m['n_listings']} sampled job listings): "
                   + ", ".join(f"{x['skill']} ({x['count']})" for x in m["top_skills"]))
    return "\n".join(out)


def check_guide(g):
    issues = []
    for key, n in (("modules", 6), ("projects", 3), ("questions", 25), ("resume_points", 6)):
        got = len(g.get(key) or [])
        if got < n:
            issues.append(f"{key}: expected {n}, got {got}")
    return issues


def make(role):
    f = facts(role)
    a = agent.retry(lambda: agent.extract_json(agent.groq_chat(
        agent.SYSTEM, PLAN_PROMPT.replace("{ROLE}", role["role"]).replace("{FACTS}", f), 3200)), tries=3)
    b = agent.retry(lambda: agent.extract_json(agent.groq_chat(
        agent.SYSTEM, PRACTICE_PROMPT.replace("{ROLE}", role["role"]).replace("{FACTS}", f), 3200)), tries=3)
    g = {**a, **b}
    g.update(slug=role["slug"], role=role["role"], generated=date.today().isoformat(), model=agent.MODEL)
    g["issues"] = check_guide(g)
    return g


def cmd_generate(a):
    agent.apply(a)
    if not os.environ.get(agent.GROQ_API_KEY_ENV):
        sys.exit(f"{agent.GROQ_API_KEY_ENV} is missing in your .env file")
    roles = [r for r in agent.load() if r.get("status") == "approved"]
    if a.only:
        roles = [r for r in roles if r["slug"] == agent.slug(a.only)]
    if not roles:
        sys.exit("No approved roles yet. Run: python agent.py review")
    todo = [r for r in roles if a.refresh or not (GUIDE_DIR / f"{r['slug']}.json").exists()]
    if a.limit:
        todo = todo[: a.limit]
    print(f"{len(todo)} kit(s) to write ({len(roles) - len(todo)} already done). Each uses about 8K Groq tokens (2 calls).")
    GUIDE_DIR.mkdir(parents=True, exist_ok=True)
    for i, r in enumerate(todo, 1):
        print(f"[{i}/{len(todo)}] {r['role']}")
        try:
            g = make(r)
        except agent.StopRun as e:
            print(f"\nSTOPPED: {e}\nKits written so far are saved. Rerun later to continue.")
            return
        except Exception as e:
            print(f"   FAILED: {str(e)[:300]}")
            continue
        (GUIDE_DIR / f"{r['slug']}.json").write_text(json.dumps(g, indent=2, ensure_ascii=False), "utf-8")
        print("   saved" + (f" | check: {'; '.join(g['issues'])}" if g["issues"] else ""))
    print("Done. Read data/guides/*.json, then: python guides.py build")


# ---------- the interactive workbook ----------
def build_kit(g, role, out):
    html = Path("kit_template.html").read_text("utf-8")
    kit = {"role": role["role"], "slug": role["slug"], "built": date.today().isoformat(),
           "market": role.get("market"), "intro": g.get("intro", ""), "modules": g.get("modules") or [],
           "projects": g.get("projects") or [], "mistakes": g.get("common_mistakes") or [],
           "questions": g.get("questions") or [], "resume": g.get("resume_points") or []}
    data = json.dumps(kit, ensure_ascii=False).replace("</", "<\\/")
    html = re.sub(r"/\*KIT\*/.*?/\*KIT_END\*/", lambda m: f"/*KIT*/{data}/*KIT_END*/", html, flags=re.S)
    html = html.replace("<title>Launch Kit</title>", f"<title>{escape(role['role'])} Launch Kit</title>")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, "utf-8")


# ---------- the printable PDF ----------
def safe(s):
    """Standard PDF fonts have no rupee sign or arrows, so swap them for plain text."""
    for a, b in (("₹", "Rs "), ("→", "->"), ("≥", ">="), ("≤", "<="), ("✓", ""), ("\u2011", "-"), ("\u00a0", " ")):
        s = str(s).replace(a, b)
    return s.encode("cp1252", "ignore").decode("cp1252")


def build_pdf(g, role, out):
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError:
        sys.exit("reportlab is not installed. Run: pip install reportlab")

    navy, blue, grey = colors.HexColor("#141b3d"), colors.HexColor("#3d5afe"), colors.HexColor("#5b6286")
    base = getSampleStyleSheet()["BodyText"]
    st = {
        "title": ParagraphStyle("t", parent=base, fontName="Helvetica-Bold", fontSize=26, leading=30, textColor=navy),
        "sub": ParagraphStyle("s", parent=base, fontSize=11, textColor=grey, spaceAfter=10),
        "h": ParagraphStyle("h", parent=base, fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=blue, spaceBefore=16, spaceAfter=6),
        "h3": ParagraphStyle("h3", parent=base, fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=navy, spaceBefore=8, spaceAfter=2),
        "b": ParagraphStyle("b", parent=base, fontSize=10, leading=14),
        "li": ParagraphStyle("li", parent=base, fontSize=10, leading=14, leftIndent=14, bulletIndent=2),
        "small": ParagraphStyle("sm", parent=base, fontSize=8.5, leading=11, textColor=grey),
        "cover": ParagraphStyle("c", parent=base, fontSize=9, leading=12, textColor=grey, leftIndent=14),
    }
    P = lambda t, s="b", **k: Paragraph(escape(safe(t)), st[s], **k)
    L = lambda t, mark="-": Paragraph(escape(safe(t)), st["li"], bulletText=mark)
    box = lambda t: [("BACKGROUND", (0, 0), (-1, 0), navy), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                     ("FONTSIZE", (0, 0), (-1, -1), 10), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9cfe8")),
                     ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]

    s = role.get("salary_lpa") or {}
    rows = [["Level", "Typical range (LPA)"]] + [[n, f"Rs {s[k]['min']:g} - {s[k]['max']:g}"]
            for n, k in (("Fresher (0-2 yrs)", "fresher"), ("Mid-level (3-7 yrs)", "mid"), ("Senior (8+ yrs)", "senior")) if k in s]
    tbl = Table(rows, colWidths=[70 * mm, 60 * mm], hAlign="LEFT")
    tbl.setStyle(TableStyle(box(0)))
    story = [P(f"{role['role']} Launch Kit", "title"), P("Printable edition | Career-Help Builds | armebuilds.xyz", "sub"),
             P("Tip: the interactive workbook (HTML file in the same ZIP) tracks your progress and shrinks the plan to what you still need to learn.", "small"),
             Spacer(1, 6), P(g.get("intro", "")), P("Pay snapshot", "h"), tbl,
             P(f"Estimates from public sources, checked {role.get('updated', '')}. {role.get('salary_basis', '')} Real offers vary by city, company and skills.", "small")]
    m = role.get("market")
    if m and m["n_listings"] >= 5:
        story += [P("What employers asked for", "h"),
                  P(f"Skills named in a sample of {m['n_listings']} job listings found on {m['as_of']} ({m['n_with_skills']} listed skills). A sample, not a full count of the market.", "small")]
        story += [L(f"{x['skill']}: {x['count']} listings") for x in m["top_skills"][:10]]
        if m.get("n_with_exp"):
            story.append(P(f"{m['fresher_friendly']} of {m['n_with_exp']} listings that stated experience welcomed freshers (0-1 years)."))
        if m.get("companies"):
            story.append(P("Companies in the sample: " + ", ".join(c["company"] for c in m["companies"]), "cover"))
    story.append(P("Your plan", "h"))
    for i, mod in enumerate(g.get("modules") or [], 1):
        block = [P(f"{i}. {mod.get('title', '')} ({mod.get('hours', '?')} hours)", "h3"), P("Skills: " + ", ".join(mod.get("skills") or []), "cover")]
        block += [L(t) for t in mod.get("tasks") or []] + [P("You are done when:", "h3")] + [L(t, "[ ]") for t in mod.get("done_when") or []]
        if mod.get("resources"):
            block.append(P("Free resources: " + "; ".join(mod["resources"]), "cover"))
        story.append(KeepTogether(block))
    story.append(P("Three projects to build", "h"))
    for i, p in enumerate(g.get("projects") or [], 1):
        block = [P(f"{i}. {p.get('title', '')}", "h3"), P(p.get("brief", "")), P("Acceptance checklist:", "h3")]
        block += [L(t, "[ ]") for t in p.get("acceptance") or []]
        if p.get("recruiter_checks"):
            block += [P("What a recruiter looks at:", "h3")] + [L(t) for t in p["recruiter_checks"]]
        if p.get("stretch"):
            block.append(P("Stretch: " + p["stretch"], "cover"))
        story.append(KeepTogether(block))
    story.append(P("Resume points (fill in the [brackets] with real work)", "h"))
    story += [L(t) for t in g.get("resume_points") or []]
    story.append(P("25 interview questions", "h"))
    for i, q in enumerate(g.get("questions") or [], 1):
        story.append(KeepTogether([P(f"{i}. {q.get('q', '')}  [{q.get('topic', '')}, {q.get('level', '')}]"),
                                   P("A strong answer includes: " + q.get("outline", ""), "cover"), Spacer(1, 3)]))
    story.append(P("Common mistakes to avoid", "h"))
    story += [L(t) for t in g.get("common_mistakes") or []]
    story += [Spacer(1, 12), P("This kit is for education. It does not promise a job or a salary. Check current job listings and "
                               "salary reports for your city before making decisions.", "small")]

    def footer(c, d):
        c.setFont("Helvetica", 8)
        c.setFillColor(grey)
        c.drawString(18 * mm, 10 * mm, safe(f"Career-Help Builds | {role['role']} Launch Kit"))
        c.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {d.page}")

    out.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(out), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
                      title=safe(f"{role['role']} Launch Kit"), author="Career-Help Builds").build(story, onFirstPage=footer, onLaterPages=footer)


README_TXT = """{role} Launch Kit
=====================

1. Open "{role} Launch Kit.html" in Chrome, Edge or Safari (double-click it). Start on the first tab.
2. Your ticks, answers and tracker are saved in your browser on this device. Don't clear site data for this file,
   and use the same browser each time.
3. The PDF is a printable copy of the same content.

Salary and hiring figures are estimates from public sources; they are not a promise of any job or salary.
Questions: see armebuilds.xyz
"""


def cmd_build(a):
    roles = {r["slug"]: r for r in agent.load()}
    files = sorted(GUIDE_DIR.glob("*.json")) if GUIDE_DIR.exists() else []
    if a.only:
        files = [f for f in files if f.stem == agent.slug(a.only)]
    if not files:
        sys.exit("No kits found. Run: python guides.py generate")
    for f in files:
        g = json.loads(f.read_text("utf-8"))
        role = roles.get(f.stem)
        if not role:
            print(f"skip {f.name}: role not in the database")
            continue
        if "modules" not in g:
            print(f"skip {f.name}: written in the old format. Run: python guides.py generate --only \"{role['role']}\" --refresh")
            continue
        html, pdf, z = KIT_DIR / f"{f.stem}.html", PDF_DIR / f"{f.stem}.pdf", ZIP_DIR / f"{f.stem}-launch-kit.zip"
        build_kit(g, role, html)
        build_pdf(g, role, pdf)
        ZIP_DIR.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(html, f"{role['role']} Launch Kit.html")
            zf.write(pdf, f"{role['role']} Launch Kit.pdf")
            zf.writestr("READ ME FIRST.txt", README_TXT.format(role=role["role"]))
        print(f"built {z}" + (f"  (check: {'; '.join(g.get('issues') or [])})" if g.get("issues") else ""))
    print(f"Done. Upload the ZIP files in {ZIP_DIR}/ to Instamojo and put each product link in config.json.")


if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--only")
    g.add_argument("--refresh", action="store_true")
    g.add_argument("--limit", type=int)
    g.add_argument("--model")
    g.set_defaults(f=cmd_generate)
    for name in ("build", "pdf"):  # "pdf" kept as an alias of build
        s = sub.add_parser(name)
        s.add_argument("--only")
        s.set_defaults(f=cmd_build)
    a = p.parse_args()
    a.f(a)
