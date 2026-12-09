"""Builds the throwaway dock-band preview: the real stylesheet and the real BOAT drawing of the dashboard, fake fleet states."""
import re, sys
src, out = sys.argv[1], sys.argv[2]
html = open(src, encoding="utf-8").read()
css = re.search(r"<style>(.*?)</style>", html, re.S).group(1)
boat = re.search(r"const BOAT = '(.*?)';", html).group(1)
anchor = re.search(r"const ANCHOR = '(.*?)';", html).group(1)
lighthouse = re.search(r"const LIGHTHOUSE = '(.*?)';", html).group(1)

page = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Dock band preview (throwaway)</title>
<link rel="stylesheet" href="/vendor/fontawesome/css/all.min.css">
<style>
%(css)s
/* ---------- PREVIEW ONLY: the new fleet pieces ---------- */
body { padding:16px; gap:28px; background:var(--surface); }
.pvstate h2 { font-size:13px; margin:0 0 2px; font-family:"Geist Mono", ui-monospace, monospace; }
.pvstate p { margin:0 0 8px; font-size:12px; color:var(--muted); max-width:760px; }
.pvframe { border:1px solid var(--line); border-radius:10px; overflow:hidden; background:var(--bg); }
.pvframe.phone { width:390px; }
.pvframe.wide { width:1180px; max-width:100%%; }
.dk-fleet { position:relative; flex:1 1 220px; min-width:120px; height:48px; overflow:hidden; color:var(--sea-line); }
.dk-fleet .dk-wave { bottom:8px; }
/* a boat at sea sits on the timeline: its place is how far its run went; it moves a little at each refresh */
.dk-fleet .dk-boat { bottom:14px; left:var(--x); animation:none; transition:left 2.5s ease-in-out; }
.dk-fleet .dk-boat.row2 { bottom:21px; }
.dk-fleet .dk-boat svg { animation:dkbob 2.6s ease-in-out infinite; animation-delay:var(--delay, 0s); }
.dk-boat[style*="--c"] { color:var(--c); }
/* a ready issue waiting for a lane: anchored in a row on the far left, its anchor dropped */
.dk-fleet .dk-boat.anchored { width:20px; height:19px; bottom:15px; }
.dk-fleet .dk-boat.anchored svg { animation:dkmoor 5s ease-in-out infinite; }
@keyframes dkmoor { 0%%, 100%% { transform:rotate(-1.5deg); } 50%% { transform:rotate(1.5deg); } }
.dk-anchor { position:absolute; bottom:1px; width:11px; height:13px; color:var(--sea-line); } .dk-anchor svg { width:100%%; height:100%%; display:block; }
.pvwait { font:600 11px "Geist Mono", ui-monospace, monospace; color:var(--fg); white-space:nowrap; }
.dk-more { position:absolute; bottom:12px; font:600 10.5px "Geist Mono", ui-monospace, monospace; color:var(--fg); white-space:nowrap; }
.dk-boat[style*="--c"] { color:var(--c); }
.dk-cnt { display:inline-flex; align-items:center; gap:4px; }
.dk-dot { display:inline-block; width:9px; height:9px; border-radius:50%%; background:var(--c); }
/* phone: the sea has no room, the counts stay, as coloured dots */
.dk-chips { display:none; gap:4px; align-items:center; flex-wrap:wrap; }
.pvframe.phone .dk-fleet { display:none; } .pvframe.phone .dk-chips { display:inline-flex; } .pvframe.phone .dockbar { flex-wrap:wrap; padding:6px 16px; } .pvframe.phone .dk-txt { flex:1 1 150px; } .pvframe.phone .dk-scene { display:none; } .pvframe.phone .dk-scene.approach { display:block; flex:none; min-width:0; width:30px; } .pvframe.phone .approach .dk-wave, .pvframe.phone .approach .dk-boat { display:none; } .pvframe.phone .dockbar .btn { min-height:40px; }
.pvlegend { display:flex; gap:12px; flex-wrap:wrap; font-size:12px; color:var(--muted); margin-top:8px; }
.pvlegend span { display:inline-flex; gap:5px; align-items:center; }
body.still .dk-boat, body.still .dk-boat svg, body.still .dk-wave { animation:none !important; }
#pvswitch { margin-bottom:16px; width:max-content; max-width:100%%; position:sticky; top:0; z-index:9; background:var(--bg); border:1px solid var(--line); border-radius:8px; padding:8px 12px; font-size:12px; display:flex; gap:14px; align-items:center; }
</style></head>
<body>
<div style="position:absolute;left:16px;top:16px;width:1200px;display:block"><div id="pvswitch"><b>Preview, throwaway · fake data</b><label><input type="checkbox" id="still"> reduced motion (boats stand still)</label>
 <span>States, desktop 1180 px + phone 390 px:</span></div>
