/* Fake data for the Shipyard preview. Throwaway. The /api/shipyard/* shapes are the preview's proposal (ADR 0005:
   a provider of the caller). Named states, chosen with ?state=:
     flownest        bdridi/flownest chosen: 7 plugin workflows, machine review-only (1 escalated run uses it),
                     project build (overrides the plugin's, uncommitted), project ship-it (invalid, line 41)
     all-projects    *All projects* chosen: plugin and machine only
     workflow-open   the plugin's build opened (YAML + graph)
     workflow-invalid  the project's ship-it opened
     editor-invalid  Duplicate on build -> build-copy, `next: code` changed to `next: coder` under review/rejected
     editor-override Duplicate on quick, renamed quick, layer project -> Save asks to confirm the override
     editor-live-runs  Edit on machine review-only -> Save warns that 1 live run uses it
     editor-changed  Edit on project build, the file changed on disk -> Save refused
     delete-confirm  Delete on project build -> confirmation, what it uncovers
     delete-refused  Delete on machine review-only -> refused, 1 live run uses it
     blocks / commands / capacity   the other tabs, bdridi/flownest chosen
*/
(() => {
const STATE = new URLSearchParams(location.search).get('state') || 'flownest';
const THEME = new URLSearchParams(location.search).get('theme');
try { localStorage.setItem('runwright-theme', THEME || 'light'); } catch {}
if (new URLSearchParams(location.search).has('wide')) document.head.insertAdjacentHTML('beforeend', '<style>.wrap{max-width:none !important}</style>');
const PROJECT = 'bdridi/flownest', ALIAS = 'flownest';

const REVIEW_ONLY = `name: review-only
family: building
input: issue
description: A second read of a pull request already open, by the reviewer alone, no code written.
start: review
nodes:
  review:
    role: reviewer
    prompt: Review the issue's open pull request against the issue and its plan, read-only.
    on:
      approved: done
      rejected: escalate
      escalate: escalate
`;
const PROJECT_BUILD = YAMLS.build.replace(/(  review:\n(?:.*\n)*?      rejected:\n        next: code\n        max: )2/, '$13')
  .replace('name: build\n', '# flownest: a third review round before escalating.\nname: build\n');
const SHIP_IT = (() => {
  const head = ['# flownest: build, then ship to the stores once the review approves.', 'name: ship-it', 'family: building', 'input: issue',
    'description: Build an issue and ship it to the stores in one go.', 'start: worktree', 'nodes:',
    '  worktree:', '    action: worktree', '    for_each: repos', '    on:', '      ok: code',
    '  code:', '    role: developer', '    prompt: Execute the plan task by task, one commit per task with its tests green.', '    for_each: repos', '    on:', '      done: proof', '      blocked: escalate',
    '  proof:', '    action: proof', '    for_each: repos', '    on:', '      ok: publish', '      red:', '        next: code', '        max: 2',
    '  publish:', '    action:', '      - push', '      - open_pull_request', '    for_each: repos', '    on:', '      ok: review',
    '  review:', '    role: reviewer', '    prompt: Review the branch against the issue, read-only.', '    for_each: repos', '    on:'];
  while (head.length < 40) head.splice(head.length - 5, 0, '    # (the store listing is read from the issue)');
  return [...head, '      approved: ship', '      rejected:', '        next: code', '        max: 2', '      escalate: escalate', ''].join('\n');
})();

const LIVE_RUN = {id:'review-only-231-7c2a', project:PROJECT, issue:231, status:'escalated', node:'review', title:'Export notes as Markdown'};
const DISK = {};   // ce que la preview a « enregistré »
const plugin = name => ({layer:'plugin', name, text:YAMLS[name], ...WF_META[name], committed:true});
const files = () => {
  const out = [...Object.keys(YAMLS).map(plugin),
    {layer:'machine', name:'review-only', text:REVIEW_ONLY, family:'building', input:'issue', description:'A second read of a pull request already open, by the reviewer alone, no code written.', used_by:[LIVE_RUN]},
    {layer:'project', project:PROJECT, name:'build', text:PROJECT_BUILD, ...WF_META.build, uncommitted:true},
    {layer:'project', project:PROJECT, name:'ship-it', text:SHIP_IT, family:'building', input:'issue', description:'Build an issue and ship it to the stores in one go.', committed:true}];
  for (const f of Object.values(DISK)) { const i = out.findIndex(x => x.layer === f.layer && x.name === f.name); i >= 0 ? out.splice(i, 1, f) : out.push(f); }
  return out;
};
const RANK = {plugin:0, machine:1, project:2};
function withLinks(list, project) {
  const scoped = list.filter(f => f.layer !== 'project' || (project && f.project === project));
  return scoped.map(f => {
    const same = scoped.filter(x => x.name === f.name && x !== f);
    const above = same.filter(x => RANK[x.layer] > RANK[f.layer]).sort((a, b) => RANK[b.layer] - RANK[a.layer])[0];
    const below = same.filter(x => RANK[x.layer] < RANK[f.layer]).sort((a, b) => RANK[b.layer] - RANK[a.layer])[0];
    const checked = window.SHIPYARD_CHECK(f.text);
    return {layer:f.layer, name:f.name, family:f.family, input:f.input, description:f.description, uncommitted:!!f.uncommitted,
      overridden_by:above?.layer || null, overrides:below?.layer || null, used_by:f.used_by || [], ...checked, text:f.text};
  });
}

/* les briques : ce que la config effective de bdridi/flownest donne (actions intégrées + [actions.reindex]) */
const BLOCKS = {
  actions:[
    ['worktree', 'Opens the run\'s branch and worktree: per repo, or the home repo\'s alone.', ['ok'], 'per repo or once'],
    ['proof', 'Runs the repo\'s proof command in its worktree.', ['ok', 'red'], 'per repo'],
    ['push', 'Pushes the run\'s branch to origin.', ['ok', 'red'], 'per repo'],
    ['open_pull_request', 'Opens the branch\'s pull request, or finds the open one.', ['ok'], 'per repo'],
    ['wait_ci', 'Waits for the pull request\'s CI.', ['ok', 'red', 'conflict'], 'per repo'],
    ['merge', 'Merges the pull request; brings it up to date when its base moved.', ['ok', 'conflict', 'base_modified'], 'per repo'],
    ['publish_issues', 'Publishes the drafts of a shaping as issues.', ['ok'], 'once'],
    ['comment_report', 'Posts the last report on the issue.', ['ok'], 'once'],
    ['mark_verdict', 'Labels the issue with the qualify verdict.', ['ok'], 'once'],
    ['mark_qualified', 'Sets the issue\'s status to qualified.', ['ok'], 'once'],
    ['cleanup', 'Removes the run\'s worktrees; red when a worktree holds unpushed commits.', ['ok', 'red'], 'per repo or once'],
  ].map(([name, what, results, plays]) => ({name, what, results, plays, layer:'plugin'})),
  project_actions:[{name:'reindex', what:'A project action: runs its command in the worktree.', command:'make reindex', results:['ok', 'red'], plays:'per repo or once', layer:'project'}],
  roles:[['product', 'product', 'opus', ['done', 'revise', 'blocked']], ['architect', 'architect', 'opus', ['done', 'agreed', 'objections', 'blocked']],
    ['developer', 'developer', 'sonnet', ['done', 'blocked']], ['diagnoser', 'diagnoser', 'opus', ['reproduced', 'not_reproduced', 'not_a_bug', 'blocked']],
    ['reviewer', 'reviewer', 'sonnet', ['approved', 'rejected', 'escalate']]].map(([name, skill, model, results]) => ({name, skill, model, results, layer:name === 'developer' ? 'project' : 'plugin'})),
  kinds:[['gate', 'Waits on a decision, by the run\'s trust: skip, ask the director, or park.', ['approve', 'revise']],
    ['parallel', 'Plays its branches (role or action nodes) at once, then follows its own on:.', ['done', 'blocked']]],
  ends:[['done', 'The run ends well.'], ['escalate', 'The run stops and asks: the first-mate, the captain or the director.'], ['park', 'The run stops, to be resumed later.']],
};
const COMMANDS = {
  slash:[
    ['shape', '/runwright:shape "<request>"', 'Interactive shaping with the director, live in their session.', ['/runwright:shape "let a user export their notes"']],
    ['launch', '/runwright:launch <workflow> #<issue> | "<request>" [full|review|supervised]', 'Launches a Runwright workflow on an issue or a request, from the project\'s home folder.', ['/runwright:launch quick #42', '/runwright:launch shape "let a user export their data"']],
    ['setup', '/runwright:setup', 'Sets up a machine for Runwright, once.', ['/runwright:setup']],
    ['upgrade', '/runwright:upgrade', 'Moves the machine to a new version of Runwright, from the director\'s own session.', ['/runwright:upgrade']],
    ['init-project', '/runwright:init-project', 'Bootstraps a project for Runwright, once.', ['/runwright:init-project']],
  ],
  terminal:[
    ['doctor', 'runwright doctor [--project <alias|owner/repo>]', 'Check the machine and every registered project.', ['runwright doctor', 'runwright doctor --project flownest']],
    ['workflows', 'runwright workflows', 'List and validate the workflows.', ['runwright workflows']],
    ['status', 'runwright status [--project <p>]', 'Show the live runs, the open escalations, the parked runs and the active missions.', ['runwright status --project flownest']],
    ['journal', 'runwright journal <run>', 'Print a run\'s events, one line each (read-only).', ['runwright journal build-212-913a']],
    ['config', 'runwright config [--effective] [--project <p>] [--issue N]', 'Show the project\'s config (read-only).', ['runwright config --effective --project flownest --issue 12']],
    ['dock', 'runwright dock [--park-gated]', 'Dock the machine before an upgrade: nothing new starts, live runs finish.', ['runwright dock']],
    ['sail', 'runwright sail', 'Leave the dock: launches resume and the parked runs are relaunched.', ['runwright sail']],
    ['resume', 'runwright resume <run> [--instruction <text>]', 'Resume a parked or failed run on its node, in a new terminal.', ['runwright resume build-212-913a --instruction "the CI token is fixed, retry"']],
    ['remedy', 'runwright remedy <run> <remedy> [--node <n>] [--instruction <text>]', 'Send a remedy to a run.', ['runwright remedy build-215-77aa retry', 'runwright remedy build-215-77aa send_back --node code --instruction "keep the old API"']],
    ['abandon', 'runwright abandon <run>', 'Give up a parked or failed run, or an open interactive shaping: remove its worktrees.', ['runwright abandon shape-req-eca2']],
    ['tell', 'runwright tell <agent> "<note>"', 'Drop a free-text note in the mailbox of the first-mate or of a captain.', ['runwright tell first-mate "hold the heals until Monday"']],
    ['dashboard', 'runwright dashboard', 'Serve the dashboard on 127.0.0.1.', ['runwright dashboard']],
    ['setup', 'runwright setup', 'Prepare the machine: ~/.runwright, the launcher, the first-mate, the monitor and the dashboard.', ['runwright setup']],
    ['upgrade', 'runwright upgrade', 'Move the machine to the installed plugin\'s version.', ['runwright upgrade']],
    ['migrate-fields', 'runwright migrate-fields --project <p>', 'Copy the older fields into the Runwright fields of the queue.', ['runwright migrate-fields --project flownest']],
  ],
};

/* le réseau : la preview garde le fetch des autres pages et répond à /api/shipyard/* */
const json = (o, status = 200) => Promise.resolve(new Response(JSON.stringify(o), {status, headers:{'Content-Type':'application/json'}}));
const before = window.fetch;
window.fetch = (input, init = {}) => {
  const url = new URL(typeof input === 'string' ? input : input.url, location.href), p = url.pathname, q = url.searchParams;
  if (!p.startsWith('/api/shipyard/')) return before(input, init).then(r => p === '/api/overview' ? tuneOverview(r) : r);
  const body = init.body ? JSON.parse(init.body) : {}, project = q.get('project') || body.project || '';
  const all = withLinks(files(), project);
  if (p === '/api/shipyard/workflows') return json({project, workflows:all.map(({text, flow, ...row}) => row)});
  if (p === '/api/shipyard/workflow') return json(all.find(f => f.layer === q.get('layer') && f.name === q.get('name')) || {error:'not found'});
  if (p === '/api/shipyard/check') return json(window.SHIPYARD_CHECK(body.text));
  if (p === '/api/shipyard/blocks') return json(project ? BLOCKS : {...BLOCKS, project_actions:[]});
  if (p === '/api/shipyard/commands') return json(COMMANDS);
  if (p === '/api/shipyard/save') {
    if (STATE === 'editor-changed') return json({error:`${body.name} changed on disk since you opened it: reload it`}, 409);
    DISK[`${body.layer}/${body.name}`] = {layer:body.layer, project:body.layer === 'project' ? project : undefined, name:body.name, text:body.text, ...(window.SHIPYARD_CHECK(body.text).header || {}), uncommitted:body.layer === 'project'};
    return json({ok:true});
  }
  if (p === '/api/shipyard/delete') return json({ok:true});
  return json({error:'not found'}, 404);
};
/* Capacity : la couche de chaque valeur (un projet à 3 couloirs les tient de sa config) */
async function tuneOverview(response) {
  const o = await response.clone().json();
  if (!o.capacity) return response;
  for (const row of Object.values(o.capacity.projects)) for (const f of ['building', 'shaping']) row[f].layer = row[f].lanes === 2 ? 'plugin' : 'project';
  o.capacity.machine_layer = {building:'plugin', shaping:'plugin'};
  return new Response(JSON.stringify(o), {status:200, headers:{'Content-Type':'application/json'}});
}

/* où la preview s'ouvre, selon l'état */
const OPEN = {
  'flownest':'#/shipyard/workflows', 'all-projects':'#/shipyard/workflows', 'workflow-open':'#/shipyard/workflows/plugin/build',
  'workflow-invalid':'#/shipyard/workflows/project/ship-it', 'editor-invalid':'#/shipyard/new?from=plugin/build',
  'editor-override':'#/shipyard/new?from=plugin/quick', 'editor-live-runs':'#/shipyard/edit/machine/review-only',
  'editor-changed':'#/shipyard/edit/project/build', 'delete-confirm':'#/shipyard/workflows/project/build',
  'delete-refused':'#/shipyard/workflows/machine/review-only', 'blocks':'#/shipyard/blocks', 'commands':'#/shipyard/commands', 'capacity':'#/shipyard/capacity',
};
window.PREVIEW = {state:STATE, project:STATE === 'all-projects' || STATE === 'capacity' ? 'all' : PROJECT, alias:ALIAS};
if (OPEN[STATE] && !location.hash) history.replaceState(null, '', OPEN[STATE]);
})();
