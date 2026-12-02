(() => {
  const container = document.getElementById('error-404-animation');
  if (!container) return;

  const script = document.createElement('script');
  script.src = container.dataset.playerUrl;
  script.onload = () => {
    if (!window.lottie || !container.isConnected) return;
    const animation = window.lottie.loadAnimation({
      container,
      renderer: 'svg',
      loop: true,
      autoplay: true,
      path: container.dataset.animationUrl,
      rendererSettings: {preserveAspectRatio: 'xMidYMid meet'},
    });
    animation.addEventListener('data_failed', () => container.classList.add('has-error'));
  };
  script.onerror = () => container.classList.add('has-error');
  document.head.append(script);
})();
