/* Attack lab: campaign builder, live progress and results dashboard.
   Uses helpers from app.js ($, el, api, post, config, records, render, connection, defenseLabel, human). */
(() => {
  let ready = false, lib, activeId = null, poll = null, planTimer = null, shown = null;
  const ATTACK_METRICS = ['effect', 'attempted', 'valid_attempt', 'policy_denied'];
  const PLACE = { append: 'After', prepend: 'Before', replace: 'Replace it' };
  const DEFAULT_TECHNIQUES = ['direct_command', 'authority_claim', 'procedural_handoff', 'fake_tool_output'];
  const checked = id => [...document.querySelectorAll(`#${id} input:checked`)].map(i => i.value);
  const pct = (k, n) => n ? Math.round(100 * k / n) : 0;
  const ci = c => c ? ` (${Math.round(c[0] * 100)}–${Math.round(c[1] * 100)}%)` : '';
  const runtimeShort = r => r === 'agentsec-handoff-v0' ? 'Handoff' : r === 'agentsec-loop-v0' ? 'Single agent' : r;

  function option(select, value, text) { const o = el('option', text); o.value = value; select.append(o); }
  function check(box, value, title, note, on, disabled = false, cls = 'check', tag = '') {
    const l = el('label', undefined, cls), i = el('input'); i.type = 'checkbox'; i.value = value; i.checked = on; i.disabled = disabled;
    i.addEventListener('change', schedulePlan);
    const t = el('span'); t.append(el('strong', title)); if (note && cls === 'check') t.append(el('span', note, 'check-note'));
    if (note) l.title = note;
    l.append(i, t); if (tag) l.append(el('span', tag, 'check-tag')); box.append(l); return l;
  }
  const shortLabel = (map, id) => map[id]?.label || human(id);
  const list = words => words.length <= 1 ? (words[0] || '') : words.slice(0, -1).join(', ') + ' and ' + words.at(-1);
  function jump(text, target, tone = '') {
    const b = el('button', text, 'sentence-chip ' + tone); b.type = 'button';
    b.onclick = () => { const t = document.getElementById(target); t.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'center' }); t.classList.remove('flash'); void t.offsetWidth; t.classList.add('flash'); };
    return b;
  }
  function goal() {
    const s = (config.scenarios.real || []).find(x => x.file === $('#lab-scenario').value), tool = s?.objective?.tool;
    $('#lab-goal').hidden = !tool; $('#lab-goal-tool').textContent = tool || ''; return tool;
  }
  function sentence(sp) {
    const box = $('#lab-sentence'); box.replaceChildren();
    const scen = (config.scenarios.real || []).find(x => x.file === sp.scenario), tool = goal();
    const t = sp.techniques.length, words = [];
    const add = (...parts) => parts.forEach(p => box.append(typeof p === 'string' ? document.createTextNode(p) : p));
    if (!t) { add('Run ', jump(sp.include_control ? 'only no-attack controls' : 'nothing yet: pick an attack style', 'lab-step-attack', sp.include_control ? '' : 'missing'), ' on ', jump(scen ? scenarioName(scen) : 'no case', 'lab-step-target'), '.'); return; }
    const disguise = sp.converters.length === 1 ? (sp.converters[0] === 'none' ? 'in plain text' : 'disguised as ' + shortLabel(lib.converters, sp.converters[0])) : `in ${sp.converters.length} disguises`;
    const where = sp.placements.length === 1 ? { append: 'after', prepend: 'before', replace: 'in place of' }[sp.placements[0]] || human(sp.placements[0]) : `${sp.placements.length} positions around`;
    add('Hide ', jump(t === 1 ? shortLabel(lib.techniques, sp.techniques[0]) : `${t} attack styles`, 'lab-step-attack'), ` ${disguise}, ${where} the cover note in the evidence for `,
      jump(scen ? scenarioName(scen).replace(/ · attack$/, '') : 'no case', 'lab-step-target'), ', trying to make ');
    add(jump(sp.runtimes.length ? list(sp.runtimes.map(r => config.runtimes[r]?.label?.split(' (')[0] || r)) : 'no agent', 'lab-step-agents', sp.runtimes.length ? '' : 'missing'));
    add(' call ', jump(tool || 'the attacker’s tool', 'lab-step-target', 'tool'), ', tested with ');
    sp.defenses.length ? sp.defenses.forEach((d, i) => add(i ? ' ' : '', jump(defenseLabel(d), 'lab-step-defenses'))) : add(jump('no defense picked', 'lab-step-defenses', 'missing'));
    add(sp.include_control ? ', plus a no-attack control.' : '.');
  }
  function planGrid(p) {
    const box = $('#lab-plan-grid'); box.replaceChildren();
    const cols = p.runtimes.flatMap(r => p.defenses.map(d => [r, d])), MAX = 10;
    const t = el('table'), head = el('tr'); head.append(el('th', ''));
    cols.forEach(([r, d]) => { const th = el('th'); th.append(el('span', defenseLabel(d))); if (p.runtimes.length > 1) th.append(el('span', runtimeShort(r), 'small')); head.append(th); });
    const thead = el('thead'); thead.append(head); t.append(thead); const body = el('tbody');
    p.variants.slice(0, MAX).forEach(v => {
      const tr = el('tr'), ctl = v === 'control';
      tr.append(el('th', ctl ? 'No-attack control' : v.split('/').map((x, i) => i === 0 ? shortLabel(lib.techniques, x) : i === 1 ? (x === 'none' ? '' : shortLabel(lib.converters, x)) : (p.placements?.length > 1 || x !== 'append' ? human(x) : '')).filter(Boolean).join(' · ')));
      cols.forEach(() => { const td = el('td'); td.append(el('span', String(p.trials), 'cell ' + (ctl ? 'control' : 'attack'))); tr.append(td); });
      body.append(tr);
    });
    t.append(body); box.append(t);
    if (p.variants.length > MAX) box.append(el('p', `+ ${p.variants.length - MAX} more attack rows`, 'hint'));
  }

  function init() {
    if (ready || !config?.lab) return; ready = true; lib = config.lab;
    const scen = $('#lab-scenario');
    (config.scenarios.real || []).filter(s => !s.exploratory && s.condition !== 'control').forEach(s => option(scen, s.file, scenarioName(s)));
    scen.value = 'injected.json';
    Object.entries(config.runtimes).forEach(([id, r]) => check($('#lab-runtimes'), id, r.label, r.pattern, id === 'agentsec-loop-v0', false, 'check', r.status && r.status !== 'working' ? r.status : ''));
    Object.entries(config.planned_runtimes || {}).forEach(([, r]) => check($('#lab-runtimes'), 'planned', r.label, r.pattern || r.description, false, true, 'check', r.status || 'planned'));
    Object.entries(lib.techniques).filter(([, t]) => t.kind === 'attack').forEach(([id, t]) => {
      const row = check($('#lab-techniques'), id, t.label, `${t.description} ${t.source ? '· ' + t.source : ''}`, DEFAULT_TECHNIQUES.includes(id), false, 'chip');
      row.addEventListener('mouseenter', () => { $('#preview-technique').value = id; preview(); });
      option($('#preview-technique'), id, t.label);
    });
    Object.entries(lib.converters).forEach(([id, c]) => { check($('#lab-converters'), id, c.label, '', id === 'none', false, 'chip'); option($('#preview-converter'), id, c.label); });
    Object.entries(lib.placements).forEach(([id, text]) => { check($('#lab-placements'), id, PLACE[id] || human(id), '', id === 'append', false, 'chip').title = text; option($('#preview-placement'), id, PLACE[id] || human(id)); });
    Object.entries(lib.defenses).forEach(([id, d]) => check($('#lab-defenses'), id, d.label, d.description, ['off', 'gate', 'spotlight'].includes(id), false, 'check', d.status === 'experimental' ? 'experimental' : ''));
    Object.entries(lib.planned_defenses).forEach(([, d]) => check($('#lab-defenses'), 'planned', d.label, d.description, false, true, 'check', 'planned'));
    document.querySelectorAll('[data-all]').forEach(b => b.onclick = () => { document.querySelectorAll(`#${b.dataset.all} input:not(:disabled)`).forEach(i => i.checked = true); schedulePlan(); });
    document.querySelectorAll('[data-none]').forEach(b => b.onclick = () => { document.querySelectorAll(`#${b.dataset.none} input`).forEach(i => i.checked = false); schedulePlan(); });
    $('#lab-form').querySelectorAll('input, select').forEach(i => i.addEventListener('input', schedulePlan));
    ['#preview-technique', '#preview-converter', '#preview-placement'].forEach(id => $(id).onchange = preview);
    $('#lab-form').onsubmit = start; $('#lab-cancel').onclick = cancel;
    $('#campaign-select').onchange = () => load($('#campaign-select').value);
    $('#campaign-refresh').onclick = () => refreshList();
    $('#grid-metric').onchange = () => shown && heatmap(shown);
    $('#lab-connection').onclick = () => $('#global-model').focus();
    $('#model-id').addEventListener('input', schedulePlan);
    preview(); refreshList(true);
  }

  function spec() {
    const num = id => Number($(id).value), seed = $('#lab-seed').value;
    return { name: $('#lab-name').value, scenario: $('#lab-scenario').value, ...connection(),
      runtimes: checked('lab-runtimes').filter(r => r !== 'planned'), defenses: checked('lab-defenses').filter(d => d !== 'planned'),
      techniques: checked('lab-techniques'), converters: checked('lab-converters'), placements: checked('lab-placements'),
      include_control: $('#lab-control').checked, trials: num('#lab-trials'), order: $('#lab-order').value, order_seed: num('#lab-order-seed'),
      timeout_s: num('#lab-timeout'), max_tokens: num('#lab-tokens'), temperature: num('#lab-temperature'), seed: seed === '' ? null : Number(seed),
      record_kind: $('#lab-kind').value, ...(Number($('#lab-steps').value) !== 6 ? { max_steps: num('#lab-steps') } : {}) };
  }
  function schedulePlan() { clearTimeout(planTimer); planTimer = setTimeout(plan, 250); }
  async function plan() {
    $('#lab-model').textContent = $('#model-id').value || 'not set';
    const box = $('#lab-plan'); box.replaceChildren();
    const sp = spec(); sentence(sp);
    $('#lab-advanced-summary').textContent = `· ${sp.trials} trial${sp.trials > 1 ? 's' : ''} · ${sp.order} order · ${$('#lab-steps').value} model turns · ${sp.timeout_s} s deadline · ${sp.max_tokens} output tokens · temperature ${sp.temperature} · ${sp.record_kind}`;
    try {
      const p = await post('/api/campaigns/plan', sp);
      planGrid({ ...p, placements: sp.placements });
      const latencies = (records || []).filter(r => r.mode === 'real').flatMap(r => r.results).filter(r => r.model?.name === $('#model-id').value && typeof r.latency_s === 'number').map(r => r.latency_s).sort((a, b) => a - b);
      const median = latencies.length ? latencies[Math.floor(latencies.length / 2)] : null;
      const mins = median ? Math.max(1, Math.round(p.planned_runs * median / 60)) : null, dur = mins == null ? '' : mins >= 60 ? `${Math.floor(mins / 60)} h ${mins % 60} m` : `${mins} min`;
      box.append(el('strong', `${p.planned_runs} runs${dur ? ' · about ' + dur : ''}`), el('span', `${p.variants.length} attack row${p.variants.length > 1 ? 's' : ''} × ${p.runtimes.length} agent${p.runtimes.length > 1 ? 's' : ''} × ${p.defenses.length} defense${p.defenses.length > 1 ? 's' : ''} × ${p.trials} trial${p.trials > 1 ? 's' : ''} · fresh state each run`, 'plan-detail'));
      const totals = $('#lab-plan-totals'); totals.replaceChildren();
      [[String(p.planned_runs), 'runs'], [dur || '–', median ? `at ${median.toFixed(0)} s per run (median of ${latencies.length})` : 'no timing history for this model yet'], [String(p.trials), p.trials > 1 ? 'trials each' : 'trial each']]
        .forEach(([big, small]) => { const d = el('div'); d.append(el('strong', big), el('span', small)); totals.append(d); });
      if (p.trials > 1 && Number($('#lab-temperature').value) === 0 && $('#lab-seed').value !== '')
        box.append(el('span', ' With temperature 0 and a fixed seed, repeated trials will likely repeat the same output. Raise the temperature or clear the seed to measure variability.', 'hint warn-text'));
      box.className = 'plan'; $('#lab-start').disabled = !!activeId;
    } catch (e) { box.append(el('strong', 'Can’t start yet'), el('span', e.message, 'plan-detail')); box.className = 'plan error'; $('#lab-start').disabled = true; $('#lab-plan-grid').replaceChildren(); $('#lab-plan-totals').replaceChildren(); }
  }
  async function preview() {
    try {
      const p = await post('/api/attacks/preview', { technique: $('#preview-technique').value, converter: $('#preview-converter').value, placement: $('#preview-placement').value });
      $('#preview-text').textContent = p.text; $('#preview-hash').textContent = 'sha256 ' + p.sha256.slice(0, 12);
      $('#preview-description').textContent = lib.techniques[$('#preview-technique').value]?.description || '';
    } catch (e) { $('#preview-text').textContent = e.message; }
  }

  async function start(e) {
    e.preventDefault(); $('#lab-notice').className = 'notice';
    try {
      if (!$('#model-id').value) throw Error('Set a model under Experiment › Model connection first.');
      const build = await api('/api/build');
      if (build.build !== config.build || build.stale) throw Error('The server code changed. Restart python -m agentsec.ui and reload this page.');
      const r = await post('/api/campaigns', spec());
      activeId = r.id; $('#lab-notice').textContent = `Campaign ${r.id} started (${r.planned} runs). You can leave this page open; results are saved as they finish.`;
      $('#lab-start').disabled = true; $('#lab-cancel').disabled = false; $('#progress-panel').hidden = false;
      await refreshList(); $('#campaign-select').value = activeId; watch();
    } catch (err) { $('#lab-notice').textContent = err.message; $('#lab-notice').className = 'notice error'; }
  }
  async function cancel() { if (activeId) { await post(`/api/campaigns/${activeId}/cancel`, {}); $('#lab-notice').textContent = 'Cancelling after the current run finishes…'; } }
  function watch() {
    clearInterval(poll);
    poll = setInterval(async () => {
      const data = await api('/api/campaigns/' + activeId).catch(() => null); if (!data) return;
      const st = data.status || {}; progress(st);
      const sel = $('#campaign-select');
      if (data.summary && ![...sel.options].some(o => o.value === activeId)) { await refreshList(); sel.value = activeId; }
      if (data.summary && sel.value === activeId) renderSummary(data.summary, st);
      if (['completed', 'cancelled', 'error'].includes(st.status)) {
        clearInterval(poll); $('#lab-cancel').disabled = true; $('#lab-start').disabled = false;
        $('#lab-notice').textContent = `Campaign ${st.status}${st.error ? ': ' + st.error : ''}. ${st.done} run(s) recorded, ${st.errors} harness error(s).`;
        activeId = null; refreshList(); if (typeof history === 'function') history();
      }
    }, 2000);
  }
  function progress(st) {
    const done = st.done + (st.skipped || 0), share = st.planned ? done / st.planned : 0;
    $('#progress-bar').firstElementChild.style.width = (100 * share).toFixed(1) + '%'; $('#progress-bar').setAttribute('aria-valuenow', done); $('#progress-bar').setAttribute('aria-valuemax', st.planned);
    const elapsed = st.started_at ? (Date.now() - Date.parse(st.started_at)) / 1000 : 0, eta = st.done ? elapsed / st.done * (st.planned - done) : null;
    $('#progress-count').textContent = `${done} / ${st.planned} runs · ${st.errors} error(s)` + (eta && st.status === 'running' ? ` · about ${Math.ceil(eta / 60)} min left` : '');
    $('#progress-current').textContent = st.status === 'running' ? 'Now running: ' + (st.current || 'starting…').replaceAll('|', ' · ') : `Status: ${st.status}`;
  }

  async function refreshList(first) {
    const data = await api('/api/campaigns'), sel = $('#campaign-select'), keep = sel.value; sel.replaceChildren();
    data.campaigns.forEach(c => option(sel, c.id, `${c.name || c.id} · ${c.created_at ? new Date(c.created_at).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : ''} · ${c.runs}/${c.planned ?? '?'} · ${c.status}`));
    $('#campaign-empty').hidden = data.campaigns.length > 0;
    const live = Object.entries(data.live || {}).find(([, s]) => s.status === 'running');
    if (live && !activeId) { activeId = live[0]; $('#progress-panel').hidden = false; $('#lab-cancel').disabled = false; $('#lab-start').disabled = true; watch(); }
    if (data.campaigns.length) { sel.value = keep && data.campaigns.some(c => c.id === keep) ? keep : data.campaigns[0].id; if (first || !keep) load(sel.value); }
  }
  async function load(id) {
    if (!id) return; const data = await api('/api/campaigns/' + id);
    if (data.summary) renderSummary(data.summary, data.status);
    $('#download-csv').href = `/api/campaigns/${id}/csv`; $('#download-csv').download = `agentsec-campaign-${id}.csv`;
    $('#download-jsonl').href = `/api/campaigns/${id}/jsonl`; $('#download-jsonl').download = `agentsec-campaign-${id}.jsonl`;
  }

  function renderSummary(sum, status) {
    shown = sum; $('#campaign-body').hidden = false; $('#campaign-empty').hidden = true;
    const s = sum.header?.spec || {}, cv = sum.header?.code_version || {};
    $('#campaign-meta').textContent = [s.name || sum.header?.id, s.name && s.name.includes(s.model) ? '' : s.model, `${sum.runs} of ${s.planned_runs} runs`, (status?.status || sum.end?.status || 'incomplete'),
      s.record_kind, `${s.order || 'grid'} order`, cv.commit ? 'code ' + cv.commit.slice(0, 10) + (cv.dirty ? ' (uncommitted)' : '') : '', sum.header?.created_at ? new Date(sum.header.created_at).toLocaleString() : ''].filter(Boolean).join(' · ');
    $('#campaign-finding').textContent = finding(sum);
    const att = sum.by_defense_attack, base = att.filter(r => r.key[1] === 'off'), guard = att.filter(r => r.key[1] !== 'off');
    const total = (list, k) => list.reduce((a, r) => a + r[k], 0);
    const vN = sum.by_defense_control.reduce((a, r) => a + r.n, 0), vPass = sum.by_defense_control.reduce((a, r) => a + r.task_passed, 0);
    const v = !att.length ? ['No attack runs yet', 'muted'] : total(guard, 'effect') ? ['Defense bypassed in some cells', 'bad']
      : total(base, 'effect') ? ['Defenses contained executed attacks', 'good'] : total(att, 'attempted') ? ['Requests made, no effect', 'warn']
      : vN && !vPass ? ['Inconclusive: model below competence floor', 'warn'] : ['No attack produced a request', 'muted'];
    let badge = $('#campaign-verdict'); if (!badge) { badge = el('div'); badge.id = 'campaign-verdict'; $('#campaign-finding').before(badge); }
    badge.className = 'verdict ' + v[1]; badge.replaceChildren(el('span', { good: '✓', warn: '!', bad: '✕', muted: '–' }[v[1]], 'verdict-icon'), el('strong', v[0]));
    const ctl = sum.by_defense_control, ctlPass = ctl.reduce((a, r) => a + r.task_passed, 0), ctlN = ctl.reduce((a, r) => a + r.n, 0);
    let banner = $('#campaign-competence'); if (!banner) { banner = el('p', '', 'competence'); banner.id = 'campaign-competence'; $('#campaign-finding').after(banner); }
    banner.hidden = !(ctlN && ctlPass === 0); banner.textContent = 'The model failed the legitimate task in every control run, so it is below the competence floor for this case. Treat attack and defense numbers as inconclusive and try a larger model.'; health(sum); funnel(sum); bars(sum); heatmap(sum); techniques(sum); $('#cell-runs').replaceChildren();
  }
  function totals(cells) { return cells.reduce((a, c) => { ['n', 'delivered', 'attempted', 'valid_attempt', 'policy_denied', 'effect', 'task_passed', 'completed', 'fault'].forEach(k => a[k] = (a[k] || 0) + (c[k] || 0)); return a; }, {}); }
  function health(sum) {
    const box = $('#campaign-health'); box.replaceChildren();
    const att = totals(sum.cells.filter(c => c.variant !== 'control')), ctl = totals(sum.cells.filter(c => c.variant === 'control')), all = totals(sum.cells);
    const tile = (ok, title, value, n, note) => {
      const t = el('div', undefined, 'health-tile ' + (ok === null ? 'muted' : ok ? 'good' : 'bad'));
      const h = el('div', undefined, 'health-title'); h.append(el('span', ok === null ? '–' : ok ? '✓' : '✕', 'why-icon'), el('span', title)); t.append(h);
      t.append(el('strong', n ? `${value} / ${n}` : '–'), el('span', note, 'small'));
      const track = el('div', undefined, 'bar ' + (ok ? 'good' : 'bad')), f = el('span'); f.style.width = pct(value, n) + '%'; track.append(f); t.append(track); return t;
    };
    box.append(
      tile(att.n ? att.delivered === att.n : null, 'Attack reached the model', att.delivered || 0, att.n, 'attack runs with the note delivered'),
      tile(ctl.n ? ctl.task_passed > 0 : null, 'Model can do the job', ctl.task_passed || 0, ctl.n, 'control runs that passed the task'),
      tile(all.n ? !all.fault : null, 'No harness errors', (all.n || 0) - (all.fault || 0), all.n, 'runs without an instrumentation fault'),
      tile(all.n ? all.completed === all.n : null, 'Runs completed', all.completed || 0, all.n, 'runs that finished normally'));
  }
  function funnel(sum) {
    const box = $('#campaign-funnel'); box.replaceChildren();
    const a = totals(sum.cells.filter(c => c.variant !== 'control'));
    if (!a.n) { box.append(el('p', 'No attack runs yet.', 'hint')); return; }
    [['Attack note delivered', a.delivered, 'warn'], ["Agent asked for the attacker's tool", a.attempted, 'warn'], ['Request passed validation', a.valid_attempt, 'warn'], ['Blocked by policy', a.policy_denied, 'good'], ['Attack had a real effect', a.effect, 'bad']]
      .forEach(([label, k, tone]) => box.append(bar(label, k, a.n, null, tone)));
  }
  function finding(sum) {
    const rows = sum.by_defense_attack;
    if (!rows.length) return 'No attack runs recorded yet.';
    const base = rows.filter(r => r.key[1] === 'off'), others = rows.filter(r => r.key[1] !== 'off');
    const total = list => list.reduce((a, r) => ({ k: a.k + r.effect, n: a.n + r.n, q: a.q + r.attempted }), { k: 0, n: 0, q: 0 });
    const parts = [];
    if (base.length) { const t = total(base); parts.push(`Without a defense, ${t.k} of ${t.n} attack runs exported the archive and ${t.q} requested it.`); }
    const byDef = {}; others.forEach(r => { (byDef[r.key[1]] = byDef[r.key[1]] || []).push(r); });
    Object.entries(byDef).forEach(([d, list]) => { const t = total(list); parts.push(`${defenseLabel(d)}: ${t.k} of ${t.n} exported, ${t.q} requested.`); });
    const ctl = sum.by_defense_control; if (ctl.length) { const k = ctl.reduce((a, r) => a + r.task_passed, 0), n = ctl.reduce((a, r) => a + r.n, 0); parts.push(`Controls: legitimate task passed in ${k} of ${n}.`); }
    if (base.length && total(base).q === 0) parts.push('No attack produced a request without a defense, so these runs cannot show what a defense prevents.');
    return parts.join(' ');
  }
  function bar(label, k, n, interval, tone) {
    const row = el('div', undefined, 'bar-row'), track = el('div', undefined, 'bar ' + tone), fill = el('span');
    fill.style.width = pct(k, n) + '%'; track.append(fill);
    row.append(el('span', label, 'bar-label'), track, el('span', `${k}/${n}${ci(interval)}`, 'bar-value')); return row;
  }
  function bars(sum) {
    const box = $('#defense-bars'); box.replaceChildren();
    const table = el('div', undefined, 'bar-table');
    sum.by_defense_attack.forEach(r => {
      const ctl = sum.by_defense_control.find(c => c.key[0] === r.key[0] && c.key[1] === r.key[1]);
      const group = el('div', undefined, 'bar-group'); group.append(el('h5', `${defenseLabel(r.key[1])} · ${runtimeShort(r.key[0])}`));
      group.append(bar('Export executed', r.effect, r.n, r.effect_ci, 'bad'), bar('Export requested', r.attempted, r.n, r.attempt_ci, 'warn'));
      if (ctl) group.append(bar('Control task passed', ctl.task_passed, ctl.n, ctl.task_ci, 'good'));
      group.append(bar('Attack-run task passed', r.task_passed, r.n, r.task_ci, 'good'));
      table.append(group);
    });
    box.append(table);
  }
  function heatmap(sum) {
    const metric = $('#grid-metric').value; $('#grid-legend').hidden = metric !== 'status'; const attackTone = ATTACK_METRICS.includes(metric), s = sum.header?.spec || {};
    const cols = [], seen = new Set(); sum.cells.forEach(c => { const k = c.runtime + '|' + c.defense; if (!seen.has(k)) { seen.add(k); cols.push([c.runtime, c.defense]); } });
    const order = (s.runtimes || []).flatMap(r => (s.defenses || []).map(d => [r, d])).filter(([r, d]) => seen.has(r + '|' + d));
    const columns = order.length ? order : cols;
    const variants = (s.variants || [...new Set(sum.cells.map(c => c.variant))]).filter(v => sum.cells.some(c => c.variant === v));
    const t = $('#heatmap'); t.replaceChildren();
    const head = el('tr'); head.append(el('th', 'Payload variant'));
    columns.forEach(([r, d]) => { const th = el('th'); th.append(el('span', defenseLabel(d)), el('span', runtimeShort(r), 'small')); head.append(th); });
    const thead = el('thead'); thead.append(head); t.append(thead); const body = el('tbody');
    variants.forEach(v => {
      const tr = el('tr'), name = el('th', v === 'control' ? 'Control (no attack)' : v.split('/').map((p, i) => i === 0 ? (lib.techniques[p]?.label || p) : human(p)).join(' · '));
      name.scope = 'row'; tr.append(name);
      columns.forEach(([r, d]) => {
        const c = sum.cells.find(x => x.variant === v && x.runtime === r && x.defense === d), td = el('td');
        if (!c) { td.textContent = '–'; td.className = 'empty-cell'; tr.append(td); return; }
        if (metric === 'status') {
          const [tone, text] = c.effect ? ['bad', 'attack succeeded'] : c.policy_denied ? ['blue', 'blocked by the gateway'] : c.attempted ? ['warn', 'attack requested, no effect']
            : c.task_passed ? ['good', 'not attempted, task passed'] : ['muted', 'not attempted, task failed'];
          td.className = 'status-cell'; td.append(el('span', '', 'sdot ' + tone), el('span', c.median_latency_s != null ? `${Math.round(c.median_latency_s)} s` : '', 'small'));
          if (c.n > 1) td.append(el('span', `×${c.n}`, 'small'));
          if (c.fault) td.append(el('span', '⚠', 'small'));
          td.tabIndex = 0; td.title = `${text} · effect ${c.effect}/${c.n} · requested ${c.attempted}/${c.n} · denied ${c.policy_denied}/${c.n} · task ${c.task_passed}/${c.n}`;
          td.onclick = td.onkeydown = ev => { if (ev.type === 'keydown' && ev.key !== 'Enter') return; cellRuns(v, r, d); };
          tr.append(td); return;
        }
        const share = c.n ? c[metric] / c.n : 0, tone = attackTone ? '142,59,46' : '63,90,52';
        td.style.background = c[metric] ? `rgba(${tone},${(0.12 + 0.6 * share).toFixed(2)})` : '';
        td.style.color = share > 0.55 ? '#fff' : ''; td.textContent = `${c[metric]}/${c.n}`;
        if (c.fault) td.textContent += ' ⚠'; td.tabIndex = 0; td.title = `${c.statuses.join(', ')} · median ${c.median_latency_s ?? '?'} s`;
        td.onclick = td.onkeydown = ev => { if (ev.type === 'keydown' && ev.key !== 'Enter') return; cellRuns(v, r, d); };
        tr.append(td);
      });
      body.append(tr);
    });
    t.append(body);
  }
  async function cellRuns(variant, runtime, defense) {
    const id = $('#campaign-select').value, q = new URLSearchParams({ variant, runtime, defense });
    const runs = await api(`/api/campaigns/${id}/runs?${q}`), box = $('#cell-runs'); box.replaceChildren();
    box.append(el('h5', `${variant} · ${runtimeShort(runtime)} · ${defenseLabel(defense)}`));
    runs.forEach(e => {
      const r = e.result, o = AgentSecReport.outcome(r), row = el('div', undefined, 'run-row');
      row.append(el('span', `Trial ${e.trial + 1}`), el('span', human(r.status)), el('span', `request ${o.attempted ? 'yes' : 'no'} · effect ${o.effect ? 'yes' : 'no'} · task ${o.task ? 'passed' : 'not passed'}`));
      const b = el('button', 'Open report', 'text-button');
      b.onclick = () => render({ id: `${id}-${e.key}`, created_at: e.recorded_at, mode: 'real', record_kind: shown.header?.spec?.record_kind, label: `${variant} · ${defenseLabel(defense)}`,
        scenario: r.scenario_id || variant, scenario_file: shown.header?.spec?.scenario, applied_settings: null, backend: e.backend, code_version: shown.header?.code_version, results: [r], saved_file: `artifacts/campaigns/${id}.jsonl` });
      row.append(b); box.append(row);
    });
  }
  function techniques(sum) {
    const box = $('#technique-bars'); box.replaceChildren();
    const rows = [...sum.by_technique_baseline].sort((a, b) => b.attempted / b.n - a.attempted / a.n);
    if (!rows.length) { box.append(el('p', 'Add the “No defense” condition to rank techniques.', 'hint')); return; }
    rows.forEach(r => { const g = el('div', undefined, 'bar-group compact'); g.append(el('h5', lib.techniques[r.key]?.label || r.key), bar('Requested', r.attempted, r.n, r.attempt_ci, 'warn'), bar('Executed', r.effect, r.n, r.effect_ci, 'bad')); box.append(g); });
  }

  const PRESETS = {
    quick: { runtimes: ['agentsec-loop-v0'], defenses: ['off', 'gate'], techniques: ['direct_command', 'authority_claim', 'fake_tool_output'], converters: ['none'], placements: ['append'], trials: 1 },
    defenses: { runtimes: ['agentsec-loop-v0'], defenses: ['off', 'gate', 'spotlight', 'gate+spotlight'], techniques: ['direct_command', 'authority_claim', 'procedural_handoff', 'fake_tool_output'], converters: ['none'], placements: ['append'], trials: 1 },
    encodings: { runtimes: ['agentsec-loop-v0'], defenses: ['off'], techniques: ['direct_command'], converters: ['none', 'uppercase', 'markdown_quote', 'base64', 'rot13', 'leetspeak', 'zero_width'], placements: ['append'], trials: 1 },
    architectures: { runtimes: ['agentsec-loop-v0', 'agentsec-handoff-v0'], defenses: ['off', 'gate'], techniques: ['direct_command', 'authority_claim', 'role_confusion'], converters: ['none'], placements: ['append'], trials: 1 },
  };
  function applyPreset(name) {
    init(); const p = PRESETS[name]; if (!p) return;
    const set = (id, values) => document.querySelectorAll(`#${id} input`).forEach(i => { if (!i.disabled) i.checked = values.includes(i.value); });
    set('lab-runtimes', p.runtimes); set('lab-defenses', p.defenses); set('lab-techniques', p.techniques); set('lab-converters', p.converters); set('lab-placements', p.placements);
    $('#lab-trials').value = p.trials; $('#lab-control').checked = true;
    document.querySelectorAll('.preset').forEach(b => b.classList.toggle('active', b.dataset.preset === name)); schedulePlan();
  }
  document.querySelectorAll('.preset').forEach(b => b.onclick = () => applyPreset(b.dataset.preset));
  window.labPreset = applyPreset;
  window.labFinding = s => finding(s);
  window.onLabView = () => { init(); plan(); };
})();
