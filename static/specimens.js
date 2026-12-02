const form = document.getElementById('specimen-form');
const fields = Object.fromEntries(['pdf', 'image', 'number', 'x', 'y', 'width'].map(name => [name, form.elements.namedItem(name)]));
const pageArea = document.getElementById('specimen-page');
const scroll = document.getElementById('specimen-preview-scroll');
const canvas = document.getElementById('specimen-canvas');
const overlay = document.getElementById('specimen-overlay');
const image = document.getElementById('specimen-image');
const resize = document.getElementById('specimen-resize');
const prev = document.getElementById('specimen-prev');
const next = document.getElementById('specimen-next');
const zoom = document.getElementById('specimen-zoom');
const previewStatus = document.getElementById('specimen-preview-status');
const status = document.getElementById('specimen-status');
const download = form.querySelector('button[type="submit"]');
const logoLibrary = document.getElementById('logo-library') || document.getElementById('stamp-library');
const logoSave = document.getElementById('logo-save');
const logoList = document.getElementById('logo-list');
const logoStatus = document.getElementById('logo-library-status');
const logoId = form.elements.namedItem('logo_id') || form.elements.namedItem('stamp_id');
const savedLabel = logoLibrary?.dataset.label || 'logo';
let pdf = null, loadingTask = null, renderTask = null, pdfLibrary = null;
let loadVersion = 0, renderVersion = 0, imageVersion = 0;
let pageWidth = 0, pageHeight = 0, imageRatio = 0, drag = null;
let rendering = false, saving = false;
let logos = [], logoSaving = false, pendingLogoId = null, logoListVersion = 0;
download.disabled = true;

function updateButtons() {
  prev.disabled = !pdf || rendering || Number(fields.number.value) <= 1;
  next.disabled = !pdf || rendering || Number(fields.number.value) >= pdf.numPages;
  download.disabled = saving || rendering || !pdf || !imageRatio || pageArea.hidden || overlay.hidden;
  if (logoSave) logoSave.disabled = logoSaving || !fields.image.files[0] || !imageRatio;
}

function clearSpecimenImage() {
  const version = ++imageVersion;
  imageRatio = 0;
  overlay.hidden = true;
  image.removeAttribute('src');
  status.textContent = '';
  updateButtons();
  return version;
}

function clearSavedLogo() {
  if (!logoId) return;
  logoId.value = '';
  pendingLogoId = null;
  fields.image.required = logoLibrary.id === 'logo-library';
  document.getElementById('logo-selected').textContent = `Belum ada ${savedLabel} tersimpan yang dipilih.`;
  renderLogoCards();
}

async function showSpecimenImage(source, version) {
  if (version !== imageVersion) return;
  image.src = source;
  await image.decode();
  if (version !== imageVersion) return;
  if (image.naturalWidth * image.naturalHeight > 16000000) throw new Error();
  imageRatio = image.naturalHeight / image.naturalWidth;
  status.textContent = '';
  if (pdf && !rendering && place()) {
    previewStatus.textContent = 'Geser gambar ke posisi yang diinginkan. Tarik sudut kanan bawah untuk mengubah ukuran.';
  }
  updateButtons();
}

function place(x = Number(fields.x.value), y = Number(fields.y.value), width = Number(fields.width.value)) {
  if (!pageWidth || !pageHeight || !imageRatio) return false;
  const maxWidth = Math.min(100, 100 * pageHeight / pageWidth / imageRatio);
  if (maxWidth < 1) {
    overlay.hidden = true;
    previewStatus.textContent = 'Gambar terlalu tinggi untuk halaman. Gunakan gambar dengan proporsi lebih lebar.';
    return false;
  }
  width = Math.max(1, Math.min(Number.isFinite(width) ? width : 20, maxWidth));
  const height = width * pageWidth * imageRatio / pageHeight;
  x = Math.max(0, Math.min(Number.isFinite(x) ? x : 65, 100 - width));
  y = Math.max(0, Math.min(Number.isFinite(y) ? y : 70, 99.9, 100 - height));
  // Round down so the exported image stays inside the page even at its edge.
  const value = number => String(Math.floor((number + 1e-9) * 10000) / 10000);
  fields.x.value = value(x);
  fields.y.value = value(y);
  fields.width.value = value(width);
  overlay.style.left = `${fields.x.value}%`;
  overlay.style.top = `${fields.y.value}%`;
  overlay.style.width = `${fields.width.value}%`;
  overlay.style.height = `${Number(fields.width.value) * pageWidth * imageRatio / pageHeight}%`;
  overlay.hidden = false;
  return true;
}

