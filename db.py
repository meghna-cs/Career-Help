#!/usr/bin/env python3
"""
SQLite storage for everything the agent collects. One file: data/careers.db (back it up!).

  python db.py stats        row counts per table
  python db.py backup       copy the database to data/backup-YYYY-MM-DD.db

Tables: roles (current record + status), runs (one row per research run), search_results (every
raw Google result we read), salary_points (each figure a source reported), salary_history (the
consolidated ranges per run, for trends) and job_listings (individual openings with skills).
"""
import json
import re
import shutil
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import date
from pathlib import Path

DB_PATH = Path("data/careers.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS roles (slug TEXT PRIMARY KEY, name TEXT NOT NULL, status TEXT NOT NULL,
  confidence TEXT, updated TEXT, record TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT NOT NULL, at TEXT NOT NULL,
  model TEXT, n_results INTEGER, n_listings INTEGER, confidence TEXT);
CREATE TABLE IF NOT EXISTS search_results (id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id), kind TEXT, query TEXT, rank INTEGER, url TEXT, domain TEXT,
  title TEXT, content TEXT);
CREATE TABLE IF NOT EXISTS salary_points (id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id), slug TEXT, level TEXT, min_lpa REAL, max_lpa REAL, url TEXT, domain TEXT);
CREATE TABLE IF NOT EXISTS salary_history (id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id), slug TEXT, level TEXT, as_of TEXT, min_lpa REAL, max_lpa REAL,
  confidence TEXT, n_sources INTEGER);
CREATE TABLE IF NOT EXISTS job_listings (id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id), slug TEXT, seen_at TEXT, title TEXT, company TEXT, location TEXT,
  exp_min REAL, exp_max REAL, salary_lpa REAL, skills TEXT, url TEXT, domain TEXT);
