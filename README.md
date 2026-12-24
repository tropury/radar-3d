# Radar 3D

Página pessoal com vagas de 3D (ArchViz e visualização de produto, 3ds Max + Corona) que pagam em USD ou EUR, além de concursos e eventos da área.

## Como funciona

- **Vagas:** `scripts/fetch_jobs.py` roda todo dia às 07:00 (Brasília) pelo GitHub Actions. Ele lê CG Connect, ArtStation, RemoteOK, Remotive, Himalayas, We Work Remotely, Jobicy e os sites de vagas de estúdios (The Boundary, INDG, Journey, OLIVER, Unispace, slantis, Utopia), dá uma nota para cada vaga com regras fixas e grava `data/jobs.json`.
- **Concursos e eventos:** listas editadas à mão em `data/contests.json` e `data/events.json`.
- **Validação:** `scripts/check.py` confere os JSON antes de publicar e barra o que estiver quebrado.

## Editar concursos e eventos

Abra o JSON, copie um item parecido e troque os campos. Datas sempre no formato `AAAA-MM-DD`.
`date_status` / `deadline_status` aceitam: `confirmada`, `a confirmar` ou `contínuo`.
Depois do commit, o Actions roda o validador sozinho.

## Ajustar as regras das vagas

No topo de `scripts/fetch_jobs.py`:
- `CORE_TITLE`: termos que precisam aparecer no título.
- `BLOCK_TITLE` / `BLOCK_COMPANY`: o que é descartado.
- `POINTS`: pontos por ferramenta (Corona, 3ds Max…).
- `STUDIOS`: estúdios lidos direto. Para incluir outro que use Teamtailor, Recruitee, Greenhouse ou Workable, acrescente uma linha.
- `MIN_SCORE` e `MAX_AGE_DAYS`: nota mínima e idade máxima.

## Rodar no PC

```
python scripts/fetch_jobs.py
python scripts/check.py
python -m http.server 8000
```
Depois abra http://localhost:8000