async function renderPage() {
  if (!pdf) return;
  const version = ++renderVersion;
  const currentPdf = pdf;
  rendering = true;
  overlay.hidden = true;
  pageArea.style.pointerEvents = 'none';
  previewStatus.textContent = 'Menampilkan halaman PDF…';
  updateButtons();
  if (renderTask) {
    renderTask.cancel();
    try { await renderTask.promise; } catch { /* Replaced by the newest page. */ }
    if (version !== renderVersion) return;
  }
  try {
    const pageNumber = Math.max(1, Math.min(currentPdf.numPages, Math.trunc(Number(fields.number.value)) || 1));
    fields.number.value = pageNumber;
    const page = await currentPdf.getPage(pageNumber);
    if (version !== renderVersion) return;
    const original = page.getViewport({scale: 1});
    pageWidth = original.width;
    pageHeight = original.height;
    scroll.hidden = false;
    const available = Math.max(180, scroll.clientWidth - 36);
    const cssScale = Math.min(1.5, available / pageWidth) * Number(zoom.value);
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const pixelScale = Math.min(cssScale * ratio, 4096 / Math.max(pageWidth, pageHeight));
    const viewport = page.getViewport({scale: pixelScale});
    canvas.width = Math.ceil(viewport.width);
    canvas.height = Math.ceil(viewport.height);
    pageArea.style.width = `${pageWidth * cssScale}px`;
    pageArea.style.height = `${pageHeight * cssScale}px`;
    pageArea.hidden = false;
    renderTask = page.render({canvasContext: canvas.getContext('2d'), viewport});
    await renderTask.promise;
    if (version !== renderVersion) return;
    if (place()) previewStatus.textContent = 'Geser gambar ke posisi yang diinginkan. Tarik kotak hijau di sudut kanan bawah untuk mengubah ukuran.';
    else if (!imageRatio) previewStatus.textContent = 'PDF siap. Pilih gambar spesimen untuk mulai menempatkannya.';
  } catch (error) {
    if (version !== renderVersion || error.name === 'RenderingCancelledException') return;
    pageArea.hidden = true;
    previewStatus.textContent = 'Halaman PDF tidak dapat ditampilkan. Pilih kembali dokumen yang valid.';
  } finally {
    if (version === renderVersion) {
      rendering = false;
      pageArea.style.pointerEvents = '';
      updateButtons();
    }
  }
}

