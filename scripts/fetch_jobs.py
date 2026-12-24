"""Coleta vagas de 3D (ArchViz / produto) em fontes publicas, pontua por regras fixas
e grava data/jobs.json. So usa a biblioteca padrao do Python.

Uso: python scripts/fetch_jobs.py
"""
import html
import json
import re
import socket
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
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
OTHER_DOLLARS = {"new zealand": "NZD", "australia": "AUD", "canada": "CAD", "singapore": "SGD", "hong kong": "HKD"}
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
    if re.search(r"\busd\b|\bus\$", t, re.I):
        return "USD", "informada"
    if re.search(r"\$\s?\d", t):
        # "$" sozinho e a moeda local em paises com dolar proprio
        for place, cur in OTHER_DOLLARS.items():
            if place in location.lower():
                return cur, "informada"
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

# Tenta IPv4 antes: onde o IPv6 nao funciona, o Python esperaria cada endereco falhar.
_getaddrinfo = socket.getaddrinfo
socket.getaddrinfo = lambda *a, **k: sorted(_getaddrinfo(*a, **k), key=lambda r: r[0] != socket.AF_INET)


def get(url, timeout=15, total=60):
    """Baixa a pagina. `total` corta sites que respondem aos pouquinhos sem nunca acabar."""
    end = time.monotonic() + total
    req = urllib.request.Request(url, headers=UA)
    parts = []
    with urllib.request.urlopen(req, timeout=timeout) as r:
        while chunk := r.read1(65536):
            parts.append(chunk)
            if time.monotonic() > end:
                raise TimeoutError(f"passou de {total}s")
    return b"".join(parts).decode("utf-8", errors="replace")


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


def from_artstation():
    jobs = []
    for page in range(1, 6):
        data = json.loads(get(f"https://www.artstation.com/api/v2/jobs/public/jobs.json?page={page}&per_page=50"))
        rows = data.get("data", [])
        for j in rows:
            desc = norm(f"{j.get('description') or ''} {j.get('skills') or ''}")
            # o site e quase todo de jogos: so passa o que nao fala de jogos
            if re.search(r"\bgam(e|es|ing|eplay)\b", f"{j['title']} {desc} {j.get('about') or ''}", re.I):
                continue
            sr = j.get("salary_range") or {}
            sal = ""
            if sr.get("min_salary"):
                periodo = {"one_time": "projeto", "yearly": "ano", "monthly": "mês", "hourly": "hora"}.get(sr.get("period"), sr.get("period") or "")
                sal = f"{sr.get('currency') or ''} {sr['min_salary']:,}" + (f"–{sr['max_salary']:,}" if sr.get("max_salary") else "+") + f"/{periodo}"
            locs = [(x.get("locality") or {}).get("country_name") or "" for x in j.get("recruitment_localities") or []]
            jobs.append({
                "title": norm(j["title"]), "company": norm(j.get("company_name")),
                "url": f"https://www.artstation.com/jobs/{j['hash_id']}",
                "location": ", ".join(dict.fromkeys(x for x in locs if x)) or ("Remote" if j.get("work_remotely") else ""),
                "type": (j.get("job_type") or "").replace("_", " "),
                "posted": j["created_at"][:10], "salary": sal, "description": desc[:4000],
                "remote": bool(j.get("work_remotely")),
                "explicit_currency": sr.get("currency") if sal else None, "source": "ArtStation",
            })
        if len(rows) < 50:
            break
        time.sleep(1)
    return jobs


# ---- estudios: leem a API publica do sistema de vagas de cada um.
# Para incluir outro estudio, acrescente uma linha em STUDIOS.

def read_recruitee(slug, name):
    jobs = []
    for j in json.loads(get(f"https://{slug}.recruitee.com/api/offers/"))["offers"]:
        sal = j.get("salary") or {}
        txt = f"{sal.get('currency') or ''} {sal['min']}–{sal.get('max') or ''}/{sal.get('period') or ''}" if sal.get("min") else ""
        jobs.append({
            "title": norm(j["title"]), "url": j["careers_url"],
            "location": ", ".join(x for x in (j.get("city"), j.get("country")) if x),
            "type": "banco de talentos" if "talent pool" in j["title"].lower() else "",
            "posted": (j.get("published_at") or j["created_at"])[:10], "salary": txt,
            "description": norm(f"{j.get('description') or ''} {j.get('requirements') or ''}"),
            "remote": bool(j.get("remote")), "explicit_currency": sal.get("currency") if txt else None,
        })
    return jobs


def read_teamtailor(host, name):
    jobs = []
    root = ET.fromstring(get(f"https://{host}.teamtailor.com/jobs.rss"))
    for it in root.iter("item"):
        locs = []
        for loc in it.findall(".//{*}location"):
            locs += [e.text.strip() for tag in ("{*}city", "{*}country") for e in loc.findall(tag) if e.text]
        jobs.append({
            "title": norm(it.findtext("title")), "url": it.findtext("link").strip(),
            "location": ", ".join(dict.fromkeys(locs)), "type": "",
            "posted": iso(parsedate_to_datetime(it.findtext("pubDate"))),
            "description": norm(it.findtext("description")),
            "remote": it.findtext("remoteStatus") == "fully",
        })
    return jobs


