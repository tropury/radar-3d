"""Confere os JSON de data/ antes de publicar. Sai com erro se algo estiver quebrado.
Uso: python scripts/check.py
(Ideia aproveitada do radar da HStudio.)"""
import json
import re
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
REQ = {
    "events": ["name", "organizer", "city", "country", "date_status", "url", "relevance", "why"],
    "contests": ["name", "organizer", "url", "kind", "deadline_status", "entry_fee", "prize", "why"],
}
STATUS = {"confirmada", "a confirmar", "contínuo"}


def main():
    erros, avisos = [], []
    dados = {}
    for f in sorted(DATA.glob("*.json")):
        try:
            dados[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:
            erros.append(f"{f.name}: JSON inválido ({e})")

    for nome, campos in REQ.items():
        lista = dados.get(nome)
        if not isinstance(lista, list):
            erros.append(f"{nome}.json ausente ou não é lista")
            continue
        for i, item in enumerate(lista):
            rot = f"{nome}[{i}] ({item.get('name')})"
            for c in campos:
                if not item.get(c):
                    erros.append(f"{rot} sem '{c}'")
            for k, v in item.items():
                if (k == "url" or k == "instagram") and v and not str(v).startswith("http"):
                    erros.append(f"{rot}.{k} inválida: {v}")
                if (k.endswith("date") or k == "next_deadline") and v and not DATE.match(str(v)):
                    erros.append(f"{rot}.{k} fora do formato AAAA-MM-DD: {v}")
            st = item.get("date_status") or item.get("deadline_status")
            if st not in STATUS:
                erros.append(f"{rot} status inválido: {st} (use {', '.join(sorted(STATUS))})")
            if st == "confirmada" and not (item.get("start_date") or item.get("next_deadline")):
                erros.append(f"{rot} está 'confirmada' mas não tem data")

    jobs = dados.get("jobs")
    if not isinstance(jobs, dict) or not isinstance(jobs.get("jobs"), list):
        erros.append("jobs.json ausente ou sem a lista 'jobs'")
    else:
        for i, j in enumerate(jobs["jobs"]):
            for c in ("title", "url", "posted", "score", "source"):
                if j.get(c) in (None, ""):
                    erros.append(f"jobs[{i}] sem '{c}'")
        if not jobs["jobs"]:
            avisos.append("nenhuma vaga na lista")
        falhas = [k for k, v in jobs.get("sources", {}).items() if not v.get("ok")]
        if falhas:
            avisos.append(f"fontes que falharam na última coleta: {', '.join(falhas)}")

    for a in avisos:
        print("AVISO:", a)
    for e in erros:
        print("ERRO:", e)
    if erros:
        sys.exit(1)
    print("OK:", {k: len(v) if isinstance(v, list) else len(v.get("jobs", [])) for k, v in dados.items()})


if __name__ == "__main__":
    main()
