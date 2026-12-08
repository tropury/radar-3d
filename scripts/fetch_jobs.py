"""Coleta vagas de 3D (ArchViz / produto) em fontes publicas, pontua por regras fixas
e grava data/jobs.json. So usa a biblioteca padrao do Python.

Uso: python scripts/fetch_jobs.py
"""
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
OUT = BASE / "data" / "jobs.json"
MAX_AGE_DAYS = 45
MIN_SCORE = 30
UA = {"User-Agent": "Mozilla/5.0 (compatible; radar-vagas-3d/1.0)"}
NOW = datetime.now(timezone.utc)

# ---------------------------------------------------------------- regras

# Pelo menos um destes precisa aparecer no TITULO para a vaga entrar.
CORE_TITLE = [
    r"arch\s?viz", r"archi?tectural visuali[sz]", r"visuali[sz](ation|er|ing) artist",
    r"3d visuali[sz]", r"cgi", r"3d artist", r"3d generalist", r"3d designer",
    r"render(ing)? artist", r"3d render", r"visuali[sz]ation", r"interior visuali[sz]",
    r"product visuali[sz]", r"3ds ?max", r"corona", r"look ?dev", r"lighting artist",
    r"3d modell?er", r"3d environment", r"unreal",
]
# Titulo com isto e descartado.
BLOCK_TITLE = [
    r"\bgame", r"gameplay", r"character", r"rigg", r"\banimator\b", r"engineer", r"developer",
    r"manager", r"\bsales\b", r"business develop", r"marketing", r"recruit", r"\bvp\b",
    r"director", r"\bhead of\b", r"account exec", r"customer", r"\bintern(ship)?\b",
    r"assistant", r"drafter", r"draftsperson", r"roblox", r"\bva\b", r"virtual assistant",
    r"teacher", r"tutor", r"\bdata\b", r"machine learning", r"concept artist", r"\bvfx\b",
    r"\banime\b", r"\bnft\b", r"medical", r"dental",
]
# Empresa com isto no nome e descartada (estudios de jogos).
BLOCK_COMPANY = [r"\bgames?\b", r"gaming", r"interactive"]
# (regex, pontos, rotulo mostrado no site)
POINTS = [
    (r"\bcorona\b", 25, "Corona"),
    (r"3ds ?max|3d studio max", 20, "3ds Max"),
    (r"arch\s?viz|archi?tectural visuali[sz]|archi?tectural render", 20, "ArchViz"),
    (r"product (visuali[sz]|render|cgi)|furniture|interior", 10, "Produto/Interiores"),
    (r"forest ?pack|rail ?clone|itoo", 8, "Forest Pack"),
    (r"unreal", 8, "Unreal"),
    (r"phoenix ?fd|\bphoenix\b", 5, "Phoenix FD"),
    (r"ty ?flow", 5, "TyFlow"),
    (r"photoshop", 3, "Photoshop"),
    (r"comfy ?ui|magnific|stable diffusion|generative ai|ai[- ]assisted", 4, "IA"),
    (r"photoreal", 5, "Fotorrealismo"),
]
TITLE_POINTS = [
    (r"arch\s?viz|visuali[sz]", 25),
    (r"3d artist|3d generalist|cgi|render", 15),
    (r"senior|sr\.?|lead", 3),
]
REMOTE = re.compile(r"remote|anywhere|worldwide|home[- ]based|work from home|remoto", re.I)

EUR_COUNTRIES = ("germany", "france", "spain", "italy", "netherlands", "portugal", "austria",
                 "belgium", "ireland", "finland", "greece", "estonia", "latvia", "lithuania",
                 "slovakia", "slovenia", "croatia", "luxembourg", "malta", "cyprus", "europe",
                 "eu", "berlin", "paris", "madrid", "barcelona", "milan", "amsterdam", "lisbon",
                 "vienna", "munich", "rome", "dublin")
USD_PLACES = ("united states", "usa", "us", "u.s.", "new york", "miami", "los angeles",
              "san francisco", "chicago", "texas", "florida", "california", "seattle", "boston",
              "americas", "north america", "dubai", "uae")
GBP_PLACES = ("united kingdom", "uk", "london", "england", "scotland", "manchester")