def read_greenhouse(slug, name):
    return [{
        "title": norm(j["title"]), "url": j["absolute_url"],
        "location": norm((j.get("location") or {}).get("name")), "type": "",
        "posted": (j.get("first_published") or j["updated_at"])[:10],
        "description": norm(html.unescape(j.get("content") or "")),
    } for j in json.loads(get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"))["jobs"]]


def read_workable(slug, name):
    return [{
        "title": norm(j["title"]), "url": j["url"],
        "location": ", ".join(x for x in (j.get("city"), j.get("country")) if x),
        "type": j.get("employment_type") or "",
        "posted": (j.get("published_on") or j["created_at"])[:10],
        "description": norm(j.get("description")), "remote": bool(j.get("telecommuting")),
    } for j in json.loads(get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true"))["jobs"]]


STUDIO_MAX_AGE = 365  # a API so lista vaga ainda aberta, entao a idade importa menos
STUDIOS = [
    # (leitor, identificador, nome, site)
    (read_teamtailor, "theboundary", "The Boundary", "https://theboundary.teamtailor.com/jobs"),
    (read_recruitee, "indg", "INDG", "https://jobs.indg.com"),
    (read_greenhouse, "journey", "Journey", "https://job-boards.greenhouse.io/journey"),
    (read_greenhouse, "oliver", "OLIVER", "https://job-boards.greenhouse.io/oliver"),
    (read_greenhouse, "unispace", "Unispace", "https://job-boards.greenhouse.io/unispace"),
    (read_teamtailor, "slantis.na", "slantis", "https://slantis.na.teamtailor.com/jobs"),
    (read_workable, "utopia-life-worth-living", "Utopia", "https://apply.workable.com/utopia-life-worth-living/"),
]


def studio_source(reader, slug, name):
    def run():
        jobs = reader(slug, name)
        for j in jobs:
            j.update(company=name, source=f"{name} (site do estúdio)", max_age=STUDIO_MAX_AGE,
                     description=j["description"][:4000])
        return jobs
    return run


# (chave, nome, site, funcao). Estudios primeiro: se a mesma vaga aparecer
# tambem num agregador, fica o link direto do estudio.
SOURCES = [(slug, name, site, studio_source(rd, slug, name)) for rd, slug, name, site in STUDIOS] + [
    ("cgconnect", "CG Connect (Chaos)", "https://cgconnect.chaos.com/jobs", from_cgconnect),
    ("artstation", "ArtStation", "https://www.artstation.com/jobs", from_artstation),
    ("remoteok", "RemoteOK", "https://remoteok.com", from_remoteok),
    ("remotive", "Remotive", "https://remotive.com", from_remotive),
    ("himalayas", "Himalayas", "https://himalayas.app", from_himalayas),
    ("wwr", "We Work Remotely", "https://weworkremotely.com", from_wwr),
    ("jobicy", "Jobicy", "https://jobicy.com", from_jobicy),
]
STUDIO_KEYS = {slug for _, slug, _, _ in STUDIOS}
KEEP_DAYS = {"cgconnect": 120, **dict.fromkeys(STUDIO_KEYS, STUDIO_MAX_AGE)}


# ---------------------------------------------------------------- principal

def job_key(j):
    return j["title"].lower(), j["company"].lower()


def main():
    old = {}
    if OUT.exists():
        try:
            old = {j["url"]: j for j in json.loads(OUT.read_text(encoding="utf-8")).get("jobs", [])}
        except Exception:
            old = {}

    collected, status = [], {}
    old_keys = {job_key(j): j for j in old.values()}
    with ThreadPoolExecutor(len(SOURCES)) as pool:  # cada fonte e um site diferente
        running = [(src, pool.submit(src[3])) for src in SOURCES]
        for (name, label, site, _), task in running:
            status[name] = {"nome": label, "site": site}
            try:
                got = task.result()
                for j in got:
                    j["source_key"] = name
                collected += got
                status[name].update(ok=True, lidas=len(got))
            except Exception as e:  # uma fonte fora do ar nao derruba as outras
                status[name].update(ok=False, erro=str(e)[:200])
            print(name, status[name], file=sys.stderr)

    result, seen = {}, {}
    for j in collected:
        lim = iso(NOW - timedelta(days=j.pop("max_age", MAX_AGE_DAYS)))
        if not j.get("url") or not j.get("title") or j["posted"] < lim:
            continue
        key = job_key(j)
        # o mesmo cargo em outra cidade do mesmo estudio e outra vaga; no resto e repeticao
        if key in seen and not (seen[key] == j["source_key"] and j["source_key"] in STUDIO_KEYS):
            continue
        seen.setdefault(key, j["source_key"])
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
        j["first_seen"] = (old.get(j["url"]) or old_keys.get(key) or {}).get("first_seen", iso(NOW))
        j.pop("tags_raw", None)
        desc = j.pop("description", "")
        j["summary"] = desc[:280] + ("…" if len(desc) > 280 else "")
        result[j["url"]] = j

    # vaga antiga que sumiu da fonte mas ainda e recente continua na lista
    for url, j in old.items():
        src = j.get("source_key", "")
        lim = iso(NOW - timedelta(days=KEEP_DAYS.get(src, MAX_AGE_DAYS)))
        if (not status.get(src, {}).get("ok", True) and url not in result
                and job_key(j) not in seen and j.get("posted", "") >= lim):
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
