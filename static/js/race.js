(() => {
  const page = document.querySelector('[data-race-page]');
  if (!page) return;
  const groupId = Number(page.dataset.groupId);
  const input = document.getElementById('typing-input');
  const form = document.getElementById('typing-form');
  const submit = document.getElementById('submit-word');
  const feedback = document.getElementById('typing-feedback');
  const soundButton = document.getElementById('sound-toggle');
  const overlay = document.getElementById('countdown-overlay');
  const socket = window.io ? io({ transports: ['websocket', 'polling'] }) : null;
  let state = null, socketReady = false, locked = false, remaining = 0, countdownTimer = null;
  let submitting = false;
  let announcedRoundId = null;
  const tokenQueue = [];
  const clientAudio = window.Arena || {
    escape(value) { const el = document.createElement('span'); el.textContent = value ?? ''; return el.innerHTML; },
    formatTime(ms) { return ms == null ? '—' : `${(ms / 1000).toFixed(2)}s`; },
    tone() {}, sound() {}, startMusic() {}, stopMusic() {}, engineRev() {}, celebration() {},
  };
  const escape = (s) => clientAudio.escape(s);

  function feedbackText(text, type = '') { feedback.textContent = text; feedback.className = `typing-feedback ${type}`; }
  function maybeAnnounceWinners() {
    if (!state?.round || state.round.status !== 'ended') return;
    const roundId = state.round.id;
    if (announcedRoundId === roundId) return; // blast exactly once per round
    announcedRoundId = roundId;
    const overlay = document.getElementById('winners-overlay');
    const host = document.getElementById('winners-podium');
    const note = document.getElementById('winners-note');
    if (!overlay || !host) return;
    clientAudio.stopMusic?.();
    const results = state.round.results || [];
    const podium = results.filter(r => r.completed).slice(0, 3);
    const medals = ['🥇', '🥈', '🥉'];
    const labels = ['1ST', '2ND', '3RD'];
    host.innerHTML = podium.length ? podium.map((r, i) => {
      const mine = Number(r.player_id) === Number(page.dataset.playerId);
      return `<div class="winner-card rank-${i + 1} ${mine ? 'is-me' : ''}"><div class="winner-medal">${medals[i]}</div><div class="winner-place">${labels[i]} PLACE</div><b>${escape(r.name)}${mine ? ' (YOU)' : ''}</b><small>${clientAudio.formatTime(r.completion_ms)} · ${r.mistake_count} mistakes${r.mcq_total ? ` · MCQ ${r.mcq_correct_count || 0}/${r.mcq_total}` : ''}</small></div>`;
    }).join('') : '<p class="winners-empty">No racers finished this heat — winners are announced when racers cross the finish line.</p>';
    if (note) note.textContent = podium.length ? '🏆 Official heat winners — congratulations! 🎉' : '';
    overlay.querySelectorAll('.confetti-piece').forEach(el => el.remove());
    document.getElementById('stadium-track')?.classList.add('party-mode');
    if (podium.length) {
      const colors = ['#ffd166', '#53edff', '#ff6382', '#5df4b4', '#a86cff'];
      for (let i = 0; i < 42; i++) {
        const piece = document.createElement('span');
        piece.className = 'confetti-piece';
        piece.style.left = `${Math.random() * 100}%`;
        piece.style.background = colors[i % colors.length];
        piece.style.animationDelay = `${Math.random() * 0.9}s`;
        piece.style.animationDuration = `${2.6 + Math.random() * 1.8}s`;
        overlay.appendChild(piece);
      }
      clientAudio.celebration?.(); // party blast: fanfare + air horns + crowd cheer
      if (podium.some(r => Number(r.player_id) === Number(page.dataset.playerId))) clientAudio.engineRev?.();
    }
    overlay.classList.remove('hidden');
  }
  function canTypeNow() {
    return Boolean(state && state.round?.status === 'active' && !state.my_score?.completed && !state.my_score?.mcq_pending && socketReady);
  }
  function keepFocus() {
    if (!input || !canTypeNow() || input.disabled) return;
    if (document.activeElement !== input) { try { input.focus({ preventScroll: true }); } catch (_) {} }
    try { const len = input.value.length; input.setSelectionRange(len, len); } catch (_) {}
  }
  function renderLiveWord() {
    const host = document.getElementById('current-word');
    if (!host || !state) return;
    const me = state.my_score, words = state.round?.challenge || [];
    if (me?.completed) { host.textContent = 'FINISH LINE! 🏁'; return; }
    const expected = words[me?.progress] || 'WAITING FOR RACE';
    const typed = (input?.value || '').split(/\s/)[0];
    let html = '';
    for (let i = 0; i < expected.length; i++) {
      const cls = i < typed.length ? (typed[i] === expected[i] ? 'char-ok' : 'char-bad') : (i === typed.length ? 'char-cursor' : 'char-todo');
      html += `<span class="${cls}">${escape(expected[i])}</span>`;
    }
    if (typed.length > expected.length) html += `<span class="char-bad extra-chars">${escape(typed.slice(expected.length))}</span>`;
    host.innerHTML = html;
  }
  function drawLanes(results) {
    const area = document.getElementById('track-lanes');
    if (!area || !state) return;
    const rows = results?.length ? results : [state.my_score];
    area.innerHTML = rows.map((r, index) => {
      const mine = Number(r.player_id) === Number(page.dataset.playerId);
      const pct = Number(r.progress_percent || 0);
      const width = mine && r.completed ? 'calc(100% - 63px)' : `calc(${Math.min(97, pct)}% - 25px)`;
      const carType = r.car || 'neon';
      const useCarImg = window.ArenaCarImages?.confirmed.has(carType);
      const imgStyle = useCarImg ? `;background-image:url(/static/cars/${carType}.png)` : '';
      return `<div class="lane"><span class="lane-number">${String(index + 1).padStart(2, '0')}</span><div class="lane-road"><span class="road-dashes"></span><div class="race-car car-${escape(carType)}${useCarImg ? ' car-img' : ''}" style="left:${width}${imgStyle}"><span class="race-car-window"></span><span class="race-car-glow"></span><i class="race-wheel left"></i><i class="race-wheel right"></i></div></div><div class="lane-info"><b>${escape(r.name)}</b><small>${mine ? `YOU · <span id="my-position">#${index + 1}</span> · ` : ''}${r.completed ? 'FINISHED' : `${r.progress || 0}/${r.total_words || 0}`}</small></div></div>`;
    }).join('');
  }
  function render() {
    if (!state) return;
    const me = state.my_score, round = state.round;
    document.getElementById('race-status').textContent = round.status.toUpperCase();
    document.getElementById('correct-count').textContent = me.correct_count;
    document.getElementById('mistake-count').textContent = me.mistake_count;
    document.getElementById('accuracy').textContent = `${Number(me.accuracy).toFixed(1)}%`;
    document.getElementById('wpm').textContent = Number(me.wpm).toFixed(1);
    document.getElementById('score').textContent = me.score;
    document.getElementById('nitro-status').textContent = me.nitro_uses ? `READY ×${me.nitro_uses}` : `${me.streak}/5`;
    const positionIndex = round.results?.findIndex(r => Number(r.player_id) === Number(page.dataset.playerId)) ?? -1;
    const positionText = positionIndex >= 0 ? `#${positionIndex + 1}` : '—';
    const myPositionEl = document.getElementById('my-position');
    if (myPositionEl) myPositionEl.textContent = positionText;
    const words = round.challenge || [];
    const attemptByPosition = new Map((me.attempts || []).map(a => [a.position, a]));
    const strip = document.getElementById('word-strip');
    strip.innerHTML = words.map((word, index) => {
      const attempt = attemptByPosition.get(index);
      const klass = attempt ? (attempt.correct ? 'done' : 'wrong') : index === me.progress ? 'current' : '';
      return `<span class="word-chip ${klass}">${escape(word)}</span>`;
    }).join('');
    renderLiveWord();
    const completedMessage = document.getElementById('completed-message');
    completedMessage.classList.toggle('hidden', !me.completed);
    document.getElementById('performance-body').innerHTML = (round.results || []).map((r, index) => `<div class="performance-row"><span class="rank">${index + 1}</span><b>${escape(r.name)}${Number(r.player_id) === Number(page.dataset.playerId) ? ' (YOU)' : ''}</b><div class="perf-result"><small>${r.completed ? clientAudio.formatTime(r.completion_ms) : `${r.mistake_count} ERR`}</small><br><small>TYPING ${r.correct_count || 0}✓/${r.mistake_count || 0}✗ · MCQ ${r.mcq_correct_count || 0}✓/${r.mcq_wrong_count || 0}✗ · ${r.score || 0} PTS</small></div></div>`).join('');
    drawLanes(round.results);
    const currentMcq = me.mcq_pending;
    const panel = document.getElementById('mcq-panel');
    if (currentMcq) {
      panel.classList.remove('hidden');
      page.classList.add('mcq-open'); // hide/dim the typing panel behind the center MCQ
      const mcqKey = `${currentMcq.index}|${currentMcq.question}|${(currentMcq.options || []).join('|')}`;
      if (panel.dataset.mcqKey !== mcqKey) {
        panel.dataset.mcqKey = mcqKey;
        document.getElementById('mcq-question').textContent = currentMcq.question;
        document.getElementById('mcq-options').innerHTML = currentMcq.options.map((option, index) => `<button type="button" data-answer="${index}">${escape(option)}</button>`).join('');
        document.getElementById('mcq-options').querySelectorAll('button').forEach(button => button.addEventListener('click', () => {
          button.disabled = true;
          socket.emit('race:mcq_submit', { group_id: groupId, index: currentMcq.index, answer_index: Number(button.dataset.answer) }, answer => {
            if (answer?.ok) { clientAudio.tone(answer.correct ? 700 : 180, .1); feedbackText(answer.correct ? 'MCQ CORRECT — POINTS ADDED. KEEP RACING!' : 'MCQ WRONG — POINTS DEDUCTED.', answer.correct ? 'success' : 'error'); }
            else feedbackText(answer?.error || 'MCQ submission failed.', 'error');
            refresh();
          });
        }));
      }
    } else { panel.classList.add('hidden'); delete panel.dataset.mcqKey; page.classList.remove('mcq-open'); }
    const canType = round.status === 'active' && !me.completed && !me.mcq_pending && socketReady;
    // Textarea stays enabled/focused during the server round-trip (tokens typed
    // ahead are queued) — disabling it here is what used to steal the cursor.
    input.disabled = !canType; submit.disabled = !canType || locked;
    if (me.completed) feedbackText('RACE COMPLETED! WAITING FOR OTHER RACERS...', 'success');
    else if (round.status === 'ended') feedbackText('ROUND ENDED BY THE RACE DIRECTOR.', 'error');
    else if (round.status === 'paused') feedbackText('RACE PAUSED BY THE RACE DIRECTOR.');
    if (canType) { keepFocus(); processQueue(); }
    maybeAnnounceWinners();
  }
  async function refresh() {
    try {
      const response = await fetch(`/api/player-state/${groupId}`, { cache: 'no-store' });
      if (response.status === 401) { location.href = '/register'; return; }
      if (!response.ok) return;
      state = await response.json();
      remaining = state.round.remaining_seconds;
      render();
    } catch (_) { feedbackText('Connection interrupted — reconnecting…', 'error'); }
  }
  function updateTimer() {
    if (remaining > 0 && state?.round.status === 'active') remaining = Math.max(0, remaining - 1);
    const minutes = Math.floor(remaining / 60), seconds = Math.floor(remaining % 60);
    const timerEl = document.getElementById('race-timer');
    if (timerEl) timerEl.textContent = `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
  }
  function submitCurrentToken() {
    if (!input || input.disabled) return false;
    const raw = input.value.trim();
    if (!raw) return false;
    const tokens = raw.split(/\s+/).filter(Boolean);
    input.value = ''; // paragraph flow: clear instantly, cursor stays for the next word
    tokenQueue.push(...tokens);
    renderLiveWord();
    processQueue();
    keepFocus();
    return true;
  }
  function processQueue() {
    if (submitting || !tokenQueue.length || !socketReady || !socket) return;
    const me = state?.my_score;
    if (!me || me.completed || me.mcq_pending) return; // queued tokens wait out an MCQ checkpoint
    submitting = true; locked = true;
    const word = tokenQueue.shift();
    socket.emit('race:submit', { group_id: groupId, word }, result => {
      submitting = false; locked = false;
      if (!result?.ok) {
        feedbackText(result?.error || 'Submission failed. Try again.', 'error');
        if (result?.state?.my_score && state) state.my_score = result.state.my_score;
        refresh(); keepFocus(); return;
      }
      feedbackText(result.correct ? 'CLEAN SUBMISSION — KEEP IT MOVING.' : `MISTAKE RECORDED (−POINTS). NEXT: ${result.expected}`, result.correct ? 'success' : 'error');
      clientAudio.tone(result.correct ? 570 : 155, .08, result.correct ? 'sine' : 'triangle');
      if (result.state?.my_score && state) {
        state.my_score = result.state.my_score;
        if (state.round.results) {
          const idx = state.round.results.findIndex(item => item.player_id === state.my_score.player_id);
          if (idx >= 0) state.round.results[idx] = { ...state.round.results[idx], ...state.my_score };
        }
      }
      if (result.state?.my_score?.completed) { tokenQueue.length = 0; clientAudio.tone(890, .35, 'triangle'); }
      refresh();
      if (!tokenQueue.length) renderLiveWord();
      keepFocus();
      processQueue();
    });
  }
  form.addEventListener('submit', event => { event.preventDefault(); submitCurrentToken(); });
  input.addEventListener('keydown', event => {
    if (event.key === 'Backspace' || event.key === 'Delete') {
      // No correcting: mistyped words stay and are submitted as mistakes.
      event.preventDefault();
      if (input.value) feedbackText('BACKSPACE IS DISABLED — MISTAKES ARE PERMANENT. SUBMIT WITH SPACE/ENTER.', 'error');
      return;
    }
    if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); submitCurrentToken(); }
    else if (event.key === ' ') { event.preventDefault(); submitCurrentToken(); }
  });
  input.addEventListener('input', () => renderLiveWord());
  input.addEventListener('blur', () => setTimeout(() => { if (canTypeNow() && !input.disabled) keepFocus(); }, 30));
  document.querySelector('.typing-panel')?.addEventListener('click', () => setTimeout(() => { if (canTypeNow() && !input.disabled) keepFocus(); }, 0));
  input.addEventListener('beforeinput', event => {
    // Covers mobile keyboards bravely sending delete events + paste/drop.
    if (['insertFromPaste', 'insertFromDrop', 'deleteContentBackward', 'deleteContentForward'].includes(event.inputType)) event.preventDefault();
  });
  input.addEventListener('paste', event => event.preventDefault());
  input.addEventListener('drop', event => event.preventDefault());
  input.addEventListener('contextmenu', event => event.preventDefault());
  soundButton?.addEventListener('click', () => { const enabled = soundButton.dataset.enabled !== 'false'; soundButton.dataset.enabled = String(!enabled); clientAudio.sound(!enabled); soundButton.textContent = enabled ? 'SOUND OFF' : 'SOUND ON'; if (!enabled) clientAudio.tone(520); });
  if (socket) {
    socket.on('connect', () => { socket.emit('race:join', { group_id: groupId }, result => { socketReady = Boolean(result?.ok); if (result?.ok) refresh(); render(); }); });
    socket.on('disconnect', () => { socketReady = false; render(); });
    socket.on('race:countdown', () => { overlay.classList.remove('hidden'); });
    socket.on('race:countdown-tick', packet => { overlay.classList.remove('hidden'); const n = document.getElementById('countdown-number'); if (n) n.textContent = packet.seconds; clientAudio.tone(440 + packet.seconds * 60, .14); });
    socket.on('race:go', () => { const n = document.getElementById('countdown-number'); if (n) n.textContent = 'GO'; clientAudio.tone(900, .35, 'triangle'); clientAudio.engineRev?.(); clientAudio.startMusic?.(); setTimeout(() => overlay.classList.add('hidden'), 650); refresh(); });
    socket.on('race:progress', packet => { if (packet.player_id !== Number(page.dataset.playerId)) refresh(); });
    socket.on('race:finished', packet => { clientAudio.tone(900, .25, 'triangle'); refresh(); });
    socket.on('race:nitro', packet => { const car = document.querySelector(`.race-car`); if (car) { car.classList.add('nitro'); setTimeout(() => car.classList.remove('nitro'), 1100); } clientAudio.tone(740, .25, 'sawtooth'); });
    socket.on('race:paused', () => refresh()); socket.on('race:resumed', () => refresh()); socket.on('race:timer', () => refresh()); socket.on('round:ended', () => refresh());
  } else feedbackText('Real-time connection library could not be loaded.', 'error');
  // Music may only start after a user gesture (browser autoplay rules):
  // first click/keypress while racing kicks the soundtrack off.
  const startMusicOnGesture = () => { if (canTypeNow()) clientAudio.startMusic?.(); };
  document.addEventListener('pointerdown', startMusicOnGesture);
  document.addEventListener('keydown', startMusicOnGesture);
  document.getElementById('winners-close')?.addEventListener('click', () => {
    document.getElementById('winners-overlay')?.classList.add('hidden');
    document.getElementById('stadium-track')?.classList.remove('party-mode');
  });
  refresh(); window.setInterval(refresh, 2500); window.setInterval(updateTimer, 1000);
})();
