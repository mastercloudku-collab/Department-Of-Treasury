(() => {
  const root = document.getElementById('email-workspace');
  if (!root) return;
  const provider = document.getElementById('email-provider');
  const authMode = document.getElementById('email-auth-mode');
  function syncAccount(preset = false) {
    if (!provider || !authMode) return;
    const value = provider.value;
    for (const option of authMode.options) option.disabled = value === 'smtp' ? option.value !== 'password'
      : value === 'outlook' ? option.value !== 'oauth2' : false;
    if (authMode.selectedOptions[0].disabled || preset) authMode.value = value === 'outlook' ? 'oauth2' : 'password';
    const oauth = authMode.value === 'oauth2';
    document.getElementById('email-oauth-fields').hidden = !oauth;
    document.querySelector('[data-email-password]').hidden = oauth;
    document.querySelector('[data-email-password] input').disabled = oauth;
    for (const input of document.querySelectorAll('#email-oauth-fields input')) input.disabled = !oauth;
    if (preset && value !== 'smtp') {
      document.getElementById('email-host').value = value === 'gmail' ? 'smtp.gmail.com' : 'smtp.office365.com';
      document.getElementById('email-port').value = '587';
      document.getElementById('email-security').value = 'starttls';
    }
  }
  provider?.addEventListener('change', () => syncAccount(true));
  authMode?.addEventListener('change', () => syncAccount());
  syncAccount();
  for (const form of root.querySelectorAll('[data-email-oauth]')) {
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const button = form.querySelector('button');
      button.disabled = true;
      try {
        const response = await fetch(form.action, {method:'POST', body:new FormData(form), credentials:'same-origin', redirect:'error'});
        if (!response.ok) throw new Error('oauth');
        const data = await response.json();
        const url = new URL(data.authorization_url);
        if (url.protocol !== 'https:' || !['accounts.google.com', 'login.microsoftonline.com'].includes(url.hostname)) throw new Error('provider');
        location.assign(url.href);
      } catch {
        const notice = document.getElementById('email-live-notice');
        notice.className = 'flash error'; notice.hidden = false;
        notice.textContent = 'Akun belum dapat dihubungkan. Periksa koneksi dan sesi login, lalu coba kembali.';
        button.disabled = false;
      }
    });
  }
  const recurrence = document.getElementById('email-recurrence');
  const until = document.getElementById('email-repeat-until');
  function syncRepeat() {
    const repeating = recurrence.value !== 'none';
    document.getElementById('email-repeat-field').hidden = !repeating;
    until.disabled = !repeating;
    until.required = repeating;
  }
  recurrence.addEventListener('change', syncRepeat);
  syncRepeat();
  const attachments = document.getElementById('email-attachments');
  attachments.addEventListener('change', () => {
    const files = [...attachments.files];
    const total = files.reduce((value, file) => value + file.size, 0);
    const error = files.length > 5 ? 'Maksimal 5 lampiran.' : files.some(file => !file.size || file.size > 5*1024*1024)
      ? 'Setiap file harus berisi data dan maksimal 5 MiB.' : total > 10*1024*1024 ? 'Total lampiran maksimal 10 MiB.' : '';
    attachments.setCustomValidity(error);
    document.getElementById('email-attachment-help').textContent = error || `${files.length} file dipilih · ${(total/1024/1024).toFixed(2)} MiB. Batas: 5 file, 5 MiB per file, total 10 MiB.`;
  });
  const labels = {pending:'Menunggu jadwal', sending:'Sedang mengirim', sent:'Terkirim ke SMTP', failed:'Gagal dikirim',
    unknown:'Status belum pasti', partial:'Sebagian penerima ditolak', retry:'Menunggu percobaan ulang', cancelled:'Dibatalkan'};
  const terminal = new Set(['sent', 'failed', 'unknown', 'partial']);
  const date = value => value ? new Intl.DateTimeFormat('id-ID', {timeZone:'Asia/Jakarta', dateStyle:'short', timeStyle:'short'}).format(new Date(value)) : '—';
  const element = (tag, text = '', className = '') => {
    const node = document.createElement(tag);
    node.textContent = text;
    if (className) node.className = className;
    return node;
  };
  const badge = status => element('span', labels[status] || status, `email-status ${status}`);
  function renderDeliveries(rows) {
    const body = document.getElementById('email-deliveries');
    const fragment = document.createDocumentFragment();
    for (const row of rows) {
      const tr = element('tr');
      tr.dataset.emailDelivery = row.id;
      const who = element('td');
      who.append(element('strong', row.subject), element('small', row.sender_email), element('p', row.recipients));
      const when = element('td', `${date(row.started_at)} WIB`);
      when.append(element('small', `Percobaan ${row.attempts}`));
      const status = element('td');
      status.append(badge(row.status), element('small', `${row.accepted.length} diterima SMTP`));
      const detail = element('td');
      detail.append(element('p', row.last_error));
      if (Object.keys(row.rejected).length) detail.append(element('small', `Ditolak: ${Object.keys(row.rejected).join(', ')}`));
      if (row.status === 'failed') {
        const form = element('form');
        form.method = 'post';
        form.action = root.dataset.retryBase.replace('/0/retry', `/${Number(row.id)}/retry`);
        const csrf = element('input');
        csrf.type = 'hidden'; csrf.name = 'csrf'; csrf.value = root.dataset.csrf;
        const retry = element('button', 'Coba lagi', 'outline');
        retry.type = 'submit';
        form.append(csrf, retry);
        form.addEventListener('submit', event => { if (!window.confirm('Coba kembali pengiriman yang gagal ini?')) event.preventDefault(); });
        detail.append(form);
      }
      tr.append(who, when, status, detail);
      fragment.append(tr);
    }
    if (!rows.length) {
      const tr = element('tr');
      const td = element('td', 'Belum ada pengiriman. Hasil akan tampil setelah jadwal diproses.', 'empty');
      td.colSpan = 4; tr.append(td); fragment.append(tr);
    }
    body.replaceChildren(fragment);
  }
  let timer = null, controller = null, busy = false, ended = false;
  let initialized = false, maximum = 0, known = new Map(), signature = '';
  const refresh = document.getElementById('email-refresh-status');
  async function update() {
    if (busy || document.hidden || ended) return;
    busy = true; refresh.disabled = true; window.clearTimeout(timer);
    controller = new AbortController();
    const timeout = window.setTimeout(() => controller?.abort(), 8000);
    try {
      const response = await fetch(root.dataset.statusUrl, {credentials:'same-origin', cache:'no-store', redirect:'error', signal:controller.signal});
      if (!response.ok) throw new Error('status');
      const data = await response.json();
      if (!Array.isArray(data.deliveries) || !Array.isArray(data.schedules)) throw new Error('response');
      if (document.hidden || ended) return;
      document.getElementById('email-count-active').textContent = data.active;
      document.getElementById('email-count-sent').textContent = data.counts.sent || 0;
      document.getElementById('email-count-failed').textContent = (data.counts.failed || 0) + (data.counts.partial || 0);
      document.getElementById('email-count-unknown').textContent = data.counts.unknown || 0;
      document.getElementById('email-worker-note').textContent = data.worker_active ? 'Pemrosesan jadwal aktif. Waktu pengiriman mengikuti WIB.'
        : 'Jadwal tetap tersimpan. Pemrosesan berjalan saat server/worker email aktif.';
      for (const item of data.schedules) {
        const row = document.querySelector(`[data-email-schedule="${Number(item.id)}"]`);
        if (!row) continue;
        const status = row.querySelector('[data-email-status]');
        status.className = `email-status ${item.last_status}`;
        status.textContent = labels[item.last_status] || item.last_status;
        row.querySelector('[data-email-next]').textContent = item.next_run ? `${date(item.next_run)} WIB` : 'Tidak ada pengiriman berikutnya';
        for (const form of row.querySelectorAll('form')) {
          if (form.action.endsWith('/send') || form.action.endsWith('/cancel')) form.querySelector('button').disabled = !item.active;
        }
      }
      if (initialized) {
        const changes = data.deliveries.filter(row => terminal.has(row.status) && (row.id > maximum || (known.has(row.id) && known.get(row.id) !== row.status)));
        if (changes.length) {
          const notice = document.getElementById('email-live-notice');
          notice.textContent = `${labels[changes[0].status]}: ${changes[0].subject}${changes.length > 1 ? ` (+${changes.length-1} pembaruan lainnya)` : ''}`;
          notice.className = `flash ${changes[0].status === 'sent' ? 'success' : 'error'}`;
          notice.hidden = false;
        }
      }
      maximum = Math.max(maximum, ...data.deliveries.map(row => row.id));
      known = new Map(data.deliveries.map(row => [row.id, row.status]));
      initialized = true;
      const nextSignature = JSON.stringify(data.deliveries);
      if (nextSignature !== signature) { renderDeliveries(data.deliveries); signature = nextSignature; }
      document.getElementById('email-status-note').textContent = 'Status diperbarui. Jadwal dan lampiran tetap tersimpan saat halaman ditutup.';
    } catch {
      if (!document.hidden && !ended) document.getElementById('email-status-note').textContent = 'Status belum dapat diperbarui. Periksa koneksi atau sesi login, lalu coba kembali.';
    } finally {
      window.clearTimeout(timeout); controller = null; busy = false; refresh.disabled = false;
      if (!document.hidden && !ended) timer = window.setTimeout(update, 15000);
    }
  }
  refresh.addEventListener('click', update);
  document.addEventListener('visibilitychange', () => { window.clearTimeout(timer); if (document.hidden) controller?.abort(); else update(); });
  window.addEventListener('pagehide', () => { ended = true; window.clearTimeout(timer); controller?.abort(); });
  window.addEventListener('pageshow', event => { if (event.persisted) { ended = false; update(); } });
  update();
})();
