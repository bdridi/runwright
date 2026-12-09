/* PREVIEW jetable : l'onglet Experiments d'un run tune, nourri d'états factices. Rien de ceci n'est mergé. */
(() => {
const MIN = 60e3, iso = ms => new Date(Date.now() - ms).toISOString();
const T = (n, hypothesis, parent, cand, verdict, reason, extra = {}) => ({n, hypothesis, parent, candidate:cand, verdict, reason, ...extra});
const RW_TRIES = [
  T(1, 'Replace the real sleeps of the monitor tests with a fake clock', [84.7, 1.2], [71.3, 1.0], 'kept', null, {commit:'a41c9e2'}),
  T(2, 'Share one SQLite store per test class instead of one per test', [71.3, 1.0], [64.0, 0.9], 'kept', null, {commit:'7be0d13'}),
  T(3, 'Cache the parsed default config across tests', [64.0, 0.9], [63.6, 1.1], 'reverted', 'noise'),
  T(4, 'Run the test modules in 4 parallel worker processes', [64.0, 0.9], [31.2, 2.8], 'reverted', 'proof', {why:'proof red: 3 tests share a temp dir'}),
  T(5, 'Remove 12 tests duplicated between test_workflow and test_workflow_load', [64.0, 0.9], [61.8, 0.8], 'kept', null, {commit:'c90f4aa', kind:'removal',
    removed:[['test_workflow.TestLoad.test_unknown_node', 'test_workflow_load.TestNodes.test_unknown_node_refused'], ['test_workflow.TestLoad.test_max_on_edge', 'test_workflow_load.TestEdges.test_max_parsed'], ['… 10 more', '']]}),
  T(6, 'Skip the dashboard server tests unless RUNWRIGHT_SLOW is set', [61.8, 0.8], [49.0, 0.7], 'reverted', 'guard', {why:'guard skipped: 0 → 14'}),
  T(7, 'Stub the git subprocess in the worktree tests', [61.8, 0.8], [54.1, 0.9], 'reverted', 'guard', {why:'guard coverage: 91.4 % → 89.7 %'}),
  T(8, 'Build the git fixture repo once per module and clone it per test', [61.8, 0.8], [52.3, 0.9], 'kept', null, {commit:'e2d7b51'}),
  T(9, 'Lower the CI grace wait in tests from 1 s to 0', [52.3, 0.9], [51.9, 1.0], 'reverted', 'noise'),
];
const EVAL_TRIES = [
  T(1, 'Give the onboarding prompt the three refusal examples from the spec', [71.2, 1.4], [76.0, 1.3], 'kept', null, {commit:'3f1a0c8'}),
  T(2, 'Ask for the JSON answer before the explanation', [76.0, 1.3], [76.6, 1.5], 'reverted', 'noise'),
  T(3, 'Relabel case 14 of the eval set as ambiguous', [76.0, 1.3], [79.1, 1.2], 'reverted', 'frozen', {why:'touched a frozen path: evals/onboarding.jsonl'}),
  T(4, 'Name the user\'s plan tier in the system prompt', [76.0, 1.3], [78.5, 1.1], 'kept', null, {commit:'9c2e7d4'}),
];
const STATES = {
  'tune-171': {title:'Tune the proof\'s duration', issue:171, project:'bdridi/runwright', status:'done', node:'cleanup', start:420,
    exp:{status:'converged', score:{metric:'duration', goal:'lower', unit:'s'}, cap:12, baseline:[84.7, 1.2], final:[52.9, 0.9], tries:RW_TRIES,
      guards:[['coverage', '91.4 %', '91.5 %', 'not lower'], ['tests', '1,598', '1,586', 'not lower, unless a removal'], ['skipped', '0', '0', 'not higher']], pr:184}},
  'tune-171-live': {title:'Tune the proof\'s duration', issue:171, project:'bdridi/runwright', status:'running', node:'measure', start:95,
    exp:{status:'running', score:{metric:'duration', goal:'lower', unit:'s'}, cap:12, baseline:[84.7, 1.2], tries:RW_TRIES.slice(0, 5), live:{n:6, hypothesis:RW_TRIES[5].hypothesis, step:'measuring', pair:3, pairs:5},
      guards:[['coverage', '91.4 %', '91.4 %', 'not lower'], ['tests', '1,598', '1,586', 'not lower, unless a removal'], ['skipped', '0', '0', 'not higher']]}},
  'tune-171-baseline': {title:'Tune the proof\'s duration', issue:171, project:'bdridi/runwright', status:'running', node:'baseline', start:6,
    exp:{status:'baseline', score:{metric:'duration', goal:'lower', unit:'s'}, cap:12, tries:[], live:{step:'baseline', pair:2, pairs:5}, guards:[]}},
  'tune-58': {title:'Raise the onboarding eval accuracy', issue:58, project:'FlowNestFR/flownest-api', status:'done', node:'cleanup', start:200,
    exp:{status:'converged', score:{metric:'accuracy', goal:'higher', unit:'%'}, cap:8, baseline:[71.2, 1.4], final:[78.3, 1.2], tries:EVAL_TRIES,
      guards:[['cases', '120', '120', 'equal'], ['p95_ms', '840', '865', 'not higher than +10 %']], pr:61}},
  'tune-23': {title:'Shrink the web bundle', issue:23, project:'bdridi/lumo-app', status:'done', node:'cleanup', start:60,
    exp:{status:'nothing', score:{metric:'bundle', goal:'lower', unit:'kB'}, cap:8, baseline:[412, 0.4], tries:[
      T(1, 'Import date-fns functions one by one', [412, 0.4], [411.8, 0.4], 'reverted', 'noise'),
      T(2, 'Lazy-load the settings page', [412, 0.4], [389, 0.3], 'reverted', 'proof', {why:'proof red: e2e settings flow'}),
      T(3, 'Drop the unused icon set', [412, 0.4], [411.9, 0.3], 'reverted', 'noise')], guards:[['e2e_failures', '0', '0', 'equal']]}},
};
const realFetch = window.fetch.bind(window);
window.fetch = async (url, opts) => {
  const m = String(url).match(/\/api\/run\/(tune-[^?]+)/);
  if (!m || !STATES[decodeURIComponent(m[1])]) return realFetch(url, opts);
  const id = decodeURIComponent(m[1]), s = STATES[id];
  const tpl = await (await realFetch('/api/run/build-1', opts)).json();
  const nodes = ['worktree', 'baseline', ...s.exp.tries.flatMap(t => ['experiment', ...(t.reason === 'frozen' ? ['frozen_check', 'revert'] : t.reason === 'proof' ? ['frozen_check', 'proof', 'revert'] : t.verdict === 'kept' ? ['frozen_check', 'proof', 'measure'] : ['frozen_check', 'proof', 'measure', 'revert']), 'record'])];
  const events = []; let k = 1, t = s.start * MIN;
  for (const node of nodes) { events.push({id:k++, at:iso(t), kind:'node_started', node, data:{}}); t -= MIN * 2; events.push({id:k++, at:iso(t), kind:'node_result', node, data:{result:'ok'}}); }
  const run = {...tpl.run, id, workflow:'tune', family:'building', project:s.project, issue:s.issue, title:s.title, mission:null, owner:'first-mate', mode:'review', node:s.node, status:s.status,
    started_at:iso(s.start * MIN), updated_at:iso(s.status === 'done' ? 3 * MIN : MIN), cost_usd:+(1.4 * (s.exp.tries.length + 1)).toFixed(2)};
  const body = {...tpl, run, events, reports:[], escalation:null, outcome:null, repos:[], issue_cost:null, costs:[{node:'experiment', role:'experimenter', model:'claude-opus-5-5', tokens_in:52000, tokens_out:6100, cache_read:900000, cache_write:70000, usd:run.cost_usd, responses:s.exp.tries.length || 1, at:iso(MIN)}], experiments:s.exp};
  return new Response(JSON.stringify(body), {headers:{'Content-Type':'application/json'}});
};

const css = `
.xp-sum{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:1px;background:var(--line);border:1px solid var(--line);border-radius:12px;overflow:hidden;margin-bottom:14px}
.xp-sum>div{background:var(--card);padding:12px 14px;min-width:0}
.xp-sum small{display:block;font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);font-weight:600}
.xp-sum b{display:block;font-size:22px;font-weight:700;letter-spacing:-.02em;font-variant-numeric:tabular-nums;margin-top:3px}
.xp-sum b em{font-style:normal;font-size:13px;font-weight:500;color:var(--muted)}
.xp-sum span{display:block;font-size:11.5px;color:var(--muted);margin-top:2px}
.xp-sum .gain b{color:var(--ok)} .xp-sum .none b{color:var(--faint)}
.xp-head{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px;margin:0 0 12px;font-size:12.5px;color:var(--muted)}
.xp-head .st{display:inline-flex;align-items:center;gap:7px;font-weight:600;color:var(--fg)}
.xp-head .st i{width:8px;height:8px;border-radius:50%;background:var(--ok)} .xp-head .st.run i{background:var(--run-dot);animation:xppulse 1.6s infinite} .xp-head .st.no i{background:var(--faint)}
@keyframes xppulse{0%{box-shadow:0 0 0 0 rgba(234,179,8,.55)}70%{box-shadow:0 0 0 8px rgba(234,179,8,0)}100%{box-shadow:0 0 0 0 rgba(234,179,8,0)}}
.xp-head a{color:var(--focus)}
.xp-grid{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:14px;margin-bottom:14px}
.xp-box{border:1px solid var(--line);border-radius:12px;padding:12px 14px;background:var(--card);min-width:0}
.xp-box h4{margin:0 0 8px;font-size:12px;font-weight:600;color:var(--muted);letter-spacing:.04em;text-transform:uppercase}
.xp-chart svg{width:100%;height:auto;display:block;overflow:visible}
.xp-chart .ax{stroke:var(--line)} .xp-chart text{fill:var(--muted);font-size:10.5px;font-family:"Geist Mono",ui-monospace,monospace}
.xp-chart .band{fill:var(--ok);opacity:.16} .xp-chart .best{fill:none;stroke:var(--fg);stroke-width:2}
.xp-chart .kept{fill:var(--ok);stroke:var(--card);stroke-width:2} .xp-chart .rev{fill:var(--card);stroke:var(--faint);stroke-width:2} .xp-chart .bad{stroke:var(--bad);stroke-width:2}
.xp-chart .hit{fill:transparent;cursor:default}
.xp-key{display:flex;flex-wrap:wrap;gap:4px 14px;margin-top:8px;font-size:11.5px;color:var(--muted)}
.xp-key i{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px;vertical-align:-1px}
.xp-key .k{background:var(--ok)} .xp-key .r{border:2px solid var(--faint);width:7px;height:7px} .xp-key .x{border-radius:0;background:none;color:var(--bad);font-style:normal;width:auto;height:auto;font-weight:700}
.xp-key .l{border-radius:0;height:2px;width:14px;background:var(--fg);vertical-align:3px}
.xp-guards{width:100%;border-collapse:collapse;font-size:12.5px}
.xp-guards td{padding:6px 0;border-top:1px solid var(--line);vertical-align:top} .xp-guards tr:first-child td{border-top:0}
.xp-guards td:first-child{font-family:"Geist Mono",ui-monospace,monospace} .xp-guards td.v{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.xp-guards small{display:block;color:var(--faint);font-size:11px}
.xp-frozen{margin-top:10px;font-size:11.5px;color:var(--muted)} .xp-frozen code{font-size:11px}
.xp-tries{border:1px solid var(--line);border-radius:12px;overflow:hidden;background:var(--card)}
.xp-row{display:grid;grid-template-columns:34px minmax(0,1fr) 120px 84px 190px 74px;gap:12px;align-items:center;padding:9px 14px;border-top:1px solid var(--line);font-size:13px}
.xp-row:first-child{border-top:0}
.xp-row.h{background:var(--soft);font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);font-weight:600;padding:6px 14px}
.xp-row .n{font-family:"Geist Mono",ui-monospace,monospace;color:var(--faint)} .xp-row .num{text-align:right;font-variant-numeric:tabular-nums}
.xp-row .sc small{display:block;color:var(--faint);font-size:11px}
.xp-row .d.good{color:var(--ok);font-weight:600} .xp-row .d.flat{color:var(--muted)}
.xp-row.rev .hy{color:var(--muted)}
.xp-v{display:inline-flex;align-items:center;gap:6px;font-size:12px;padding:2px 8px;border-radius:99px;font-weight:500;white-space:nowrap}
.xp-v.kept{background:var(--ok-bg);color:var(--ok)} .xp-v.noise{background:var(--soft);color:var(--muted)} .xp-v.broke{background:var(--bad-bg);color:var(--bad)}
.xp-why{display:block;font-size:11px;color:var(--muted);margin-top:3px}
.xp-tag{display:inline-block;margin-left:6px;font-size:11px;padding:0 6px;border-radius:5px;background:var(--q-bg);color:var(--q);font-weight:600;vertical-align:1px}
.xp-rm{margin-top:6px;font-size:11.5px;color:var(--muted)} .xp-rm summary{cursor:pointer;color:var(--focus)} .xp-rm li{font-family:"Geist Mono",ui-monospace,monospace;font-size:11px;margin:3px 0}
.xp-row.live{background:var(--run-bg)} .xp-row.live .xp-v{background:var(--card);color:var(--run)}
.xp-commit{font-family:"Geist Mono",ui-monospace,monospace;font-size:11.5px;color:var(--focus)}
.xp-empty{padding:28px 14px;text-align:center;color:var(--muted);font-size:13px}
.xp-note{font-size:11.5px;color:var(--faint);margin-top:10px}
@media (max-width:760px){
 .xp-sum{grid-template-columns:repeat(2,minmax(0,1fr))} .xp-grid{grid-template-columns:1fr}
 .xp-row.h{display:none}
 .xp-row{grid-template-columns:28px minmax(0,1fr) auto;grid-template-areas:"n hy hy" "n sc v" "n d c";gap:4px 10px}
 .xp-row .n{grid-area:n;align-self:start} .xp-row .hy{grid-area:hy} .xp-row .sc{grid-area:sc;text-align:left} .xp-row .d{grid-area:d;text-align:left} .xp-row .vv{grid-area:v;text-align:right} .xp-row .c{grid-area:c;text-align:right}
}`;
document.head.insertAdjacentHTML('beforeend', `<style>${css}</style>`);

const e = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;'}[c]));
const fmt = (v, u) => u === '%' ? `${v.toFixed(1)} %` : u === 'kB' ? `${v.toFixed(1)} kB` : `${v.toFixed(1)} s`;
const pctOf = (a, b) => (b - a) / a * 100;
function delta(t, goal) {
  const p = pctOf(t.parent[0], t.candidate[0]);
  const good = goal === 'lower' ? p < 0 : p > 0;
  return `<span class="d num ${t.verdict === 'kept' ? 'good' : 'flat'}">${p > 0 ? '+' : '−'}${Math.abs(p).toFixed(1)} %</span>`;
}
function verdict(t) {
  if (t.verdict === 'kept') return `<span class="xp-v kept"><i class="fa-solid fa-check"></i>Kept</span>`;
  if (t.reason === 'noise') return `<span class="xp-v noise">Reverted · within noise</span>`;
  const label = {proof:'proof red', guard:'guard', frozen:'frozen path'}[t.reason];
  return `<span class="xp-v broke"><i class="fa-solid fa-xmark"></i>Reverted · ${label}</span>${t.why ? `<span class="xp-why">${e(t.why.replace(/^[^:]+: /, ''))}</span>` : ''}`;
}
function row(t, x) {
  const removal = t.kind === 'removal' ? `<span class="xp-tag">−12 tests</span><details class="xp-rm"><summary>Removed tests and what covers them</summary><ul>${t.removed.map(([a, b]) => `<li>${e(a)}${b ? ` → ${e(b)}` : ''}</li>`).join('')}</ul></details>` : '';
  return `<div class="xp-row ${t.verdict === 'kept' ? '' : 'rev'}"><span class="n">${t.n}</span><span class="hy">${e(t.hypothesis)}${removal}</span>
    <span class="sc num">${fmt(t.candidate[0], x.score.unit)}<small>vs ${fmt(t.parent[0], x.score.unit)} ± ${t.parent[1]}</small></span>${delta(t, x.score.goal)}
    <span class="vv">${verdict(t)}</span><span class="c num">${t.commit ? `<span class="xp-commit">${t.commit}</span>` : '<span class="faint">—</span>'}</span></div>`;
}
function liveRow(x) {
  const l = x.live;
  return `<div class="xp-row live"><span class="n">${l.n}</span><span class="hy">${e(l.hypothesis)}</span><span class="sc num">…</span><span class="d num">…</span>
    <span class="vv"><span class="xp-v"><i class="fa-solid fa-gauge-high"></i>Measuring · pair ${l.pair} of ${l.pairs}</span></span><span class="c num faint">—</span></div>`;
}
function chart(x) {
  const pts = x.tries, W = 560, H = 200, L = 44, R = 12, Tp = 20, B = 26;
  const vals = [x.baseline[0], ...pts.map(t => t.candidate[0]), ...pts.map(t => t.parent[0])];
  let lo = Math.min(...vals), hi = Math.max(...vals); const pad = (hi - lo) * .12 || 1; lo -= pad; hi += pad;
  const n = Math.max(pts.length, 1), X = i => L + (W - L - R) * i / n, Y = v => Tp + (H - Tp - B) * (hi - v) / (hi - lo);
  let best = x.baseline, path = `M${X(0)},${Y(best[0])}`, band = [];
  band.push([0, best]);
  pts.forEach(t => { if (t.verdict === 'kept') { path += ` H${X(t.n)} V${Y(t.candidate[0])}`; best = t.candidate; band.push([t.n, best]); } });
  path += ` H${X(n)}`;
  const bands = band.map(([i, b], k) => { const to = k + 1 < band.length ? band[k + 1][0] : n; return `<rect class="band" x="${X(i)}" width="${X(to) - X(i)}" y="${Y(b[0] + b[1])}" height="${Y(b[0] - b[1]) - Y(b[0] + b[1])}"/>`; }).join('');
  const ticks = [0, .33, .66, 1].map(f => lo + (hi - lo) * f).map(v => `<line class="ax" x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${L - 6}" y="${Y(v) + 3}" text-anchor="end">${v.toFixed(0)}</text>`).join('');
  const xt = [0, ...pts.map(t => t.n)].map(i => `<text x="${X(i)}" y="${H - 8}" text-anchor="middle">${i === 0 ? 'base' : i}</text>`).join('');
  const dots = pts.map(t => {
    const cx = X(t.n), cy = Y(t.candidate[0]), tip = `<title>Try ${t.n}: ${e(t.hypothesis)} · ${fmt(t.candidate[0], x.score.unit)} · ${t.verdict}${t.reason ? ` (${t.reason})` : ''}</title>`;
    const mark = t.verdict === 'kept' ? `<circle class="kept" cx="${cx}" cy="${cy}" r="5.5"/>`
      : t.reason === 'noise' ? `<circle class="rev" cx="${cx}" cy="${cy}" r="4.5"/>`
      : `<path class="bad" d="M${cx - 4.5},${cy - 4.5}L${cx + 4.5},${cy + 4.5}M${cx + 4.5},${cy - 4.5}L${cx - 4.5},${cy + 4.5}"/>`;
    return `<g>${mark}<circle class="hit" cx="${cx}" cy="${cy}" r="12">${tip}</circle></g>`;
  }).join('');
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Score per try, ${x.score.goal} is better; the line is the best kept state">${ticks}${bands}<path class="best" d="${path}"/>${dots}${xt}
    <text x="${W - R}" y="${Tp - 2}" text-anchor="end">${e(x.score.metric)} (${e(x.score.unit)}) · ${x.score.goal} is better</text></svg>
    <div class="xp-key"><span><i class="l"></i>best kept state</span><span><i class="k"></i>kept</span><span><i class="r"></i>within noise</span><span><i class="x">✕</i>proof, guard or frozen path</span><span><i class="k" style="opacity:.25;border-radius:2px"></i>noise band (± spread)</span></div>`;
}
window.experimentsTab = d => {
  const x = d.experiments, u = x.score.unit, kept = x.tries.filter(t => t.verdict === 'kept').length, rev = x.tries.length - kept;
  if (x.status === 'baseline') return `<div class="xp-head"><span class="st run"><i></i>Measuring the baseline…</span><span>pair ${x.live.pair} of ${x.live.pairs} · ${e(x.score.metric)}, ${x.score.goal} is better · cap ${x.cap} tries</span></div>
    <div class="xp-tries"><div class="xp-empty">No try yet: the first one starts once the baseline is measured.</div></div>`;
  const last = x.final || (x.tries.filter(t => t.verdict === 'kept').pop() || {candidate:x.baseline}).candidate;
  const g = pctOf(x.baseline[0], last[0]), better = x.status !== 'nothing' && kept;
  const head = ({converged:() => `<span class="st"><i></i>Converged</span><span>${x.tries.length} tries of ${x.cap} max · pull request <a href="#">#${x.pr} ↗</a> · gain re-measured base against head</span>`,
    running:() => `<span class="st run"><i></i>Try ${x.live.n} of ${x.cap} max</span><span>${e(x.score.metric)}, ${x.score.goal} is better</span>`,
    nothing:() => `<span class="st no"><i></i>No gain above noise</span><span>${x.tries.length} tries of ${x.cap} max · no pull request</span>`})[x.status]();
  const sum = `<div class="xp-sum"><div><small>Baseline</small><b>${fmt(x.baseline[0], u)} <em>± ${x.baseline[1]}</em></b><span>the base, before any change</span></div>
    <div><small>${x.final ? 'Final' : x.status === 'running' ? 'Best so far' : 'Best'}</small><b>${better ? fmt(last[0], u) : '—'}${better ? ` <em>± ${last[1]}</em>` : ''}</b><span>${x.final ? 'head, measured against the base' : better ? 'last kept try' : 'nothing kept'}</span></div>
    <div class="${better ? 'gain' : 'none'}"><small>Gain</small><b>${better ? `${g > 0 ? '+' : '−'}${Math.abs(g).toFixed(1)} %` : '0 %'}</b><span>${x.score.goal} is better</span></div>
    <div><small>Tries</small><b>${kept} <em>kept</em> · ${rev} <em>reverted</em></b><span>cap ${x.cap}</span></div></div>`;
  const guards = `<div class="xp-box"><h4>Guards · base → ${x.status === 'running' ? 'now' : 'head'}</h4><table class="xp-guards">${x.guards.map(([m, a, b, rule]) => `<tr><td>${e(m)}<small>${e(rule)}</small></td><td class="v">${e(a)} → <b>${e(b)}</b></td></tr>`).join('')}</table>
    <div class="xp-frozen"><i class="fa-solid fa-lock"></i> Frozen: <code>${x.score.unit === '%' ? 'evals/onboarding.jsonl, bench/eval.py' : x.score.unit === 'kB' ? 'scripts/bench-bundle.mjs' : 'tools/bench.py, tools/coverage.py'}</code></div>
    <div class="xp-frozen"><i class="fa-solid fa-shield-halved"></i> Proof green on every kept try</div></div>`;
  const rows = [...x.tries].reverse();
  return `<div class="xp-head">${head}</div>${sum}<div class="xp-grid"><div class="xp-box xp-chart"><h4>Score per try</h4>${chart(x)}</div>${guards}</div>
    <div class="xp-tries"><div class="xp-row h"><span>#</span><span>Hypothesis</span><span class="num">Score</span><span class="num">vs parent</span><span>Verdict</span><span class="num">Commit</span></div>
    ${x.live ? liveRow(x) : ''}${rows.map(t => row(t, x)).join('')}</div>
    <p class="xp-note">Each try is measured against its parent (the best kept state) in the same window, alternately, ${'5'} pairs; kept only above the spread measured then. Newest first.</p>`;
};
})();
