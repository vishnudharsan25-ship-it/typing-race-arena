(() => {
  const page = document.querySelector('[data-admin-page]');
  if (!page) return;
  const message = document.getElementById('admin-message');
  const roundSelect = document.getElementById('round-select');
  const escape = (window.Arena && Arena.escape) ? Arena.escape : (value) => { const el = document.createElement('span'); el.textContent = value ?? ''; return el.innerHTML; };
  const formatTime = (window.Arena && Arena.formatTime) ? Arena.formatTime : (ms) => ms == null ? '—' : `${(ms / 1000).toFixed(2)}s`;
  const resetModal = document.getElementById('admin-confirm');
  let pendingReset = false;
  function notify(text, error = false) { message.textContent = text; message.classList.remove('hidden'); message.style.background = error ? '#3a1828' : '#14362f'; message.style.color = error ? '#ff9ab0' : '#5df4b4'; setTimeout(() => message.classList.add('hidden'), 5000); }
  async function refresh(preferredRoundId = null) {
    try {
      const response = await fetch('/api/public-state', { cache: 'no-store' });
      if (!response.ok) { if (response.status === 401) location.href = '/admin/login'; return; }
      const state = await response.json();
      const connectionEl = document.getElementById('admin-connection');
      if (connectionEl) {
        const localServer = ['localhost', '127.0.0.1', '::1'].includes(location.hostname);
        connectionEl.textContent = `● LIVE on ${location.host} · updated ${new Date().toLocaleTimeString()} · ${state.participant_count} player(s) registered on THIS server` +
          (localServer ? ' ⚠ LOCALHOST SERVER: this is a separate local database — players on the public Render link will NOT appear here. Open the Render admin link instead.' : '');
        connectionEl.style.color = localServer ? '#ffd166' : '';
      }
      document.getElementById('admin-count').textContent = state.participant_count;
      document.getElementById('admin-connected').textContent = state.participants.filter(p => p.connected).length;
      document.getElementById('admin-status').textContent = state.tournament.status.toUpperCase();
      document.getElementById('admin-roster-list').innerHTML = state.participants.map(p => `<div class="roster-row"><i class="presence-dot ${p.connected ? 'online' : ''}"></i><b>${escape(p.name)}</b><small>${escape(p.car.toUpperCase())} · ${p.connected ? 'ONLINE' : 'OFFLINE'}</small></div>`).join('') || (state.other_participant_count ? '<p class="micro-note">⚠ ' + state.other_participant_count + ' player(s) exist in a previous tournament — use RESET TOURNAMENT to clear them, then re-register.</p>' : '<p class="micro-note">No participants registered on ' + location.origin + ' yet. Share THIS exact link with players — registrations on a different address (e.g. localhost:5000 or a tunnel link) go to a different database and will not appear here.</p>');
      const rounds = state.groups.map(g => ({ group: g, round: g.round })).filter(x => x.round);
      const selected = roundSelect.value;
      roundSelect.innerHTML = '<option value="">Choose an available round…</option>' + rounds.map(({group, round}) => `<option value="${round.id}">${escape(group.stage.toUpperCase())} · HEAT ${group.group_number} · ${round.status.toUpperCase()} · #${round.id}</option>`).join('');
      const preferred = preferredRoundId && [...roundSelect.options].find(o => o.value === String(preferredRoundId));
      if (preferred) {
        roundSelect.value = preferred.value;
      } else if (selected && [...roundSelect.options].some(o => o.value === selected)) {
        roundSelect.value = selected;
      } else {
        // Nothing valid selected (e.g. right after creating a practice/qualifying
        // round): auto-select the newest WAITING round so START RACE works at once.
        const optionsWithValue = [...roundSelect.options].filter(o => o.value);
        const newestWaiting = optionsWithValue.filter(o => o.text.includes('WAITING')).pop();
        const fallback = newestWaiting || optionsWithValue.pop();
        if (fallback) roundSelect.value = fallback.value;
      }
      const results = rounds.flatMap(({group, round}) => (round.results || []).map(r => ({...r, stage: group.stage, group_number: group.group_number, round_status: round.status}))).sort((a,b) => Number(a.completed !== b.completed) ? (a.completed ? -1 : 1) : a.mistake_count - b.mistake_count || (a.completion_ms ?? Infinity) - (b.completion_ms ?? Infinity) || b.accuracy - a.accuracy || b.wpm - a.wpm);
      document.getElementById('admin-performance-body').innerHTML = results.map((r, index) => `<tr><td>#${index + 1}</td><td>${escape(r.name)}</td><td>${escape(r.stage.toUpperCase())} / ${r.group_number}</td><td>${r.completed ? 'FINISHED' : (r.round_status === 'ended' ? 'INCOMPLETE' : 'RACING')}</td><td>${r.correct_count || 0} ✓ / ${r.mistake_count || 0} ✗</td><td>${r.mcq_correct_count || 0} ✓ / ${r.mcq_wrong_count || 0} ✗</td><td>${r.completion_ms == null ? '—' : formatTime(r.completion_ms)}</td><td>${Number(r.accuracy).toFixed(1)}%</td><td>${Number(r.wpm).toFixed(1)}</td><td>${r.score}</td></tr>`).join('') || '<tr><td colspan="10">No heats have been created.</td></tr>';
    } catch (_) {
      const connectionEl = document.getElementById('admin-connection');
      if (connectionEl) connectionEl.textContent = `⚠ Could not reach the server at ${location.host} — retrying automatically. Players must register using THIS exact link: ${location.origin}`;
      notify('Unable to refresh server state.', true);
    }
  }
  async function act(action, button) {
    const payload = { action };
    if (['create_groups', 'start_practice', 'approve_qualification'].includes(action)) {
      payload.stage = document.getElementById('stage').value;
      payload.group_size = Number(document.getElementById('group-size').value);
      payload.timer_seconds = Number(document.getElementById('timer-seconds').value);
      const customWords = document.getElementById('custom-words')?.value.trim();
      if (customWords) payload.words_text = customWords;
    }
    if (action === 'save_stage_words') {
      payload.stage = document.getElementById('stage').value;
      payload.text = document.getElementById('custom-words').value;
    }
    if (action === 'approve_qualification') payload.next_stage = document.getElementById('next-stage').value;
    if (action === 'create_tournament') payload.mode = button.dataset.mode;
    if (['start_round', 'pause_round', 'resume_round', 'extend_timer', 'end_round', 'stop_round'].includes(action)) payload.round_id = Number(roundSelect.value);
    if (action === 'extend_timer') payload.seconds = Number(button.dataset.seconds || 60);
    if (action === 'qualify_players') { payload.stage = document.getElementById('stage').value; payload.count = Number(document.getElementById('qualify-count').value); }
    if (action === 'announce') payload.message = document.getElementById('announcement-input').value;
    if (action === 'reset_tournament') { pendingReset = true; resetModal.classList.remove('hidden'); return; }
    if (['start_round', 'pause_round', 'resume_round', 'extend_timer', 'end_round'].includes(action) && !payload.round_id) {
      // Nothing selected: refresh once (auto-selects the newest waiting round),
      // then re-read. START may still send 0 — the server resolves the newest
      // waiting round itself, so this banner should never dead-end the admin.
      await refresh();
      payload.round_id = Number(roundSelect.value || 0);
      if (!payload.round_id && action !== 'start_round') { notify('No round is available for this action yet. Create a round first.', true); return; }
    }
    try {
      const response = await fetch('/api/admin/action', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload) });
      const data = await response.json();
      if (!response.ok || data.error) { notify(data.error || 'The action could not be completed.', true); return; }
      if (data.qualified) notify(`Qualification review: ${data.qualified.map(p => p.name).join(', ') || 'No completed racers qualified.'}`);
      else if (action === 'save_stage_words') notify(`Saved ${data.word_count} custom word(s) for ${String(data.stage).replaceAll('-', ' ').toUpperCase()} — races created in this stage will use them.`);
      else if (action === 'announce_winners') notify('Champions announced. Open /winners to view the podium.');
      else notify(`${action.replaceAll('_', ' ').toUpperCase()} complete.`);
      const createdRoundId = Array.isArray(data.round_ids) ? data.round_ids[data.round_ids.length - 1] : null;
      await refresh(createdRoundId || data.round_id || null);
      if (createdRoundId && (!roundSelect.value || roundSelect.value === '')) roundSelect.value = String(createdRoundId);
      if (createdRoundId) notify(`Round #${createdRoundId} created and selected — press START RACE when ready.`);
    } catch (_) { notify('The server could not be reached.', true); }
  }
  document.querySelectorAll('[data-action]').forEach(button => button.addEventListener('click', () => act(button.dataset.action, button)));
  document.getElementById('confirm-reset').addEventListener('click', async () => {
    if (!pendingReset) return;
    pendingReset = false; resetModal.classList.add('hidden');
    try { const response = await fetch('/api/admin/action', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'reset_tournament',confirm:'RESET'})}); const data = await response.json(); if (!response.ok) notify(data.error || 'Reset failed.', true); else { notify('Tournament reset.'); await refresh(); } } catch (_) { notify('Reset failed.', true); }
  });
  document.getElementById('cancel-reset').addEventListener('click', () => { pendingReset = false; resetModal.classList.add('hidden'); });
  document.getElementById('stage')?.addEventListener('change', async (event) => {
    try {
      const state = await fetch('/api/public-state', { cache: 'no-store' }).then(r => r.json());
      const box = document.getElementById('custom-words');
      if (box) box.value = (state.stage_words?.[event.target.value] || []).join(' ');
    } catch (_) { /* keep whatever is typed */ }
  });
  document.getElementById('admin-refresh')?.addEventListener('click', () => refresh());
  refresh(); window.setInterval(refresh, 2500);
})();
