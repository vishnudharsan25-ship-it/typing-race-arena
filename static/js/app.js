(() => {
  const audio = { enabled: true, context: null };
  function tone(freq = 520, duration = .08, type = 'sine') {
    if (!audio.enabled) return;
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      audio.context ||= new Ctx();
      if (audio.context.state === 'suspended') audio.context.resume();
      const oscillator = audio.context.createOscillator();
      const gain = audio.context.createGain();
      oscillator.type = type;
      oscillator.frequency.value = freq;
      gain.gain.setValueAtTime(.045, audio.context.currentTime);
      gain.gain.exponentialRampToValueAtTime(.001, audio.context.currentTime + duration);
      oscillator.connect(gain); gain.connect(audio.context.destination);
      oscillator.start(); oscillator.stop(audio.context.currentTime + duration);
    } catch (_) { /* Audio is an optional enhancement. */ }
  }
  window.Arena = {
    sound(on) { audio.enabled = on; },
    tone,
    formatTime(ms) { return ms == null ? '—' : `${(ms / 1000).toFixed(2)}s`; },
    escape(value) { const el = document.createElement('span'); el.textContent = value ?? ''; return el.innerHTML; }
  };
  const count = document.getElementById('participant-count');
  if (count) {
    const refreshCount = () => fetch('/api/public-state', { cache: 'no-store' }).then(r => r.ok ? r.json() : null).then(s => { if (s) count.textContent = s.participant_count; }).catch(() => {});
    refreshCount(); window.setInterval(refreshCount, 5000);
  }
})();
