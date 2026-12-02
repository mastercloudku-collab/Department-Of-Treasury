(() => {
  'use strict';
  const canvas = document.getElementById('login-arrival-particles');
  if (!canvas) return;
  const context = canvas.getContext('2d');
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (!context || reducedMotion) {
    canvas.remove();
    return;
  }

  const colors = ['24, 199, 165', '74, 229, 209', '139, 245, 224', '255, 255, 255'];
  let width = 0;
  let height = 0;
  let frame = 0;
  let startedAt = null;
  let particles = [];
  const duration = 1350;

  function resize() {
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    width = window.innerWidth;
    height = window.innerHeight;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
  }

  function seedParticles() {
    const count = Math.min(88, Math.max(42, Math.round(width * height / 14500)));
    const originX = width * .5;
    const originY = height * .43;
    particles = Array.from({length: count}, () => {
      const angle = Math.random() * Math.PI * 2;
      const speed = 35 + Math.random() * 150;
      return {
        x: originX + (Math.random() - .5) * 36,
        y: originY + (Math.random() - .5) * 36,
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed - 12,
        radius: 1 + Math.random() * 3,
        delay: Math.random() * .2,
        color: colors[Math.floor(Math.random() * colors.length)]
      };
    });
  }

  function draw(now) {
    if (startedAt === null) startedAt = now;
    const progress = Math.min((now - startedAt) / duration, 1);
    context.clearRect(0, 0, width, height);
    for (const particle of particles) {
      const age = Math.max(0, (progress - particle.delay) / (1 - particle.delay));
      const fadeIn = Math.min(age * 7, 1);
      const fadeOut = Math.max(0, 1 - age);
      const opacity = fadeIn * fadeOut * .9;
      if (opacity <= 0) continue;
      const x = particle.x + particle.vx * age;
      const y = particle.y + particle.vy * age + 18 * age * age;
      context.beginPath();
      context.fillStyle = `rgba(${particle.color}, ${opacity})`;
      context.shadowColor = `rgba(${particle.color}, ${opacity})`;
      context.shadowBlur = particle.radius * 5;
      context.arc(x, y, particle.radius * (1 - age * .35), 0, Math.PI * 2);
      context.fill();
    }
    context.shadowBlur = 0;
    if (progress < 1) frame = window.requestAnimationFrame(draw);
    else {
      canvas.remove();
      document.body.classList.remove('login-arrival');
      window.removeEventListener('resize', resize);
    }
  }

  resize();
  seedParticles();
  window.addEventListener('resize', resize, {passive: true});
  frame = window.requestAnimationFrame(draw);
  window.setTimeout(() => {
    if (canvas.isConnected) {
      window.cancelAnimationFrame(frame);
      canvas.remove();
      document.body.classList.remove('login-arrival');
      window.removeEventListener('resize', resize);
    }
  }, duration + 500);
})();