fields.pdf.addEventListener('change', async () => {
  const version = ++loadVersion;
  ++renderVersion;
  renderTask?.cancel();
  const oldLoadingTask = loadingTask;
  loadingTask = null;
  pdf = null;
  pageArea.hidden = true;
  scroll.hidden = true;
  rendering = false;
  fields.number.value = 1;
  document.getElementById('specimen-page-count').textContent = '/ —';
  updateButtons();
  await oldLoadingTask?.destroy();
  if (version !== loadVersion) return;
  const file = fields.pdf.files[0];
  if (!file) {
    previewStatus.textContent = 'Pilih dokumen PDF untuk melihat halaman di sini.';
    return;
  }
  if (file.size > 10 * 1024 * 1024) {
    previewStatus.textContent = 'Ukuran PDF maksimal 10 MB.';
    return;
  }
  previewStatus.textContent = 'Membaca PDF…';
  try {
    pdfLibrary ||= await import('./vendor/pdfjs/pdf.mjs');
    pdfLibrary.GlobalWorkerOptions.workerSrc = new URL('./vendor/pdfjs/pdf.worker.mjs', import.meta.url).href;
    const data = new Uint8Array(await file.arrayBuffer());
    if (version !== loadVersion) return;
    if (new TextDecoder().decode(data.slice(0, 5)) !== '%PDF-') throw new Error('Gunakan dokumen berformat PDF.');
    const vendor = new URL('./vendor/pdfjs/', import.meta.url).href;
    loadingTask = pdfLibrary.getDocument({data, cMapUrl: vendor + 'cmaps/', cMapPacked: true,
      standardFontDataUrl: vendor + 'standard_fonts/', wasmUrl: vendor + 'wasm/',
      isEvalSupported: false});
    const loadedPdf = await loadingTask.promise;
    if (version !== loadVersion) return;
    if (loadedPdf.numPages > 200) throw new Error('PDF maksimal 200 halaman.');
    pdf = loadedPdf;
    fields.number.max = pdf.numPages;
    document.getElementById('specimen-page-count').textContent = `/ ${pdf.numPages}`;
    await renderPage();
  } catch (error) {
    if (version !== loadVersion) return;
    previewStatus.textContent = error.name === 'PasswordException' ? 'Gunakan PDF tanpa kata sandi.'
      : (error.message?.startsWith('PDF maksimal') || error.message?.startsWith('Gunakan dokumen'))
        ? error.message : 'PDF tidak dapat dibuka. Pilih file PDF yang valid.';
    updateButtons();
  }
});

fields.image.addEventListener('change', async () => {
  clearSavedLogo();
  const version = clearSpecimenImage();
  const file = fields.image.files[0];
  if (!file) return;
  if (file.size > 2 * 1024 * 1024 || !/\.(png|jpe?g)$/i.test(file.name)) {
    status.textContent = 'Pilih gambar PNG/JPG maksimal 2 MB.';
    return;
  }
  try {
    const data = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = reject;
      reader.readAsDataURL(file);
    });
    await showSpecimenImage(data, version);
  } catch {
    if (version === imageVersion) status.textContent = 'Gambar tidak dapat dibuka atau melebihi 16 juta piksel. Pilih PNG/JPG lain.';
  }
});

async function logoRequest(url, options = {}) {
  const response = await window.SIGTransfers.fetch(url, options);
  if (response.redirected) throw new Error('Sesi berakhir. Muat ulang halaman dan masuk kembali.');
  if (!response.ok) {
    const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
    throw new Error(doc.querySelector('main p, p')?.textContent || `Koleksi ${savedLabel} tidak dapat diperbarui. Coba lagi.`);
  }
  return response.json();
}

function renderLogoCards() {
  if (!logoList) return;
  logoList.replaceChildren();
  document.getElementById('logo-library-empty').hidden = logos.length > 0;
  for (const logo of logos) {
    const selected = logoId.value === String(logo.id);
    const card = document.createElement('article');
    card.className = `logo-card${selected ? ' is-selected' : ''}`;
    card.dataset.logoId = logo.id;
    const thumb = document.createElement('img');
    thumb.src = logo.url;
    thumb.alt = logo.name;
    thumb.loading = 'lazy';
    const name = document.createElement('strong');
    name.textContent = logo.name;
    const actions = document.createElement('div');
    actions.className = 'logo-card-actions';
    const use = document.createElement('button');
    use.type = 'button';
    use.className = 'outline';
    use.dataset.logoUse = logo.id;
    use.textContent = selected ? 'Dipakai' : 'Gunakan';
    use.setAttribute('aria-pressed', String(selected));
    use.addEventListener('click', () => selectSavedLogo(logo));
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'outline logo-delete';
    remove.dataset.logoDelete = logo.id;
    remove.textContent = 'Hapus';
    remove.addEventListener('click', () => deleteSavedLogo(logo, remove));
    actions.append(use, remove);
    card.append(thumb, name, actions);
    logoList.append(card);
  }
}

