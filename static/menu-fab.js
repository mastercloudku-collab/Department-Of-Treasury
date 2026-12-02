(() => {
  const root = document.querySelector('[data-menu-fab]');
  const sidebar = document.getElementById('app-sidebar');
  if (!root || !sidebar) return;
  const itemList = root.querySelector('[data-menu-fab-items]');
  const toggle = root.querySelector('[data-menu-fab-toggle]');
  const dialog = document.querySelector('[data-menu-fab-dialog]');
  const options = dialog.querySelector('[data-menu-fab-options]');
  const key = 'sig-menu-fab-items-v1';
  const positionKey = 'sig-menu-fab-position-v1';
  const entries = [...sidebar.querySelectorAll('a.nav-item[href], a.nav-subitem[href]')]
    .map(link => ({href: link.href, label: link.querySelector('.nav-title')?.textContent.trim() || link.getAttribute('aria-label') || link.textContent.trim()}))
    .filter(item => item.href && item.label);
  let selected;
  try { selected = JSON.parse(localStorage.getItem(key) || '[]'); } catch { selected = []; }
  if (!Array.isArray(selected)) selected = [];
  selected = selected.filter(href => entries.some(item => item.href === href)).slice(0, 4);

  const clampPosition = (left, top) => ({
    left: Math.max(8, Math.min(left, window.innerWidth - root.offsetWidth - 8)),
    top: Math.max(8, Math.min(top, window.innerHeight - root.offsetHeight - 8))
  });
  const applyPosition = (left, top, save = false) => {
    let point = clampPosition(left, top);
    const assistant = document.querySelector('.chatbot-floating');
    if (assistant) {
      const box = assistant.getBoundingClientRect();
      const overlaps = (x, y) => x < box.right && x + root.offsetWidth > box.left && y < box.bottom && y + root.offsetHeight > box.top;
      if (overlaps(point.left, point.top)) {
        point = clampPosition(point.left, box.top - root.offsetHeight - 12);
        if (overlaps(point.left, point.top)) point = clampPosition(box.left - root.offsetWidth - 12, point.top);
      }
    }
    root.style.left = `${point.left}px`; root.style.top = `${point.top}px`;
    root.style.right = 'auto'; root.style.bottom = 'auto';
    if (save) localStorage.setItem(positionKey, JSON.stringify(point));
  };
  try {
    const saved = JSON.parse(localStorage.getItem(positionKey) || 'null');
    if (Number.isFinite(saved?.left) && Number.isFinite(saved?.top)) applyPosition(saved.left, saved.top);
  } catch { /* Keep the default lower-right position. */ }

  let drag = null;
  let suppressClick = false;
  toggle.addEventListener('pointerdown', event => {
    if (event.button !== 0) return;
    const rect = root.getBoundingClientRect();
    drag = {id: event.pointerId, x: event.clientX, y: event.clientY, left: rect.left, top: rect.top, moved: false};
    toggle.setPointerCapture(event.pointerId);
  });
  toggle.addEventListener('pointermove', event => {
    if (!drag || event.pointerId !== drag.id) return;
    const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 6) return;
    drag.moved = true; root.classList.add('is-dragging');
    applyPosition(drag.left + dx, drag.top + dy);
  });
  const finishDrag = event => {
    if (!drag || event.pointerId !== drag.id) return;
    if (drag.moved) { suppressClick = true; applyPosition(root.getBoundingClientRect().left, root.getBoundingClientRect().top, true); }
    drag = null; root.classList.remove('is-dragging');
  };
  toggle.addEventListener('pointerup', finishDrag);
  toggle.addEventListener('pointercancel', finishDrag);
  toggle.addEventListener('click', event => {
    if (!suppressClick) return;
    event.preventDefault(); event.stopImmediatePropagation(); suppressClick = false;
  }, true);
  window.addEventListener('resize', () => applyPosition(root.getBoundingClientRect().left, root.getBoundingClientRect().top, true));

  const render = () => {
    itemList.replaceChildren();
    selected.forEach(href => {
      const item = entries.find(entry => entry.href === href);
      if (!item) return;
      const link = document.createElement('a');
      link.className = 'menu-fab-link'; link.href = item.href; link.title = item.label;
      const label = document.createElement('span'); label.textContent = item.label;
      const icon = document.createElement('span'); icon.className = 'menu-fab-link-icon'; icon.textContent = item.label.slice(0, 1).toUpperCase();
      link.append(label, icon); itemList.append(link);
    });
    [
      ['search', 'Pencarian Cepat', '⌕'],
      ['clipboard', 'Clipboard', '▣'],
      ['calculator', 'Kalkulator', '÷']
    ].forEach(([action, name, glyph]) => {
      const button = document.createElement('button');
      button.type = 'button'; button.className = 'menu-fab-link menu-fab-action'; button.dataset.fabAction = action;
      const label = document.createElement('span'); label.textContent = name;
      const icon = document.createElement('span'); icon.className = 'menu-fab-link-icon'; icon.textContent = glyph;
      button.append(label, icon); itemList.append(button);
    });
    [...itemList.children].forEach((item, index, items) => {
      item.style.animationDelay = `${(items.length - index - 1) * 35}ms`;
    });
    itemList.hidden = !root.classList.contains('is-open');
  };
  const fillOptions = () => {
    options.replaceChildren();
    entries.forEach(item => {
      const label = document.createElement('label'); label.className = 'menu-fab-option';
      const checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.value = item.href; checkbox.checked = selected.includes(item.href); checkbox.maxLength = 4;
      checkbox.addEventListener('change', () => {
        if (checkbox.checked && selected.length >= 4) { checkbox.checked = false; return; }
        selected = checkbox.checked ? [...selected, item.href] : selected.filter(href => href !== item.href);
      });
      label.append(checkbox, document.createTextNode(item.label)); options.append(label);
    });
  };
  toggle.addEventListener('click', () => {
    const open = root.classList.toggle('is-open');
    toggle.setAttribute('aria-expanded', String(open));
    toggle.setAttribute('aria-label', open ? 'Tutup pintasan menu' : 'Buka pintasan menu');
    itemList.hidden = !open;
  });
  root.querySelector('[data-menu-fab-settings]').addEventListener('click', () => { fillOptions(); dialog.showModal(); });
  dialog.querySelector('[data-menu-fab-clear]').addEventListener('click', () => { selected = []; fillOptions(); });
  dialog.addEventListener('close', () => {
    if (dialog.returnValue !== 'ok') return;
    localStorage.setItem(key, JSON.stringify(selected.slice(0, 4))); render();
  });
  const clipboardDialog = document.querySelector('[data-fab-clipboard]');
  const clipboardText = clipboardDialog.querySelector('[data-clipboard-text]');
  const clipboardStatus = clipboardDialog.querySelector('[data-clipboard-status]');
  try { clipboardText.value = localStorage.getItem('sig-fab-clipboard-v1') || ''; } catch { /* optional */ }
  clipboardText.addEventListener('input', () => localStorage.setItem('sig-fab-clipboard-v1', clipboardText.value));
  clipboardDialog.querySelector('[data-clipboard-copy]').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(clipboardText.value); clipboardStatus.textContent = 'Teks disalin.'; }
    catch { clipboardStatus.textContent = 'Clipboard tidak tersedia. Izinkan akses clipboard pada browser.'; }
  });
  clipboardDialog.querySelector('[data-clipboard-paste]').addEventListener('click', async () => {
    try { clipboardText.value = await navigator.clipboard.readText(); clipboardText.dispatchEvent(new Event('input')); clipboardStatus.textContent = 'Teks ditempel.'; }
    catch { clipboardStatus.textContent = 'Browser tidak memberi izin membaca clipboard.'; }
  });
  const calculator = document.querySelector('[data-fab-calculator]');
  const expression = calculator.querySelector('[data-calc-expression]');
  const calcResult = calculator.querySelector('[data-calc-result]');
  const keypad = calculator.querySelector('[data-calc-keypad]');
  const keys = [
    ['sin(', 'cos(', 'tan(', '?(', 'AC'],
    ['7', '8', '9', '?', '('],
    ['4', '5', '6', '?', ')'],
    ['1', '2', '3', '?', '^'],
    ['0', '.', '?', '%', '+'],
    ['log(', 'ln(', 'abs(', 'DEL', '='],
    ['e', '!', '*', '/', '-']
  ];
  keys.flat().forEach(keyValue => {
    const button = document.createElement('button');
    button.type = 'button'; button.className = 'fab-calc-key';
    button.textContent = keyValue; button.dataset.calcKey = keyValue;
    if (['=', 'AC'].includes(keyValue)) button.classList.add('is-accent');
    keypad.append(button);
  });
  const evaluate = source => {
    const text = source.replaceAll('?', '*').replaceAll('?', '/').replaceAll('?', '-').replaceAll('?', 'pi').replaceAll(',', '.');
    const tokens = [];
    let index = 0;
    while (index < text.length) {
      if (/\s/.test(text[index])) { index++; continue; }
      const number = text.slice(index).match(/^(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?/i);
      const word = text.slice(index).match(/^[a-z]+/i);
      if (number) { tokens.push({type: 'number', value: Number(number[0])}); index += number[0].length; }
      else if (word) { tokens.push({type: 'word', value: word[0].toLowerCase()}); index += word[0].length; }
      else if ('+-*/^()%!'.includes(text[index])) tokens.push({type: text[index++]});
      else throw new Error('Karakter tidak dikenali.');
    }
    let cursor = 0;
    const peek = () => tokens[cursor];
    const take = type => { if (peek()?.type !== type) throw new Error('Periksa operator atau tanda kurung.'); return tokens[cursor++]; };
    const primary = () => {
      const token = peek();
      if (!token) throw new Error('Ekspresi belum lengkap.');
      if (token.type === 'number') { cursor++; return token.value; }
      if (token.type === '(') { cursor++; const value = add(); take(')'); return value; }
      if (token.type === 'word') {
        cursor++;
        if (token.value === 'pi') return Math.PI;
        if (token.value === 'e') return Math.E;
        if (!['sqrt', 'sin', 'cos', 'tan', 'log', 'ln', 'abs'].includes(token.value)) throw new Error('Fungsi tidak dikenal.');
        const value = peek()?.type === '(' ? (cursor++, addAndClose()) : unary();
        const funcs = {sqrt: Math.sqrt, sin: Math.sin, cos: Math.cos, tan: Math.tan, log: Math.log10, ln: Math.log, abs: Math.abs};
        return funcs[token.value](value);
      }
      throw new Error('Masukkan angka atau fungsi.');
    };
    const addAndClose = () => { const value = add(); take(')'); return value; };
    const postfix = () => {
      let value = primary();
      while (peek()?.type === '%' || peek()?.type === '!') {
        const op = tokens[cursor++].type;
        if (op === '%') value /= 100;
        else {
          if (value < 0 || value > 170 || !Number.isInteger(value)) throw new Error('Faktorial hanya untuk bilangan bulat 0 sampai 170.');
          const n = value; value = 1;
          for (let i = 2; i <= n; i++) value *= i;
        }
      }
      return value;
    };
    const power = () => { const base = postfix(); return peek()?.type === '^' ? (cursor++, base ** unary()) : base; };
    const unary = () => peek()?.type === '+' ? (cursor++, unary()) : peek()?.type === '-' ? (cursor++, -unary()) : power();
    const multiply = () => { let value = unary(); while (peek()?.type === '*' || peek()?.type === '/') { const op = tokens[cursor++].type; const right = unary(); if (op === '/' && right === 0) throw new Error('Tidak bisa membagi dengan nol.'); value = op === '*' ? value * right : value / right; } return value; };
    const add = () => { let value = multiply(); while (peek()?.type === '+' || peek()?.type === '-') { const op = tokens[cursor++].type; const right = multiply(); value = op === '+' ? value + right : value - right; } return value; };
    if (!tokens.length) throw new Error('Masukkan perhitungan.');
    const value = add();
    if (cursor !== tokens.length) throw new Error('Periksa kembali ekspresi.');
    if (!Number.isFinite(value)) throw new Error('Hasil tidak terdefinisi.');
    return value;
  };
  const calculate = () => {
    try {
      const value = evaluate(expression.value);
      calcResult.textContent = Number(value.toPrecision(12)).toLocaleString('id-ID', {maximumFractionDigits: 10});
      calcResult.classList.remove('has-error');
    } catch (error) { calcResult.textContent = error.message; calcResult.classList.add('has-error'); }
  };
  keypad.addEventListener('click', event => {
    const button = event.target.closest('[data-calc-key]');
    if (!button) return;
    const keyValue = button.dataset.calcKey;
    if (keyValue === '=') { calculate(); return; }
    if (keyValue === 'AC') { expression.value = ''; calcResult.textContent = '0'; calcResult.classList.remove('has-error'); return; }
    if (keyValue === 'DEL') { expression.value = expression.value.slice(0, -1); return; }
    const insert = keyValue === '?(' ? 'sqrt(' : keyValue;
    expression.setRangeText(insert, expression.selectionStart, expression.selectionEnd, 'end');
    expression.focus();
  });
  calculator.querySelector('[data-calc-run]').addEventListener('click', calculate);
  expression.addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); calculate(); } });
  itemList.addEventListener('click', event => {
    const button = event.target.closest('[data-fab-action]');
    if (!button) return;
    root.classList.remove('is-open'); itemList.hidden = true; toggle.setAttribute('aria-expanded', 'false');
    if (button.dataset.fabAction === 'search') {
      const input = document.getElementById('global-app-search');
      input?.focus(); input?.scrollIntoView({behavior: 'smooth', block: 'nearest'});
    } else if (button.dataset.fabAction === 'clipboard') clipboardDialog.showModal();
    else { calcResult.textContent = '0'; calcResult.classList.remove('has-error'); calculator.showModal(); expression.focus(); }
  });
  render();
  const animation = root.querySelector('.menu-fab-toggle-animation');
  const player = document.createElement('script');
  player.src = animation.dataset.playerUrl;
  player.onload = () => {
    if (!window.lottie || !animation.isConnected) return;
    try {
      window.lottie.loadAnimation({
        container: animation, renderer: 'svg',
        loop: !window.matchMedia('(prefers-reduced-motion: reduce)').matches,
        autoplay: true, path: animation.dataset.animationUrl
      }).addEventListener('DOMLoaded', () => root.classList.add('has-lottie'));
    } catch { /* Keep the plus fallback. */ }
  };
  player.onerror = () => root.classList.remove('has-lottie');
  document.head.append(player);
})();
