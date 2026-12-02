(() => {
  const mainAnimation = document.getElementById('auth-login-animation');
  const dashboardAnimation = document.getElementById('auth-dashboard-animation');
  const dashboard2Animation = document.getElementById('auth-dashboard-2-animation');
  const idleAnimation = document.getElementById('auth-idle-animation');
  if (!mainAnimation || !dashboardAnimation || !dashboard2Animation) return;

  const targets = [mainAnimation, dashboardAnimation, dashboard2Animation];
  let active = null;
  let timer = null;
  let isIdle = false;
  let idlePlayer = null;

  window.addEventListener('auth-idle-start', () => {
    isIdle = true;
    idlePlayer?.goToAndPlay(0, true);
  });
  window.addEventListener('auth-idle-end', () => {
    isIdle = false;
    idlePlayer?.stop();
  });

  function ready() {
    return targets.filter((container) => container.classList.contains('is-ready') &&
      !container.classList.contains('has-error'));
  }

  function activate(container) {
    if (!container || !ready().includes(container)) return;
    targets.forEach((item) => {
      const selected = item === container;
      item.classList.toggle('is-active', selected);
      item.setAttribute('aria-hidden', String(!selected));
    });
    active = container;
  }

  function schedule(restart = true) {
    const available = ready();
    if (restart || available.length < 2 || document.hidden) {
      window.clearTimeout(timer);
      timer = null;
    }
    if (available.length < 2 || document.hidden || timer !== null) return;
    timer = window.setTimeout(() => {
      const current = ready();
      activate(current[(current.indexOf(active) + 1) % current.length]);
      schedule();
    }, 3000);
  }

  const script = document.createElement('script');
  script.src = mainAnimation.dataset.playerUrl;
  script.onload = () => {
    if (!window.lottie) return;
    targets.forEach((container) => {
      const animation = window.lottie.loadAnimation({
        container,
        renderer: 'svg',
        loop: true,
        autoplay: true,
        path: container.dataset.animationUrl,
        rendererSettings: {preserveAspectRatio: 'xMidYMid meet'},
      });
      animation.addEventListener('DOMLoaded', () => {
        container.classList.add('is-ready');
        if (!active) activate(container);
        schedule(false);
      });
      animation.addEventListener('data_failed', () => {
        container.classList.add('has-error');
        schedule();
      });
    });
    if (idleAnimation) {
      idlePlayer = window.lottie.loadAnimation({
        container: idleAnimation,
        renderer: 'svg',
        loop: true,
        autoplay: false,
        path: idleAnimation.dataset.animationUrl,
        rendererSettings: {preserveAspectRatio: 'xMidYMid meet'},
      });
      idlePlayer.addEventListener('DOMLoaded', () => {
        idleAnimation.classList.add('is-ready');
        if (isIdle) idlePlayer.goToAndPlay(0, true);
      });
      idlePlayer.addEventListener('data_failed', () => idleAnimation.classList.add('has-error'));
    }
  };
  script.onerror = () => targets.forEach((container) => container.classList.add('has-error'));
  document.head.append(script);

  document.addEventListener('visibilitychange', schedule);
})();
