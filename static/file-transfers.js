(() => {
  'use strict';
  const nativeFetch = window.fetch.bind(window);
  const storageKey = 'sig-file-transfer';
  const pendingActionKey = 'sig-action-pending';
  const activeForms = new WeakSet();
  let region;
  let noticeRegion;
  let noticeCount = 0;
  function actionNotice(message, kind = 'success') {
    if (!message) return;
    if (!noticeRegion) {
      noticeRegion = document.createElement('div');
      noticeRegion.className = 'action-notifications';
      noticeRegion.setAttribute('role', 'region');
      noticeRegion.setAttribute('aria-label', 'Notifikasi aksi');
      document.body.append(noticeRegion);
    }
    const item = document.createElement('div');
    item.className = `action-notification is-${kind}`;
    item.setAttribute('role', kind === 'error' ? 'alert' : 'status');
    item.setAttribute('aria-live', kind === 'error' ? 'assertive' : 'polite');
    const text = document.createElement('span');
    text.textContent = message;
    const close = document.createElement('button');
    close.type = 'button';
    close.className = 'action-notification-close';
    close.setAttribute('aria-label', 'Tutup notifikasi');
    close.textContent = '×';
    close.addEventListener('click', () => item.remove());
    item.append(text, close);
    noticeRegion.prepend(item);
    if (++noticeCount > 4) noticeRegion.lastElementChild?.remove();
    setTimeout(() => item.remove(), 6500);
  }
  window.SIGActionNotice = {show: actionNotice};
  const bytes = value => {
    const units = ['B', 'KB', 'MB', 'GB'];
    let index = 0;
    while (value >= 1024 && index < units.length - 1) { value /= 1024; index++; }
    return `${value.toLocaleString('id-ID', {maximumFractionDigits: index ? 1 : 0})} ${units[index]}`;
  };
  function card(name, kind, total = 0, again) {
    if (!region) {
      region = document.createElement('div');
      region.className = 'file-transfers';
      region.setAttribute('role', 'region');
      region.setAttribute('aria-label', 'Transfer file');
      document.body.append(region);
    }
    const root = document.createElement('section');
    root.className = 'file-transfer';
    root.innerHTML = '<div class="file-transfer-header"><span class="file-transfer-type"></span><div class="file-transfer-copy"><strong class="file-transfer-name"></strong><small class="file-transfer-size"></small></div><span class="file-transfer-percent"></span></div><progress max="100" aria-label="Progres transfer"></progress><div class="file-transfer-actions"><button type="button" class="file-transfer-again" hidden></button><button type="button" class="file-transfer-close">Batalkan</button></div><p class="file-transfer-message" role="status" aria-live="polite"></p>';
    const get = cls => root.querySelector(`.file-transfer-${cls}`);
    const progress = root.querySelector('progress');
    const upload = kind === 'upload';
    get('name').textContent = name;
    get('type').textContent = name.includes('.') ? name.split('.').pop().slice(0, 5).toUpperCase() : 'FILE';
    get('again').textContent = upload ? 'Upload lagi' : 'Unduh lagi';
    get('again').onclick = () => { root.remove(); again?.(); };
    region.prepend(root);
    // Keep completed cards until dismissed, with a bounded notification stack.
    if (region.children.length > 4) [...region.children].reverse().find(el => el.dataset.state !== 'active')?.remove();
    const api = {
      root, abort: null,
      update(loaded, size = total) {
        total = size;
        if (size > 0) {
          const percent = Math.min(100, Math.floor(loaded / size * 100));
          progress.value = percent;
          get('percent').textContent = `${percent}%`;
          get('size').textContent = `${bytes(loaded)} dari ${bytes(size)}`;
        } else { progress.removeAttribute('value'); get('percent').textContent = ''; get('size').textContent = loaded ? bytes(loaded) : 'Menyiapkan file…'; }
      },
      message(text) { get('message').textContent = text; },
      finish(ok = true, message = '') {
        root.dataset.state = ok ? 'done' : 'error';
        if (ok) { progress.value = 100; get('percent').textContent = '100%'; if (total) api.update(total); else get('size').textContent = 'File siap'; }
        else { progress.value = 0; get('percent').textContent = ''; }
        get('close').textContent = 'Tutup';
        get('again').hidden = !again;
        api.abort = null;
        api.message(message || `${name} ${upload ? 'berhasil diupload.' : 'siap; unduhan diteruskan ke browser.'}`);
        actionNotice(message || `${name} ${upload ? 'berhasil diupload.' : 'berhasil diunduh.'}`, ok ? 'success' : 'error');
      },
      rename(value) { name = value; get('name').textContent = value; get('type').textContent = value.split('.').pop().slice(0, 5).toUpperCase(); }
    };
    root.dataset.state = 'active';
    get('close').onclick = () => { if (api.abort) api.abort(); else root.remove(); };
    api.update(0);
    api.message(upload ? 'Mengupload file…' : 'Menyiapkan unduhan…');
    return api;
  }
  function save(blob, name) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url; link.download = name; link.dataset.transferHandled = 'true';
    document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }
  function filename(disposition, fallback) {
    const encoded = disposition?.match(/filename\*=UTF-8''([^;]+)/i);
    const plain = disposition?.match(/filename="?([^";]+)"?/i);
    try { return (encoded ? decodeURIComponent(encoded[1]) : plain?.[1] || fallback).replace(/[\\/]/g, '_'); }
    catch { return fallback; }
  }
  async function download(url, name) {
    const item = card(name, 'download', 0, () => download(url, name));
    const controller = new AbortController();
    item.abort = () => controller.abort();
    try {
      const response = await nativeFetch(url, {signal: controller.signal, credentials: 'same-origin'});
      if (!response.ok || response.headers.get('content-type')?.includes('text/html')) throw new Error('File belum dapat diunduh. Periksa akses atau coba kembali.');
      name = filename(response.headers.get('content-disposition'), name);
      item.rename(name);
      const total = Number(response.headers.get('content-length')) || 0;
      const reader = response.body.getReader();
      const chunks = [];
      let loaded = 0;
      while (true) {
        const {done, value} = await reader.read();
        if (done) break;
        chunks.push(value); loaded += value.byteLength; item.update(loaded, total);
      }
      item.update(loaded, loaded);
      save(new Blob(chunks, {type: response.headers.get('content-type') || 'application/octet-stream'}), name);
      item.finish();
    } catch (error) { item.finish(false, error.name === 'AbortError' ? 'Unduhan dibatalkan.' : error.message); }
  }
  function uploadFetch(url, options = {}, navigation = false, form = null) {
    const files = options.body instanceof FormData ? [...options.body.values()].filter(value => value instanceof File && value.name) : [];
    if (!files.length) return notifyFetch(nativeFetch, url, options);
    const name = files.length === 1 ? files[0].name : `${files[0].name} (+${files.length - 1} file)`;
    const size = files.reduce((sum, file) => sum + file.size, 0);
    const action = form?.action;
    const again = form ? () => form.querySelector('input[type="file"]')?.click() : null;
    const item = card(name, 'upload', size, again);
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open(options.method || 'POST', url);
      xhr.responseType = 'blob';
      for (const [key, value] of new Headers(options.headers || {})) xhr.setRequestHeader(key, value);
      if (navigation) xhr.setRequestHeader('X-SIG-Transfer', 'upload');
      item.abort = () => xhr.abort();
      xhr.upload.onprogress = event => {
        item.update(event.lengthComputable ? Math.min(size, event.loaded / event.total * size) : event.loaded, event.lengthComputable ? size : 0);
        if (event.lengthComputable && event.loaded === event.total) item.message('Upload terkirim. Memproses file…');
      };
      const fail = message => { item.finish(false, message); reject(new Error(message)); };
      xhr.onerror = () => fail('Koneksi gagal. Periksa data sebelum mencoba kembali.');
      xhr.onabort = () => fail('Transfer dihentikan. Periksa data sebelum mengulang upload.');
      xhr.onload = async () => {
        try {
          const response = new Response(xhr.response, {status: xhr.status, statusText: xhr.statusText, headers: xhr.getAllResponseHeaders().trim().split(/[\r\n]+/).filter(Boolean).map(line => { const i = line.indexOf(':'); return [line.slice(0, i), line.slice(i + 1).trim()]; })});
          Object.defineProperties(response, {url: {value: xhr.responseURL}, redirected: {value: xhr.responseURL !== new URL(url, location.href).href}});
          if (!response.ok) { item.finish(false, `Upload gagal (${response.status}). Periksa file dan coba kembali.`); resolve(response); return; }
          if (navigation) {
            const result = await response.json();
            if (!result.redirect) throw new Error('Respons upload tidak dikenali.');
            const target = new URL(result.redirect, location.href);
            if (target.origin !== location.origin) throw new Error('Tujuan upload tidak valid.');
            item.finish(result.ok, result.message);
            try { sessionStorage.setItem(storageKey, JSON.stringify({name, size, action, ok: result.ok, message: result.message, time: Date.now()})); } catch {}
            location.assign(target.href);
          } else {
            if (response.headers.get('content-type')?.includes('text/html')) item.finish(false, 'Periksa hasil upload atau masuk kembali.');
            else if (response.headers.get('content-type')?.includes('application/json')) {
              const result = await response.clone().json();
              item.finish(result.ok !== false && result.success !== false && !result.error, result.error || '');
            } else item.finish();
          }
          resolve(response);
        } catch (error) { fail(error.message || 'Upload gagal. Silakan coba kembali.'); }
      };
      if (options.signal) {
        if (options.signal.aborted) { fail('Upload dibatalkan.'); return; }
        options.signal.addEventListener('abort', () => xhr.abort(), {once: true});
      }
      xhr.send(options.body);
    });
  }

  async function responseOutcome(response) {
    let message = '';
    let failed = !response.ok;
    const contentType = response.headers.get('content-type') || '';
    if (contentType.includes('application/json')) {
      try {
        const data = await response.clone().json();
        failed ||= data.ok === false || data.success === false || Boolean(data.error);
        message = data.error || data.message || '';
      } catch {}
    } else if (contentType.includes('text/html')) {
      try {
        const html = await response.clone().text();
        const parsed = new DOMParser().parseFromString(html, 'text/html');
        const flash = parsed.querySelector('.flash.error, .flash.success, .flash.warning');
        if (flash) {
          message = flash.textContent.trim();
          failed ||= flash.classList.contains('error');
        }
      } catch {}
    }
    if (failed && !message) message = `Aksi gagal (HTTP ${response.status}). Periksa isian lalu coba lagi.`;
    if (!failed && !message && response.headers.has('content-disposition')) return null;
    return {failed, message: message || 'Aksi berhasil diproses.'};
  }

  async function notifyFetch(fetcher, input, options = {}) {
    const method = String(options.method || input?.method || 'GET').toUpperCase();
    let url;
    try { url = new URL(typeof input === 'string' ? input : input.url, location.href); } catch {}
    if (!['POST', 'PUT', 'PATCH', 'DELETE'].includes(method) || !url || url.origin !== location.origin || /\/chatbot\/access\/?$/.test(url.pathname)) {
      return fetcher(input, options);
    }
    let pendingTimer;
    try {
      const request = fetcher(input, options);
      pendingTimer = setTimeout(() => actionNotice('Aksi sedang diproses…', 'pending'), 350);
      const response = await request;
      clearTimeout(pendingTimer);
      const outcome = await responseOutcome(response);
      if (outcome) actionNotice(outcome.message, outcome.failed ? 'error' : 'success');
      return response;
    } catch (error) {
      clearTimeout(pendingTimer);
      actionNotice(error.message || 'Aksi gagal karena koneksi terputus.', 'error');
      throw error;
    }
  }

  window.fetch = (input, options = {}) => notifyFetch(nativeFetch, input, options);

  const flashes = [...document.querySelectorAll('.flash')];
  let pendingAction = null;
  try {
    pendingAction = JSON.parse(sessionStorage.getItem(pendingActionKey) || 'null');
    sessionStorage.removeItem(pendingActionKey);
  } catch {}
  flashes.forEach(flash => {
    const kind = flash.classList.contains('error') ? 'error' : flash.classList.contains('warning') ? 'info' : 'success';
    actionNotice(flash.textContent.trim(), kind);
    flash.remove();
  });
  if (!flashes.length && pendingAction && Date.now() - pendingAction.time < 120000) {
    actionNotice(`${pendingAction.label} terkirim. Periksa hasil pada halaman ini.`, 'info');
  }
  window.addEventListener('submit', event => {
    const form = event.target;
    if (event.defaultPrevented || !(form instanceof HTMLFormElement) || form.method.toUpperCase() !== 'POST' ||
        new URL(form.action, location.href).origin !== location.origin || form.querySelector('input[type="file"]')) return;
    const label = event.submitter?.textContent?.trim() || form.querySelector('button[type="submit"], input[type="submit"]')?.textContent?.trim() || 'Formulir';
    try { sessionStorage.setItem(pendingActionKey, JSON.stringify({label, time: Date.now()})); } catch {}
    actionNotice(`${label} sedang dikirim…`, 'pending');
  });
  const isDownload = link => link.hasAttribute('download') || /\/(?:download|export|excel)(?:[./_-]|$)|\.(?:xlsx?|csv|zip)$/i.test(new URL(link.href, location.href).pathname) || /\b(?:unduh|download|ekspor)\b/i.test(link.textContent);
  window.SIGTransfers = {fetch: uploadFetch, download, isDownload};
  window.addEventListener('submit', event => {
    const form = event.target;
    if (event.defaultPrevented || form.method.toLowerCase() !== 'post' || new URL(form.action).origin !== location.origin || !form.querySelector('input[type="file"]')) return;
    const data = new FormData(form, event.submitter);
    if (![...data.values()].some(value => value instanceof File && value.name)) return;
    event.preventDefault();
    if (activeForms.has(form)) return;
    activeForms.add(form);
    uploadFetch(form.action, {method: 'POST', body: data}, true, form).catch(() => {}).finally(() => activeForms.delete(form));
  });
  window.addEventListener('click', event => {
    const link = event.target.closest('a[href]');
    if (!link || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || link.dataset.transferHandled) return;
    const url = new URL(link.href, location.href);
    if (url.protocol === 'blob:' && link.hasAttribute('download')) {
      // Generated files are already available; let the browser start saving immediately.
      const item = card(link.download || 'File', 'download');
      item.finish();
      return;
    }
    if (url.origin !== location.origin || !/^https?:$/.test(url.protocol) || url.pathname === location.pathname && url.hash) return;
    if (!isDownload(link)) return;
    event.preventDefault();
    download(url.href, link.download || url.pathname.split('/').pop() || 'File');
  });
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey) || 'null');
    sessionStorage.removeItem(storageKey);
    if (saved && Date.now() - saved.time < 120000) {
      const form = [...document.forms].find(form => form.action === saved.action);
      const item = card(saved.name, 'upload', saved.size, form ? () => form.querySelector('input[type="file"]')?.click() : null);
      item.finish(saved.ok, saved.message);
    }
  } catch {}
})();