def norm(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def detect_currency(text, location, explicit=None):
    """Retorna (moeda, 'informada'|'estimada'|None)."""
    if explicit and explicit.upper() in ("USD", "EUR", "GBP", "CHF", "CAD", "AUD", "BRL"):
        return explicit.upper(), "informada"
    t = text
    if re.search(r"€|\beur\b|\beuros?\b", t, re.I):
        return "EUR", "informada"
    if re.search(r"£|\bgbp\b", t, re.I):
        return "GBP", "informada"
    if re.search(r"\busd\b|us\$|\$\s?\d", t, re.I):
        return "USD", "informada"
    if "países" in location:
        return None, None
    loc = f" {location.lower()} "
    def has(words):
        return any(re.search(rf"(^|[^a-z]){re.escape(w)}([^a-z]|$)", loc) for w in words)
    if has(GBP_PLACES):
        return "GBP", "estimada"
    if has(EUR_COUNTRIES):
        return "EUR", "estimada"
    if has(USD_PLACES):
        return "USD", "estimada"
    return None, None


def score_job(job):
    title = job["title"].lower()
    if any(re.search(p, title) for p in BLOCK_TITLE):
        return None
    if not any(re.search(p, title) for p in CORE_TITLE):
        return None
    if any(re.search(p, job.get("company", "").lower()) for p in BLOCK_COMPANY):
        return None
    full = f"{job['title']} {job.get('tags_raw', '')} {job.get('description', '')}".lower()
    pts, tags = 0, []
    for rx, p in TITLE_POINTS:
        if re.search(rx, title):
            pts += p
    for rx, p, label in POINTS:
        if re.search(rx, full):
            pts += p
            tags.append(label)
    if job.get("remote"):
        pts += 10
    if job.get("currency") in ("USD", "EUR"):
        pts += 10 if job.get("currency_source") == "informada" else 5
    elif job.get("currency") == "GBP":
        pts += 4
    pts += job.pop("source_bonus", 0)
    # 'unreal' sozinho sem nada de archviz/produto costuma ser vaga de jogo
    if tags == ["Unreal"] and "visuali" not in title:
        pts -= 10
    job["tags"] = tags
    job["score"] = max(0, min(100, pts))
    return job


# ---------------------------------------------------------------- fontes

def get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")


def from_cgconnect():
    jobs = []
    for page in (1, 2, 3, 4):
        b = get(f"https://cgconnect.chaos.com/jobs?page={page}")
        blocks = re.split(r'id="job_\d+"', b)[1:]
        if not blocks:
            break
        for blk in blocks:
            m = re.search(r'<h2[^>]*>\s*<a[^>]*href="(/jobs/[^"]+)"[^>]*>(.*?)</a>', blk, re.S)
            if not m:
                continue
            comp = re.search(r'<a[^>]*href="/companies/[^"]+"[^>]*>(.*?)</a>', blk, re.S)
            dt = re.search(r'datetime="([^"]+)"', blk)
            divs = [norm(x) for x in re.findall(r"<div[^>]*>([^<]{2,80})</div>", blk)]
            jtype = next((d for d in divs if re.search(r"full|part|freelance|contract", d, re.I)), "")
            loc = next((d for d in divs if d != jtype), "")
            jobs.append({
                "title": norm(m.group(2)),
                "company": norm(comp.group(1)) if comp else "",
                "url": "https://cgconnect.chaos.com" + m.group(1),
                "location": loc,
                "type": jtype,
                "posted": dt.group(1)[:10] if dt else iso(NOW),
                "source": "CG Connect (Chaos)",
                "source_bonus": 10,  # o site inteiro e de ArchViz
                "max_age": 120,  # publica pouco e as vagas ficam abertas mais tempo
            })
        time.sleep(1)
    return jobs


def from_remoteok():
    data = json.loads(get("https://remoteok.com/api"))
    jobs = []
    for j in data[1:]:
        sal = ""
        if j.get("salary_min"):
            sal = f"USD {j['salary_min']:,}–{j.get('salary_max') or j['salary_min']:,}/ano"
        jobs.append({
            "title": norm(j.get("position")), "company": norm(j.get("company")),
            "url": j.get("url") or f"https://remoteok.com/remote-jobs/{j.get('id')}",
            "location": j.get("location") or "Remote", "type": "",
            "posted": (j.get("date") or iso(NOW))[:10], "salary": sal,
            "description": norm(j.get("description"))[:4000],
            "tags_raw": " ".join(j.get("tags") or []),
            "remote": True, "explicit_currency": "USD" if sal else None,
            "source": "RemoteOK",
        })
    return jobs


def from_remotive():
    data = json.loads(get("https://remotive.com/api/remote-jobs?category=design"))
    return [{
        "title": norm(j["title"]), "company": norm(j.get("company_name")), "url": j["url"],
        "location": j.get("candidate_required_location") or "Remote",
        "type": (j.get("job_type") or "").replace("_", " "),
        "posted": (j.get("publication_date") or iso(NOW))[:10],
        "salary": norm(j.get("salary")), "description": norm(j.get("description"))[:4000],
        "tags_raw": " ".join(j.get("tags") or []), "remote": True, "source": "Remotive",
    } for j in data.get("jobs", [])]


def from_himalayas():
    jobs, seen = [], set()
    for q in ("3d artist", "archviz", "3d visualization", "cgi artist", "3ds max",
              "architectural visualization", "3d generalist", "rendering"):
        data = json.loads(get("https://himalayas.app/jobs/api/search?q=" + urllib.parse.quote(q)))
        for j in data.get("jobs", []):
            url = j.get("applicationLink") or j.get("guid")
            if url in seen:
                continue
            seen.add(url)
            sal = ""
            if j.get("minSalary"):
                sal = f"{j.get('currency') or ''} {int(j['minSalary']):,}–{int(j.get('maxSalary') or j['minSalary']):,}/{j.get('salaryPeriod') or 'ano'}".strip()
            loc = ", ".join(j.get("locationRestrictions") or []) or "Worldwide"
            pub = j.get("pubDate")
            jobs.append({
                "title": norm(j.get("title")), "company": norm(j.get("companyName")), "url": url,
                "location": loc, "type": j.get("employmentType") or "",
                "posted": iso(datetime.fromtimestamp(int(pub), timezone.utc)) if pub else iso(NOW),
                "salary": sal, "description": norm(j.get("description"))[:4000],
                "tags_raw": " ".join(j.get("categories") or []), "remote": True,
                "explicit_currency": j.get("currency"), "source": "Himalayas",
            })
        time.sleep(1)
    return jobs


def from_wwr():
    b = get("https://weworkremotely.com/categories/remote-design-jobs.rss")
    jobs = []
    for it in re.findall(r"<item>(.*?)</item>", b, re.S):
        def tag(n):
            m = re.search(rf"<{n}>(.*?)</{n}>", it, re.S)
            return norm(re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", m.group(1), flags=re.S)) if m else ""
        title = tag("title")
        company, _, role = title.partition(":")
        pub = tag("pubDate")
        try:
            posted = iso(datetime.strptime(pub[:25], "%a, %d %b %Y %H:%M:%S"))
        except ValueError:
            posted = iso(NOW)
        jobs.append({
            "title": role.strip() or title, "company": company.strip() if role else "",
            "url": tag("link"), "location": tag("region") or "Remote", "type": tag("type"),
            "posted": posted, "description": tag("description")[:4000], "remote": True,
            "source": "We Work Remotely",
        })
    return jobs


def from_jobicy():
    data = json.loads(get("https://jobicy.com/api/v2/remote-jobs?count=100&industry=design-multimedia"))
    jobs = []
    for j in data.get("jobs", []):
        sal = ""
        if j.get("annualSalaryMin"):
            sal = f"{j.get('salaryCurrency') or ''} {j['annualSalaryMin']}–{j.get('annualSalaryMax') or ''}/ano".strip()
        jobs.append({
            "title": norm(j.get("jobTitle")), "company": norm(j.get("companyName")), "url": j.get("url"),
            "location": j.get("jobGeo") or "Remote", "type": ", ".join(j.get("jobType") or []),
            "posted": (j.get("pubDate") or iso(NOW))[:10], "salary": sal,
            "description": norm(j.get("jobDescription"))[:4000], "remote": True,
            "explicit_currency": j.get("salaryCurrency"), "source": "Jobicy",
        })
    return jobs


SOURCES = [from_cgconnect, from_remoteok, from_remotive, from_himalayas, from_wwr, from_jobicy]


# ---------------------------------------------------------------- principal

def main():
    old = {}
    if OUT.exists():
        try:
            old = {j["url"]: j for j in json.loads(OUT.read_text(encoding="utf-8")).get("jobs", [])}
        except Exception:
            old = {}

    collected, status = [], {}
    for fn in SOURCES:
        name = fn.__name__.replace("from_", "")
        try:
            got = fn()
            for j in got:
                j["source_key"] = name
            collected += got
            status[name] = {"ok": True, "lidas": len(got)}
        except Exception as e:  # uma fonte fora do ar nao derruba as outras
            status[name] = {"ok": False, "erro": str(e)[:200]}
        print(name, status[name], file=sys.stderr)

    limit = iso(NOW - timedelta(days=MAX_AGE_DAYS))
    result, seen = {}, set()
    for j in collected:
        lim = iso(NOW - timedelta(days=j.pop("max_age", MAX_AGE_DAYS)))
        if not j.get("url") or not j.get("title") or j["posted"] < lim:
            continue
        key = (j["title"].lower(), j["company"].lower())
        if key in seen:
            continue
        seen.add(key)
        places = [x for x in j.get("location", "").split(",") if x.strip()]
        if len(places) > 4:
            j["location"] = f"{len(places)} países (inclui {'Brasil' if 'Brazil' in j['location'] else places[0].strip()})"
        text = f"{j.get('salary', '')} {j.get('description', '')[:1500]}"
        cur, src = detect_currency(text, j.get("location", ""), j.pop("explicit_currency", None))
        j["currency"], j["currency_source"] = cur, src
        j["remote"] = bool(j.get("remote") or REMOTE.search(f"{j['title']} {j.get('location', '')}"))
        j = score_job(j)
        if not j or j["score"] < MIN_SCORE:
            continue
        j["first_seen"] = old.get(j["url"], {}).get("first_seen", iso(NOW))
        j.pop("tags_raw", None)
        desc = j.pop("description", "")
        j["summary"] = desc[:280] + ("…" if len(desc) > 280 else "")
        result[j["url"]] = j

    # vaga antiga que sumiu da fonte mas ainda e recente continua na lista
    for url, j in old.items():
        if url not in result and j.get("posted", "") >= (limit if j.get("source_key") != "cgconnect" else iso(NOW - timedelta(days=120))) and not status.get(j.get("source_key", ""), {}).get("ok", True):
            result[url] = j

    jobs = sorted(result.values(), key=lambda x: x["posted"], reverse=True)
    jobs.sort(key=lambda x: x["score"], reverse=True)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({
        "updated": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": status,
        "jobs": jobs,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(jobs)} vagas gravadas em {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()
