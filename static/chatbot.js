(() => {
  const appendMessage = (messages, className, title, text, mascotUrl = '') => {
    const article = document.createElement('article');
    article.className = `chatbot-message ${className}`;
    const isBot = className.split(/\s+/).includes('chatbot-from-bot');
    let content = article;
    if (isBot) {
      const mascot = document.createElement('img');
      mascot.className = 'chatbot-message-mascot';
      mascot.src = mascotUrl || messages.dataset.responseMascot || '';
      mascot.alt = 'Maskot SIG punya ide';
      mascot.loading = 'lazy';
      const copy = document.createElement('div');
      copy.className = 'chatbot-message-copy';
      article.append(mascot, copy);
      content = copy;
    }
    const heading = document.createElement('strong');
    heading.textContent = title;
    content.append(heading);
    if (text) {
      const paragraph = document.createElement('p');
      paragraph.textContent = text;
      content.append(paragraph);
    }
    messages.append(article);
    return content;
  };

  const bindChatForm = (form) => {
    if (!form) return;
    const input = form.querySelector('#chatbot-question');
    const messages = form.closest('.chatbot-card, .chatbot-popup')?.querySelector('#chatbot-messages');
    if (!input || !messages) return;
    const renderAnswerList = (answers) => {
      const content = appendMessage(messages, 'chatbot-from-bot chatbot-answer-found', 'SIG Assistant',
        `${answers.length} jawaban cocok. Pilih pertanyaan untuk melihat jawabannya.`);
      const label = document.createElement('label');
      label.className = 'chatbot-answer-select-label';
      label.textContent = 'Pilih pertanyaan';
      const select = document.createElement('select');
      select.className = 'chatbot-answer-select';
      select.setAttribute('aria-label', 'Pilih pertanyaan untuk melihat jawaban');
      const placeholder = document.createElement('option');
      placeholder.value = '';
      placeholder.textContent = 'Pilih jawaban…';
      placeholder.disabled = true;
      placeholder.selected = true;
      select.append(placeholder);
      answers.forEach((answer, index) => {
        const option = document.createElement('option');
        option.value = String(index);
        option.textContent = answer.question;
        select.append(option);
      });
      label.append(select);
      const answerPanel = document.createElement('div');
      answerPanel.className = 'chatbot-selected-answer';

      const showAnswer = (answer) => {
        answerPanel.replaceChildren();
        const question = document.createElement('strong');
        question.className = 'chatbot-match-question';
        question.textContent = answer.question;
        answerPanel.append(question);
        if (answer.answer) {
          const response = document.createElement('p');
          response.className = 'chatbot-answer-text';
          response.textContent = answer.answer;
          answerPanel.append(response);
        }
        if (answer.attachments?.length) {
          const attachments = document.createElement('div');
          attachments.className = 'chatbot-answer-attachments';
          answer.attachments.forEach((file) => {
            if (file.mimetype?.startsWith('image/')) {
              const link = document.createElement('a');
              link.href = file.url;
              link.target = '_blank';
              link.rel = 'noopener';
              link.setAttribute('aria-label', `Buka gambar ${file.filename}`);
              const image = document.createElement('img');
              image.src = file.url;
              image.alt = file.filename;
              image.loading = 'lazy';
              link.append(image);
              attachments.append(link);
            } else {
              const link = document.createElement('a');
              link.href = file.url;
              link.textContent = `Unduh ${file.filename} (${Math.ceil(file.size / 1024)} KB)`;
              link.setAttribute('download', file.filename);
              attachments.append(link);
            }
          });
          answerPanel.append(attachments);
        }
        messages.scrollTop = messages.scrollHeight;
      };
      select.addEventListener('change', () => {
        const answer = answers[Number(select.value)];
        if (answer) showAnswer(answer);
      });
      content.append(label, answerPanel);
      messages.scrollTop = messages.scrollHeight;
    };

    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const question = input.value.trim();
      if (!question) return;
      appendMessage(messages, 'chatbot-from-user', 'Anda', question);
      input.value = '';
      input.disabled = true;
      const submit = form.querySelector('button[type="submit"]');
      if (submit) submit.disabled = true;
      messages.scrollTop = messages.scrollHeight;
      try {
        const url = new URL(form.action, window.location.href);
        url.searchParams.set('q', question);
        const response = await fetch(url, { headers: { Accept: 'application/json' } });
        if (!response.ok) throw new Error('Gagal mengambil jawaban.');
        const result = await response.json();
        if (result.fallback) {
          appendMessage(messages, 'chatbot-from-bot chatbot-answer-missing', 'SIG Assistant', 'Jawaban belum ada di database. Tambahkan pertanyaan serupa beserta jawabannya pada bagian Database Jawaban agar bisa dijawab berikutnya.', messages.dataset.fallbackMascot);
        } else {
          renderAnswerList(result.answers);
        }
      } catch {
        appendMessage(messages, 'chatbot-from-bot chatbot-answer-missing', 'SIG Assistant', 'Tidak dapat memuat jawaban saat ini. Coba lagi sebentar.');
      } finally {
        input.disabled = false;
        if (submit) submit.disabled = false;
        input.focus();
        messages.scrollTop = messages.scrollHeight;
      }
    });
  };

  document.querySelectorAll('#chatbot-question-form').forEach(bindChatForm);

  const widget = document.getElementById('chatbot-floating');
  if (!widget) return;
  const popup = document.getElementById('chatbot-popup');
  const launcher = document.getElementById('chatbot-launcher');
  const handle = document.getElementById('chatbot-drag-handle');
  const positionKey = 'sig-chatbot-position-v2';
  let launcherPosition = null;
  let launcherSize = null;
  let drag = null;
  let suppressClick = false;
  let suppressTimer = null;
  const recordAccess = () => {
    const csrf = widget.dataset.csrf;
    if (!csrf || !widget.dataset.accessUrl) return;
    fetch(widget.dataset.accessUrl, {method: 'POST', credentials: 'same-origin', keepalive: true,
      headers: {'X-CSRF-Token': csrf, Accept: 'application/json'}}).catch(() => {});
  };
  const liveAnimationContainer = document.getElementById('chatbot-live-animation');
  let lottieLoad = null;
  const loadLottiePlayer = container => {
    if (window.lottie) return Promise.resolve();
    if (lottieLoad) return lottieLoad;
    lottieLoad = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = container.dataset.playerUrl;
      script.async = true;
      script.onload = resolve;
      script.onerror = reject;
      document.head.append(script);
    });
    return lottieLoad;
  };
  let liveAnimation = null;
  const startLiveAnimation = () => {
    if (!liveAnimationContainer || liveAnimation || liveAnimationContainer.dataset.started === 'true') return;
    liveAnimationContainer.dataset.started = 'true';
    loadLottiePlayer(liveAnimationContainer).then(() => {
      if (!window.lottie || !liveAnimationContainer.isConnected) return;
      liveAnimation = window.lottie.loadAnimation({
        container: liveAnimationContainer,
        renderer: 'svg',
        loop: true,
        autoplay: true,
        path: liveAnimationContainer.dataset.animationUrl,
        rendererSettings: {preserveAspectRatio: 'xMidYMid meet'},
      });
      liveAnimation.addEventListener('DOMLoaded', () => {
        liveAnimationContainer.closest('.chatbot-popup-logo-tile')?.classList.add('has-live-animation');
      });
      liveAnimation.addEventListener('data_failed', () => {
        liveAnimation?.destroy();
        liveAnimation = null;
        liveAnimationContainer.dataset.started = 'false';
      });
    }).catch(() => { liveAnimationContainer.dataset.started = 'false'; });
  };
  const menuToggle = document.getElementById('sidebar-toggle');
  const menuAnimationContainer = document.getElementById('sidebar-toggle-animation');
  let menuAnimation = null;
  let menuAnimationStarted = false;
  const startMenuAnimation = () => {
    if (!menuAnimationContainer || menuAnimationStarted) return;
    menuAnimationStarted = true;
    loadLottiePlayer(menuAnimationContainer).then(() => {
      if (!window.lottie || !menuAnimationContainer.isConnected) return;
      menuAnimation = window.lottie.loadAnimation({
        container: menuAnimationContainer,
        renderer: 'svg',
        loop: true,
        autoplay: true,
        path: menuAnimationContainer.dataset.animationUrl,
        rendererSettings: {preserveAspectRatio: 'xMidYMid meet'},
      });
      menuAnimation.addEventListener('DOMLoaded', () => {
        menuAnimationContainer.parentElement?.classList.add('has-animation');
        menuAnimation?.setSpeed(1.4);
      });
      menuAnimation.addEventListener('data_failed', () => {
        menuAnimation?.destroy();
        menuAnimation = null;
        menuAnimationStarted = false;
      });
    }).catch(() => { menuAnimationStarted = false; });
  };
  if (menuToggle && !menuToggle.hidden) startMenuAnimation();
  else if (menuToggle) {
    const menuVisibilityObserver = new MutationObserver(() => {
      if (menuToggle.hidden) return;
      menuVisibilityObserver.disconnect();
      startMenuAnimation();
    });
    menuVisibilityObserver.observe(menuToggle, {attributes: true, attributeFilter: ['hidden']});
  }
  const locationAnimationContainer = document.getElementById('header-location-animation');
  let locationAnimation = null;
  let locationAnimationStarted = false;
  const startLocationAnimation = () => {
    if (!locationAnimationContainer || locationAnimationStarted) return;
    locationAnimationStarted = true;
    loadLottiePlayer(locationAnimationContainer).then(() => {
      if (!window.lottie || !locationAnimationContainer.isConnected) return;
      locationAnimation = window.lottie.loadAnimation({
        container: locationAnimationContainer,
        renderer: 'svg',
        loop: true,
        autoplay: true,
        path: locationAnimationContainer.dataset.animationUrl,
        rendererSettings: {preserveAspectRatio: 'xMidYMid meet'},
      });
      locationAnimation.addEventListener('DOMLoaded', () => {
        locationAnimationContainer.parentElement?.classList.add('has-animation');
      });
      locationAnimation.addEventListener('data_failed', () => {
        locationAnimation?.destroy();
        locationAnimation = null;
        locationAnimationStarted = false;
      });
    }).catch(() => { locationAnimationStarted = false; });
  };
  startLocationAnimation();
  const searchAnimationContainer = document.getElementById('global-search-animation');
  let searchAnimation = null;
  let searchAnimationStarted = false;
  const startSearchAnimation = () => {
    if (!searchAnimationContainer || searchAnimationStarted) return;
    searchAnimationStarted = true;
    loadLottiePlayer(searchAnimationContainer).then(() => {
      if (!window.lottie || !searchAnimationContainer.isConnected) return;
      searchAnimation = window.lottie.loadAnimation({
        container: searchAnimationContainer,
        renderer: 'svg',
        loop: true,
        autoplay: true,
        path: searchAnimationContainer.dataset.animationUrl,
        rendererSettings: {preserveAspectRatio: 'xMidYMid meet'},
      });
      searchAnimation.addEventListener('data_failed', () => {
        searchAnimation?.destroy();
        searchAnimation = null;
        searchAnimationStarted = false;
      });
    }).catch(() => { searchAnimationStarted = false; });
  };
  startSearchAnimation();
  const clampPosition = (left, top, width = widget.offsetWidth, height = widget.offsetHeight) => ({
    left: Math.max(8, Math.min(left, window.innerWidth - width - 8)),
    top: Math.max(8, Math.min(top, window.innerHeight - height - 8)),
  });
  const setPosition = (left, top) => {
    const point = clampPosition(left, top);
    widget.style.left = `${point.left}px`;
    widget.style.top = `${point.top}px`;
    widget.style.right = 'auto';
    widget.style.bottom = 'auto';
    return point;
  };
  const savePosition = () => {
    try { localStorage.setItem(positionKey, JSON.stringify(launcherPosition)); } catch { /* Storage may be disabled. */ }
  };
  const rememberPopupAnchor = () => {
    const rect = widget.getBoundingClientRect();
    launcherPosition = clampPosition(rect.right - launcherSize.width, rect.bottom - launcherSize.height,
      launcherSize.width, launcherSize.height);
    savePosition();
  };
  const open = () => {
    if (!popup.hidden) { document.getElementById('chatbot-question')?.focus(); return; }
    recordAccess();
    const rect = launcher.getBoundingClientRect();
    launcherPosition = {left: rect.left, top: rect.top};
    launcherSize = {width: rect.width, height: rect.height};
    popup.hidden = false;
    startLiveAnimation();
    popup.setAttribute('aria-hidden', 'false');
    launcher.hidden = true;
    launcher.setAttribute('aria-expanded', 'true');
    widget.classList.add('is-open');
    requestAnimationFrame(() => {
      if (popup.hidden) return;
      setPosition(rect.right - widget.offsetWidth, rect.bottom - widget.offsetHeight);
      document.getElementById('chatbot-question')?.focus();
    });
  };
  const close = () => {
    if (popup.hidden) return;
    const rect = widget.getBoundingClientRect();
    popup.hidden = true;
    popup.setAttribute('aria-hidden', 'true');
    launcher.hidden = false;
    launcher.setAttribute('aria-expanded', 'false');
    widget.classList.remove('is-open');
    const position = launcherPosition || {left: rect.left, top: rect.top};
    launcherPosition = setPosition(position.left, position.top);
    savePosition();
    launcher.focus();
  };
  launcher.addEventListener('click', event => {
    if (suppressClick && event.detail !== 0) {
      event.preventDefault();
      suppressClick = false;
      return;
    }
    suppressClick = false;
    open();
  });
  widget.querySelector('[data-chatbot-close]').addEventListener('click', close);
  widget.querySelector('[data-chatbot-minimize]').addEventListener('click', close);
  document.querySelectorAll('[data-chatbot-open]').forEach(link => link.addEventListener('click', event => {
    event.preventDefault();
    open();
  }));
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !popup.hidden) close();
  });

  try {
    const saved = JSON.parse(localStorage.getItem(positionKey) || 'null');
    if (Number.isFinite(saved?.left) && Number.isFinite(saved?.top)) {
      requestAnimationFrame(() => {
        if (!popup.hidden) return;
        launcherPosition = setPosition(saved.left, saved.top);
      });
    }
  } catch { /* Use the default bottom corner. */ }
  window.addEventListener('resize', () => {
    if (!widget.style.left || !widget.style.top) return;
    const rect = widget.getBoundingClientRect();
    const point = setPosition(rect.left, rect.top);
    if (popup.hidden) { launcherPosition = point; savePosition(); }
    else rememberPopupAnchor();
  });

  const bindDrag = (target, isLauncher) => {
    target.addEventListener('pointerdown', event => {
      if (!event.isPrimary || event.button !== 0 || drag) return;
      if (!isLauncher && event.target.closest('button')) return;
      const rect = widget.getBoundingClientRect();
      drag = {pointerId: event.pointerId, target, x: event.clientX, y: event.clientY,
        left: rect.left, top: rect.top, moved: false};
      target.setPointerCapture(event.pointerId);
      if (!isLauncher) event.preventDefault();
    });
    target.addEventListener('pointermove', event => {
      if (!drag || drag.target !== target || event.pointerId !== drag.pointerId) return;
      const dx = event.clientX - drag.x;
      const dy = event.clientY - drag.y;
      if (!drag.moved && Math.hypot(dx, dy) < 6) return;
      drag.moved = true;
      target.classList.add('is-dragging');
      event.preventDefault();
      setPosition(drag.left + dx, drag.top + dy);
    });
    const stopDrag = event => {
      if (!drag || drag.target !== target || event.pointerId !== drag.pointerId) return;
      const moved = drag.moved;
      drag = null;
      target.classList.remove('is-dragging');
      if (target.hasPointerCapture(event.pointerId)) target.releasePointerCapture(event.pointerId);
      if (!moved) return;
      if (isLauncher) {
        const rect = widget.getBoundingClientRect();
        launcherPosition = setPosition(rect.left, rect.top);
        savePosition();
        suppressClick = true;
        clearTimeout(suppressTimer);
        suppressTimer = setTimeout(() => { suppressClick = false; }, 600);
      } else rememberPopupAnchor();
    };
    target.addEventListener('pointerup', stopDrag);
    target.addEventListener('pointercancel', stopDrag);
    target.addEventListener('lostpointercapture', stopDrag);
  };
  bindDrag(handle, false);
  bindDrag(launcher, true);
})();
