(() => {
  const card = document.querySelector('.auth-card');
  const handle = card?.querySelector('.auth-drag-handle');
  if (card && handle) {
    const clamp = (value, max) => Math.min(Math.max(0, value), Math.max(0, max));
    const place = (left, top) => {
      const x = clamp(left, window.innerWidth - card.offsetWidth);
      const y = clamp(top, window.innerHeight - card.offsetHeight);
      card.style.setProperty('--auth-card-left', `${x}px`);
      card.style.setProperty('--auth-card-top', `${y}px`);
      card.classList.add('is-dragged');
    };
    handle.addEventListener('pointerdown', (event) => {
      if (event.button !== 0) return;
      const rect = card.getBoundingClientRect();
      const offsetX = event.clientX - rect.left;
      const offsetY = event.clientY - rect.top;
      handle.setPointerCapture(event.pointerId);
      card.classList.add('is-dragging');
      event.preventDefault();
      const move = (moveEvent) => place(moveEvent.clientX - offsetX, moveEvent.clientY - offsetY);
      const stop = () => {
        card.classList.remove('is-dragging');
        handle.removeEventListener('pointermove', move);
        handle.removeEventListener('pointerup', stop);
        handle.removeEventListener('pointercancel', stop);
      };
      handle.addEventListener('pointermove', move);
      handle.addEventListener('pointerup', stop, { once: true });
      handle.addEventListener('pointercancel', stop, { once: true });
    });
    handle.addEventListener('keydown', (event) => {
      const shifts = { ArrowLeft: [-20, 0], ArrowRight: [20, 0], ArrowUp: [0, -20], ArrowDown: [0, 20] };
      const shift = shifts[event.key];
      if (!shift) return;
      event.preventDefault();
      const rect = card.getBoundingClientRect();
      place(rect.left + shift[0], rect.top + shift[1]);
    });
    window.addEventListener('resize', () => {
      if (!card.classList.contains('is-dragged')) return;
      const rect = card.getBoundingClientRect();
      place(rect.left, rect.top);
    });
  }

  const captcha = document.querySelector('.auth-captcha[data-captcha-refresh-url]');
  const captchaImage = captcha?.querySelector('#login-captcha-image');
  const captchaId = document.getElementById('login-captcha-id');
  const captchaAnswer = document.querySelector('input[name="captcha_answer"]');
  const captchaRefresh = captcha?.querySelector('#login-captcha-refresh');
  const captchaCountdown = captcha?.querySelector('[data-captcha-countdown]');
  const captchaStatus = captcha?.querySelector('[data-captcha-status]');
  const loginForm = captcha?.closest('form');
  if (captcha && captchaImage && captchaId && captchaAnswer && captchaRefresh && captchaCountdown) {
    let timer = null;
    let refreshPromise = null;
    const refreshCaptcha = async () => {
      if (refreshPromise) return refreshPromise;
      clearInterval(timer);
      captchaCountdown.textContent = 'Memuat kode baru…';
      captchaRefresh.setAttribute('aria-busy', 'true');
      refreshPromise = (async () => {
        const response = await fetch(captcha.dataset.captchaRefreshUrl, {
          credentials: 'same-origin',
          cache: 'no-store',
          headers: {'X-Requested-With': 'XMLHttpRequest'}
        });
        if (!response.ok) throw new Error('Kode CAPTCHA belum dapat diperbarui.');
        const page = new DOMParser().parseFromString(await response.text(), 'text/html');
        const nextImage = page.getElementById('login-captcha-image');
        const nextId = page.getElementById('login-captcha-id')?.value;
        if (!nextImage?.src || !nextId || !nextImage.src.startsWith('data:image/png;base64,')) {
          throw new Error('Kode CAPTCHA belum dapat diperbarui.');
        }
        captchaImage.src = nextImage.src;
        captchaId.value = nextId;
        captchaAnswer.value = '';
        if (captchaStatus) captchaStatus.textContent = 'Kode CAPTCHA diperbarui.';
      })();
      try {
        await refreshPromise;
        startCaptchaCountdown();
      } catch (error) {
        captchaCountdown.textContent = 'Gagal memuat. Tekan Muat kode baru.';
        if (captchaStatus) captchaStatus.textContent = error.message;
      } finally {
        captchaRefresh.removeAttribute('aria-busy');
        refreshPromise = null;
      }
    };
    const startCaptchaCountdown = () => {
      clearInterval(timer);
      const deadline = Date.now() + 15_000;
      let previousSecond = null;
      const updateCountdown = () => {
        const remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
        if (remaining !== previousSecond) {
          captchaCountdown.textContent = remaining
            ? `Kode berubah dalam ${remaining} detik`
            : 'Kode berubah otomatis…';
          previousSecond = remaining;
        }
        if (!remaining) {
          clearInterval(timer);
          timer = null;
          refreshCaptcha();
        }
      };
      updateCountdown();
      timer = window.setInterval(updateCountdown, 250);
    };
    captchaRefresh.addEventListener('click', (event) => {
      event.preventDefault();
      refreshCaptcha();
    });
    loginForm?.addEventListener('submit', (event) => {
      if (!refreshPromise) return;
      event.preventDefault();
      if (captchaStatus) captchaStatus.textContent = 'Tunggu sampai kode CAPTCHA selesai diperbarui.';
    });
    startCaptchaCountdown();
  }

  document.querySelectorAll('[data-password-toggle]').forEach((button) => {
    button.addEventListener('click', () => {
      const input = button.closest('.auth-password-wrap')?.querySelector('input');
      if (!input) return;
      const visible = input.type === 'password';
      input.type = visible ? 'text' : 'password';
      button.setAttribute('aria-pressed', String(visible));
      button.setAttribute('aria-label', visible ? 'Sembunyikan kata sandi' : 'Tampilkan kata sandi');
      button.title = visible ? 'Sembunyikan kata sandi' : 'Tampilkan kata sandi';
    });
  });

  const idleLoginCard = document.querySelector('.auth-body .auth-card');
  if (idleLoginCard && document.getElementById('login-captcha-image')) {
    let idleTimer = null;
    let isIdle = false;
    const restoreLogin = () => {
      if (isIdle) {
        document.body.classList.remove('auth-idle-mode');
        window.dispatchEvent(new Event('auth-idle-end'));
        isIdle = false;
      }
      clearTimeout(idleTimer);
      idleTimer = null;
      if (!document.hidden) idleTimer = window.setTimeout(enterIdleMode, 60_000);
    };
    const enterIdleMode = () => {
      if (document.hidden) return;
      if (idleLoginCard.contains(document.activeElement)) document.activeElement.blur();
      document.body.classList.add('auth-idle-mode');
      isIdle = true;
      window.dispatchEvent(new Event('auth-idle-start'));
    };
    ['pointerdown', 'pointermove', 'keydown', 'touchstart', 'wheel', 'click', 'input', 'focusin'].forEach((eventName) => {
      document.addEventListener(eventName, restoreLogin, {passive: eventName !== 'keydown'});
    });
    document.addEventListener('visibilitychange', restoreLogin);
    restoreLogin();
  }
})();
