/* Fake data for the Runwright dashboard preview. Throwaway. Shapes follow the real /api/*; NEW fields are marked "NEW". */
(() => {
const MIN = 60e3, HOUR = 3600e3;
const iso = ms => new Date(Date.now() - ms).toISOString();
const params = new URLSearchParams(location.search);
const STATE = params.get('state') || 'busy-machine';

/* --- projects: alias = registry key (NEW: `aliases` in /api/overview) -------------------------------------------- */
const PROJECTS = [
  ['flownest', 'FlowNestFR/flownest-specs', {building:2, shaping:2}],
  ['antimurphy', 'bdridi/anti-murphy', {building:3, shaping:2}],
  ['runwright', 'bdridi/runwright', {building:2, shaping:2}],
  ['tether', 'bdridi/tether', {building:2, shaping:2}],
  ['ballet', 'bdridi/ballet-v2', {building:2, shaping:1}],
  ['atelier', 'bdridi/atelier-web', {building:2, shaping:2}],
  ['lumo', 'bdridi/lumo-app', {building:2, shaping:2}],
  ['harbor', 'acme-labs/harbor-api', {building:1, shaping:1}],
];
const full = alias => PROJECTS.find(p => p[0] === alias)[1];

/* --- runs ------------------------------------------------------------------------------------------------------- */
const FAM = {shape:'shaping', frame:'shaping', qualify:'shaping', build:'building', heal:'building', quick:'building', 'strict-quick':'building', improve:'building'};
const FLOW_OF = w => FLOWS[w] || FLOWS.shape;
const ROLE_NODES_COST = {architect:'claude-opus-5-5', developer:'claude-sonnet-5-5', reviewer:'claude-opus-5-5', product:'claude-opus-5-5', diagnoser:'claude-sonnet-5-5'};
let seq = 1000;
function run(o) {
  const r = {id:o.id, workflow:o.workflow, family:FAM[o.workflow], project:full(o.project), issue:o.issue ?? null, request:o.request ?? null, mission:o.mission ?? null,
    owner:o.owner || 'first-mate', mode:o.mode || 'full', node:o.node, status:o.status, started_at:iso(o.start), updated_at:iso(o.end ?? Math.min(o.start, 2 * MIN)),
    title:o.title ?? null, roles:o.roles || null, worker:o.worker || null, escalation:o.escalation || null, priced:3};
  r.cost_usd = o.roles ? Object.values(o.roles).reduce((a, b) => a + b, 0) : o.cost ?? 1;
  return r;
}
const LIVE = {
  shape1:run({id:'shape-req-1bd5', workflow:'shape', project:'runwright', request:'UI improvements: sidebar, branding, menu, sailing mode, cost per role, run statuses, mission voyage', title:'UI improvements: sidebar, branding, menu, sailing, cost per role', owner:'director', mode:'interactive',
    node:'frame', status:'running', start:52 * MIN, worker:{kind:'agent', role:'product'}, cost:1.07}),
  sq136:run({id:'strict-quick-136-fc2f', workflow:'strict-quick', project:'runwright', issue:136, title:'Ship a minimal default values.md and make values overridable by layer', mode:'review',
    node:'wait_ci', status:'escalated', start:36 * MIN, end:6 * MIN, worker:{kind:'director', holder:'first-mate', what:'wait_ci · no checks'},
    roles:{architect:0.85, developer:1.75, reviewer:0.80, 'first-mate':0.25},
    escalation:{holder:'first-mate', cause:'wait_ci.no_checks', node:'wait_ci', at:iso(6 * MIN), context:"node wait_ci returned 'no_checks'", tried:{passes:2}, recommendation:'Check the repo has a CI workflow on this branch, then run `runwright remedy` with retry.'}}),
  b73:run({id:'build-73-3ae2', workflow:'build', project:'flownest', issue:73, title:'retirement-age-by-birth-year · Retirement age follows the birth year', node:'review', status:'running', start:41 * MIN, worker:{kind:'agent', role:'reviewer'},
    mission:'FlowNestFR/flownest-specs:CAP-007 · Sourced assumptions', owner:'captain:FlowNestFR/flownest-specs:CAP-007 · Sourced assumptions', cost:3.2}),
  h21:run({id:'heal-21-9c0d', workflow:'heal', project:'antimurphy', issue:21, title:'Sync fails when the calendar has an all-day event', node:'wait_ci', status:'waiting', start:19 * MIN, worker:{kind:'script', node:'wait_ci'}, cost:0.9}),
  b112:run({id:'build-112-7a1e', workflow:'build', project:'tether', issue:112, title:'Goodnight ritual can be closed by either partner', node:'plan', status:'running', start:8 * MIN, worker:{kind:'agent', role:'architect'}, cost:0.6}),
  b44:run({id:'build-44-b7f3', workflow:'build', project:'lumo', issue:44, title:'Daily reminder respects quiet hours', node:'plan_gate', status:'escalated', start:27 * MIN, end:3 * MIN, mode:'review',
    worker:{kind:'director', holder:'director', what:'plan gate'}, roles:{architect:1.4, 'first-mate':0.1},
    escalation:{holder:'director', cause:'gate.plan', node:'plan_gate', at:iso(3 * MIN), context:'The plan is written on #44 and waits for the director before any code is written.', tried:{}, recommendation:'Read the plan on #44, then approve it or ask for a revision.'}}),
  b9:run({id:'build-9-d210', workflow:'build', project:'harbor', issue:9, title:'Paginate the invoices endpoint', node:'code', status:'running', start:14 * MIN, worker:{kind:'agent', role:'developer'}, cost:1.35}),
  q57:run({id:'qualify-57-e5c1', workflow:'qualify', project:'atelier', issue:57, title:'Checkout button stays disabled after a coupon error', node:'draft', status:'running', start:4 * MIN, worker:{kind:'agent', role:'product'}, cost:0.3}),
};
/* siblings of issue #136: the issue cost block sums them (NEW: roles split per run) */
const SIBLINGS = [
  run({id:'shape-136-a1b2', workflow:'shape', project:'runwright', issue:136, title:'Ship a minimal default values.md and make values overridable by layer', node:'publish', status:'done', start:30 * HOUR, end:29 * HOUR,
    roles:{product:0.85, architect:0.45, 'first-mate':0.10}, owner:'director', mode:'interactive'}),
  run({id:'heal-136-c3d4', workflow:'heal', project:'runwright', issue:136, title:'Ship a minimal default values.md and make values overridable by layer', node:'home_cleanup', status:'failed', start:3 * HOUR, end:2.6 * HOUR,
    roles:{diagnoser:0.30, developer:0.70, reviewer:0.25, 'first-mate':0.10}}),
];
const TITLES = ['Rename the export button', 'Cache the exchange rates', 'Retry on 502 from the payments gateway', 'Dark mode for the settings page', 'Fix the off-by-one in the pager', 'Document the webhook payloads',
  'Split the onboarding into two steps', 'Add a health endpoint', 'Stop logging the access token', 'Faster cold start', 'Handle the empty state of the inbox', 'Add keyboard shortcuts to the board'];
function history() {
  const out = [], wfs = ['build', 'build', 'heal', 'build', 'shape', 'qualify', 'improve', 'quick', 'build', 'heal'];
  const st = ['done', 'done', 'done', 'failed', 'done', 'parked', 'done', 'done', 'failed', 'done'];
  for (let i = 0; i < 34; i++) {
    const p = PROJECTS[(i * 3) % PROJECTS.length][0], w = wfs[i % wfs.length], s = st[(i * 7) % st.length], n = 100 + i * 3;
    const f = FLOW_OF(w), last = f.nodes[f.nodes.length - 1].name;
    out.push(run({id:`${w}-${n}-${(i * 2654435761 >>> 0).toString(16).slice(0, 4)}`, workflow:w, project:p, issue:FAM[w] === 'shaping' && i % 2 ? undefined : n, request:FAM[w] === 'shaping' && i % 2 ? TITLES[i % TITLES.length] : undefined,
      title:TITLES[i % TITLES.length], node:s === 'done' ? last : f.nodes[Math.min(4, f.nodes.length - 1)].name, status:s, start:(2 + i * 1.7) * HOUR, end:(1.6 + i * 1.7) * HOUR, cost:1 + (i * 37 % 60) / 10}));
  }
  if (STATE === 'busy-machine') out.push(run({id:'build-23-0f1e', workflow:'build', project:'runwright', node:'home_cleanup', status:'done', start:230 * HOUR, end:229 * HOUR, cost:2.2, title:null}));
  return out;
}

/* --- missions ---------------------------------------------------------------------------------------------------- */
const MKEY = 'FlowNestFR/flownest-specs:CAP-007 · Sourced assumptions';
const ISSUES = [[70, 'market-returns', 'Market returns follow the official statistics'], [71, 'sourced-engine-values', 'Every engine value carries its source'], [72, 'assumptions', 'The assumptions behind the trajectory'],
  [73, 'retirement-age-by-birth-year', 'Retirement age follows the birth year'], [74, 'unemployment-allowance-rule', 'Unemployment allowance follows the insurer’s rules'],
  [75, 'capital-taxes-2026', 'Capital taxes and the 2026 property tax'], [76, 'household-expenses-from-income', 'Household expenses follow income']];
const RUNID = {70:'build-70-54b6', 71:'build-71-a4e2', 72:'build-72-a3e3', 73:'build-73-3ae2', 74:'build-74-907d', 75:'build-75-7574', 76:'build-76-bcd7'};
function mission(variant) {
  const doneN = {start:0, underway:3, complete:7}[variant];
  const programme = ISSUES.map(([n, slug, t], i) => {
    const state = i < doneN ? 'done' : (variant === 'underway' && i === doneN ? 'running' : 'todo');
    return {issue:n, title:`${slug} · ${t}`, key:null, source:'milestone', blocked_by:[], run:state === 'todo' ? null : RUNID[n], workflow:state === 'todo' ? null : 'build', node:state === 'running' ? 'review' : state === 'done' ? 'home_cleanup' : null, worker:state === 'running' ? {kind:'agent', role:'reviewer'} : null, state};
  });
  const runs = programme.filter(r => r.run).map(r => ({id:r.run, workflow:'build', family:'building', issue:r.issue, node:r.node, status:r.state === 'done' ? 'done' : 'running', started_at:iso((8 - r.issue % 70) * HOUR), updated_at:iso(MIN)}));
  const alone = variant === 'start' ? [] : [
    {id:6885, run:'build-72-a3e3', at:iso(5 * HOUR), node:'worktree', data:{remedy:'retry', instruction:null}},
    {id:6890, run:'build-71-a4e2', at:iso(9 * HOUR), node:'publish', data:{remedy:'resume', instruction:'#72 is merged: go on with #73'}}];
  return {id:MKEY, project:full('flownest'), milestone:'CAP-007 · Sourced assumptions', captain:'captain:' + MKEY, status:variant === 'complete' ? 'closed' : 'active', budget_usd:120,
    spent_usd:{start:0, underway:40, complete:87.91}[variant], report:variant === 'complete' ? '## Delivered\n\nAll 7 issues, closed, in the order of the orders, each with workflow `build`, trust `full`.\n\n## Decided alone\n\n- Retried #72 after a GitHub rate limit.\n- Added Blocked-by links to enforce the order.' : null,
    started_at:iso(variant === 'start' ? 3 * MIN : 46 * HOUR), updated_at:iso(MIN),
    orders:{objective:'Deliver #70 to #76, in order', workflow:'build', workflows:['build'], trust:'full'},
    objective:'Deliver the issues of this milestone (#70 to #76, sourced assumptions), nothing beyond them, in the proposed order: #70, then #71 (slice A before slice B), then #72 alongside slice B, then #73, #74, #75 and #76 one after the other to avoid conflicts on the YAML files and on Camille’s snapshot. Follow each issue’s framing note for the technical choices, and for #72 follow the mock-ups of the preview/assumptions branch of flownest-web.',
    runs, phases:{shaping:[], building:runs}, programme, progress:{done:doneN, total:7}, decided_alone:alone,
    /* NEW: the captain's card */
    captain_card:{name:'Captain of CAP-007', model:'opus', orders_line:'Deliver #70–#76 in the proposed order, one after the other on the YAML files.',
      never:['merge without a green proof', 'contradict the validated spec', 'leave the mission\u2019s objective', 'exceed the mission\u2019s budget'],
      orders_charter:['launch the issues one at a time, in the proposed order'],
      decided_alone_count:alone.length}};
}

/* --- doctor: the content of ~/.runwright/doctor.json, `Check(status, scope, name, detail, fix)` as doctor.py writes it (ADR 0003) ------- */
const ck = (status, scope, name, detail, fix = '') => ({status, scope, name, detail, fix});
function doctor(alert, projects) {
  const M = 'machine', T = n => 'term_' + n;
  const checks = [ck('ok', M, 'tool git', 'git version 2.47.1'), ck('ok', M, 'tool python3', 'Python 3.15.2'), ck('ok', M, 'tool gh', 'gh version 2.63.0 (2026-11-18)'), ck('ok', M, 'tool claude', '2.1.4 (Claude Code)'), ck('ok', M, 'tool orca', 'orca 1.4.2'),
    ck('ok', M, 'gh auth', 'logged in'), ck('ok', M, 'home', '/Users/bilel/.runwright'), ck('ok', M, 'launcher', '/Users/bilel/.local/bin/runwright'),
    alert ? ck('warning', M, 'version', 'installed 0.34.0, running 0.33.2', 'runwright upgrade') : ck('ok', M, 'version', '0.34.0'),
    ck('ok', M, 'terminal first-mate', 'alive (' + T('b6bac20e-d2dc-42f3') + ')'), ck('ok', M, 'terminal monitor', 'alive (' + T('b72c9bd8-f713-407f') + ')'), ck('ok', M, 'terminal dashboard', 'alive (' + T('e222b1a5-8749-4094') + ')'),
    ck('ok', M, 'mailbox first-mate', 'readable'), ck('ok', M, 'mailbox captain:FlowNestFR/flownest-specs:CAP-007 · Sourced assumptions', 'readable'),
    ck('ok', M, 'captain CAP-007 · Sourced assumptions', 'alive (' + T('2f7a91c4-5b0e-41d8') + ')')];
  for (const [alias, name] of projects) {
    const repo = name.split('/').pop();
    checks.push(ck('ok', alias, 'registry', '/Users/bilel/Workspace/' + repo), ck('ok', alias, 'config', 'loaded'), ck('ok', alias, 'capacity', 'building 2/10, shaping 2/10'), ck('ok', alias, 'triggers', '6 cells'), ck('ok', alias, 'workflows', '8 valid'),
      ck('ok', alias, 'roles', '3 role file(s)'), ck('ok', alias, 'philosophy', '4 rule(s), 2 meditation(s)'), ck('ok', alias, 'repo ' + repo, '/Users/bilel/Workspace/' + repo),
      alert && alias === 'antimurphy' ? ck('failing', alias, 'queue field Runwright Status', 'lacks to-approve, approved', 'add the option(s) in the owner’s issue field settings on GitHub') : ck('ok', alias, 'queue field Runwright Status', 'present'),
      ck('ok', alias, 'queue field Runwright Size', 'present'), ck('ok', alias, 'queue field Runwright Trust', 'present'),
      ck('ok', alias, 'ci secrets ' + repo, 'no secret used'));
  }
  return {captured_at:iso(4 * MIN), checks};
}

/* --- the state -------------------------------------------------------------------------------------------------- */
function make(name) {
  const quiet = name === 'quiet-docked', docking = name === 'docking';
  const projects = quiet ? PROJECTS.slice(0, 3) : PROJECTS;
  const variant = name === 'mission-start' ? 'start' : name === 'mission-complete' ? 'complete' : 'underway';
  let live = quiet ? [] : docking ? [LIVE.b73, LIVE.h21] : Object.values(LIVE);
  if (name === 'mission-start' || name === 'mission-complete') live = live.filter(r => r.id !== 'build-73-3ae2');
  const missions = quiet ? [] : [mission(variant)];
  const all = [...live, ...SIBLINGS.filter(() => !quiet), ...history().filter(r => projects.some(p => p[1] === r.project))].sort((a, b) => b.started_at.localeCompare(a.started_at));
  const S = {name, version:1, dock:quiet ? 'docked' : docking ? 'docking' : 'sailing', projects, live, all, missions, doctor:doctor(name === 'doctor-alert', projects)};
  return S;
}
const S = make(STATE);

function liveOf(r) { const {id, workflow, family, project, issue, request, mission, owner, mode, node, status, started_at, updated_at, cost_usd, priced, worker, title} = r; return {title, id, workflow, family, project, issue, request, mission, owner, mode, node, status, started_at, updated_at, cost_usd, priced, worker}; }
function overview() {
  const used = {};
  for (const r of S.live) { (used[r.project] ||= {}); used[r.project][r.family] = (used[r.project][r.family] || 0) + 1; }
  const esc = S.live.filter(r => r.escalation).map(r => ({run:r.id, workflow:r.workflow, project:r.project, issue:r.issue, node:r.node, ...r.escalation}));
  const cap = {machine:{building:10, shaping:10}, projects:Object.fromEntries(S.projects.map(([a, n, l]) => [n, {mission:null, building:{lanes:l.building, layer:'plugin'}, shaping:{lanes:l.shaping, layer:'plugin'}}])), findings:[], used};
  const wfs = {};
  for (const r of S.all) { const w = wfs[r.workflow] ||= {name:r.workflow, family:r.family, runs:0, live:0, escalated:0, last_at:r.started_at}; w.runs++; if (S.live.includes(r)) w.live++; if (r.status === 'escalated') w.escalated++; }
  return {version:'v' + S.version, projects:S.projects.map(p => p[1]), aliases:Object.fromEntries(S.projects.map(p => [p[1], p[0]])),
    agents:[{name:'dashboard', status:'running', model:'', updated_at:iso(4 * MIN)}, {name:'first-mate', status:'running', model:'sonnet', updated_at:iso(3 * HOUR)}, {name:'monitor', status:'running', model:'', updated_at:iso(40e3)}],
    live:S.live.map(liveOf), escalations:esc, workflows:Object.values(wfs), missions:S.missions,
    costs:{usd:486.2, tokens_in:22382, tokens_out:6846416, cache_read:1096991873, cache_write:44015859, runs:117, priced:110, periods:{today:{usd:31.04, piloting:0}, week:{usd:484.14, piloting:58.72}, month:{usd:486.2, piloting:58.72}}},
    quota:{captured_at:iso(2 * MIN), windows:{five_hour:{used_percent:34, resets_at:new Date(Date.now() + 2 * HOUR).toISOString()}, seven_day:{used_percent:59, resets_at:new Date(Date.now() + 30 * HOUR).toISOString()}}, stale:false},
    capacity:cap, dock:{state:S.dock}, plugin_version:'0.34.0', doctor:S.doctor};
}

/* the list: status filters are the director's words (NEW facet keys: running, needs; `active` is gone) */
const bucket = r => r.status === 'escalated' ? 'needs' : r.status === 'running' || r.status === 'waiting' ? 'running' : r.status;
function runs(q) {
  const proj = q.get('project'), scope = S.all.filter(r => !proj || r.project === proj);
  let list = scope;
  const st = q.get('status'), fam = q.get('family'), wf = q.get('workflow'), text = (q.get('q') || '').toLowerCase();
  if (st === 'live') list = list.filter(r => bucket(r) === 'running' || bucket(r) === 'needs'); else if (st) list = list.filter(r => bucket(r) === st);
  if (fam) list = list.filter(r => r.family === fam);
  if (wf) list = list.filter(r => r.workflow === wf);
  if (text) list = list.filter(r => `${r.id} ${r.title || ''} ${r.request || ''} #${r.issue}`.toLowerCase().includes(text));
  const count = f => scope.filter(f).length, facet = (key, filter) => { const m = {}; scope.filter(filter).forEach(r => { const k = r.family + '|' + r[key]; m[k] = (m[k] || 0) + 1; }); return m; };
  const wfFacet = Object.entries(facet('workflow', () => true)).map(([k, n]) => ({family:k.split('|')[0], workflow:k.split('|')[1], runs:n}));
  const famFacet = ['shaping', 'building'].map(f => ({family:f, runs:count(r => r.family === f)}));
  const act = scope.filter(r => ['running', 'waiting', 'escalated'].includes(r.status)), families = [];
  for (const f of ['shaping', 'building']) {
    const rs = act.filter(r => r.family === f); if (!rs.length) continue;
    const ws = {}; rs.forEach(r => ws[r.workflow] = (ws[r.workflow] || 0) + 1);
    families.push({family:f, runs:rs.length, workflows:Object.entries(ws).map(([workflow, n]) => ({workflow, runs:n}))});
  }
  const page = Math.max(1, +q.get('page') || 1), per = 10;
  return {scope:{project:proj || '', runs:scope.length},
    active:{running:act.filter(r => r.status !== 'escalated').length, needs:act.filter(r => r.status === 'escalated').length, families},
    facets:{status:{'':scope.length, running:count(r => bucket(r) === 'running'), needs:count(r => bucket(r) === 'needs'), done:count(r => r.status === 'done'), failed:count(r => r.status === 'failed'), parked:count(r => r.status === 'parked')}, family:famFacet, workflow:wfFacet},
    total:list.length, page, per_page:per, runs:list.slice((page - 1) * per, page * per).map(r => ({...liveOf(r), title:r.title}))};
}

/* the detail of a run: the real flow, a journal walked along it, the costs rows (NEW: per-issue cost by role) */
const OK = new Set(['ok', 'done', 'approved', 'agreed', 'approve']);
function walk(flow, stopAt) {
  const by = Object.fromEntries(flow.nodes.map(n => [n.name, n])), path = [];
  for (let name = flow.start; by[name] && !path.includes(name);) {
    path.push(name); if (name === stopAt) break;
    const ahead = by[name].on.filter(t => !path.includes(t.next) && !['escalate', 'park', 'done'].includes(t.next));
    const pick = ahead.find(t => OK.has(t.result)) || ahead[0]; if (!pick) break; name = pick.next;
  }
  return {path, by};
}
const GROUP = {'first-mate':'steering', captain:'steering'};
function detail(id) {
  const r = S.all.find(x => x.id === id); if (!r) return {error:'run not found'};
  const flow = FLOW_OF(r.workflow), {path, by} = walk(flow, ['done', 'failed', 'parked'].includes(r.status) && r.node !== flow.nodes.at(-1).name ? r.node : r.status === 'done' ? null : r.node);
  const events = []; let t = Date.parse(r.started_at), n = 1;
  const ev = (kind, node, data, dt = 90e3) => events.push({id:seq + n++, at:new Date(t += dt).toISOString(), kind, node, data});
  ev('run_started', null, {workflow:r.workflow, trust:r.mode === 'full' ? 'full' : 'review', launched:true}, 0);
  const costs = [], roleUsd = r.roles || null;
  path.forEach((name, i) => {
    const node = by[name], current = name === r.node && !['done'].includes(r.status);
    ev('node_started', name, {passage:1});
    if (node.kind === 'role') {
      ev('worker_started', name, {role:node.target, repo:repoOf(r)});
      if (!(current && ['running', 'waiting'].includes(r.status))) {
        ev('worker_report', name, {role:node.target, repo:repoOf(r), result:OK.has(node.on[0].result) ? node.on[0].result : 'done', summary:`${node.target} finished its work on ${name}`}, 4 * MIN);
        costs.push({node:name, role:node.target, model:ROLE_NODES_COST[node.target] || 'claude-sonnet-5-5', tokens_in:40 + i * 3, tokens_out:12000 + i * 2100, cache_read:900000 + i * 90000, cache_write:60000, usd:roleUsd ? roleUsd[node.target] ?? 0 : 0.4 + (i % 3) * 0.5, responses:10 + i});
      }
    }
    if (!current || r.status === 'done') ev('node_result', name, {result:node.on[0]?.result || 'ok'}, 40e3);
  });
  if (r.status === 'escalated') ev('escalation', r.node, {cause:r.escalation.cause, context:r.escalation.context});
  if (r.status === 'done') ev('run_finished', null, {status:'done'});
  if (roleUsd && roleUsd['first-mate']) costs.push({node:'—', role:'first-mate', model:'claude-sonnet-5-5', tokens_in:12, tokens_out:5400, cache_read:410000, cache_write:30000, usd:roleUsd['first-mate'], responses:9});
  if (!costs.length && !r.roles) costs.push({node:path.find(x => by[x].kind === 'role') || '—', role:'developer', model:'claude-sonnet-5-5', tokens_in:30, tokens_out:9000, cache_read:700000, cache_write:40000, usd:r.cost_usd, responses:12});
  if (roleUsd) { // make the rows add up when the run's roles were given directly
    const have = new Set(costs.map(c => c.role)); for (const [role, usd] of Object.entries(roleUsd)) if (!have.has(role)) costs.push({node:'—', role, model:'claude-sonnet-5-5', tokens_in:20, tokens_out:7000, cache_read:500000, cache_write:30000, usd, responses:8});
  }
  const sibs = r.issue ? S.all.filter(x => x.project === r.project && x.issue === r.issue) : [];
  const byRole = {}; let total = 0;
  const rolesOf = x => x.roles || {[x.family === 'shaping' ? 'product' : 'developer']:x.cost_usd};
  for (const x of sibs) for (const [role, usd] of Object.entries(rolesOf(x))) { const g = GROUP[role] || role; byRole[g] = (byRole[g] || 0) + usd; total += usd; }
  const repo = repoOf(r), pr = FAM[r.workflow] === 'building' ? 135 + (r.issue || 0) : null;
  return {run:{...liveOf(r), title:r.title, pid:1, terminal:'term_x'}, state:{id:r.id, status:r.status, node:r.node, context:{in_play:[repo]}, waiting:null, history:[]},
    repos:FAM[r.workflow] === 'building' ? [{name:repo, branch:`${repo}/${r.issue}-${(r.title || 'work').toLowerCase().replace(/[^a-z0-9]+/g, '-').slice(0, 28)}`, pr, pr_url:`https://github.com/${r.project}/pull/${pr}`, in_play:true, focus:false}] : [],
    flow, events, reports:[], escalation:r.escalation, costs, outcome:null,
    issue_cost:r.issue ? {project:r.project, issue:r.issue, total_usd:total, runs:sibs.map(x => ({id:x.id, workflow:x.workflow, status:x.status, usd:x.cost_usd})), by_role:Object.entries(byRole).map(([name, usd]) => ({name, usd}))} : null};
}
const repoOf = r => r.project.split('/').pop().replace('-specs', '');

/* --- the fake network ------------------------------------------------------------------------------------------ */
const json = (o, status = 200) => Promise.resolve(new Response(JSON.stringify(o), {status, headers:{'Content-Type':'application/json'}}));
window.fetch = (input, init = {}) => {
  const url = new URL(typeof input === 'string' ? input : input.url, location.href), p = url.pathname, method = (init.method || 'GET').toUpperCase();
  if (method === 'POST' && p === '/api/dock') { S.dock = S.live.length ? 'docking' : 'docked'; S.version++; return json({ok:true}); }
  if (method === 'POST' && p === '/api/sail') { S.dock = 'sailing'; S.version++; return json({ok:true}); }
  if (p === '/api/overview') return url.searchParams.get('since') === 'v' + S.version ? json({unchanged:true}) : json(overview());
  if (p === '/api/runs') return json(runs(url.searchParams));
  if (p.startsWith('/api/run/')) return json(detail(decodeURIComponent(p.slice(9))));
  if (p === '/api/missions') return json({missions:S.missions});
  if (p === '/api/costs') return json({...COSTS, quota:overview().quota});
  return json({error:'not found'}, 404);
};
})();
/* debug only: ?dbg=1 reports horizontal overflow and small tap targets in the document title */
if (new URLSearchParams(location.search).has('dbg')) setTimeout(() => {
  const iw = innerWidth, bad = [...document.querySelectorAll('body *')].filter(e => { const r = e.getBoundingClientRect(); return r.width && r.right > iw + 1 && getComputedStyle(e).position !== 'fixed'; }).slice(0, 14).map(e => (e.className.toString().slice(0, 24) || e.tagName) + '@' + Math.round(e.getBoundingClientRect().right) + (e.closest('.tscroll, .gwrap, .plist, .scroll-x, .stseg') ? '(in scroller)' : ''));
  const small = [...document.querySelectorAll('a, button, input, [data-tip]')].filter(e => { const r = e.getBoundingClientRect(); return r.width && r.height && (r.height < 40 || r.width < 40) && getComputedStyle(e).visibility !== 'hidden'; }).map(e => (e.className.toString() || e.tagName).slice(0, 22) + ':' + Math.round(e.getBoundingClientRect().width) + 'x' + Math.round(e.getBoundingClientRect().height));
  document.title = JSON.stringify({sw:document.documentElement.scrollWidth, iw, over:bad, small:[...new Set(small)].slice(0, 25)});
}, 3500);
