#!/usr/bin/env python3
"""
Turns approved roles into a static website in dist/ (one page per role, sitemap, robots.txt).

  python build_site.py             build approved roles listed in roles.txt, displayed alphabetically
  python build_site.py --drafts    include drafts too (preview only, hidden from Google)
  python build_site.py --demo      build from sample_roles.json (placeholder data)

Preview:  python -m http.server -d dist 8000   then open http://localhost:8000
Deploy:   upload the dist folder to Cloudflare Pages or Netlify.
"""
import argparse
import json
import re
import shutil
import sys
from html import escape
from pathlib import Path

LEVELS = ("fresher", "mid", "senior")


def slugify(s):
    return re.sub(r"(^-|-$)", "", re.sub(r"[^a-z0-9]+", "-", s.lower()))


def ok(v):
    return isinstance(v, dict) and all(isinstance(v.get(k), (int, float)) for k in ("min", "max"))


def lpa(v):
    return f"₹{v['min']:g}–{v['max']:g} LPA"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--drafts", action="store_true")
    ap.add_argument("--demo", action="store_true")
    args = ap.parse_args()

    cfg = json.loads(Path("config.json").read_text("utf-8"))
    free = bool(cfg.get("free_mode"))  # true = kits download straight from this site, no payment links
    if args.demo:
        roles, sample = json.loads(Path("sample_roles.json").read_text("utf-8")), True
    else:
        import db
        roles = db.load_roles()
        for r in roles:  # pay trend appears once a role has been researched on two different days
            h = db.history(r["slug"])
            r["history"] = h if len(h) >= 2 else []
        allowed = {"approved"} | ({"draft", "needs_review"} if args.drafts else set())
        roles, sample = [r for r in roles if r.get("status") in allowed], args.drafts
        rt = Path("roles.txt")
        if rt.exists():  # roles.txt controls which roles are published, not their display order
            allowed_slugs = {slugify(l.split("#")[0].strip()) for l in rt.read_text("utf-8").splitlines() if l.split("#")[0].strip()}
            for r in roles:
                if slugify(r["role"]) not in allowed_slugs:
                    print(f"Skipping {r['role']}: not listed in roles.txt")
            roles = [r for r in roles if slugify(r["role"]) in allowed_slugs]

    links, good = cfg.get("payment_links") or {}, []
    for r in roles:
        if all(ok((r.get("salary_lpa") or {}).get(l)) for l in LEVELS):
            r["buy_url"] = links.get(slugify(r["role"])) or cfg["payment_link"]
            good.append(r)
        else:
            print(f"Skipping {r.get('role')}: salary numbers incomplete")
    if not good:
        sys.exit("No roles to publish. Run `python agent.py review` (or approve-clean), or use --demo.")
    good.sort(key=lambda role: role["role"].casefold())
    got = []
    if free:  # publish each finished kit as a website page, with a separate PDF download
        for r in good:
            sl = slugify(r["role"])
            kit_html, pdf = Path("kits") / f"{sl}.html", Path("guides") / f"{sl}.pdf"
            if kit_html.exists() and pdf.exists():
                r["kit_url"] = f"/roles/{sl}/launch-kit/"
                got.append((sl, pdf))
            else:
                print(f"No kit yet for {r['role']}: its page will say 'coming soon'. Run: python guides.py build --only \"{r['role']}\"")
    if not sample and not free and "your-payment-link" in cfg["payment_link"]:
        print("WARNING: payment_link in config.json is still the placeholder.")

    base = Path("template.html").read_text("utf-8")
    for marker in ("<!--SEO-->", '<main id="app" tabindex="-1"></main>', "/*CONFIG_START*/", "/*ROLES_START*/"):
        assert marker in base, f"template.html is missing {marker}"
    roles_js = json.dumps(good, ensure_ascii=False).replace("</", "<\\/")
    base = re.sub(r"/\*ROLES_START\*/.*?/\*ROLES_END\*/",
                  lambda m: f"/*ROLES_START*/const ROLES={roles_js};/*ROLES_END*/", base, flags=re.S)

    site, domain, extra = cfg["site_name"], cfg["domain"].rstrip("/"), cfg.get("head_html", "")

    def page(path, title, desc, preset, fallback):
        url = domain + path
        head = (f'<title>{escape(title)}</title>\n<meta name="description" content="{escape(desc, True)}">\n'
                f'<link rel="canonical" href="{url}">\n<meta property="og:type" content="website">\n'
                f'<meta property="og:title" content="{escape(title, True)}">\n'
                f'<meta property="og:description" content="{escape(desc, True)}">\n'
                f'<meta property="og:url" content="{url}">\n<meta property="og:site_name" content="{escape(site, True)}">\n'
                f'<meta name="twitter:card" content="summary">')
        if sample:
            head += '\n<meta name="robots" content="noindex">'  # preview builds never reach Google
        head += ("\n" + extra) if extra else ""
        conf = (f'/*CONFIG_START*/const PRICE={json.dumps(cfg["price"], ensure_ascii=False)},'
                f'PAYMENT_LINK={json.dumps(cfg["payment_link"])},SAMPLE_DATA={"true" if sample else "false"},FREE_MODE={"true" if free else "false"};'
                f'window.PAGE_ROLE={json.dumps(preset)};/*CONFIG_END*/')
        h = base.replace("<!--SEO-->", head)
        h = re.sub(r"/\*CONFIG_START\*/.*?/\*CONFIG_END\*/", lambda m: conf, h, flags=re.S)
        return h.replace('<main id="app" tabindex="-1"></main>', f'<main id="app" tabindex="-1">{fallback}</main>')

    out = Path("dist")
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    if free and got:
        (out / "downloads").mkdir()
        for sl, pdf in got:
            shutil.copy(pdf, out / "downloads" / f"{sl}-launch-kit.pdf")

    li = "".join(f'<li><a href="/roles/{slugify(r["role"])}/">{escape(r["role"])}</a></li>' for r in good)
    home_desc = ("See what careers in India pay at fresher, mid and senior level, which skills each one needs, "
                 "and which companies hire.")
    home = page("/", f"{site}: what Indian careers actually pay", home_desc, "",
                f"<h1>What does your career actually pay?</h1><ul>{li}</ul>")
    (out / "index.html").write_text(home, "utf-8")
    (out / "404.html").write_text(home, "utf-8")

    urls = [(domain + "/", "")]
    for r in good:
        sl, s = slugify(r["role"]), r["salary_lpa"]
        desc = (f"{r['role']} salary in India: fresher {lpa(s['fresher'])}, mid-level {lpa(s['mid'])}, "
                f"senior {lpa(s['senior'])}. Skills, education and companies.")
        fb = (f"<h1>{escape(r['role'])}</h1><p>{escape(r.get('summary', ''))}</p><ul>"
              + "".join(f"<li>{n}: {lpa(s[k])}</li>" for n, k in (("Fresher", "fresher"), ("Mid-level", "mid"), ("Senior", "senior")))
              + "</ul>")
        d = out / "roles" / sl
        d.mkdir(parents=True)
        (d / "index.html").write_text(
            page(f"/roles/{sl}/", f"{r['role']} salary in India, skills and companies | {site}", desc, sl, fb), "utf-8")
        urls.append((f"{domain}/roles/{sl}/", r.get("updated", "")))
        if free and r.get("kit_url"):
            kit_html = Path("kits") / f"{sl}.html"
            kit_dir = d / "launch-kit"
            kit_dir.mkdir()
            kit_page = kit_html.read_text("utf-8").replace(
                "<!--SITE_ACTIONS-->",
                f'<a class="btn quiet kit-back" href="/roles/{sl}/">Back to {escape(r["role"])}</a>'
                f'<a class="btn p kit-download" href="/downloads/{sl}-launch-kit.pdf" download aria-label="Download free PDF">'
                f'<span class="download-wide">Download free PDF</span><span class="download-short">PDF</span></a>',
                1,
            )
            (kit_dir / "index.html").write_text(kit_page, "utf-8")
            urls.append((domain + r["kit_url"], r.get("updated", "")))

    sm = "".join(f"<url><loc>{u}</loc>" + (f"<lastmod>{m}</lastmod>" if m else "") + "</url>" for u, m in urls)
    (out / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sm}</urlset>', "utf-8")
    (out / "robots.txt").write_text(
        "User-agent: *\nDisallow: /\n" if sample else f"User-agent: *\nAllow: /\nDisallow: /downloads/\nSitemap: {domain}/sitemap.xml\n", "utf-8")
    if free:
        print(f"FREE MODE: {len(got)} kit page(s) published with printable PDF downloads in dist/roles/.")
    print(f"Built {len(good)} role page(s) into dist/" + ("  [PREVIEW: hidden from search engines]" if sample else ""))


if __name__ == "__main__":
    import os
    os.chdir(Path(__file__).resolve().parent)
    main()