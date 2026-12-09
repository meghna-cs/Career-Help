# Career-Help

**Real careers. Clear pay. Better choices.**

[Website](https://careerhelp.meghnadutta2006.workers.dev/) · [Demo video](https://drive.google.com/file/d/19M78qfiHK0zVtDfyz5q9G4Li-s37XVwy/view?usp=drive_link)

Career-Help is a data-informed career guide for people exploring jobs in India. It combines researched role pages, estimated salary ranges, skills and hiring snapshots with interactive Launch Kits and printable PDFs.

> Salary and hiring information is indicative, based on public sources, and is not a guarantee of pay or employment.

<!-- Replace the two placeholder URLs above with the live website and demo video links. -->

## What the project does

- Builds a browsable, responsive website with a dashboard and a page for each published role.
- Collects public search results and job-listing samples for role research.
- Presents estimated fresher, mid-level, and senior salary ranges, along with skills, education, career paths, sources, and hiring snapshots where available.
- Generates interactive Launch Kits with study planning, projects, interview practice, and resume tools.
- Produces printable PDFs and ZIP bundles for Launch Kits.
- Includes a home-page skill matcher to help visitors discover roles related to skills they select.

## How it works

```text
roles.txt
   |
   v
agent.py run  --->  Serper search + Groq structuring
   |                         |
   +-------------------------+
   v
data/careers.db  --->  agent.py review / approve-clean
   |                              |
   |                              +--> guides.py generate --> data/guides/*.json
   |                                                        |
   |                                                        +--> guides.py build
   |                                                             kits/*.html
   |                                                             guides/*.pdf
   |                                                             deliver/*.zip
   v
build_site.py  --->  dist/  --->  preview or deploy to a static host
```

Generated research must be reviewed before publishing. The website builder publishes approved roles listed in `roles.txt`; it displays them alphabetically.

## Requirements

- Python 3.10 or later
- A [Serper](https://serper.dev/) API key for web search
- A [Groq](https://console.groq.com/keys) API key for structuring research and generating kit content
- Python packages: `httpx` and `reportlab`

The site build itself is static and does not need API keys. The API keys are needed for research and kit generation; `reportlab` is used when building printable PDFs.

## Setup (Windows PowerShell)

Run these commands from the project directory:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install httpx reportlab
Copy-Item .env.example .env
```

Add your real keys to `.env`:

```text
SERPER_API_KEY=your-serper-key
GROQ_API_KEY=your-groq-key
```

Then check the API connections:

```powershell
python agent.py check
```

Keep `.env` private. Never commit or share API keys. Research queries and source content are sent to the configured providers.

## Research and approve a role

Add one role name per line to `roles.txt`, then run research for that role:

```powershell
python agent.py run --only "Data Analyst"
```

Useful research options:

```powershell
python agent.py run                          # research roles in roles.txt that are not in the database
python agent.py run --only "Data Analyst"    # research one role
python agent.py run --only "Data Analyst" --no-jobs
python agent.py run --refresh --limit 5      # refresh up to five roles
```

Research uses Serper to find public sources and job listings, then Groq to structure the findings. Each run is stored in the SQLite database at `data/careers.db`.

Review the role, sources, salary ranges, and any validation notes before approving it:

```powershell
python agent.py review
```

`review` lets you approve, skip, reject, or quit for each pending role. `approve-clean` can approve draft roles with no validation issues and medium or high confidence, but you should still spot-check their sources:

```powershell
python agent.py approve-clean
```

## Generate a Launch Kit

Generate the kit content for an approved role:

```powershell
python guides.py generate --only "Data Analyst"
```

Review and edit the generated content in `data/guides/<role-slug>.json`, then build the interactive HTML, printable PDF, and ZIP:

```powershell
python guides.py build --only "Data Analyst"
```

To regenerate existing content, use `--refresh`:

```powershell
python guides.py generate --only "Data Analyst" --refresh
```

AI-generated material can contain errors. Read the kit and PDF before publishing or distributing them.

## Build and preview the website

Build the static site from approved roles:

```powershell
python build_site.py
```

Preview it locally:

```powershell
python -m http.server -d dist 8000
```

Open [http://localhost:8000](http://localhost:8000) in a browser. The generated website is in `dist/`; deploy that folder to a static host such as Cloudflare Pages or Netlify.

Other build modes:

```powershell
python build_site.py --drafts  # include drafts for a no-index preview
python build_site.py --demo    # build the sample content in sample_roles.json
```

In free mode, the site links to available in-site Launch Kits and PDF downloads. Kit availability is determined by the built kit HTML and PDF files. Site and payment settings are in `config.json`.

## Useful commands

```powershell
python agent.py list
python agent.py stats
python agent.py history "Data Analyst"
python agent.py skills
python db.py stats
python db.py backup
```

- `list` shows each role's status and confidence.
- `stats` reports database counts.
- `history` shows saved salary snapshots for a role.
- `skills` summarizes skills from sampled job listings.
- `db.py backup` copies the research database into `data/`.

## Project layout

| Path | Purpose |
| --- | --- |
| `roles.txt` | Role names to research and the allow-list for publishing |
| `agent.py` | Research, validation, review, and role-management commands |
| `db.py` | SQLite schema and database operations |
| `data/careers.db` | Role research, sources, salary points, history, and job-listing samples |
| `data/guides/` | Generated Launch Kit content in JSON |
| `guides.py` | Launch Kit HTML, PDF, and ZIP generation |
| `template.html` | Shared source template for the main website and role pages |
| `kit_template.html` | Shared source template for interactive Launch Kits |
| `build_site.py` | Generates the static website in `dist/` |
| `config.json` | Site, free-mode, and payment configuration |
| `kits/`, `guides/`, `deliver/` | Generated Launch Kit HTML, PDFs, and ZIP bundles |
| `dist/` | Generated website ready for local preview or deployment |

Generated output directories are excluded from version control. The research database is runtime data; back it up before making manual changes.

## Troubleshooting

- **API check fails:** Confirm the keys are set in `.env`, then run `python agent.py check` again.
- **No roles to publish:** Ensure the role is approved, listed in `roles.txt`, and has complete salary ranges.
- **PDF build says `reportlab` is missing:** Run `python -m pip install reportlab`.
- **Kit build fails on malformed generated content:** Inspect `data/guides/<role-slug>.json`. For interview questions, each entry must be an object with fields such as `q`, `topic`, `level`, and `outline`. Regenerate with `python guides.py generate --only "Role Name" --refresh`, review the JSON, then build again.

## Data limitations

Salary estimates and hiring snapshots are compiled from public sources and sampled search results. They are not a complete census of the job market and can vary by location, employer, experience, and source. Review cited sources and keep the site's limitations clear when publishing.


Here’s a more natural version, like you’re showing the site to someone:

**[Homepage]**  
“Hey, this is Career-Help. If you’re trying to figure out what a career actually involves—and what it might pay—this is a place to start.”

**[Scroll through roles]**  
“You can browse different roles and compare estimated salaries for freshers, mid-level professionals, and senior roles.”

**[Open a role page]**  
“Let’s open Data Analyst. Here you can get a quick idea of the skills and education involved, see a possible career path, and check the sources behind the salary estimates.”

**[Show the skill matcher]**  
“If you’re not sure which role to look at, pick some skills you already have. Career-Help will suggest a few roles to explore.”

**[Open a Launch Kit]**  
“And if one catches your eye, there’s a Launch Kit to help you take the next step—with a study plan, project ideas, interview practice, and resume tools.”

**[End on homepage]**  
“That’s Career-Help: Real careers. Clear pay. Better choices.”

**Optional small text at the end:** “Salary figures are estimates from public sources, not guarantees.”