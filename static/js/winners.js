(() => {
  const canvas = document.getElementById('confetti-canvas');
  if (canvas) {
    const ctx = canvas.getContext('2d');
    let particles = [];
    function resize() { canvas.width = innerWidth; canvas.height = innerHeight; }
    resize(); addEventListener('resize', resize);
    const colors = ['#53edff', '#a86cff', '#6af3b4', '#ffe082', '#ff6382'];
    particles = Array.from({length: 100}, () => ({x: Math.random()*canvas.width, y: Math.random()*-canvas.height, vx: (Math.random()-.5)*2, vy: 1+Math.random()*3, size: 3+Math.random()*5, color: colors[Math.floor(Math.random()*colors.length)], spin: Math.random()*6}));
    let frame = 0;
    function draw() { ctx.clearRect(0,0,canvas.width,canvas.height); particles.forEach(p => { p.x += p.vx; p.y += p.vy; p.spin += .08; if (p.y > canvas.height) p.y = -12; ctx.save(); ctx.translate(p.x,p.y); ctx.rotate(p.spin); ctx.fillStyle=p.color; ctx.fillRect(-p.size/2,-p.size/2,p.size,p.size*1.7); ctx.restore(); }); if (frame++ < 600) requestAnimationFrame(draw); }
    draw();
  }
  document.getElementById('victory-sound')?.addEventListener('click', () => { Arena.tone(523,.22,'triangle'); setTimeout(()=>Arena.tone(659,.22,'triangle'),180); setTimeout(()=>Arena.tone(784,.35,'triangle'),360); });
})();
