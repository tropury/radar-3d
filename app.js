// Radar 3D: lê os JSON de data/ e monta as abas. Sem dependências.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const today = new Date(); today.setHours(0, 0, 0, 0);
const parse = (d) => (d ? new Date(d + "T00:00:00") : null);
const days = (d) => Math.round((parse(d) - today) / 864e5);
const fmt = (d) => { const x = parse(d); return x ? `${String(x.getDate()).padStart(2, "0")}/${String(x.getMonth() + 1).padStart(2, "0")}/${x.getFullYear()}` : ""; };
const ago = (d) => { const n = -days(d); return n <= 0 ? "hoje" : n === 1 ? "ontem" : `há ${n} dias`; };

const state = { jobs: [], contests: [], events: [], meta: {}, moeda: "forte", tool: "", ev: "" };

async function load(name) {
  const r = await fetch(`data/${name}.json?t=${Date.now()}`);
  if (!r.ok) throw new Error(name);
  return r.json();
}

// ------------------------------------------------------------ vagas
function jobCard(j) {
  const cls = j.score >= 70 ? "hi" : j.score >= 45 ? "md" : "";
  const isNew = j.first_seen && -days(j.first_seen) <= 3;
  const tags = (j.tags || []).map((t) => `<span class="tag tool">${esc(t)}</span>`).join("");
  const cur = j.currency
    ? `<span class="cur ${j.currency}">${j.currency}<span class="est">${j.currency_source === "estimada" ? "estimada" : "informada"}</span></span>`
    : `<span class="cur none">moeda ?</span>`;
  return `<a class="job" href="${esc(j.url)}" target="_blank" rel="noopener">
    <div class="score ${cls}" title="Nota de compatibilidade">${j.score}</div>
    <div>
      <div class="job-t">${esc(j.title)}</div>
      <div class="job-c">${esc(j.company)}${j.company ? " · " : ""}${esc(j.location)}${j.type ? " · " + esc(j.type) : ""}</div>
      <div class="tags">${isNew ? '<span class="tag new">nova</span>' : ""}${j.remote ? '<span class="tag">remota</span>' : ""}${tags}</div>
    </div>
    <div class="job-r">${cur}${j.salary ? `<div class="salary">${esc(j.salary)}</div>` : ""}<div>${ago(j.posted)}</div><div>${esc(j.source)}</div></div>
  </a>`;
}

function filteredJobs() {
  const q = $("#q").value.trim().toLowerCase();
  const remote = $("#f-remote").checked, onlyNew = $("#f-new").checked;
  let list = state.jobs.filter((j) => {
    if (state.moeda === "forte" && !["USD", "EUR", "GBP"].includes(j.currency)) return false;
    if (["USD", "EUR"].includes(state.moeda) && j.currency !== state.moeda) return false;
    if (state.tool && !(j.tags || []).includes(state.tool)) return false;
    if (remote && !j.remote) return false;
    if (onlyNew && -days(j.first_seen || j.posted) > 7) return false;
    if (q && !`${j.title} ${j.company} ${j.location} ${(j.tags || []).join(" ")}`.toLowerCase().includes(q)) return false;
    return true;
  });
  if ($("#sort").value === "date") list = [...list].sort((a, b) => b.posted.localeCompare(a.posted));
  return list;
}

function renderJobs() {
  const list = filteredJobs();
  $("#l-vagas").innerHTML = list.length ? list.map(jobCard).join("") : `<div class="empty">Nenhuma vaga com esses filtros. Tente "Todas" as moedas.</div>`;
  const semMoeda = state.jobs.filter((j) => !j.currency).length;
  $("#v-hint").textContent = `${list.length} de ${state.jobs.length} vagas.` + (state.moeda === "forte" && semMoeda ? ` ${semMoeda} vagas sem moeda identificada estão escondidas; clique em "Todas" para ver.` : "");
}