<div id="app"></div></div>
<script>
const BOAT = '%(boat)s', ANCHOR = '%(anchor)s', LIGHTHOUSE = '%(lighthouse)s';
/* one colour per project: its place in the registry (config.toml order) picks a slot of a fixed palette, none of them blue (the sea is); a hash of the name is the alternative if the order may change */
const PALETTE = ['#e11d48', '#9333ea', '#16a34a', '#d97706', '#db2777', '#4d7c0f', '#7c2d12', '#475569'];
const hash = s => [...s].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);
const colour = project => PALETTE[Object.values(PROJECTS).indexOf(project) %% PALETTE.length];
const PROJECTS = {flownest:'FlowNestFR/flownest-specs', antimurphy:'bdridi/anti-murphy', runwright:'bdridi/runwright', tether:'bdridi/tether'};
/* NEW in /api/overview: live[] already exists (project, issue, id, workflow); ready[] = ready issues waiting for a lane (project, issue, title) */
const live = (p, issue, wf, progress) => ({id:`${wf}-${issue}-x`, project:PROJECTS[p], alias:p, issue, workflow:wf, progress});
const wait = (p, issue, title) => ({project:PROJECTS[p], alias:p, issue, title});
const STATES = [
 {name:'busy-machine', note:'Normal day: 4 runs at sea (further right = further along the run), 3 ready issues waiting for a lane: anchored in a row on the far left, anchor dropped.',
  live:[live('flownest', 49, 'build', .62), live('flownest', 56, 'heal', .18), live('antimurphy', 31, 'quick', .85), live('runwright', 192, 'quick', .35)],
  ready:[wait('antimurphy', 33, 'Sort the tray'), wait('tether', 12, 'Pairing screen'), wait('flownest', 57, 'Import budget')]},
 {name:'one-run', note:'One run at sea, nothing waits: no anchored boat, the sea is all there is.', live:[live('runwright', 192, 'quick', .4)], ready:[]},
 {name:'empty-sea', note:'Nothing live, nothing waiting: the band keeps its current look (wave only).', live:[], ready:[]},
 {name:'crowded-harbour', note:'9 issues wait: the first 4 are anchored, then "+5". The sea starts after them.', live:[live('flownest', 49, 'build', .3), live('antimurphy', 31, 'quick', .75)],
  ready:[1,2,3,4,5,6,7,8,9].map(n => wait(['flownest', 'antimurphy', 'tether', 'runwright'][n %% 4], 60 + n, 'Issue ' + (60 + n)))},
 {name:'docking', note:'Docking (existing look kept): boats finish their run, the existing boat to the lighthouse stays. Fleet not drawn: nothing new will leave the harbour.', dock:'docking', live:[live('flownest', 49, 'build', .9)], ready:[wait('tether', 12, 'Pairing screen')]},
];
const title = r => `${r.alias} · ${r.issue != null ? '#' + r.issue : ''} ${r.workflow || r.title || ''}`.trim();
const boat = (r, extra) => `<span class="dk-boat ${extra.cls || ''}" style="--c:${colour(r.project)};${extra.style || ''}" title="${title(r)}" role="img" aria-label="${title(r)}">${BOAT}</span>`;
function words(s) {
  if (s.dock === 'docking') return `<b>Docking</b> <span>· ${s.live.length} run still at sea</span>`;
  const n = s.live.length, w = s.ready.length;
  return `<b>Sailing</b> <span>· ${n ? n + (n === 1 ? ' run' : ' runs') + ' at sea' : 'no run at sea'}${w ? ' · ' + w + ' waiting' : ''}</span>`;
}
const chips = s => `<span class="dk-chips" aria-hidden="true">${s.live.map(r => `<span class="dk-dot" style="--c:${colour(r.project)}"></span>`).join('')}${s.ready.length ? `<span class="pvwait">⚓ ${s.ready.length}</span>` : ''}</span>`;
function fleet(s) {
  const shown = s.ready.slice(0, 4), more = s.ready.length - shown.length;
  const zone = s.ready.length ? 10 + shown.length * 22 + (more > 0 ? 30 : 0) : 6;
  const moored = shown.map((r, k) => boat(r, {cls:'anchored', style:`--x:${6 + k * 22}px`}) + `<span class="dk-anchor" aria-hidden="true" style="left:${11 + k * 22}px">${ANCHOR}</span>`).join('')
    + (more > 0 ? `<span class="dk-more" style="left:${8 + shown.length * 22}px">+${more}</span>` : '');
  const sea = s.live.map((r, i) => boat(r, {cls:i %% 2 ? 'row2' : '', style:`--x:calc(${zone}px + ${r.progress} * (100%% - ${zone}px - 28px));--delay:${-(i * 0.7)}s`})).join('');
  return `<span class="dk-fleet" style="--zone:${zone}px"><span class="dk-wave"></span>${moored}${sea}</span>`;
}
function bar(s) {
  const docking = s.dock === 'docking';
  const scene = docking ? `<span class="dk-scene approach" aria-hidden="true"><span class="dk-wave"></span><span class="dk-boat">${BOAT}</span><span class="dk-lh">${LIGHTHOUSE}</span></span>` : fleet(s);
  const acts = docking ? '<button class="btn" data-dock="sail"><i class="fa-solid fa-sailboat"></i> Set sail</button>'
    : '<label><input type="checkbox"> park runs waiting on a gate</label><button class="btn"><i class="fa-solid fa-anchor"></i> Dock</button>';
  return `<div class="dockbar ${s.dock || 'sailing'}"><span class="dk-ic">${docking ? BOAT : BOAT}</span><span class="dk-txt">${words(s)}</span>${chips(s)}${scene}<span class="dock-acts">${acts}</span></div>`;
}
const used = new Set(STATES.flatMap(s => [...s.live, ...s.ready].map(r => r.alias)));
document.getElementById('app').innerHTML = STATES.map(s => `<section class="pvstate"><h2>${s.name}</h2><p>${s.note}</p>
  <div class="pvframe wide">${bar(s)}</div><div class="pvframe phone" style="margin-top:8px">${bar(s)}</div></section>`).join('')
  + `<div class="pvlegend"><b>Colours (one per project, stable):</b> ${[...used].map(a => `<span><i class="dk-dot" style="--c:${colour(PROJECTS[a])}"></i>${a}</span>`).join('')}<span>· hover a boat for its project and issue</span></div>`;
const still = document.getElementById('still');
if (location.search.includes('still')) { still.checked = true; document.body.classList.add('still'); }
still.onchange = () => document.body.classList.toggle('still', still.checked);
</script></body></html>
""" % {"css": css, "boat": boat, "anchor": anchor, "lighthouse": lighthouse}
open(out, "w", encoding="utf-8").write(page)
