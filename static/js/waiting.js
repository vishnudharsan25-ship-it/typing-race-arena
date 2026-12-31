(() => {
  const root = document.querySelector('[data-waiting-room]');
  if (!root) return;
  const list = document.getElementById('lobby-list');
  const count = document.getElementById('lobby-count');
  const status = document.getElementById('tournament-state');
  const announcement = document.getElementById('announcement');
  const assigned = document.getElementById('assigned-race');
  const socket = window.io ? io({ transports: ['websocket', 'polling'] }) : null;
  // Race soundtrack runs from the waiting room until the winners ceremony.
  const soundBtn = document.getElementById('waiting-sound-toggle');
  soundBtn?.addEventListener('click', () => {
    const enabled = soundBtn.dataset.enabled !== 'false';
    soundBtn.dataset.enabled = String(!enabled);
    window.Arena?.sound(!enabled);
    soundBtn.textContent = enabled ? 'SOUND OFF' : 'SOUND ON';
  });
  const startMusicOnGesture = () => window.Arena?.startMusic?.();
  document.addEventListener('pointerdown', startMusicOnGesture);
  document.addEventListener('keydown', startMusicOnGesture);
  let eliminationRedirected = false;
  socket?.on('connect', () => socket.emit('lobby:join'));
  socket?.on('lobby:presence', refresh);
  async function refresh() {
    const escapeHtml = (window.Arena && Arena.escape) ? Arena.escape : (value) => { const el = document.createElement('span'); el.textContent = value ?? ''; return el.innerHTML; };
    try {
      const response = await fetch('/api/waiting-state', { cache: 'no-store' });
      if (!response.ok) return;
      const state = await response.json();
      count.textContent = state.participant_count;
      status.textContent = (state.tournament_status || 'waiting').toUpperCase();
      announcement.textContent = state.announcement || 'Race director announcements will appear here.';
      list.innerHTML = state.participants.map((player, index) => `<div class="lobby-row"><span class="lobby-avatar">${escapeHtml((player.name || '?')[0].toUpperCase())}</span><b>${escapeHtml(player.name)}</b><small>${escapeHtml((player.car || '').toUpperCase())}</small><i class="presence-dot ${player.connected ? 'online' : ''}"></i></div>`).join('') || '<p class="micro-note">No racers have registered yet.</p>';
      // Show the race entry as soon as a heat is assigned (even while the round is
      // still "waiting" for the director to start it), so players are never stuck
      // with no way into their race page.
      if (state.eliminated) {
        // Not selected for the auto-created next stage: reject to the dashboard.
        const stageLabel = String(state.next_stage || 'next round').replaceAll('-', ' ').toUpperCase();
        assigned.classList.remove('hidden');
        assigned.innerHTML = `<b>NOT SELECTED FOR THE ${stageLabel}.</b><p>Your run in the previous round has ended and the next stage moves on without you. Taking you back to the dashboard…</p><a class="button primary" href="/">GO TO DASHBOARD ↗</a>`;
        if (!eliminationRedirected) {
          eliminationRedirected = true;
          setTimeout(() => { location.href = '/'; }, 6000);
        }
      } else if (state.group_id) {
        const statusText = {
          waiting: ['YOUR HEAT IS ASSIGNED.', 'You are on the grid. Enter the track and stand by — typing starts when the race director starts your heat.'],
          countdown: ['YOUR HEAT IS STARTING.', 'Join your assigned group now. The synchronized start is controlled by the race director.'],
          active: ['YOUR HEAT IS LIVE.', 'Join your assigned group now and start typing.'],
          paused: ['YOUR HEAT IS PAUSED.', 'Enter the track — your progress is saved while paused.'],
          ended: ['YOUR HEAT HAS ENDED.', 'Enter the track to view the final results of your heat.'],
        };
        const [title, body] = statusText[state.round_status] || statusText.waiting;
        const linkText = state.round_status === 'ended' ? 'VIEW YOUR RACE ↗' : 'ENTER THE TRACK ↗';
        assigned.classList.remove('hidden');
        assigned.innerHTML = `<b>${title}</b><p>${body}</p><a class="button primary" href="/race/${state.group_id}">${linkText}</a>`;
      } else {
        assigned.classList.add('hidden');
        assigned.innerHTML = '';
      }
    } catch (_) { /* Polling retries on the next interval. */ }
  }
  refresh(); window.setInterval(refresh, 2500);
})();
