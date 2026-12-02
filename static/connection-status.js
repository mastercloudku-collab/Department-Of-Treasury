(() => {
  const root = document.getElementById('header-connection');
  if (!root) return;
  const button = document.getElementById('header-connection-button');
  const panel = document.getElementById('header-connection-panel');
  const test = document.getElementById('header-connection-test');
  const label = document.getElementById('header-connection-label');
  const bars = root.querySelector('.connection-bars');
  const latencyLabel = document.getElementById('header-connection-latency');
  const speedLabel = document.getElementById('header-connection-speed');
  const detailLatency = document.getElementById('connection-detail-latency');
  const detailSpeed = document.getElementById('connection-detail-speed');
  const detailUpdated = document.getElementById('connection-detail-updated');
  const message = document.getElementById('connection-detail-message');
  const local = ['localhost', '127.0.0.1', '[::1]', '::1'].includes(location.hostname);
  document.getElementById('header-connection-scope').textContent = local
    ? 'Mode lokal: mengukur akses browser ke aplikasi di komputer ini. Koneksi internet belum diuji.'
    : 'Mengukur koneksi browser ke server aplikasi yang sedang Anda buka.';
  const storageKey = 'sig-web-connection-v1';
  const speedInterval = 5 * 60 * 1000;
  const number = new Intl.NumberFormat('id-ID', {maximumFractionDigits: 1});
  let sample = {mbps: null, sampledAt: 0};
  try {
    const stored = JSON.parse(sessionStorage.getItem(storageKey));
    if (stored && (stored.mbps === null || (Number.isFinite(stored.mbps) && stored.mbps > 0))
        && Number.isFinite(stored.sampledAt)) sample = stored;
  } catch { /* Measurements still work when browser storage is disabled. */ }
  let busy = false;
  let timer = null;
  let controller = null;
  let ended = false;

  function closePanel(focus = false) {
    panel.hidden = true;
    button.setAttribute('aria-expanded', 'false');
    if (focus) button.focus();
  }
  button.addEventListener('click', () => {
    const open = panel.hidden;
    panel.hidden = !open;
    button.setAttribute('aria-expanded', String(open));
    if (open) test.focus();
  });
  document.getElementById('header-connection-close').addEventListener('click', () => closePanel(true));
  document.addEventListener('pointerdown', event => { if (!root.contains(event.target)) closePanel(); });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !panel.hidden) { event.preventDefault(); closePanel(true); }
  });

  function show(state, text, level, latency = null, mbps = null) {
    root.dataset.state = state;
    if (label.textContent !== text) label.textContent = text;
    bars.dataset.level = String(level);
    latencyLabel.textContent = latency === null ? '— ms' : `${Math.round(latency)} ms`;
    speedLabel.textContent = mbps === null ? '— Mbps' : `≈ ${number.format(mbps)} Mbps`;
    detailLatency.textContent = latency === null ? 'Belum tersedia' : `${Math.round(latency)} ms`;
    detailSpeed.textContent = mbps === null ? 'Belum tersedia' : `≈ ${number.format(mbps)} Mbps`;
  }
  function timestamp() {
    detailUpdated.textContent = new Intl.DateTimeFormat('id-ID', {
      timeZone: 'Asia/Jakarta', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
    }).format(new Date()) + ' WIB';
  }
  async function fetchProbe(url, download = false) {
    controller = new AbortController();
    const timeout = window.setTimeout(() => controller?.abort(), 8000);
    try {
      const response = await fetch(url, {cache: 'no-store', credentials: 'same-origin',
        redirect: 'manual', signal: controller.signal});
      if (response.type === 'opaqueredirect' || response.status === 401 || response.status === 403) throw new Error('login');
      if (!response.ok) throw new Error('server');
      if (download) {
        if (response.headers.get('X-Connection-Probe') !== 'sig-connection-v1') throw new Error('response');
        const bytes = await response.arrayBuffer();
        if (bytes.byteLength !== 128 * 1024) throw new Error('response');
        return bytes.byteLength;
      }
      const data = await response.json();
      if (data.status !== 'ok' || data.probe !== 'sig-connection-v1') throw new Error('response');
      return data;
    } finally { window.clearTimeout(timeout); controller = null; }
  }
  async function check(forceSpeed = false) {
    if (busy || document.hidden || ended) return;
    busy = true;
    window.clearTimeout(timer);
    test.disabled = true;
    test.textContent = 'Mengukur…';
    try {
      const start = performance.now();
      await fetchProbe(root.dataset.pingUrl);
      const latency = Math.max(1, performance.now() - start);
      const fresh = Date.now() >= sample.sampledAt && Date.now() - sample.sampledAt < speedInterval;
      let speedFailed = fresh && sample.mbps === null;
      if (forceSpeed || !fresh) {
        try {
          const downloadStart = performance.now();
          const bytes = await fetchProbe(root.dataset.downloadUrl, true);
          const duration = Math.max(1, performance.now() - downloadStart);
          sample = {mbps: bytes * 8 / duration / 1000, sampledAt: Date.now()};
          try { sessionStorage.setItem(storageKey, JSON.stringify(sample)); } catch { /* Optional cache. */ }
        } catch (error) {
          if (document.hidden || ended) return;
          if (error.message === 'login') throw error;
          sample = {mbps: null, sampledAt: Date.now()};
          try { sessionStorage.setItem(storageKey, JSON.stringify(sample)); } catch { /* Optional cache. */ }
          speedFailed = true;
        }
      }
      if (document.hidden || ended) return;
      let level = latency <= 250 ? 4 : latency <= 800 ? 3 : 1;
      if (sample.mbps !== null && sample.mbps < 3) level = Math.min(level, sample.mbps < 1 ? 1 : 2);
      show(speedFailed ? 'warning' : level === 4 ? 'good' : 'warning',
        speedFailed ? 'Perlu dicek' : level === 4 ? 'Lancar' : level >= 2 ? 'Cukup' : 'Lambat',
        speedFailed ? 1 : level, latency, sample.mbps);
      message.textContent = speedFailed ? 'Server merespons, tetapi uji unduh belum berhasil. Coba uji kembali.'
        : `Hasil akses web: ${label.textContent.toLowerCase()}. Perkiraan unduh termasuk waktu respons server.`;
      timestamp();
    } catch (error) {
      if (document.hidden || ended) return;
      const login = error.message === 'login';
      show('offline', login ? 'Masuk ulang' : navigator.onLine === false ? 'Offline' : 'Terputus', 0);
      message.textContent = login ? 'Sesi berakhir atau akses ditolak. Masuk kembali untuk memeriksa koneksi.'
        : 'Aplikasi belum dapat dijangkau. Periksa jaringan atau server, lalu coba kembali.';
      timestamp();
    } finally {
      busy = false;
      test.disabled = false;
      test.textContent = 'Uji sekarang';
      if (!document.hidden && !ended) timer = window.setTimeout(() => check(), 30000);
    }
  }
  test.addEventListener('click', () => check(true));
  document.addEventListener('visibilitychange', () => {
    window.clearTimeout(timer);
    if (document.hidden) controller?.abort();
    else check();
  });
  for (const event of ['online', 'offline']) window.addEventListener(event, () => check());
  window.addEventListener('pagehide', () => {
    ended = true;
    window.clearTimeout(timer);
    controller?.abort();
  });
  window.addEventListener('pageshow', event => { if (event.persisted) { ended = false; check(); } });
  check();
})();
