(() => {
  const root = document.getElementById('header-database');
  const label = document.getElementById('header-storage-label');
  const bar = document.getElementById('header-storage-bar');
  if (!root || !label || !bar) return;

  const number = new Intl.NumberFormat('id-ID', {maximumFractionDigits: 1});
  const bytes = value => {
    let unit = 0;
    while (value >= 1024 && unit < 4) { value /= 1024; ++unit; }
    return `${number.format(value)} ${['B', 'KiB', 'MiB', 'GiB', 'TiB'][unit]}`;
  };
  let busy = false;
  let timer = null;
  let controller = null;
  let ended = false;

  async function update() {
    if (busy || document.hidden || ended) return;
    busy = true;
    window.clearTimeout(timer);
    controller = new AbortController();
    const timeout = window.setTimeout(() => controller?.abort(), 8000);
    try {
      const response = await fetch(new URL(root.dataset.statusUrl, location.href), {
        cache: 'no-store', credentials: 'same-origin', redirect: 'error', signal: controller.signal,
      });
      if (!response.ok) throw new Error('unavailable');
      const data = await response.json();
      if (!data.available || !Number.isFinite(data.total_bytes) || data.total_bytes <= 0
          || !Number.isFinite(data.used_bytes) || data.used_bytes < 0
          || !Number.isFinite(data.free_bytes) || data.free_bytes < 0
          || !Number.isFinite(data.percent) || data.percent < 0 || data.percent > 100
          || !['healthy', 'warning', 'critical'].includes(data.state)) throw new Error('invalid');
      if (document.hidden || ended) return;
      const percent = number.format(data.percent);
      root.dataset.state = data.state;
      label.textContent = `Disk ${percent}%`;
      bar.value = data.percent;
      const detail = `Terpakai ${bytes(data.used_bytes)} dari ${bytes(data.total_bytes)}; tersisa ${bytes(data.free_bytes)}.`;
      bar.title = detail;
      bar.setAttribute('aria-valuetext', `${percent}% terpakai. ${detail}`);
    } catch {
      if (document.hidden || ended) return;
      root.dataset.state = 'unavailable';
      label.textContent = 'Disk —';
      bar.removeAttribute('value');
      bar.removeAttribute('aria-valuetext');
      bar.title = 'Kapasitas disk belum dapat diperiksa.';
    } finally {
      window.clearTimeout(timeout);
      controller = null;
      busy = false;
      if (!document.hidden && !ended) timer = window.setTimeout(update, 60000);
    }
  }

  document.addEventListener('visibilitychange', () => {
    window.clearTimeout(timer);
    if (document.hidden) controller?.abort();
    else update();
  });
  window.addEventListener('online', update);
  window.addEventListener('pagehide', () => { ended = true; window.clearTimeout(timer); controller?.abort(); });
  window.addEventListener('pageshow', event => { if (event.persisted) { ended = false; update(); } });
  update();
})();
