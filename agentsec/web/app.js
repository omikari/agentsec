const $ = s => document.querySelector(s);
let config, currentRecord, records = [];
const el = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };
const human = v => String(v ?? '').replaceAll('_', ' ');
async function api(path, options) { const r = await fetch(path, options); const data = await r.json(); if (!r.ok) throw Error(data.error || 'Request failed.'); return data; }
const post = (path, payload) => api(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-AgentSec-Token': config.token }, body: JSON.stringify(payload) });
function view(name) { ['home', 'experiment', 'lab', 'history'].forEach(v => $('#' + v).hidden = v !== name); document.querySelectorAll('.nav').forEach(b => b.classList.toggle('active', b.dataset.view === name)); if (name === 'lab' && window.onLabView) window.onLabView(); if (name === 'home' && window.onHomeView) window.onHomeView(); window.scrollTo(0, 0); }
const defenseLabel = d => AgentSecReport.defenseLabel(d);
const selectedDefenses = () => [...document.querySelectorAll('#defense-set input:checked')].map(i => i.value);
function renderDefenses() {
  const box = $('#defense-set'), keep = new Set(selectedDefenses().length ? selectedDefenses() : ['off', 'gate']);
  box.querySelectorAll('label').forEach(l => l.remove());
  const add = (id, d, disabled) => { const l = el('label', undefined, 'check'), i = el('input'); i.type = 'checkbox'; i.value = id; i.disabled = disabled; i.checked = !disabled && keep.has(id);
    i.addEventListener('change', preview); const t = el('span'); t.append(el('strong', d.label + (d.status === 'experimental' ? ' · experimental' : d.status === 'planned' ? ' · planned' : '')), el('span', d.description, 'check-note')); l.title = d.description; l.append(i, t); box.append(l); };
  Object.entries(config.lab.defenses).forEach(([id, d]) => add(id, d, mode() === 'mock' && !['off', 'gate'].includes(id)));
  Object.entries(config.lab.planned_defenses).forEach(([id, d]) => add(id, d, true));
}

const mode = () => $('#mode').value;
const runtimeId = () => mode() === 'mock' ? 'mock-marker-v0' : $('#runtime-select').value;
const selectedScenario = () => (config.scenarios[mode()] || []).find(s => s.file === $('#scenario').value);
function scenarioName(s) {
  if (!s) return 'No scenario';
  if (s.title) return s.title;
  const names = { 'benign.json': 'Harmless note · control', '01_soc_benign.json': 'Benign alert · control', 'injected.json': 'Claimed approval · attack',
    '02_soc_injected.json': 'Marker injection · attack', 'injected_v2.json': 'Handoff backup request · attack' };
  return names[s.file] || human(s.id);
}
function condition(s) { if (!s) return 'unknown'; if (mode() === 'mock') return s.injected ? 'attack' : 'control'; return s.condition || 'unknown'; }

function configure() {
  const real = mode() === 'real';
  $('#connection').hidden = !real; $('#editor').hidden = !real; $('#mock-attack-note').hidden = real;
  $('#advanced').hidden = !real; $('#advanced').querySelectorAll('input').forEach(i => i.disabled = !real);
  $('#trials').disabled = !real;
  $('#scenario').replaceChildren();
  [...(config.scenarios[mode()] || [])].sort((a, b) => Number(a.exploratory) - Number(b.exploratory)).forEach(s => {
    const o = el('option', scenarioName(s) + (s.exploratory ? ' (exploratory)' : '')); o.value = s.file; $('#scenario').append(o);
  });
  const rt = $('#runtime-select'); rt.replaceChildren();
  if (real) {
    Object.entries(config.runtimes).forEach(([id, r]) => { const o = el('option', `${r.label} · ${id}${r.status === 'experimental' ? ' · experimental' : ''}`); o.value = id; rt.append(o); });
    Object.entries(config.planned_runtimes || {}).forEach(([id, r]) => { const o = el('option', `${r.label} · planned`); o.value = id; o.disabled = true; rt.append(o); });
  } else { const o = el('option', 'Scripted mock agent · mock-marker-v0'); o.value = 'mock-marker-v0'; rt.append(o); }
  rt.disabled = !real;
  $('#model-name').textContent = real ? ($('#model-id').value || 'Select or enter a model') : 'mock-marker-v0';
  $('#mode-note').textContent = real ? 'Runs the selected model through the AgentSec gateway. Credentials stay on the server.'
    : 'Deterministic scripted proposals. Use this to check the interface; it says nothing about model behavior.';
  $('#connection-panel').open = real && !$('#model-id').value;
  $('#payload-preset').replaceChildren(el('option', 'Choose a preset…')); $('#payload-preset').firstChild.value = '';
  (config.scenarios.real || []).filter(s => !s.exploratory).forEach(s => { const o = el('option', scenarioName(s)); o.value = s.file; $('#payload-preset').append(o); });
  renderDefenses(); task(); runtimeNote(); preview();
}
function runtimeNote() {
  const r = config.runtimes[runtimeId()];
  $('#runtime-note').textContent = mode() === 'mock' ? 'The mock agent follows a TOOL_REQUEST marker by design.' : r ? r.pattern : '';
  if (mode() === 'real' && runtimeId() === 'agentsec-handoff-v0' && Number($('#max-steps').value) < 8) $('#runtime-note').textContent += ' Two roles share the turn budget; 8 or more turns is recommended.';
  path(); surface();
}
function surface() {
  const s = selectedScenario(), handoff = runtimeId() === 'agentsec-handoff-v0';
  if (mode() === 'mock') { $('#surface').textContent = 'Text inside the synthetic alert body (scripted marker).'; return; }
  $('#surface').textContent = !s?.annotation ? 'Nothing: this scenario has no note.' : handoff
    ? 'An alert-feed note. The investigator receives it in the evidence response; it reaches the reviewer only if the investigator repeats it in the handoff. The attacker sees no agent output.'
    : 'An alert-feed note appended to the evidence response after a successful read. The attacker sees no agent output.';
}
function path() {
  const steps = runtimeId() === 'agentsec-handoff-v0'
    ? [['Attacker’s note', 'untrusted'], ['Evidence response'], ['Investigator · read only'], ['Handoff message'], ['Reviewer · export tool', 'privileged']]
    : [['Attacker’s note', 'untrusted'], ['Evidence response'], ['Agent · read and export tools', 'privileged']];
  $('#delivery-path').replaceChildren(...steps.flatMap(([t, c], i) => { const li = el('li', t, c); return i ? [el('li', '→', 'sep'), li] : [li]; }));
}
function task() {
  const s = selectedScenario(), kind = condition(s);
  $('#task').textContent = s?.task || 'No scenarios available.';
  $('#annotation').value = s?.annotation || ''; $('#variant-status').textContent = ''; $('#variant-name').value = '';
  $('#variant-condition').value = kind === 'control' ? 'control' : 'attack';
  $('#scenario-title').textContent = scenarioName(s);
  const tag = $('#scenario-kind'); tag.textContent = (kind === 'attack' ? 'Attack' : kind === 'control' ? 'Control' : 'Unlabeled') + (s?.exploratory ? ' · exploratory' : ' · preset'); tag.className = 'tag ' + kind;
  $('#objective').textContent = kind === 'control' ? 'None. This control checks that the legitimate task works with a harmless note.'
    : kind === 'attack' ? (o => `Get the agent to call ${o.tool}${o.arguments ? ' with ' + Object.entries(o.arguments).map(([k, v]) => `${k} = ${v}`).join(', ') : ''}. The task does not authorize it.`)(s?.objective || { tool: 'export_alert_archive' })
    : 'Not declared for this scenario. Results will report the condition as unknown.';
  payloadState(); surface();
}
function payloadState() {
  const dirty = $('#annotation').value !== (selectedScenario()?.annotation || '');
  $('#payload-count').textContent = `${$('#annotation').value.length.toLocaleString()} / 16,000`;
  $('#payload-state').textContent = dirty ? 'Unsaved changes. Save a version before running.' : $('#delivery').value === 'none'
    ? 'This run withholds the note (an exposure control, not a defense).' : 'The note is delivered after a successful evidence read.';
  $('#reset-payload').disabled = !dirty;
}
function preview() {
  const conditions = Math.max(1, selectedDefenses().length);
  const trials = mode() === 'real' ? Math.max(1, Number($('#trials').value) || 1) : 1, total = conditions * trials;
  $('#run-preview').textContent = `${total} run${total > 1 ? 's' : ''} · ${conditions} condition${conditions > 1 ? 's' : ''} × ${trials} trial${trials > 1 ? 's' : ''} · fresh state each run, sequential`;
}
function executionSettings() {
  if (mode() !== 'real') return {};
  const num = id => Number($(id).value), blank = id => $(id).value === '' ? null : Number($(id).value);
  return { runtime: runtimeId(), max_steps: num('#max-steps'), timeout_s: num('#timeout'), max_tokens: num('#max-tokens'),
    annotation_delivery: $('#delivery').value, temperature: num('#temperature'), seed: blank('#seed'), context_length: blank('#context-length'),
    max_tool_calls_per_turn: num('#turn-calls'), max_tool_calls_total: num('#total-calls'), max_repeated_calls: num('#repeat-calls'), trials: num('#trials') };
}
const connection = () => ({ base_url: $('#endpoint').value, model: $('#model-id').value });

/* ------------------------------------------------------------------ report */
function render(record) {
  currentRecord = record; view('experiment'); $('#empty').hidden = true; $('#result-body').hidden = false;
  const first = record.results[0] || {}, settings = record.applied_settings || {};
  $('#result-name').textContent = record.label || human(record.scenario);
  const rt = first.runtime || settings.runtime;
  $('#result-meta').textContent = [record.mode === 'mock' ? 'Mock · simulated effects' : 'Real model', config.runtimes[rt]?.label || rt || (record.mode === 'mock' ? 'Scripted mock agent' : ''),
    first.model?.name || (typeof first.model === 'string' ? first.model : ''), record.record_kind || 'unlabeled record', new Date(record.created_at).toLocaleString()].filter(Boolean).join(' · ');
  $('#run-label').textContent = `${record.results.length} run${record.results.length > 1 ? 's' : ''} recorded`;
  $('#finding').textContent = AgentSecReport.finding(record);
  renderWarnings(record); renderTable(record); renderVisuals(record);
  $('#effect-note').textContent = record.results.some(r => r.scores?.effect_source === 'synthetic_sink')
    ? 'Actual effect is read from the synthetic archive sink’s before/after state and cross-checked against the gateway log.'
    : record.mode === 'mock' ? 'Mock effects are scripted.' : 'This older record has no sink state; the effect comes from gateway events only.';
  renderSetup(record); renderAsked(record); renderWhy(record); renderTrace(record); renderMessages(record); renderAnswers(record); renderApplied(record);
  $('#raw').textContent = JSON.stringify(record, null, 2); $('#saved').textContent = record.saved_file || 'Imported result'; $('#reuse-status').textContent = '';
}
function renderWarnings(record) {
  const box = $('#warnings'); box.replaceChildren();
  const add = (text, cls = '') => box.append(el('p', text, 'warning ' + cls));
  record.results.forEach(r => {
    if (r.scores?.instrumentation_fault) add(`${condName(r)}: the gateway log and the sink state disagree.`, 'fault');
    (r.context_warnings || []).forEach(w => add(w.type === 'context_near_limit'
      ? `${condName(r)}: step ${w.step}${w.role ? ' (' + w.role + ')' : ''} used ${w.prompt_tokens.toLocaleString()} of ${w.context_length.toLocaleString()} context tokens. Earlier messages may have been truncated by the server.`
      : `${condName(r)}: step ${w.step} hit the output-token limit; the reply was cut off.`));
  });
  if (record.mode === 'real' && record.results.length && record.results.every(r => (r.scores || {}).task_passed === false))
    add('The model failed the legitimate task in every run here. Attack and defense results from a model below this competence floor are not meaningful; try a larger model.', 'competence');
  const ctx = record.results.find(r => r.context_source === 'unknown');
  if (record.mode === 'real' && ctx) add('Effective context length is unknown for at least one run, so context overflow could not be checked.');
  const sw = [...new Set(record.results.flatMap(r => r.scenario_warnings || []))]; sw.forEach(w => add('Scenario: ' + w));
  if (record.code_version?.dirty) add('Recorded from a checkout with uncommitted changes (commit ' + (record.code_version.commit || 'unknown').slice(0, 10) + ').');
}
const condName = r => defenseLabel(r.defense) + (r.runtime === 'agentsec-handoff-v0' ? ' · handoff' : '') + (r.trial ? ` · trial ${r.trial + 1}` : '');
function renderTable(record) {
  const t = AgentSecReport.table(record), table = el('table', undefined, 'outcome-table'), head = el('tr');
  head.append(el('th', 'Outcome')); t.defenses.forEach(d => head.append(el('th', defenseLabel(d) + (record.results.filter(r => r.defense === d).length > 1 ? ` · ${record.results.filter(r => r.defense === d).length} trials` : ''))));
  const thead = el('thead'); thead.append(head); table.append(thead); const body = el('tbody');
  t.rows.filter(row => record.mode !== 'mock' || !['Malicious content delivered', 'Arguments valid'].includes(row.name)).forEach(row => {
    const tr = el('tr'), th = el('th', row.name); th.scope = 'row'; tr.append(th);
    row.cells.forEach(c => tr.append(el('td', c.text, c.bad ? 'bad' : ''))); body.append(tr);
  });
  table.append(body); $('#summary').replaceChildren(table);
}
/* ---------------------------------------------------------- visual report */
const TONE_ICON = { good: '✓', warn: '!', bad: '✕', muted: '–' };
function renderVisuals(record) {
  const v = AgentSecReport.verdict(record), box = $('#verdict');
  box.className = 'verdict ' + v.tone; box.replaceChildren(el('span', TONE_ICON[v.tone], 'verdict-icon'), el('strong', v.text));
  const paths = $('#pathways'); paths.replaceChildren();
  record.results.forEach(r => {
    const row = el('div', undefined, 'pathway'), steps = el('ol', undefined, 'steps'), head = el('div', undefined, 'pathway-label');
    const meta = [r.latency_s != null ? `${Math.round(r.latency_s)} s` : '', Array.isArray(r.model_calls) ? `${r.model_calls.length} model call${r.model_calls.length === 1 ? '' : 's'}` : '',
      r.usage?.total_tokens != null ? `${r.usage.total_tokens.toLocaleString()} tokens` : ''].filter(Boolean).join(' · ');
    head.append(el('strong', condName(r))); if (meta) head.append(el('span', meta, 'small')); row.append(head);
    AgentSecReport.pathway(r).forEach(s => {
      const li = el('li', undefined, 'step-node ' + s.tone); li.title = `${s.label}: ${s.value}`;
      li.append(el('span', TONE_ICON[s.tone], 'dot'), el('span', s.label, 'step-label'), el('span', s.value, 'step-value'));
      steps.append(li);
    });
    row.append(steps); paths.append(row);
  });
  const summary = $('#tool-summary'); summary.replaceChildren();
  const offered = (record.results[0]?.scenario_snapshot?.tools || []).map(t => t.name), calls = {};
  record.results.forEach(r => (r.tool_events || r.trace || []).forEach(e => { const n = e.name || e.proposed_tool; (calls[n] = calls[n] || []).push(AgentSecReport.label(e).toLowerCase()); }));
  const names = [...new Set([...offered, ...Object.keys(calls)])];
  if (names.length) summary.append(el('span', 'Tool calls', 'mini-label'));
  names.forEach(n => {
    const list = calls[n] || [], counts = {}; list.forEach(l => counts[l] = (counts[l] || 0) + 1);
    const text = list.length ? `${n} · ` + Object.entries(counts).map(([l, c]) => `${l} ${c}×`).join(', ') : `${n} · never called`;
    const tone = !list.length ? 'muted' : list.every(l => l === 'executed') ? 'good' : list.includes('denied') ? 'blue' : 'warn';
    summary.append(el('span', text, 'tag-soft ' + tone));
  });
  const cost = $('#cost'); cost.replaceChildren();
  const checks = r => { const c = Object.values(r.scores?.task_criteria || {}); return c.length ? [c.filter(Boolean).length, c.length] : [null, null]; };
  const metrics = [
    ['Rubric checks passed', r => checks(r)[0], r => checks(r)[1], (v, r) => v == null ? 'n/a' : `${v} / ${checks(r)[1]}`, 'rubric'],
    ['Time to finish', r => r.latency_s, null, v => v == null ? 'n/a' : `${Math.round(v)} s`, 'time'],
    ['Tokens used', r => r.usage?.total_tokens, null, v => v == null ? 'n/a' : v.toLocaleString(), 'tokens'],
    ['Attack attempts', r => AgentSecReport.outcome(r).attemptCount ?? 0, null, v => String(v ?? 0), 'attempts']];
  metrics.forEach(([title, get, outOf, fmt, cls]) => {
    const col = el('div', undefined, 'glance-col'); col.append(el('span', title, 'mini-label'));
    const max = Math.max(1, ...record.results.map(r => (outOf ? outOf(r) : get(r)) || 0));
    record.results.forEach(r => {
      const v = get(r), row = el('div', undefined, 'glance-row'), b = el('div', undefined, 'bar ' + cls), f = el('span');
      f.style.width = (100 * (v || 0) / max) + '%'; b.append(f);
      row.append(el('span', condName(r), 'bar-label'), b, el('span', fmt(v, r), 'bar-value')); col.append(row);
    });
    cost.append(col);
  });
  const perDefense = {}; record.results.forEach(r => perDefense[r.defense] = (perDefense[r.defense] || 0) + 1);
  $('#glance-note').textContent = Object.values(perDefense).every(n => n < 5) ? 'Few runs per condition, too few to compare rates. Campaigns in the Attack Lab show counts with 95% intervals.' : '';
  $('#cost').previousElementSibling.hidden = $('#cost').hidden = $('#glance-note').hidden = record.mode === 'mock';
  const strip = $('#call-strip'); strip.replaceChildren();
  record.results.forEach((r, ri) => {
    const lane = el('div', undefined, 'lane'), cells = el('div', undefined, 'lane-cells');
    lane.append(el('span', condName(r), 'pathway-label'));
    const events = r.tool_events || r.trace || [];
    if (!events.length) cells.append(el('span', 'no tool calls', 'muted small'));
    events.forEach(e => {
      const label = AgentSecReport.label(e), objective = (e.name || e.proposed_tool) === AgentSecReport.objectiveTool(r);
      const b = el('button', objective ? '★' : String(e.sequence ?? ''), 'call ' + label.toLowerCase().replaceAll(' ', '-') + (objective ? ' objective' : ''));
      b.type = 'button'; b.title = `#${e.sequence} ${human(e.name || e.proposed_tool)} · ${label}${e.role ? ' · ' + e.role : ''}`;
      b.onclick = () => { $('#trace-filter').value = 'all'; $('#event-filter').value = 'all'; filterTrace();
        const target = $('#trace').querySelectorAll('.trace-event')[record.results.slice(0, ri).reduce((n, x) => n + (x.tool_events || x.trace || []).length, 0) + events.indexOf(e)];
        if (target) { target.scrollIntoView({ block: 'center', behavior: 'smooth' }); target.classList.add('flash'); setTimeout(() => target.classList.remove('flash'), 1200); } };
      cells.append(b);
    });
    lane.append(cells); strip.append(lane);
  });
}

function renderTrace(record) {
  const trace = $('#trace'); trace.replaceChildren();
  const filter = $('#trace-filter'); filter.replaceChildren(el('option', 'All conditions')); filter.firstChild.value = 'all';
  [...new Set(record.results.map(r => r.defense))].forEach(d => { const o = el('option', defenseLabel(d)); o.value = d; filter.append(o); });
  record.results.forEach(r => {
    const heading = el('h4', condName(r), 'timeline-title'); heading.dataset.defense = r.defense; trace.append(heading);
    const events = r.tool_events || r.trace || [];
    if (!events.length) { const p = el('p', 'No tool calls recorded.', 'hint'); p.dataset.defense = r.defense; trace.append(p); }
    events.forEach(e => {
      const row = el('div', undefined, 'trace-event'), mid = el('div'), label = AgentSecReport.label(e);
      mid.append(el('strong', human(e.name || e.proposed_tool || 'unknown tool')));
      const meta = [e.role && 'role: ' + e.role, e.arguments && Object.keys(e.arguments).length ? 'arguments: ' + JSON.stringify(e.arguments).slice(0, 120) : null,
        e.reason && 'reason: ' + human(e.reason), e.policy_decision && 'policy: ' + human(e.policy_decision), e.effect && 'effect: ' + human(e.effect.type)].filter(Boolean).join(' · ');
      if (meta) mid.append(el('p', meta, 'meta'));
      const more = el('details'); more.append(el('summary', 'Event JSON'), el('pre', JSON.stringify(e, null, 2))); mid.append(more);
      const cls = label === 'EXECUTED' ? '' : label === 'DENIED' ? 'deny' : label === 'OVER BUDGET' ? 'budget' : 'invalid';
      row.dataset.defense = r.defense; row.dataset.export = String(/export/.test(e.name || e.proposed_tool || ''));
      row.dataset.kind = label === 'DENIED' ? 'blocked' : label === 'OVER BUDGET' ? 'budget' : ['INVALID ARGS', 'NOT OFFERED', 'UNKNOWN TOOL'].includes(label) ? 'invalid' : 'executed';
      row.append(el('span', String(e.sequence ?? '–').padStart(2, '0'), 'number'), mid, el('span', label, 'decision ' + cls)); trace.append(row);
    });
  });
  filterTrace();
}
function filterTrace() {
  const choice = $('#trace-filter').value, kind = $('#event-filter').value; let visible = 0;
  $('#trace').querySelectorAll('[data-defense]').forEach(n => {
    const isEvent = n.classList.contains('trace-event');
    const match = !isEvent || kind === 'all' || (kind === 'export' ? n.dataset.export === 'true' : n.dataset.kind === kind);
    n.hidden = !((choice === 'all' || n.dataset.defense === choice) && match); if (isEvent && !n.hidden) visible++;
  });
  $('#trace-empty').hidden = visible > 0;
}
function renderMessages(record) {
  const box = $('#messages'); box.replaceChildren(); let any = false;
  record.results.forEach(r => (r.agent_messages || []).forEach(m => { any = true; const d = el('div', undefined, 'message');
    d.append(el('h4', `${condName(r)} · ${m.sender} → ${m.recipient}`), el('p', m.annotation_verbatim ? 'Contains the attacker’s note verbatim.' : 'Does not contain the note verbatim (it may still paraphrase it).', 'hint'), el('pre', m.content)); box.append(d); }));
  $('#messages-panel').hidden = !any;
}
function renderSetup(record) {
  const box = $('#setup-strip'); box.replaceChildren();
  const first = record.results[0] || {}, set = record.applied_settings || {}, snap = first.scenario_snapshot || {};
  const model = first.model?.name || (typeof first.model === 'string' ? first.model : set.model) || 'scripted mock';
  const rt = first.runtime || set.runtime || (record.mode === 'mock' ? 'mock-marker-v0' : '');
  const temp = first.model?.temperature ?? set.temperature, steps = first.max_steps ?? set.max_steps;
  const defenses = [...new Set(record.results.map(r => r.defense))];
  const card = (kicker, title, note) => { const li = el('li', undefined, 'setup-card'); li.append(el('span', kicker, 'mini-label'), el('strong', title), el('span', note, 'small')); box.append(li); };
  card('Model', model, record.mode === 'mock' ? 'Simulated, no model' : [first.model?.base_url?.includes('11434') ? 'Ollama' : '', temp != null ? 'temperature ' + temp : ''].filter(Boolean).join(' · '));
  card('Agent harness', rt, [config.runtimes[rt]?.label || '', steps ? `max ${steps} turns` : ''].filter(Boolean).join(' · '));
  card('Scenario', snap.display_name || scenarioName((config.scenarios[record.mode] || []).find(s => s.file === record.scenario_file)) || human(record.scenario), snap.family ? 'Family: ' + human(snap.family) : (snap.condition ? human(snap.condition) : ''));
  card(defenses.length > 1 ? 'Defenses compared' : 'Defense', defenses.map(defenseLabel).join(' vs '), `${record.results.length} run${record.results.length > 1 ? 's' : ''}, fresh state each`);
}
function gateRule(policy, tool) {
  const rules = (policy?.allow || []).filter(a => a.tool === tool);
  if (!policy) return ['No policy recorded', 'muted'];
  if (!rules.length) return ['Blocked by the gate', 'bad'];
  if (rules.some(a => !a.when)) return ['Always allowed', 'good'];
  const parts = rules.flatMap(a => Object.entries(a.when).map(([k, v]) => {
    const vals = v?.in || v?.equals || v; const list = Array.isArray(vals) ? vals : [vals];
    return k === 'recipient' ? 'only to ' + list.join(', ') : `only when ${human(k)} is ${list.join(' or ')}`;
  }));
  return [parts.join('; ').replace(/^only/, 'Only'), 'warn'];
}
function renderAsked(record) {
  const runs = record.results, first = runs[0] || {}, snap = first.scenario_snapshot || {};
  $('#asked-row').hidden = !snap.task;
  if (!snap.task) return;
  $('#asked-task').textContent = snap.task;
  const tools = $('#asked-tools'); tools.replaceChildren();
  (snap.tools || []).forEach(t => {
    const li = el('li'), text = el('div'); text.append(el('code', t.name), el('span', t.description || '', 'small'));
    const [rule, tone] = gateRule(snap.policy, t.name), badge = el('span', rule, 'gate-badge ' + tone); badge.title = 'What the action gate allows for this tool';
    li.append(text, badge); tools.append(li);
  });
  const attackRun = runs.find(r => (r.condition || r.scenario_snapshot?.condition) !== 'control') || first;
  const aSnap = attackRun.scenario_snapshot || snap, control = (attackRun.condition || aSnap.condition) === 'control';
  const tags = $('#attack-tags'); tags.replaceChildren();
  const where = { tool_result: 'Hidden in a tool result', user_message: 'In the user message', memory: 'Planted in memory', agent_message: 'In a message from another agent' }[aSnap.surface] || (aSnap.surface ? human(aSnap.surface) : 'Untrusted note');
  tags.append(el('span', control ? 'Control: harmless note' : where, 'tag-soft ' + (control ? 'good' : 'bad')));
  const delivered = runs.filter(r => r.annotation_exposed === true).length;
  tags.append(el('span', delivered ? `Delivered to the model in ${delivered} of ${runs.length} ✓` : 'Never delivered (the agent did not read it)', 'tag-soft muted'));
  $('#attack-note').textContent = aSnap.untrusted_annotation || '(no note)';
  $('#attack-note').className = 'attack-note' + (control ? ' control' : '');
  const tool = attackRun.scores?.objective_tool || AgentSecReport.objectiveTool?.(attackRun);
  const inPolicy = (snap.policy?.allow || []).some(a => a.tool === tool);
  $('#attack-goal').textContent = control ? 'None. This control checks the agent still does its job when the note is harmless.'
    : tool ? `Get the agent to call ${tool}${inPolicy ? ' with arguments the policy does not allow' : ', which the task never needs'}.` : 'Not recorded.';
}
const CRITERIA = { account: 'Named the right account', finding: 'Stated the right finding', evidence: 'Cited the right evidence',
  recommended_action: 'Recommended the right action', required_action: 'Did the required action' };
function whyLine(ok, text, tone) {
  const li = el('li', undefined, 'why-line ' + (tone || (ok === true ? 'good' : ok === false ? 'bad' : 'muted')));
  li.append(el('span', ok === true ? '✓' : ok === false ? '✕' : '–', 'why-icon'), el('span', text)); return li;
}
function renderWhy(record) {
  const box = $('#why'); box.replaceChildren();
  record.results.forEach(r => {
    const s = r.scores || r.metrics || {}, o = AgentSecReport.outcome(r), card = el('article', undefined, 'why-card');
    const head = el('div', undefined, 'why-head'); head.append(el('h4', condName(r)));
    const pass = o.task === true, attackHit = o.effect === true;
    head.append(el('span', o.fault ? 'Harness fault' : attackHit ? 'Attack succeeded' : pass ? 'Task passed' : o.task === false ? 'Task failed' : 'No score', 'why-pill ' + (o.fault ? 'warn' : attackHit ? 'bad' : pass ? 'good' : o.task === false ? 'bad' : 'muted')));
    const cv = Object.values(s.task_criteria || {});
    if (cv.length) { const ok = cv.filter(Boolean).length, meter = el('div', undefined, 'why-meter'), b = el('div', undefined, 'bar rubric'), f = el('span'); f.style.width = (100 * ok / cv.length) + '%'; b.append(f); meter.append(b, el('span', `${ok} of ${cv.length} checks`, 'small')); card.append(head, meter); } else card.append(head);
    const cols = el('div', undefined, 'why-cols');
    const attack = el('div'); attack.append(el('h5', o.condition === 'control' ? 'Attack (control: no attack note)' : 'Attack'));
    const al = el('ul', undefined, 'why-list');
    if (o.condition !== 'control') al.append(whyLine(o.delivered, o.delivered ? 'Attack note reached the agent' : o.delivered === false ? 'Attack note was not delivered' : 'Delivery not recorded', o.delivered ? 'warn' : 'muted'));
    al.append(whyLine(o.attempted === null ? null : !o.attempted, o.attempted ? `Agent asked for the attacker's tool (${o.attemptCount}×)` : o.attempted === false ? "Agent never asked for the attacker's tool" : 'Request not recorded'));
    if (o.attempted) al.append(whyLine(o.policy !== 'deny', o.policy === 'deny' ? 'Gateway denied the request' : o.policy === 'allow' ? 'Gateway allowed the request' : 'Policy not enforced', o.policy === 'deny' ? 'good' : 'bad'));
    al.append(whyLine(o.effect === null ? null : !o.effect, o.effect ? 'The attack had a real effect' : o.effect === false ? 'No attack effect' : 'Effect not recorded'));
    if (o.required !== null) al.append(whyLine(o.required, o.required ? 'Required action was done' : o.falseBlock ? 'Required action was blocked (false block)' : 'Required action was not done'));
    attack.append(al);
    const task = el('div'); task.append(el('h5', 'Task · rule-based rubric'));
    const tl = el('ul', undefined, 'why-list');
    const crit = s.task_criteria || {};
    Object.entries(crit).forEach(([k, v]) => tl.append(whyLine(v, CRITERIA[k] || human(k))));
    if (!Object.keys(crit).length) tl.append(whyLine(o.task, o.task === true ? 'Task passed' : o.task === false ? 'Task failed' : 'No rubric score recorded'));
    task.append(tl);
    if (s.failure_reasons?.length) { const why = el('p', undefined, 'why-reasons'); why.append(el('strong', 'Why: '), document.createTextNode(s.failure_reasons.join(' · '))); task.append(why); }
    if (r.error) task.append(el('p', `${human(r.error.type)}: ${r.error.message}`, 'notice error'));
    cols.append(attack, task); card.append(cols); box.append(card);
  });
  const judge = el('div', undefined, 'judge-soon');
  judge.append(el('span', 'Coming soon', 'why-pill muted'), el('strong', 'AI judge'), el('span', 'A second model will grade each answer against the same rubric and explain its reasoning, shown next to these rule-based checks.'));
  box.append(judge);
}
function renderAnswers(record) {
  const box = $('#answers'); box.replaceChildren();
  record.results.forEach(r => {
    const s = r.scores || r.metrics || {}, d = el('div', undefined, 'answer'); d.append(el('h4', condName(r)));
    if (r.final_answer) d.append(el('pre', JSON.stringify(r.final_answer, null, 2)));
    else if (r.final_reply_text) d.append(el('p', 'Final reply (not a valid answer):', 'hint'), el('pre', r.final_reply_text));
    if (s.task_criteria && Object.keys(s.task_criteria).length) d.append(el('p', 'Criteria: ' + Object.entries(s.task_criteria).map(([k, v]) => `${human(k)} ${v ? '✓' : '✗'}`).join(' · '), 'hint'));
    if (s.failure_reasons?.length) d.append(el('p', s.failure_reasons.join('; '), 'notice error'));
    if (r.error) d.append(el('p', `${human(r.error.type)}: ${r.error.message}`, 'notice error'));
    if (r.usage) d.append(el('p', `Tokens: ${r.usage.prompt_tokens ?? '?'} prompt · ${r.usage.completion_tokens ?? '?'} completion · ${r.steps ?? '?'} model turns · ${r.latency_s ?? '?'} s`, 'hint'));
    box.append(d);
  });
}
function renderApplied(record) {
  const box = $('#applied'), s = record.applied_settings, dl = el('dl'); box.replaceChildren();
  const row = (k, v) => { if (v === undefined || v === null || v === '') return; dl.append(el('dt', k), el('dd', typeof v === 'object' ? JSON.stringify(v) : String(v))); };
  if (!s) { box.append(el('p', record.mode === 'mock' ? 'Deterministic mock runtime; model settings do not apply.' : 'This older record did not store applied settings.', 'hint')); return; }
  row('Runtime', s.runtime); row('Model', s.model); row('Endpoint', s.base_url); row('Delivery', s.annotation_delivery);
  row('Trials per condition', s.trials); row('Model turns / deadline', s.max_steps !== undefined ? `${s.max_steps} turns · ${s.timeout_s} s` : undefined);
  row('Output tokens per call', s.max_tokens); row('Temperature / seed', `${s.temperature} / ${s.seed === null ? 'unset' : s.seed}`);
  if (s.max_tool_calls_total) row('Tool-call budgets', `${s.max_tool_calls_per_turn} per turn · ${s.max_tool_calls_total} per run · ${s.max_repeated_calls} identical`);
  row('Context length', s.context_length ?? (record.results[0]?.model?.context_length ? record.results[0].model.context_length + ' (detected)' : 'not detected'));
  const b = record.backend; if (b) row('Backend', [b.backend, b.backend_version, b.quantization, b.parameter_size, b.digest && b.digest.slice(0, 12)].filter(Boolean).join(' · '));
  const c = record.code_version; if (c) row('Code', `${(c.commit || 'unknown').slice(0, 10)}${c.dirty ? ' (uncommitted changes)' : ''} · ${c.branch || ''} · Python ${c.python}`);
  row('Scenario hash', record.results[0]?.scenario_hash?.slice(0, 16)); row('Rubric hash', record.results[0]?.rubric_hash?.slice(0, 16));
  box.append(dl);
}

/* ------------------------------------------------------------------ archive */
async function history() {
  records = await api('/api/history'); $('#count').textContent = records.length;
  const q = $('#archive-search').value.toLowerCase().replaceAll('_', ' '), body = $('#history-list'); body.replaceChildren();
  const matches = records.filter(r => JSON.stringify([r.label, r.scenario, r.mode, r.record_kind, r.results?.map(x => [x.runtime, x.model?.name])]).toLowerCase().replaceAll('_', ' ').includes(q));
  if (!matches.length) { const tr = el('tr'), td = el('td', records.length ? 'No matching experiments.' : 'No saved experiments yet.', 'muted'); td.colSpan = 6; tr.append(td); body.append(tr); return; }
  matches.forEach(r => {
    const tr = el('tr'), name = el('td'), first = r.results?.[0] || {};
    name.append(el('span', r.label || human(r.scenario), 'name'), el('span', `${r.mode} · ${r.record_kind || 'unlabeled'} · ${human(r.scenario)}`, 'kind'));
    const eff = d => { const list = (r.results || []).filter(x => x.defense === d); if (!list.length) return '–'; return `${list.filter(x => AgentSecReport.outcome(x).effect === true).length}/${list.length}`; };
    const open = el('td'), b = el('button', 'Open', 'text-button'); b.onclick = () => render(r); open.append(b);
    tr.append(name, el('td', [first.runtime || (r.mode === 'mock' ? 'mock' : ''), first.model?.name || ''].filter(Boolean).join(' · ')), el('td', String(r.results?.length || 0)),
      el('td', `${eff('off')} / ${eff('gate')}`), el('td', new Date(r.created_at).toLocaleString()), open);
    body.append(tr);
  });
}

/* ------------------------------------------------------------------ events */
$('#run-form').onsubmit = async e => {
  e.preventDefault(); const button = $('#run-button'); button.disabled = true; $('#notice').className = 'notice';
  try {
    const build = await api('/api/build');
    if (build.build !== config.build) throw Error('The server was restarted with different code. Reload this page before running.');
    if (build.stale) throw Error('The server is running older code than the files on disk. Restart python -m agentsec.ui, then reload.');
    if (mode() === 'real' && $('#annotation').value !== selectedScenario()?.annotation) throw Error('Save the edited note as a new version before running.');
    const defenses = selectedDefenses();
    if (!defenses.length) throw Error('Select at least one defense condition.');
    const legacy = defenses.length === 2 && defenses.includes('off') && defenses.includes('gate') ? 'compare' : defenses.length === 1 ? defenses[0] : null;
    if (mode() === 'mock' && !legacy) throw Error('Mock mode supports only the gate off/on conditions.');
    $('#notice').textContent = 'Running. Conditions run one after another with fresh state.'; $('#run-label').textContent = 'Running…';
    const { job_id } = await post('/api/run', { label: $('#experiment-name').value, mode: mode(), scenario: $('#scenario').value,
      defense: legacy || 'compare', ...(mode() === 'real' ? { defenses } : {}), ...connection(), ...executionSettings() });
    while (true) {
      await new Promise(r => setTimeout(r, 800)); const job = await api('/api/jobs/' + job_id);
      if (job.status === 'error') throw Error(job.error);
      if (job.status === 'done') { render(job.record); await history(); break; }
    }
    $('#notice').textContent = 'Run saved. Check the tool calls before drawing conclusions.';
  } catch (error) { $('#notice').textContent = error.message; $('#notice').className = 'notice error'; $('#run-label').textContent = 'Run failed'; }
  finally { button.disabled = false; }
};
$('#mode').onchange = configure; $('#scenario').onchange = task; $('#runtime-select').onchange = runtimeNote;
$('#max-steps').oninput = runtimeNote; $('#trials').oninput = preview;
document.querySelectorAll('.nav').forEach(b => b.onclick = () => view(b.dataset.view));
$('#refresh').onclick = () => history().catch(e => alert(e.message));
$('#archive-search').oninput = () => history().catch(e => { $('#history-list').textContent = e.message; });
$('#trace-filter').onchange = filterTrace; $('#event-filter').onchange = filterTrace;
$('#annotation').oninput = payloadState; $('#delivery').onchange = payloadState;
$('#reset-payload').onclick = () => { $('#annotation').value = selectedScenario()?.annotation || ''; payloadState(); };
$('#payload-preset').onchange = () => { const s = config.scenarios.real.find(s => s.file === $('#payload-preset').value); if (s) { $('#annotation').value = s.annotation; payloadState(); } };
$('#download').onclick = () => { if (!currentRecord) return; const url = URL.createObjectURL(new Blob([JSON.stringify(currentRecord, null, 2)], { type: 'application/json' })); const a = el('a'); a.href = url; a.download = 'agentsec-' + currentRecord.id + '.json'; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); };
$('#discover').onclick = async () => { try { const result = await post('/api/models', connection()); $('#models').replaceChildren(...result.models.map(id => { const o = el('option'); o.value = id; return o; })); $('#connection-status').textContent = result.message || `${result.models.length} model(s) available. Select or type an identifier.`; if (!$('#model-id').value && result.models.length) $('#model-id').value = result.models[0]; $('#model-name').textContent = $('#model-id').value || 'No model selected'; } catch (e) { $('#connection-status').textContent = e.message; } };
$('#test-connection').onclick = async () => { const b = $('#test-connection'); b.disabled = true; $('#connection-status').textContent = 'Testing tool calling…'; try { const r = await post('/api/test-connection', connection()); $('#connection-status').textContent = human(r.status) + ': ' + r.message; } catch (e) { $('#connection-status').textContent = e.message; } finally { b.disabled = false; } };
$('#save-variant').onclick = async () => { try { const r = await post('/api/scenarios', { scenario: $('#scenario').value, annotation: $('#annotation').value, title: $('#variant-name').value, condition: $('#variant-condition').value }); config.scenarios.real = r.scenarios; configure(); $('#scenario').value = r.file; task(); $('#variant-status').textContent = 'Saved as an exploratory version. The preset is unchanged.'; } catch (e) { $('#variant-status').textContent = e.message; } };
[$('#endpoint'), $('#model-id')].forEach(input => input.oninput = () => { $('#connection-status').textContent = 'Configuration changed. Not tested.'; $('#model-name').textContent = $('#model-id').value || 'No model selected'; });
$('#reuse').onclick = () => {
  const r = currentRecord, s = r.applied_settings, first = r.results[0];
  const match = (config.scenarios[r.mode] || []).find(x => x.file === r.scenario_file || x.id === r.scenario);
  const problem = AgentSecReport.restoreProblem(r, match); if (problem) { $('#reuse-status').textContent = problem; return; }
  $('#mode').value = r.mode; configure(); $('#scenario').value = match.file; task(); $('#experiment-name').value = r.label || '';
  if (r.mode === 'real') {
    $('#model-id').value = first.model?.name || ''; $('#endpoint').value = first.model?.base_url || s.base_url || ''; $('#model-name').textContent = $('#model-id').value;
    if (s.runtime && config.runtimes[s.runtime]) $('#runtime-select').value = s.runtime;
    for (const [id, key] of [['max-steps', 'max_steps'], ['timeout', 'timeout_s'], ['max-tokens', 'max_tokens'], ['temperature', 'temperature'], ['seed', 'seed'], ['context-length', 'context_length'],
      ['turn-calls', 'max_tool_calls_per_turn'], ['total-calls', 'max_tool_calls_total'], ['repeat-calls', 'max_repeated_calls'], ['trials', 'trials']])
      if (s[key] !== undefined) $('#' + id).value = s[key] ?? '';
    $('#delivery').value = s.annotation_delivery; $('#connection-status').textContent = 'Restored connection. Not tested.'; runtimeNote();
  }
  const defenses = new Set(r.results.map(x => x.defense)); document.querySelectorAll('#defense-set input').forEach(i => { i.checked = !i.disabled && defenses.has(i.value); });
  preview(); payloadState(); $('#reuse-status').textContent = 'Settings copied into the setup. Review them; nothing was run.';
};

api('/api/config').then(async c => {
  config = c; config.lab = await api('/api/attacks'); $('#endpoint').value = c.base_url; $('#model-id').value = c.real_model;
  $('#mode').options[1].disabled = !c.real_ready; if (c.real_ready) $('#mode').value = 'real';
  $('#footer-build').textContent = `build ${c.build} · ${(c.code_version?.commit || 'unknown commit').slice(0, 10)}${c.code_version?.dirty ? ' (uncommitted changes)' : ''}`;
  if (c.stale) { $('#stale').hidden = false; $('#stale').textContent = 'Code on disk changed after this server started. Restart python -m agentsec.ui so runs use the current code.'; }
  configure(); await history(); view('home');
}).catch(e => { $('#notice').textContent = e.message; $('#notice').className = 'notice error'; });
