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
  // --- Synthesized street-race soundtrack (original WebAudio beat, no audio files) ---
  const music = { playing: false, timer: null, step: 0, nextNoteTime: 0, celebrations: 0, noise: null };
  function audioCtx() {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return null;
      audio.context ||= new Ctx();
      if (audio.context.state === 'suspended') audio.context.resume();
      return audio.context;
    } catch (_) { return null; }
  }
  function noiseBuffer(ctx) {
    if (!music.noise) {
      music.noise = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate);
      const data = music.noise.getChannelData(0);
      for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1;
    }
    return music.noise;
  }
  function kick(t) {
    const ctx = audio.context, osc = ctx.createOscillator(), g = ctx.createGain();
    osc.type = 'sine'; osc.frequency.setValueAtTime(150, t); osc.frequency.exponentialRampToValueAtTime(42, t + .11);
    g.gain.setValueAtTime(.5, t); g.gain.exponentialRampToValueAtTime(.001, t + .16);
    osc.connect(g).connect(ctx.destination); osc.start(t); osc.stop(t + .18);
  }
  function noiseHit(t, type, freq, gainPeak, dur) {
    const ctx = audio.context, src = ctx.createBufferSource(), f = ctx.createBiquadFilter(), g = ctx.createGain();
    src.buffer = noiseBuffer(ctx); f.type = type; f.frequency.value = freq;
    g.gain.setValueAtTime(gainPeak, t); g.gain.exponentialRampToValueAtTime(.001, t + dur);
    src.connect(f).connect(g).connect(ctx.destination); src.start(t); src.stop(t + dur + .02);
  }
  function bassNote(t, freq) {
    const ctx = audio.context, osc = ctx.createOscillator(), f = ctx.createBiquadFilter(), g = ctx.createGain();
    osc.type = 'sawtooth'; osc.frequency.value = freq; f.type = 'lowpass'; f.frequency.value = 320;
    g.gain.setValueAtTime(.16, t); g.gain.exponentialRampToValueAtTime(.001, t + .24);
    osc.connect(f).connect(g).connect(ctx.destination); osc.start(t); osc.stop(t + .26);
  }
  function pluck(t, freq) {
    const ctx = audio.context, osc = ctx.createOscillator(), g = ctx.createGain();
    osc.type = 'triangle'; osc.frequency.value = freq;
    g.gain.setValueAtTime(.07, t); g.gain.exponentialRampToValueAtTime(.001, t + .2);
    osc.connect(g).connect(ctx.destination); osc.start(t); osc.stop(t + .22);
  }
  const BASS_LINE = [55, 0, 55, 0, 0, 55, 0, 65.41, 55, 0, 55, 0, 73.42, 0, 82.41, 98];
  const LEAD_LINE = [440, 523.25, 659.25, 783.99, 659.25];
  function scheduleStep(step, t) {
    if ([0, 4, 8, 12].includes(step)) kick(t);
    if (step === 14) kick(t);
    if (step % 2 === 0) noiseHit(t, 'highpass', 7500, .1, .05);
    if (step === 4 || step === 12) noiseHit(t, 'bandpass', 1800, .22, .14);
    const bass = BASS_LINE[step % 16];
    if (bass) bassNote(t, bass);
    if ([0, 3, 6, 10, 12].includes(step)) pluck(t, LEAD_LINE[(step + (music.step >> 4)) % LEAD_LINE.length]);
  }
  function musicSchedule() {
    const ctx = audio.context, stepDur = 60 / 128 / 4;
    while (music.nextNoteTime < ctx.currentTime + .14) {
      scheduleStep(music.step % 16, music.nextNoteTime);
      music.nextNoteTime += stepDur; music.step++;
    }
  }
  // Optional real track: if a legally-obtained file exists at
  // /static/audio/race-theme.mp3 it loops instead of the synthesized beat.
  const fileMusic = { el: null, checked: false };
  let mediaAssetsPromise = null;
  function probeRaceTheme() {
    if (fileMusic.checked) return Promise.resolve(!!fileMusic.el);
    if (mediaAssetsPromise) return mediaAssetsPromise.then(() => !!fileMusic.el).catch(() => false);
    fileMusic.checked = true;
    return new Promise(res => {
      const a = new Audio(); a.preload = 'auto'; a.src = '/static/audio/race-theme.mp3';
      let done = false;
      const finish = ok => { if (done) return; done = true; if (ok) fileMusic.el = a; res(ok); };
      const to = setTimeout(() => finish(a.readyState >= 2), 1800);
      a.addEventListener('canplaythrough', () => { clearTimeout(to); finish(true); }, { once: true });
      a.addEventListener('error', () => { clearTimeout(to); finish(false); }, { once: true });
    });
  }
  function startSynth(ctx) {
    music.step = 0; music.nextNoteTime = ctx.currentTime + .06;
    music.timer = setInterval(musicSchedule, 25);
  }
  function startMusic() {
    if (music.playing || !audio.enabled) return;
    const ctx = audioCtx(); if (!ctx) return;
    music.playing = true;
    startSynth(ctx); // instant beat while probing for the real track file
    probeRaceTheme().then(ok => {
      if (!ok || !music.playing || !audio.enabled) return;
      if (music.timer) { clearInterval(music.timer); music.timer = null; }
      const a = fileMusic.el; a.loop = true; a.volume = .55;
      a.play().catch(() => { if (music.playing && !music.timer) startSynth(ctx); });
    });
  }
  function stopMusic() {
    music.playing = false;
    if (music.timer) { clearInterval(music.timer); music.timer = null; }
    if (fileMusic.el) { try { fileMusic.el.pause(); } catch (_) {} }
  }
  function engineRev() {
    if (!audio.enabled) return;
    const ctx = audioCtx(); if (!ctx) return;
    const t = ctx.currentTime, osc = ctx.createOscillator(), g = ctx.createGain(), f = ctx.createBiquadFilter();
    osc.type = 'sawtooth'; f.type = 'lowpass'; f.frequency.value = 900;
    osc.frequency.setValueAtTime(70, t); osc.frequency.exponentialRampToValueAtTime(430, t + .45);
    osc.frequency.exponentialRampToValueAtTime(120, t + .85);
    g.gain.setValueAtTime(.0001, t); g.gain.exponentialRampToValueAtTime(.16, t + .08);
    g.gain.exponentialRampToValueAtTime(.001, t + .9);
    osc.connect(f).connect(g).connect(ctx.destination); osc.start(t); osc.stop(t + .95);
    noiseHit(t, 'lowpass', 500, .08, .7);
  }
  function celebration() {
    music.celebrations++;
    if (!audio.enabled) return;
    const ctx = audioCtx(); if (!ctx) return;
    const t0 = ctx.currentTime + .02;
    // Fanfare arpeggio
    [523.25, 659.25, 783.99, 1046.5, 783.99, 1046.5, 1318.5].forEach((freq, i) => {
      const osc = ctx.createOscillator(), g = ctx.createGain(), t = t0 + i * .13;
      osc.type = 'triangle'; osc.frequency.value = freq;
      g.gain.setValueAtTime(.22, t); g.gain.exponentialRampToValueAtTime(.001, t + .4);
      osc.connect(g).connect(ctx.destination); osc.start(t); osc.stop(t + .45);
    });
    // Party air-horns
    [0, .55, 1.1].forEach(offset => {
      const osc = ctx.createOscillator(), g = ctx.createGain(), t = t0 + offset;
      osc.type = 'sawtooth'; osc.frequency.setValueAtTime(370, t); osc.frequency.exponentialRampToValueAtTime(740, t + .3);
      g.gain.setValueAtTime(.1, t); g.gain.exponentialRampToValueAtTime(.001, t + .42);
      osc.connect(g).connect(ctx.destination); osc.start(t); osc.stop(t + .45);
    });
    // Crowd cheer swell (filtered noise)
    const src = ctx.createBufferSource(), f = ctx.createBiquadFilter(), g = ctx.createGain();
    src.buffer = noiseBuffer(ctx); src.loop = true; f.type = 'bandpass'; f.frequency.value = 900; f.Q.value = .6;
    g.gain.setValueAtTime(.0001, t0); g.gain.exponentialRampToValueAtTime(.22, t0 + .5);
    g.gain.exponentialRampToValueAtTime(.001, t0 + 2.4);
    src.connect(f).connect(g).connect(ctx.destination); src.start(t0); src.stop(t0 + 2.5);
    // Confetti pops
    for (let i = 0; i < 7; i++) noiseHit(t0 + .15 + i * .22, 'bandpass', 2400 + Math.random() * 1200, .14, .07);
  }
  window.Arena = {
    sound(on) { audio.enabled = on; if (on) startMusic(); else stopMusic(); },
    tone,
    startMusic, stopMusic, engineRev, celebration,
    musicPlaying: () => music.playing,
    musicMode: () => (fileMusic.el && !fileMusic.el.paused ? 'file' : (music.playing ? 'synth' : 'off')),
    celebrationCount: () => music.celebrations,
    formatTime(ms) { return ms == null ? '—' : `${(ms / 1000).toFixed(2)}s`; },
    escape(value) { const el = document.createElement('span'); el.textContent = value ?? ''; return el.innerHTML; }
  };
  // Car pictures: drop transparent PNG side-profiles at /static/cars/<type>.png
  // (sports/supercar/formula/muscle/neon/classic) and they replace the CSS cars
  // everywhere (register picker + race lanes) automatically.
  window.ArenaCarImages = { confirmed: new Set() };
  mediaAssetsPromise = fetch('/api/media-assets', { cache: 'no-store' }).then(r => r.json()).then(media => {
    (media.cars || []).forEach(type => {
      window.ArenaCarImages.confirmed.add(type);
      document.querySelectorAll('.car-' + type).forEach(el => {
        el.classList.add('car-img');
        el.style.backgroundImage = `url(/static/cars/${type}.png)`;
      });
    });
    if (media.raceTheme) {
      const a = new Audio('/static/audio/race-theme.mp3');
      a.preload = 'auto';
      fileMusic.el = a;
    }
    fileMusic.checked = true;
  }).catch(() => {});
  const count = document.getElementById('participant-count');
  if (count) {
    const refreshCount = () => fetch('/api/public-state', { cache: 'no-store' }).then(r => r.ok ? r.json() : null).then(s => { if (s) count.textContent = s.participant_count; }).catch(() => {});
    refreshCount(); window.setInterval(refreshCount, 5000);
  }
})();
