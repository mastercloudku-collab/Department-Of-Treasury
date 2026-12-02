(() => {
  const form = document.querySelector('[data-bank-scan-form]');
  if (!form) return;

  const progressPanel = document.querySelector('[data-bank-scan-progress]');
  const bar = progressPanel.querySelector('progress');
  const percentLabel = progressPanel.querySelector('[data-bank-scan-percent]');
  const message = progressPanel.querySelector('[data-bank-scan-message]');
  const submitButton = form.querySelector('[data-bank-scan-submit]');
  const scanIdInput = form.querySelector('[name="scan_id"]');
  let active = false;

  const createScanId = () => {
    if (window.crypto?.randomUUID) return window.crypto.randomUUID();
    const bytes = new Uint8Array(16);
    window.crypto.getRandomValues(bytes);
    return [...bytes].map(value => value.toString(16).padStart(2, '0')).join('');
  };

  const showProgress = (state) => {
    if (Number.isFinite(state.percent)) {
      const percent = Math.max(0, Math.min(100, state.percent));
      bar.value = percent;
      percentLabel.textContent = `${percent}%`;
    }
    message.textContent = state.message || 'Memproses PDF...';
    progressPanel.dataset.state = state.stage || 'working';
    if (state.current && state.total) {
      message.textContent += ` (${state.current}/${state.total})`;
    }
  };

  form.addEventListener('submit', (event) => {
    if (active) {
      event.preventDefault();
      return;
    }
    const fileInput = form.querySelector('[name="pdf_file"]');
    const file = fileInput?.files?.[0];
    if (!file) return;

    event.preventDefault();
    active = true;
    const scanId = createScanId();
    scanIdInput.value = scanId;
    progressPanel.hidden = false;
    showProgress({stage: 'uploading', percent: 0, message: `Mengunggah ${file.name}...`});
    submitButton.disabled = true;

    const xhr = new XMLHttpRequest();
    let stopPolling = false;
    xhr.open('POST', form.action);
    xhr.setRequestHeader('X-SIG-Transfer', 'upload');

    const pollProgress = async () => {
      const progressUrl = form.dataset.progressUrl.replace('SCAN_ID', encodeURIComponent(scanId));
      while (!stopPolling) {
        try {
          const response = await fetch(progressUrl, {credentials: 'same-origin', cache: 'no-store'});
          if (response.ok) {
            const data = await response.json();
            if (data.progress) showProgress(data.progress);
            if (['complete', 'error'].includes(data.progress?.stage)) return;
          }
        } catch {}
        await new Promise(resolve => window.setTimeout(resolve, 500));
      }
    };
    pollProgress();

    const fail = (text) => {
      stopPolling = true;
      active = false;
      submitButton.disabled = false;
      showProgress({stage: 'error', percent: null, message: text});
    };

    xhr.upload.addEventListener('progress', (uploadEvent) => {
      if (!uploadEvent.lengthComputable) return;
      const percent = Math.floor(uploadEvent.loaded / uploadEvent.total * 20);
      showProgress({stage: 'uploading', percent, message: `Mengunggah PDF ${file.name}...`});
    });
    xhr.upload.addEventListener('load', () => {
      showProgress({stage: 'waiting', percent: 20, message: 'Unggahan selesai. Menyiapkan pemindaian...'});
    });
    xhr.addEventListener('error', () => fail('Koneksi ke server terputus saat pemindaian. Periksa apakah aplikasi masih berjalan dan lihat log server untuk mengetahui penyebabnya.'));
    xhr.addEventListener('abort', () => fail('Pemindaian dibatalkan.'));
    xhr.addEventListener('load', () => {
      let result;
      try { result = JSON.parse(xhr.responseText); }
      catch { fail(`Pemindaian gagal (HTTP ${xhr.status}). Coba unggah ulang PDF.`); return; }
      stopPolling = true;
      if (!xhr.status || xhr.status >= 400 || !result.ok || !result.redirect) {
        fail(result.message || `Pemindaian gagal (HTTP ${xhr.status}).`);
        return;
      }
      showProgress({stage: 'complete', percent: 100, message: result.message || 'Pemindaian selesai.'});
      window.setTimeout(() => {
        const destination = new URL(result.redirect, window.location.href);
        if (destination.origin === window.location.origin) window.location.assign(destination.href);
      }, 300);
    });

    const formData = new FormData(form, event.submitter);
    xhr.send(formData);
  }, true);
})();