async function loadLogoLibrary() {
  const version = ++logoListVersion;
  try {
    const result = await logoRequest(logoLibrary.dataset.url);
    if (version !== logoListVersion) return;
    logos = result[logoLibrary.dataset.itemsKey];
    if ((logoId.value && !logos.some(logo => String(logo.id) === logoId.value)) ||
        (pendingLogoId && !logos.some(logo => logo.id === pendingLogoId))) {
      clearSavedLogo();
      clearSpecimenImage();
    }
    renderLogoCards();
  } catch (error) {
    if (version === logoListVersion) logoStatus.textContent = error.message;
  }
}

async function selectSavedLogo(logo) {
  clearSavedLogo();
  fields.image.value = '';
  const version = clearSpecimenImage();
  pendingLogoId = logo.id;
  logoStatus.textContent = 'Memuat logo…';
  try {
    await showSpecimenImage(logo.url, version);
    if (version !== imageVersion) return;
    logoId.value = logo.id;
    pendingLogoId = null;
    fields.image.required = false;
    document.getElementById('logo-name').value = '';
    document.getElementById('logo-selected').textContent = `${savedLabel[0].toUpperCase()}${savedLabel.slice(1)} dipakai: ${logo.name}`;
    logoStatus.textContent = `${savedLabel[0].toUpperCase()}${savedLabel.slice(1)} siap digunakan. Unggah PDF lalu geser gambar ke tempat yang diinginkan.`;
    renderLogoCards();
    updateButtons();
  } catch {
    if (version !== imageVersion) return;
    clearSavedLogo();
    clearSpecimenImage();
    logoStatus.textContent = `${savedLabel[0].toUpperCase()}${savedLabel.slice(1)} tidak dapat dimuat. Muat ulang halaman dan pilih kembali.`;
  }
}

async function deleteSavedLogo(logo, button) {
  if (!window.confirm(`Hapus ${savedLabel} "${logo.name}" dari koleksi?`)) return;
  button.disabled = true;
  const data = new FormData();
  data.set('csrf', form.elements.namedItem('csrf').value);
  try {
    await logoRequest(`${logoLibrary.dataset.url}/${logo.id}/delete`, {method: 'POST', body: data});
    if (logoId.value === String(logo.id) || pendingLogoId === logo.id) {
      clearSavedLogo();
      clearSpecimenImage();
    }
    logoStatus.textContent = `${savedLabel[0].toUpperCase()}${savedLabel.slice(1)} ${logo.name} dihapus dari koleksi.`;
    await loadLogoLibrary();
  } catch (error) {
    logoStatus.textContent = error.message;
    button.disabled = false;
  }
}

logoSave?.addEventListener('click', async () => {
  const file = fields.image.files[0];
  if (!file || !imageRatio || logoSaving) return;
  const name = document.getElementById('logo-name');
  if (!name.reportValidity()) return;
  const version = imageVersion;
  const data = new FormData();
  data.set('csrf', form.elements.namedItem('csrf').value);
  data.set('image', file);
  data.set('name', name.value);
  logoSaving = true;
  updateButtons();
  logoStatus.textContent = 'Menyimpan logo…';
  try {
    const result = await logoRequest(logoLibrary.dataset.url, {method: 'POST', body: data});
    await loadLogoLibrary();
    if (version === imageVersion) {
      await selectSavedLogo(result[logoLibrary.dataset.itemKey]);
      const label = `${savedLabel[0].toUpperCase()}${savedLabel.slice(1)}`;
      logoStatus.textContent = result.created ? `${label} tersimpan dan siap digunakan kembali.` : `${label} ini sudah ada dalam koleksi dan siap digunakan.`;
    }
  } catch (error) {
    logoStatus.textContent = error.message;
  } finally {
    logoSaving = false;
    updateButtons();
  }
});
if (logoLibrary) {
  logoStatus.textContent = 'Memuat koleksi logo…';
  loadLogoLibrary().then(() => {
    if (logoStatus.textContent === 'Memuat koleksi logo…') logoStatus.textContent = '';
  });
}

fields.number.addEventListener('change', renderPage);
prev.addEventListener('click', () => { fields.number.value = Number(fields.number.value) - 1; renderPage(); });
next.addEventListener('click', () => { fields.number.value = Number(fields.number.value) + 1; renderPage(); });
zoom.addEventListener('change', renderPage);
for (const name of ['x', 'y', 'width']) fields[name].addEventListener('change', () => place());

