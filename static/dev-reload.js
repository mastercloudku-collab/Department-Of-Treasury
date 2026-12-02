// Included only in local development. Never refresh an unfinished form silently.
(() => {
  const revision = document.currentScript.dataset.revision;
  let dirty = false;
  let checking = false;
  let pending = false;
  document.addEventListener('input', () => { dirty = true; });
  document.addEventListener('change', () => { dirty = true; });
  window.setInterval(async () => {
    if (checking || pending || document.hidden) return;
    checking = true;
    try {
      const response = await fetch('/__dev/revision', { cache: 'no-store' });
      if (!response.ok) return;
      const current = await response.json();
      if (current.revision && current.revision !== revision) {
        pending = true;
        if (!dirty) {
          window.location.reload();
        } else {
          const reload = document.createElement('button');
          reload.type = 'button';
          reload.className = 'primary dev-reload';
          reload.textContent = 'Perubahan siap — klik untuk memuat ulang';
          reload.title = 'Selesaikan atau simpan formulir Anda sebelum memuat ulang.';
          reload.addEventListener('click', () => window.location.reload());
          document.body.append(reload);
        }
      }
    } catch {
      // Wait for the restarting local server; keep the current page intact.
    } finally {
      checking = false;
    }
  }, 1200);
})();