CREATE INDEX IF NOT EXISTS i_runs ON runs(slug, id);
CREATE INDEX IF NOT EXISTS i_hist ON salary_history(slug, as_of);
CREATE INDEX IF NOT EXISTS i_jobs ON job_listings(slug, run_id);
"""

ALIASES = {
    "ms excel": "Excel", "microsoft excel": "Excel", "excel": "Excel", "advanced excel": "Excel",
    "powerbi": "Power BI", "power bi": "Power BI", "ms power bi": "Power BI", "js": "JavaScript",
    "javascript": "JavaScript", "typescript": "TypeScript", "reactjs": "React", "react.js": "React",
    "react js": "React", "node": "Node.js", "nodejs": "Node.js", "node.js": "Node.js", "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL", "mysql": "MySQL", "sql": "SQL", "py": "Python", "python": "Python",
    "ml": "Machine Learning", "machine learning": "Machine Learning", "aws": "AWS",
    "amazon web services": "AWS", "gcp": "GCP", "google cloud": "GCP", "azure": "Azure", "gen ai": "Generative AI",
    "genai": "Generative AI", "generative ai": "Generative AI", "k8s": "Kubernetes", "kubernetes": "Kubernetes",
    "ci/cd": "CI/CD", "git": "Git", "github": "Git", "figma": "Figma", "tableau": "Tableau", "docker": "Docker",
    "linux": "Linux", "java": "Java", "c++": "C++", "html": "HTML", "css": "CSS", "rest api": "REST APIs",
    "rest apis": "REST APIs", "apis": "REST APIs", "api": "REST APIs", "selenium": "Selenium", "jira": "Jira",
}


def normalize_skill(s):
    s = re.sub(r"\s+", " ", str(s or "").strip().strip(".,;:()"))
    if not s or len(s) > 32:
        return None
    k = s.lower()
    if k in ALIASES:
        return ALIASES[k]
    return s if any(ch.isupper() for ch in s) else s.title()


def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.executescript(SCHEMA)
    return c


def _upsert(c, rec):
    c.execute(
        "INSERT INTO roles(slug, name, status, confidence, updated, record) VALUES (?,?,?,?,?,?) "
        "ON CONFLICT(slug) DO UPDATE SET name=excluded.name, status=excluded.status, "
        "confidence=excluded.confidence, updated=excluded.updated, record=excluded.record",
        (rec["slug"], rec["role"], rec.get("status", "draft"), rec.get("confidence"), rec.get("updated"),
         json.dumps(rec, ensure_ascii=False)))


def load_roles():
    with closing(connect()) as c:
        return [json.loads(r["record"]) for r in c.execute("SELECT record FROM roles ORDER BY rowid")]


def save_roles(roles):
    """Upsert role records (used for status changes; adds no research history)."""
    with closing(connect()) as c, c:
        for r in roles:
            _upsert(c, r)


def compute_market(listings, as_of):
    """Summarise the job-listing sample. Returns None if there were no listings."""
    if not listings:
        return None
    sk, n_sk = Counter(), 0
    for l in listings:
        ss = {normalize_skill(x) for x in l.get("skills") or []} - {None}
        if ss:
            n_sk += 1
            sk.update(ss)
    exp = [l for l in listings if l.get("exp_min") is not None]
    comp = Counter(l["company"].strip() for l in listings if l.get("company"))
    loc = Counter(re.split(r"[,/(]", l["location"])[0].strip().title() for l in listings if l.get("location"))
    sal = sorted(l["salary_lpa"] for l in listings if isinstance(l.get("salary_lpa"), (int, float)))
    return {"as_of": as_of, "n_listings": len(listings), "n_with_skills": n_sk,
            "top_skills": [{"skill": k, "count": c} for k, c in sk.most_common(12)],
            "n_with_exp": len(exp), "fresher_friendly": sum(1 for l in exp if l["exp_min"] <= 1),
            "companies": [{"company": k, "count": c} for k, c in comp.most_common(8)],
            "locations": [{"city": k, "count": c} for k, c in loc.most_common(6) if k],
            "stated_salaries": sal[:12]}


def save_run(rec, model=""):
    """Store one research run (raw results, salary figures, listings, history) and upsert the role."""
    raw, pts, lst = rec.pop("_raw", []), rec.pop("_points", []), rec.pop("_listings", [])
    today = rec.get("updated") or date.today().isoformat()
    for l in lst:
        l["skills"] = [s for s in (normalize_skill(x) for x in l.get("skills") or []) if s]
    rec["market"] = compute_market(lst, today)
    with closing(connect()) as c, c:
        rid = c.execute("INSERT INTO runs(slug, at, model, n_results, n_listings, confidence) VALUES (?,?,?,?,?,?)",
                        (rec["slug"], today, model, len(raw), len(lst), rec.get("confidence"))).lastrowid
        c.executemany(
            "INSERT INTO search_results(run_id, kind, query, rank, url, domain, title, content) VALUES (?,?,?,?,?,?,?,?)",
            [(rid, x["kind"], x["query"], x["rank"], x["url"], x["domain"], x["title"], x["content"]) for x in raw])
        c.executemany(
            "INSERT INTO salary_points(run_id, slug, level, min_lpa, max_lpa, url, domain) VALUES (?,?,?,?,?,?,?)",
            [(rid, rec["slug"], lv, lo, hi, u, d) for lv, lo, hi, u, d in pts])
        n_src = len({p[4] for p in pts})
        c.executemany(
            "INSERT INTO salary_history(run_id, slug, level, as_of, min_lpa, max_lpa, confidence, n_sources) VALUES (?,?,?,?,?,?,?,?)",
            [(rid, rec["slug"], lv, today, v["min"], v["max"], rec.get("confidence"), n_src)
             for lv, v in (rec.get("salary_lpa") or {}).items()])
        c.executemany(
            "INSERT INTO job_listings(run_id, slug, seen_at, title, company, location, exp_min, exp_max, salary_lpa, skills, url, domain) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [(rid, rec["slug"], today, l["title"], l["company"], l.get("location"), l.get("exp_min"), l.get("exp_max"),
              l.get("salary_lpa"), json.dumps(l["skills"]), l.get("url"), (l.get("url") or "").split("/")[2] if l.get("url") else None)
             for l in lst])
        _upsert(c, rec)
    return rec


def history(slug):
    """Salary snapshots over time: [{as_of, fresher:{min,max}, mid:{...}, senior:{...}}], oldest first."""
    with closing(connect()) as c:
        rows = c.execute("SELECT as_of, level, min_lpa, max_lpa FROM salary_history WHERE slug=? ORDER BY as_of, run_id",
                         (slug,)).fetchall()
    by = {}
    for r in rows:  # a later run on the same day overwrites the earlier one
        by.setdefault(r["as_of"], {})[r["level"]] = {"min": r["min_lpa"], "max": r["max_lpa"]}
    return [{"as_of": d, **lv} for d, lv in by.items()]


def skill_demand():
    """Across all roles, using each role's latest run: [(skill, mentions, n_roles)] most common first."""
    with closing(connect()) as c:
        rows = c.execute("SELECT j.slug, j.skills FROM job_listings j JOIN "
                         "(SELECT slug, MAX(id) AS rid FROM runs GROUP BY slug) r ON j.run_id = r.rid").fetchall()
    mentions, roles = Counter(), {}
    for r in rows:
        for s in json.loads(r["skills"] or "[]"):
            mentions[s] += 1
            roles.setdefault(s, set()).add(r["slug"])
    return [(s, n, len(roles[s])) for s, n in mentions.most_common()]


def stats():
    with closing(connect()) as c:
        return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("roles", "runs", "search_results", "salary_points", "salary_history", "job_listings")}


if __name__ == "__main__":
    import os
    import sys
    os.chdir(Path(__file__).resolve().parent)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "stats"
    if cmd == "backup":
        dst = DB_PATH.with_name(f"backup-{date.today().isoformat()}.db")
        shutil.copy(DB_PATH, dst)
        print("copied to", dst)
    else:
        for k, v in stats().items():
            print(f"{k:16} {v}")
