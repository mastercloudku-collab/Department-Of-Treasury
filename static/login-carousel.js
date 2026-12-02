(() => {
  const gallery = document.querySelector('[data-auth-gallery]');
  if (!gallery) return;

  const slides = Array.from(gallery.querySelectorAll('.auth-hero-slide'));
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  let active = null;
  let timer = null;
  const ready = () => slides.filter((slide) => slide.classList.contains('is-ready'));

  function activate(slide) {
    if (!slide || !slide.classList.contains('is-ready')) return;
    const slideImage = `url("${slide.currentSrc || slide.src}")`;
    gallery.style.setProperty('--auth-slide-bg', slideImage);
    document.body.style.setProperty('--auth-page-slide', slideImage);
    document.body.classList.add('auth-has-page-slide');
    slides.forEach((item) => {
      const selected = item === slide;
      item.classList.toggle('is-active', selected);
      item.setAttribute('aria-hidden', String(!selected));
    });
    active = slide;
    gallery.classList.add('has-image');
  }

  function schedule(restart = true) {
    const available = ready();
    if (restart || available.length < 2 || motion.matches || document.hidden) {
      window.clearTimeout(timer);
      timer = null;
    }
    if (available.length < 2 || motion.matches || document.hidden || timer !== null) return;
    timer = window.setTimeout(() => {
      const current = ready();
      activate(current[(current.indexOf(active) + 1) % current.length]);
      schedule();
    }, 4000);
  }

  function loadedImage(slide) {
    if (!slide.naturalWidth) return;
    slide.classList.add('is-ready');
    if (!active) activate(slide);
    schedule(false);
  }

  function failedImage(slide) {
    if (!slide.dataset.fallbackTried && slide.dataset.fallbackSrc) {
      slide.dataset.fallbackTried = 'true';
      slide.src = slide.dataset.fallbackSrc;
      return;
    }
    slide.classList.remove('is-ready', 'is-active');
    slide.setAttribute('aria-hidden', 'true');
    if (active === slide) {
      active = null;
      gallery.classList.remove('has-image');
      activate(ready()[0]);
    }
    schedule();
  }

  slides.forEach((slide) => {
    slide.classList.remove('is-active');
    slide.setAttribute('aria-hidden', 'true');
    slide.addEventListener('load', () => loadedImage(slide));
    slide.addEventListener('error', () => failedImage(slide));
    if (slide.complete) {
      if (slide.naturalWidth) loadedImage(slide);
      else failedImage(slide);
    }
  });

  document.addEventListener('visibilitychange', schedule);
  motion.addEventListener('change', schedule);
})();