// ------------------------------------------------------------ concursos
function badge(status) {
  if (status === "confirmada") return '<span class="badge ok">prazo confirmado</span>';
  if (status === "contínuo") return '<span class="badge cont">mensal · sempre aberto</span>';
  return '<span class="badge tbc">a confirmar</span>';
}
function sortContests(list) {
  const rank = (c) => (c.next_deadline && days(c.next_deadline) >= 0 ? 0 : c.deadline_status === "contínuo" ? 1 : 2);
  return [...list].sort((a, b) => rank(a) - rank(b) || (a.next_deadline || "").localeCompare(b.next_deadline || ""));
}
function contestCard(c) {
  const d = c.next_deadline ? days(c.next_deadline) : null;
  const cd = d !== null && d >= 0 ? `<div class="countdown">${d === 0 ? "fecha hoje" : `faltam ${d} dias`} · ${fmt(c.next_deadline)}</div>` : "";
  return `<article class="card">
    <div class="card-top"><div><h3>${esc(c.name)}</h3><div class="org">${esc(c.organizer)} · ${esc(c.kind)}</div></div>${badge(c.deadline_status)}</div>
    ${cd}
    <p>${esc(c.why)}</p>
    <dl class="kv"><dt>Prêmio</dt><dd>${esc(c.prize)}</dd><dt>Inscrição</dt><dd>${esc(c.entry_fee)}</dd><dt>Software</dt><dd>${esc(c.software)}</dd></dl>
    <div class="links"><a href="${esc(c.url)}" target="_blank" rel="noopener">Ver regulamento →</a></div>
  </article>`;
}

// ------------------------------------------------------------ eventos
function sortEvents(list) {
  const key = (e) => (e.start_date && days(e.end_date || e.start_date) >= 0 ? "0" + e.start_date : e.date_status === "contínuo" ? "1" : "2" + e.name);
  return [...list].sort((a, b) => key(a).localeCompare(key(b)));
}
function eventCard(e) {
  const when = e.start_date ? `${fmt(e.start_date)}${e.end_date ? " a " + fmt(e.end_date) : ""}` : esc(e.expected);
  const d = e.start_date ? days(e.start_date) : null;
  return `<article class="card">
    <div class="card-top"><div><h3>${esc(e.name)}</h3><div class="org">${esc(e.organizer)}</div></div>
      <div style="display:flex;gap:6px;flex-direction:column;align-items:flex-end">${e.brasil ? '<span class="badge br">Brasil</span>' : ""}${badge(e.date_status)}</div></div>
    ${d !== null && d >= 0 ? `<div class="countdown">${d === 0 ? "é hoje" : `em ${d} dias`}</div>` : ""}
    <dl class="kv"><dt>Quando</dt><dd>${when}</dd>${e.start_date && e.expected ? `<dt></dt><dd>${esc(e.expected)}</dd>` : ""}<dt>Onde</dt><dd>${esc(e.city)}, ${esc(e.country)}</dd><dt>Relevância</dt><dd>${esc(e.relevance)}</dd></dl>
    <p>${esc(e.why)}</p>
    <div class="links"><a href="${esc(e.url)}" target="_blank" rel="noopener">Site oficial →</a>${e.instagram ? `<a href="${esc(e.instagram)}" target="_blank" rel="noopener">Instagram →</a>` : ""}</div>
  </article>`;
}
function renderEvents() {
  const list = sortEvents(state.events).filter((e) => !state.ev || (state.ev === "br" ? e.brasil : !e.brasil));
  $("#l-eventos").innerHTML = list.map(eventCard).join("") || `<div class="empty">Nada por aqui.</div>`;
}

function mini(dateStr, title, sub, url, fallback) {
  const x = parse(dateStr);
  const box = x ? `<div class="date"><b>${String(x.getDate()).padStart(2, "0")}</b>${MESES[x.getMonth()]} ${String(x.getFullYear()).slice(2)}</div>` : `<div class="date"><b>·</b>${fallback}</div>`;
  return `<a class="mini" href="${esc(url)}" target="_blank" rel="noopener">${box}<div><div class="mini-t">${esc(title)}</div><div class="mini-s">${esc(sub)}</div></div></a>`;
}

