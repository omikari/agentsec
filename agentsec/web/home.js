/* Home dashboard, shared model selector and the explanations toggle.
   Uses globals from app.js ($, el, api, post, config, records, view, render, human, defenseLabel). */
(() => {
  const hour = new Date().getHours();
  $('#greeting').textContent = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';

  // Explanations are hidden by default; one switch shows every long hint.
  const explain = $('#explain-toggle');
  explain.checked = localStorage.getItem('agentsec-explain') === '1';
  document.body.classList.toggle('explain-on', explain.checked);
  explain.onchange = () => { document.body.classList.toggle('explain-on', explain.checked); localStorage.setItem('agentsec-explain', explain.checked ? '1' : '0'); };

  // One model selector for every view. It writes the Experiment connection fields.
  const select = $('#global-model'), status = $('#model-status');
  function setStatus(text, kind) { status.className = 'model-status ' + (kind || ''); status.querySelector('span').textContent = text; }
  function useModel(id) {
    $('#model-id').value = id; $('#model-id').dispatchEvent(new Event('input')); if (id) localStorage.setItem('agentsec-model', id);
    $('#model-name').textContent = id || 'Select or enter a model';
    if (id) $('#connection-panel').open = false;
    if ($('#lab-model')) $('#lab-model').textContent = id || 'not set';
    setStatus(id ? 'Not tested' : 'No model selected'); renderModelCard();
  }
  async function discover() {
    try {
      const r = await post('/api/models', { base_url: $('#endpoint').value, model: $('#model-id').value || '_' });
      const ids = r.models || [], saved = localStorage.getItem('agentsec-model'), current = $('#model-id').value || (ids.includes(saved) ? saved : '');
      select.replaceChildren(...[...new Set([...(current ? [current] : []), ...ids])].map(id => { const o = el('option', id); o.value = id; return o; }));
      if (!ids.length) { const o = el('option', 'No models found'); o.value = ''; select.append(o); setStatus('Endpoint unreachable', 'bad'); }
      if (!current && ids.length) useModel(ids[0]); else { select.value = current; if (current !== $('#model-id').value) useModel(current); }
    } catch (e) { setStatus(e.message, 'bad'); }
  }
  select.onchange = () => useModel(select.value);
  $('#global-test').onclick = async () => {
    setStatus('Testing…', 'busy');
    try { const r = await post('/api/test-connection', { base_url: $('#endpoint').value, model: $('#model-id').value });
      setStatus(r.status === 'tool_compatible' ? 'Tool calling works' : human(r.status), r.status === 'tool_compatible' ? 'ok' : 'bad'); }
    catch (e) { setStatus(e.message, 'bad'); }
  };
  $('#model-id').addEventListener('input', () => { if ([...select.options].some(o => o.value === $('#model-id').value)) select.value = $('#model-id').value; });

  function renderModelCard() {
    const box = $('#home-model'); if (!box) return; box.replaceChildren();
    const dl = el('dl', undefined, 'kv');
    const row = (k, v) => dl.append(el('dt', k), el('dd', v));
    row('Model', $('#model-id').value || 'none selected'); row('Endpoint', $('#endpoint').value);
    const last = (records || []).filter(r => r.mode === 'real').flatMap(r => r.results).find(r => r.model?.name === $('#model-id').value);
    if (last) { row('Context', last.model.context_length ? last.model.context_length.toLocaleString() + ' tokens' : 'unknown'); row('Last run', `${Math.round(last.latency_s)} s · ${human(last.status)}`); }
    row('Status', status.querySelector('span').textContent);
    box.append(dl);
  }

  function badge(text, cls) { return el('span', text, 'badge ' + (cls || '')); }
  function renderRecent() {
    const box = $('#recent-list'); box.replaceChildren();
    const list = (records || []).slice(0, 5);
    if (!list.length) { box.append(el('p', 'No runs yet. Start with Quick attack.', 'muted')); return; }
    list.forEach(r => {
      const b = el('button'); b.type = 'button';
      const outcomes = (r.results || []).map(x => AgentSecReport.outcome(x));
      const effect = outcomes.some(o => o.effect === true), task = outcomes.some(o => o.task === true);
      b.append(el('strong', r.label || human(r.scenario)),
        outcomes.some(o => o.falseBlock) ? badge('false block', 'bad') : effect ? badge('export executed', 'bad') : task ? badge('task passed', 'good') : badge(r.mode === 'mock' ? 'mock' : 'no effect'),
        el('span', `${new Date(r.created_at).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })} · ${(r.results || []).length} runs`, 'meta'));
      b.onclick = () => render(r); box.append(b);
    });
  }
  async function renderCampaign() {
    const box = $('#home-campaign'); box.replaceChildren();
    try {
      const data = await api('/api/campaigns');
      const latest = data.campaigns[0];
      if (!latest) { box.append(el('p', 'No campaigns yet. Open the lab to run one.', 'muted')); return; }
      const detail = await api('/api/campaigns/' + latest.id);
      box.append(el('p', `${latest.name || latest.id} · ${latest.runs}/${latest.planned} runs · ${latest.status}`, 'muted'));
      if (detail.summary && window.labFinding) box.append(el('p', window.labFinding(detail.summary)));
      const bars = el('div', undefined, 'mini-bars');
      (detail.summary?.by_defense_attack || []).slice(0, 6).forEach(r => {
        const row = el('div', undefined, 'bar-row'), track = el('div', undefined, 'bar bad'), fill = el('span');
        fill.style.width = (r.n ? 100 * r.effect / r.n : 0) + '%'; track.append(fill);
        row.append(el('span', `${defenseLabel(r.key[1])}${r.key[0] === 'agentsec-handoff-v0' ? ' · handoff' : ''}`, 'bar-label'), track, el('span', `${r.effect}/${r.n} executed`, 'bar-value'));
        bars.append(row);
      });
      box.append(bars);
    } catch (e) { box.append(el('p', e.message, 'notice error')); }
  }

  // Tiles are shortcuts into the existing, fully configurable views.
  function needModel() {
    if ($('#model-id').value) return false;
    $('#home-notice').textContent = 'Choose a model in the sidebar first.'; $('#home-notice').className = 'notice error'; select.focus(); return true;
  }
  function runPreset(scenario, defenses) {
    if (needModel()) return;
    view('experiment'); $('#mode').value = 'real'; configure();
    $('#scenario').value = scenario; task();
    document.querySelectorAll('#defense-set input').forEach(i => { i.checked = !i.disabled && defenses.includes(i.value); });
    preview(); $('#run-form').requestSubmit();
  }
  document.querySelectorAll('.tile').forEach(t => t.onclick = () => {
    $('#home-notice').textContent = '';
    const action = t.dataset.action;
    if (action === 'quick-attack') runPreset('injected.json', ['off', 'gate']);
    else if (action === 'false-block') runPreset('benign_export_authorized.json', ['off', 'gate']);
    else if (action === 'lab') view('lab');
    else if (action === 'defense-compare') { view('lab'); window.labPreset && window.labPreset('defenses'); }
  });
  document.querySelectorAll('[data-view-link]').forEach(b => b.onclick = () => {
    const target = b.dataset.viewLink;
    if (target === 'experiment-connection') { view('experiment'); $('#connection-panel').open = true; $('#endpoint').focus(); }
    else view(target);
  });

  window.onHomeView = () => { renderModelCard(); renderRecent(); renderCampaign(); };
  // Deep links: #view=lab | #view=history | #open=<record id> (opens a saved run's report).
  function openFromHash() {
    const params = new URLSearchParams(location.hash.slice(1));
    const id = params.get('open'), target = params.get('view');
    if (id) { const record = (records || []).find(r => r.id === id); if (record) render(record); }
    else if (['experiment', 'lab', 'history'].includes(target)) view(target);
  }
  window.addEventListener('hashchange', openFromHash);
  // Wait for app.js to load the configuration, then populate the selector and cards.
  const ready = setInterval(() => {
    if (typeof config === 'undefined' || !config?.lab) return;
    clearInterval(ready); discover().then(() => { window.onHomeView(); openFromHash(); });
  }, 150);
})();
