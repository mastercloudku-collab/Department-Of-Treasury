(() => {
  'use strict';
  const upload = document.querySelector('.excel-upload-form');
  if (upload) {
    const input = upload.querySelector('input[name="excel_file"]');
    const preview = upload.parentElement.querySelector('.data-upload-files');
    const label = preview?.querySelector('.data-upload-files-count');
    const list = preview?.querySelector('.data-upload-files-list');
    const button = upload.querySelector('button[type="submit"]');
    input?.addEventListener('change', () => {
      const files = [...input.files];
      if (preview) preview.hidden = files.length === 0;
      if (label) label.textContent = `${files.length} file Excel dipilih`;
      if (list) {
        list.replaceChildren();
        for (const file of files) {
          const item = document.createElement('li');
          item.textContent = file.name;
          list.append(item);
        }
      }
      if (button) button.textContent = files.length > 1 ? `Upload ${files.length} file` : 'Upload Excel';
    });
  }
  const root = document.querySelector('[data-data-selection]');
  if (!root) return;
  const bar = root.querySelector('.data-selection-bar');
  const pageBox = root.querySelector('.data-select-page');
  const rowBoxes = [...root.querySelectorAll('.data-select-row')];
  const allButton = root.querySelector('.data-select-all');
  const clearButton = root.querySelector('.data-clear-selection');
  const deleteButton = root.querySelector('.data-delete-selection');
  const exportButtons = [...root.querySelectorAll('.data-export-selection')];
  const count = root.querySelector('.data-selection-count');
  const status = root.querySelector('.data-selection-status');
  const query = root.dataset.query || '';
  const filterQuery = root.dataset.filterQuery || '';
  const scope = JSON.stringify([query, filterQuery]);
  const total = Number(root.dataset.total) || 0;
  const revision = Number(root.dataset.revision);
  const prefix = 'sig-data-selection:' + root.dataset.dataset + ':';
  const storageKey = prefix + encodeURIComponent(scope);
  const activeKey = prefix + 'active-query';
  const allAvailable = !allButton.disabled;
  const limit = 10000;
  let selected = new Map();
  let busy = false;
  let restoredWarning = '';

  function message(text, error = false) {
    status.textContent = text;
    status.classList.toggle('is-error', error);
  }

  try {
    const previousQuery = sessionStorage.getItem(activeKey);
    if (previousQuery !== null && previousQuery !== scope) {
      sessionStorage.removeItem(prefix + encodeURIComponent(previousQuery));
    }
    sessionStorage.setItem(activeKey, scope);
    const stored = JSON.parse(sessionStorage.getItem(storageKey) || 'null');
    if (stored && stored.schema_revision === revision && Array.isArray(stored.selection)) {
      for (const row of stored.selection.slice(0, limit)) {
        if (Number.isSafeInteger(row.id) && row.id > 0 && Number.isSafeInteger(row.version) && row.version > 0) {
          selected.set(row.id, row.version);
        }
      }
    } else if (stored) {
      sessionStorage.removeItem(storageKey);
      restoredWarning = 'Kolom data berubah. Pilih kembali baris yang diperlukan.';
    }
  } catch (_) {
    // Selection remains usable when browser storage is unavailable.
  }

  function remember() {
    try {
      if (!selected.size) sessionStorage.removeItem(storageKey);
      else sessionStorage.setItem(storageKey, JSON.stringify({
        schema_revision: revision,
        selection: [...selected].map(([id, version]) => ({id, version})),
      }));
    } catch (_) { /* In-memory selection still works. */ }
  }

  function render() {
    for (const box of rowBoxes) {
      box.checked = selected.has(Number(box.dataset.id));
      box.disabled = busy;
      box.closest('tr').classList.toggle('data-row-selected', box.checked);
    }
    pageBox.checked = total > 0 && selected.size === total;
    pageBox.indeterminate = selected.size > 0 && selected.size < total;
    pageBox.disabled = busy || !total;
    count.textContent = selected.size.toLocaleString('id-ID') + ' baris dipilih';
    clearButton.disabled = busy || !selected.size;
    deleteButton.disabled = busy || !selected.size;
    exportButtons.forEach(button => { button.disabled = busy || !selected.size; });
    allButton.disabled = busy || !allAvailable;
    bar.setAttribute('aria-busy', String(busy));
  }

  function changeRows(boxes, checked) {
    const additions = boxes.filter(box => !selected.has(Number(box.dataset.id))).length;
    if (checked && selected.size + additions > limit) {
      message('Pilihan maksimal 10.000 baris. Kurangi pilihan terlebih dahulu.', true);
      render();
      return;
    }
    for (const box of boxes) {
      const id = Number(box.dataset.id);
      if (checked) selected.set(id, Number(box.dataset.version));
      else selected.delete(id);
    }
    message('');
    remember();
    render();
  }

  for (const box of rowBoxes) box.addEventListener('change', () => changeRows([box], box.checked));

  async function selectAllResults() {
    if (busy) return;
    busy = true;
    render();
    message('Mengambil semua hasil pencarian…');
    try {
      const url = new URL(root.dataset.selectionUrl, window.location.href);
      url.searchParams.set('q', query);
      for (const [name, value] of new URLSearchParams(filterQuery)) url.searchParams.append(name, value);
      const response = await fetch(url, {credentials: 'same-origin', cache: 'no-store'});
      if (!response.ok) throw new Error(await responseError(response));
      const payload = await response.json();
      if (payload.schema_revision !== revision) throw new Error('Kolom data berubah. Muat ulang halaman dan pilih kembali baris.');
      if (!Array.isArray(payload.selection) || payload.selection.length > limit) throw new Error('Pilihan maksimal 10.000 baris. Batasi hasil dengan pencarian.');
      selected = new Map(payload.selection.map(row => [row.id, row.version]));
      remember();
      message('Semua ' + selected.size.toLocaleString('id-ID') + ' hasil pencarian dipilih, termasuk halaman lain.');
    } catch (error) {
      message(error.message || 'Tidak dapat mengambil data pilihan.', true);
    } finally {
      busy = false;
      render();
    }
  }

  pageBox.addEventListener('change', () => {
    if (pageBox.checked) {
      selectAllResults();
    } else {
      selected.clear();
      remember();
      render();
      message('Pilihan semua hasil dibatalkan.');
    }
  });
  clearButton.addEventListener('click', () => {
    selected.clear();
    remember();
    render();
    message('Pilihan dibatalkan.');
  });

  async function responseError(response) {
    try {
      const payload = await response.json();
      if (payload.error) return payload.error;
    } catch (_) { /* Authentication and CSRF errors may return HTML. */ }
    if (response.status === 409) return 'Data telah berubah. Muat ulang halaman dan pilih kembali baris.';
    if (response.status === 400 || response.status === 403) return 'Permintaan tidak dapat diproses. Muat ulang halaman dan coba lagi.';
    return 'Tindakan belum berhasil. Periksa koneksi dan coba lagi.';
  }

  allButton.addEventListener('click', selectAllResults);

  async function submitSelection(url) {
    const form = new URLSearchParams();
    form.set('csrf', root.dataset.csrf);
    form.set('schema_revision', String(revision));
    form.set('q', query);
    for (const [name, value] of new URLSearchParams(filterQuery)) form.append(name, value);
    form.set('selection', JSON.stringify([...selected].map(([id, version]) => ({id, version}))));
    const response = await fetch(url, {method: 'POST', body: form, credentials: 'same-origin'});
    if (!response.ok || response.redirected) throw new Error(await responseError(response));
    return response;
  }

  for (const button of exportButtons) button.addEventListener('click', async () => {
    if (!selected.size || busy) return;
    busy = true;
    render();
    message('Menyiapkan dokumen pilihan…');
    try {
      const format = button.dataset.format;
      const response = await submitSelection(format === 'pdf' ? root.dataset.pdfUrl : root.dataset.excelUrl);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = root.dataset.dataset + '_pilihan.' + (format === 'pdf' ? 'pdf' : 'xlsx');
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      message('Dokumen berisi ' + selected.size.toLocaleString('id-ID') + ' baris pilihan berhasil dibuat.');
    } catch (error) {
      message(error.message || 'Dokumen pilihan belum berhasil dibuat.', true);
    } finally {
      busy = false;
      render();
    }
  });

  deleteButton.addEventListener('click', async () => {
    if (!selected.size || busy) return;
    if (!window.confirm('Hapus ' + selected.size.toLocaleString('id-ID') + ' baris pilihan? Tindakan ini tidak dapat dibatalkan.')) return;
    busy = true;
    render();
    message('Menghapus baris pilihan…');
    try {
      const response = await submitSelection(root.dataset.deleteUrl);
      const result = await response.json();
      if (!Number.isInteger(result.deleted)) throw new Error('Hasil penghapusan tidak dapat dibaca. Muat ulang halaman.');
      selected.clear();
      remember();
      window.location.reload();
    } catch (error) {
      message(error.message || 'Data pilihan belum berhasil dihapus.', true);
      busy = false;
      render();
    }
  });

  bar.hidden = false;
  for (const picker of root.querySelectorAll('.data-filter-picker')) {
    picker.addEventListener('change', () => {
      const amount = picker.querySelectorAll('input:checked').length;
      picker.querySelector('summary span').textContent = amount ? amount + ' dipilih' : 'Semua';
    });
    picker.addEventListener('keydown', event => {
      if (event.key === 'Escape' && picker.open) {
        picker.open = false;
        picker.querySelector('summary').focus();
      }
    });
  }
  document.addEventListener('click', event => {
    for (const picker of root.querySelectorAll('.data-filter-picker[open]')) {
      if (!picker.contains(event.target)) picker.open = false;
    }
  });

  const kpiFilterForm = root.querySelector('.kpi-database-filters');
  if (kpiFilterForm) {
    const optionCheckboxes = () => [...kpiFilterForm.querySelectorAll('.kpi-filter-option input[type="checkbox"]')];
    const visibleOptionCheckboxes = () => optionCheckboxes().filter(box => !box.closest('.kpi-filter-option').hidden);
    const updateKpiFilterSummary = () => {
      const picker = kpiFilterForm.querySelector('.kpi-filter-picker');
      const summary = picker?.querySelector('summary span');
      const boxes = optionCheckboxes();
      if (!summary) return;
      const checked = boxes.filter(box => box.checked).length;
      summary.textContent = !checked || checked === boxes.length
        ? `Semua nilai (${boxes.length})` : `${checked} dipilih`;
    };
    for (const box of optionCheckboxes()) {
      box.addEventListener('change', updateKpiFilterSummary);
    }
    kpiFilterForm.querySelector('.kpi-filter-select-all')?.addEventListener('click', () => {
      visibleOptionCheckboxes().forEach(box => { box.checked = true; });
      updateKpiFilterSummary();
    });
    kpiFilterForm.querySelector('.kpi-filter-clear-values')?.addEventListener('click', () => {
      visibleOptionCheckboxes().forEach(box => { box.checked = false; });
      updateKpiFilterSummary();
    });
    kpiFilterForm.querySelector('.kpi-filter-option-search')?.addEventListener('input', event => {
      const query = event.target.value.trim().toLocaleLowerCase('id-ID');
      kpiFilterForm.querySelectorAll('.kpi-filter-option').forEach(option => {
        option.hidden = Boolean(query) && !option.textContent.toLocaleLowerCase('id-ID').includes(query);
      });
    });
    kpiFilterForm.querySelector('#kpi-filter-field')?.addEventListener('change', event => {
      optionCheckboxes().forEach(box => { box.checked = false; });
      const search = kpiFilterForm.querySelector('#kpi-filter-search');
      if (search) search.value = '';
      event.target.form.requestSubmit();
    });
    kpiFilterForm.querySelector('#kpi-filter-month')?.addEventListener('change', event => {
      optionCheckboxes().forEach(box => { box.checked = false; });
      event.target.form.requestSubmit();
    });
    kpiFilterForm.addEventListener('submit', () => {
      const boxes = optionCheckboxes();
      if (boxes.length && boxes.every(box => box.checked)) {
        // An empty value list means all values and keeps the URL short.
        boxes.forEach(box => { box.disabled = true; });
      }
    });
  }

  const printPdfButton = root.querySelector('.data-print-pdf');
  if (printPdfButton && root.dataset.printUrl) {
    let printing = false;
    printPdfButton.addEventListener('click', async () => {
      if (printing) return;
      const popup = window.open('', '_blank');
      if (!popup) {
        message('Izinkan pop-up untuk membuka PDF.', true);
        return;
      }
      popup.opener = null;
      popup.document.open();
      popup.document.write('<!doctype html><html lang="id"><meta charset="utf-8"><title>Menyiapkan PDF</title><body style="font:16px Arial,sans-serif;padding:32px;color:#243b35"><p>PDF sedang dibuat…</p></body></html>');
      popup.document.close();
      printing = true;
      printPdfButton.disabled = true;
      message('Membuat PDF dan membuka dialog cetak…');
      try {
        const response = await fetch(root.dataset.printUrl, {credentials: 'same-origin', cache: 'no-store'});
        if (!response.ok || !response.headers.get('content-type')?.includes('application/pdf')) {
          throw new Error(response.status === 413
            ? 'PDF maksimal 2.000 baris. Gunakan filter untuk membatasi hasil.'
            : 'PDF tidak berhasil dibuat. Pastikan hasil filter tidak melebihi 2.000 baris.');
        }
        const pdfUrl = URL.createObjectURL(await response.blob());
        let printStarted = false;
        const startPrint = () => {
          if (printStarted || popup.closed) return;
          printStarted = true;
          popup.focus();
          popup.print();
        };
        popup.addEventListener('load', () => {
          if (popup.location.href !== pdfUrl) return;
          popup.addEventListener('beforeunload', () => URL.revokeObjectURL(pdfUrl), {once: true});
          window.setTimeout(startPrint, 350);
        });
        popup.location.replace(pdfUrl);
        window.setTimeout(startPrint, 3000);
        message('PDF siap; dialog cetak dibuka.');
      } catch (error) {
        if (!popup.closed) {
          const notice = popup.document.createElement('p');
          notice.textContent = error.message || 'PDF gagal dibuat. Coba kembali.';
          popup.document.body.replaceChildren(notice);
        }
        message(error.message || 'PDF gagal dibuat. Coba kembali.', true);
      } finally {
        printing = false;
        printPdfButton.disabled = false;
      }
    });
  }

  render();
  if (!restoredWarning && rowBoxes.some(box => selected.has(Number(box.dataset.id)) && selected.get(Number(box.dataset.id)) !== Number(box.dataset.version))) {
    restoredWarning = 'Sebagian data pilihan telah berubah. Batalkan pilihan lalu pilih kembali baris yang diperlukan.';
  }
  if (restoredWarning) message(restoredWarning, true);
})();