// ------------------------------------------------------------ resumo e fontes
function renderResumo() {
  const forte = state.jobs.filter((j) => ["USD", "EUR"].includes(j.currency));
  const novas = state.jobs.filter((j) => -days(j.first_seen || j.posted) <= 7);
  const corona = state.jobs.filter((j) => (j.tags || []).includes("Corona"));
  const abertos = state.contests.filter((c) => c.deadline_status === "contínuo" || (c.next_deadline && days(c.next_deadline) >= 0));
  $("#stats").innerHTML = [
    [state.jobs.length, "vagas relevantes"], [forte.length, "em USD ou EUR"], [novas.length, "novas nesta semana"],
    [corona.length, "pedem Corona"], [abertos.length, "concursos abertos"],
  ].map(([n, t]) => `<div class="stat"><b>${n}</b><span>${t}</span></div>`).join("");
  const top = [...state.jobs].sort((a, b) => b.score - a.score).slice(0, 6);
  $("#r-vagas").innerHTML = top.length ? top.map(jobCard).join("") : `<div class="empty">Nenhuma vaga ainda. O robô roda todo dia.</div>`;
  $("#r-concursos").innerHTML = sortContests(state.contests).slice(0, 5)
    .map((c) => mini(c.next_deadline, c.name, `${c.deadline_status === "contínuo" ? "mensal" : c.deadline_status} · ${c.prize}`, c.url, c.deadline_status === "contínuo" ? "mensal" : "a conf.")).join("");
  $("#r-eventos").innerHTML = sortEvents(state.events).slice(0, 5)
    .map((e) => mini(e.start_date, e.name, `${e.city}, ${e.country}${e.start_date ? "" : " · " + e.expected}`, e.url, "a conf.")).join("");
}

function renderFontes() {
  const NOMES = { cgconnect: ["CG Connect (Chaos)", "https://cgconnect.chaos.com/jobs"], remoteok: ["RemoteOK", "https://remoteok.com"], remotive: ["Remotive", "https://remotive.com"], himalayas: ["Himalayas", "https://himalayas.app"], wwr: ["We Work Remotely", "https://weworkremotely.com"], jobicy: ["Jobicy", "https://jobicy.com"] };
  const src = state.meta.sources || {};
  $("#l-fontes").innerHTML = Object.entries(NOMES).map(([k, [n, u]]) => {
    const s = src[k];
    const st = !s ? "—" : s.ok ? `<span class="st-ok">ok · ${s.lidas} lidas</span>` : `<span class="st-err">falhou na última coleta</span>`;
    const kept = state.jobs.filter((j) => j.source_key === k).length;
    return `<div class="src"><a href="${u}" target="_blank" rel="noopener">${n}</a><span>${kept} na lista</span>${st}</div>`;
  }).join("");
}

// ------------------------------------------------------------ navegação
function go(tab) {
  $$(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
  $$(".tab").forEach((s) => s.classList.toggle("on", s.id === tab));
  history.replaceState(null, "", "#" + tab);
  window.scrollTo({ top: 0 });
}
document.addEventListener("click", (e) => {
  const t = e.target.closest("[data-tab],[data-go]");
  if (t) { e.preventDefault(); go(t.dataset.tab || t.dataset.go); }
});
function chips(id, key, cb) {
  $(id).addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    $$(`${id} button`).forEach((x) => x.classList.toggle("on", x === b));
    state[key] = b.dataset.v; cb();
  });
}

(async function init() {
  try {
    const [jobs, contests, events] = await Promise.all([load("jobs"), load("contests"), load("events")]);
    state.jobs = jobs.jobs || []; state.meta = jobs; state.contests = contests; state.events = events;
  } catch (err) {
    $("main").insertAdjacentHTML("afterbegin", `<div class="empty" style="margin-top:20px">Não consegui ler os dados (${esc(err.message)}). Se abriu o arquivo direto do disco, use um servidor local ou o GitHub Pages.</div>`);
    return;
  }
  const upd = state.meta.updated ? new Date(state.meta.updated) : null;
  const updTxt = upd ? `Vagas atualizadas em ${upd.toLocaleDateString("pt-BR")} às ${upd.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}` : "";
  $("#stamp").textContent = updTxt; $("#foot-upd").textContent = updTxt;
  $("#c-vagas").textContent = state.jobs.length;
  $("#c-concursos").textContent = state.contests.length;
  $("#c-eventos").textContent = state.events.length;

  renderResumo(); renderJobs(); renderFontes(); renderEvents();
  $("#l-concursos").innerHTML = sortContests(state.contests).map(contestCard).join("");

  ["#q", "#f-remote", "#f-new", "#sort"].forEach((s) => $(s).addEventListener("input", renderJobs));
  chips("#f-moeda", "moeda", renderJobs);
  chips("#f-tool", "tool", renderJobs);
  chips("#f-ev", "ev", renderEvents);
  const h = location.hash.slice(1);
  if (h && $("#" + h)?.classList.contains("tab")) go(h);
})();
