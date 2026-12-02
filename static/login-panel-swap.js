(() => {
  const gallery = document.querySelector('.auth-background.has-login-animation');
  const imageStage = gallery?.querySelector('.auth-slideshow-stage');
  const animationStage = gallery?.querySelector('.auth-lottie-stage');
  if (!gallery || !imageStage || !animationStage) return;

  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  let timer = null;

  function swap() {
    const before = new Map([
      [imageStage, imageStage.getBoundingClientRect().top],
      [animationStage, animationStage.getBoundingClientRect().top],
    ]);
    gallery.classList.toggle('is-swapped');

    if (!reducedMotion.matches && typeof imageStage.animate === 'function') {
      requestAnimationFrame(() => {
        [imageStage, animationStage].forEach((stage) => {
          const distance = before.get(stage) - stage.getBoundingClientRect().top;
          stage.animate(
            [
              { transform: `translateY(${distance}px) scale(.985)`, opacity: .86 },
              { transform: 'translateY(0) scale(1)', opacity: 1 },
            ],
            { duration: 1200, easing: 'cubic-bezier(.45,0,.55,1)' },
          );
        });
      });
    }
    schedule();
  }

  function schedule() {
    window.clearTimeout(timer);
    timer = document.hidden ? null : window.setTimeout(swap, 6000);
  }

  document.addEventListener('visibilitychange', schedule);
  schedule();
})();
