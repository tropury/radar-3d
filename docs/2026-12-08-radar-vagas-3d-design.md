# Radar de Vagas 3D — Design

## Intenção
Página pessoal hospedada no GitHub Pages que funciona como radar de carreira do Diego
(3D Generalist / ArchViz / visualização de produto — 3ds Max + Corona, Forest Pack, Phoenix FD,
TyFlow, Photoshop, um pouco de Unreal; IA: Magnific, ComfyUI). Objetivo: achar vagas que
paguem em **USD ou EUR** sem precisar caçar manualmente, e acompanhar concursos e eventos da área.

## Objetivos
- Aba **Vagas** atualizada automaticamente todo dia, com as mais relevantes primeiro.
- Aba **Concursos**: render farms, estúdios, eventos — com data, local/online, prazo e link.
- Aba **Eventos**: conferências de 3D/ArchViz (D2, WorldVizFest, 3D London…) incluindo Brasil.

## Não-objetivos
- LinkedIn e Instagram (bloqueiam robôs e proíbem scraping) — fora por enquanto.
- IA para avaliar vagas (usuário escolheu regras fixas, custo zero).
- Backend/servidor, login, banco de dados.

## Anti-objetivos
- Encher a lista de vagas de games, animação de personagem, gerência ou de software que ele não usa.
- Depender de instalação ou manutenção técnica para funcionar.

## Restrições
- Gratuito: GitHub Pages + GitHub Actions.
- Pages no plano grátis é público (URL não indexada, mas acessível com o link).
- Arquivos em `D:\IDENTIDADE VISUAL\PAGINA WEB\02 - Website Vagas` (nunca no G:).
- **V-Ray não entra como palavra-chave** (não usa o software).

## Abordagens consideradas
- **A) Regras fixas (escolhida):** palavras-chave + moeda + pontuação. Grátis, simples, previsível.
- B) IA (Claude API) dando nota contra o perfil — descartada pelo usuário (custo/chave).
- Scraping de LinkedIn/Instagram — descartado (bloqueios e termos de uso).

## Como funciona (decidido)
- `scripts/fetch_jobs.py` (Python, só biblioteca padrão) roda diariamente no GitHub Actions,
  lê fontes públicas (APIs/RSS), filtra por palavras-chave da área, pontua e grava `data/jobs.json`.
- Pontuação: Corona/3ds Max pesam mais; archviz/visualization/product render/CGI;
  Forest Pack, Phoenix, TyFlow, Unreal, Photoshop; bônus remoto e USD/EUR; penalidade/descarte
  para games, character, rigging, gerência.
- Vagas com mais de 45 dias são descartadas; vagas já vistas mantêm a data em que apareceram.
- `data/events.json` e `data/contests.json` são listas curadas (pesquisadas na web), editáveis à mão.
- Site estático (HTML/CSS/JS puro): 3 abas, busca, filtros (moeda, remoto, ferramenta),
  ordenação por nota/data, contagem regressiva de prazos, selo "Brasil".

## Deixado para quem constrói (decisões minhas)
- Lista exata de fontes: apenas as que respondem sem login (verificadas na implementação).
- Visual: escuro, estilo portfólio 3D.