overlay.addEventListener('pointerdown', event => {
  if (drag || !event.isPrimary || event.button !== 0 || rendering) return;
  event.preventDefault();
  overlay.focus({preventScroll: true});
  const rect = pageArea.getBoundingClientRect();
  drag = {id: event.pointerId, resizing: event.target === resize, startX: event.clientX, startY: event.clientY,
    x: Number(fields.x.value), y: Number(fields.y.value), width: Number(fields.width.value), rect};
  overlay.setPointerCapture(event.pointerId);
  overlay.classList.add('is-dragging');
});
overlay.addEventListener('pointermove', event => {
  if (!drag || drag.id !== event.pointerId) return;
  const dx = (event.clientX - drag.startX) / drag.rect.width * 100;
  const dy = (event.clientY - drag.startY) / drag.rect.height * 100;
  if (drag.resizing) {
    const maxWidth = Math.min(100 - drag.x, (100 - drag.y) * pageHeight / pageWidth / imageRatio);
    place(drag.x, drag.y, Math.min(maxWidth, drag.width + dx));
  } else place(drag.x + dx, drag.y + dy, drag.width);
});
function stopDrag(event) {
  if (!drag || drag.id !== event.pointerId) return;
  drag = null;
  overlay.classList.remove('is-dragging');
}
overlay.addEventListener('pointerup', stopDrag);
overlay.addEventListener('pointercancel', stopDrag);
overlay.addEventListener('lostpointercapture', stopDrag);
overlay.addEventListener('keydown', event => {
  const step = event.shiftKey ? 1 : .1;
  if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) return;
  event.preventDefault();
  if (event.target === resize) {
    const delta = ['ArrowRight', 'ArrowDown'].includes(event.key) ? step : -step;
    place(undefined, undefined, Number(fields.width.value) + delta);
  } else {
    place(Number(fields.x.value) + (event.key === 'ArrowLeft' ? -step : event.key === 'ArrowRight' ? step : 0),
      Number(fields.y.value) + (event.key === 'ArrowUp' ? -step : event.key === 'ArrowDown' ? step : 0));
  }
});
pageArea.addEventListener('click', event => {
  if (event.target !== canvas || !imageRatio || rendering) return;
  const rect = pageArea.getBoundingClientRect();
  const width = Number(fields.width.value);
  place((event.clientX - rect.left) / rect.width * 100 - width / 2,
    (event.clientY - rect.top) / rect.height * 100 - width * pageWidth * imageRatio / pageHeight / 2);
  overlay.focus({preventScroll: true});
});
let resizeTimer, lastContainerWidth = 0;
new ResizeObserver(entries => {
  const width = entries[0].contentRect.width;
  if (Math.abs(width - lastContainerWidth) < 1) return;
  lastContainerWidth = width;
  clearTimeout(resizeTimer);
  if (pdf) resizeTimer = setTimeout(renderPage, 150);
}).observe(document.querySelector('.specimen-preview'));

form.addEventListener('submit', async event => {
  event.preventDefault();
  if (saving || rendering || !pdf || !imageRatio) return;
  place();
  const data = new FormData(form);
  saving = true;
  updateButtons();
  status.textContent = 'Memproses PDF…';
  try {
    const response = await window.SIGTransfers.fetch(form.action, {method: 'POST', body: data});
    if (!response.ok || !response.headers.get('content-type')?.includes('application/pdf')) {
      const text = await response.text();
      const doc = new DOMParser().parseFromString(text, 'text/html');
      throw new Error(doc.querySelector('main p, p')?.textContent || 'Gagal memproses PDF. Periksa file dan posisi atau masuk kembali.');
    }
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = url;
    link.download = 'dokumen-spesimen.pdf';
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    status.textContent = 'PDF berhasil dibuat dan diunduh sesuai posisi spesimen.';
  } catch (error) {
    status.textContent = error.message || 'Koneksi gagal. Silakan coba lagi.';
  } finally {
    saving = false;
    updateButtons();
  }
});
