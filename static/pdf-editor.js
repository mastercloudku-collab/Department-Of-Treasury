const root = document.getElementById('pdf-editor');
const catalog = document.getElementById('pdf-tool-catalog');
const panel = document.getElementById('pdf-tool-panel');
const form = document.getElementById('pdf-tool-form');
const inputs = document.getElementById('pdf-tool-inputs');
const title = document.getElementById('pdf-tool-title');
const description = document.getElementById('pdf-tool-description');
const status = document.getElementById('pdf-tool-status');
const result = document.getElementById('pdf-tool-result');
const screeningResult = document.getElementById('pdf-tool-screening-results');
const preview = document.getElementById('pdf-editor-preview');
const previewCanvas = document.getElementById('pdf-preview-canvas');
const previewPage = document.getElementById('pdf-preview-page');
const pdfTextLayer = document.getElementById('pdf-text-layer');
const pdfTextChoice = document.getElementById('pdf-text-edit-choice');
const pdfTextEditDialog = document.querySelector('[data-pdf-text-edit-dialog]');
const pdfTextReplacement = document.getElementById('pdf-text-replacement');
const screeningPages = document.getElementById('pdf-screening-pages');
const previewStatus = document.getElementById('pdf-preview-status');
const previewNumber = document.getElementById('pdf-preview-number');
const previewCount = document.getElementById('pdf-preview-count');
const formFieldsPanel = document.getElementById('pdf-form-fields');
const screeningRules = document.getElementById('screening-rules');
const screeningRows = document.getElementById('screening-rule-rows');
const screeningRulesToggle = document.getElementById('screening-rules-toggle');
const screeningRulesContent = document.getElementById('screening-rules-content');
const mergePanel = document.getElementById('pdf-merge-files');
const mergeGrid = document.getElementById('pdf-merge-file-grid');
const mergeCount = document.querySelector('[data-merge-selection-count]');
const mergeNote = document.querySelector('[data-merge-note]');
const mergeRanksPanel = document.querySelector('[data-merge-type-ranks]');
const mergeSortStatus = document.querySelector('[data-merge-sort-status]');
const mergeAutoSort = document.querySelector('[data-merge-auto-sort]');
const mergeSaveSettings = document.querySelector('[data-merge-save-settings]');
const mergeResetSettings = document.querySelector('[data-merge-reset-settings]');
const mergeProfileSelect = document.querySelector('[data-merge-profile-select]');
const mergeProfileName = document.querySelector('[data-merge-profile-name]');
const pdfMenuToggles = document.querySelector('[data-pdf-menu-toggles]');
const pdfMenuReset = document.querySelector('[data-pdf-menu-reset]');
const PDF_MENU_VISIBILITY_KEY = 'sig-pdf-menu-visibility-v1';
const hiddenPdfMenuItems = (() => {
  try {
    const saved = JSON.parse(localStorage.getItem(PDF_MENU_VISIBILITY_KEY) || '[]');
    return new Set(Array.isArray(saved) ? saved.filter(value => typeof value === 'string') : []);
  } catch {
    return new Set();
  }
})();
const specs = {
  merge: {title: 'Gabungkan PDF', description: 'Pilih 2 sampai 10 file PDF. Halaman digabung sesuai urutan file yang dipilih.'},
  split: {title: 'Pisahkan PDF', description: 'Tulis kelompok halaman untuk setiap file hasil, pisahkan kelompok dengan titik koma. Contoh: 1-2;3-5.'},
  delete_pages: {title: 'Hapus halaman', description: 'Pilih halaman yang akan dihapus. Contoh: 2,4-6. Minimal satu halaman harus tersisa.', fields: [{name: 'pages', label: 'Halaman yang dihapus', placeholder: 'Contoh: 2,4-6', required: true}]},
  extract_pages: {title: 'Ekstrak halaman', description: 'Pilih halaman yang ingin disimpan ke PDF baru.', fields: [{name: 'pages', label: 'Halaman yang diekstrak', placeholder: 'Contoh: 1-3,5', required: true}]},
  organize: {title: 'Atur urutan halaman', description: 'Tulis semua nomor halaman dalam urutan baru. Contoh untuk PDF 3 halaman: 3,1,2.', fields: [{name: 'pages', label: 'Urutan halaman', placeholder: 'Contoh: 3,1,2', required: true}]},
  image_to_pdf: {title: 'Gambar ke PDF', description: 'Jadikan setiap gambar JPG/PNG sebagai satu halaman PDF. Orientasi halaman mengikuti gambar.', images: true},
  compress: {title: 'Kompres PDF', description: 'Kompres konten halaman dan objek yang berulang. Pengurangan ukuran bergantung pada isi PDF.'},
  repair: {title: 'Perbaiki PDF', description: 'Baca ulang dan tulis kembali PDF yang dapat dibuka. File yang rusak berat mungkin tetap tidak bisa diperbaiki.'},
  pdf_to_jpg: {title: 'PDF ke JPG', description: 'Render halaman pilihan menjadi gambar JPG di browser. Pilih halaman pada pratinjau.'},
  rotate: {title: 'Putar PDF', description: 'Pilih halaman tertentu atau kosongkan daftar untuk memutar semua halaman.', fields: [
    {name: 'pages', label: 'Halaman (opsional)', placeholder: 'Kosong = semua halaman'},
    {name: 'degrees', label: 'Arah rotasi', type: 'select', options: [['90', '90° searah jarum jam'], ['180', '180°'], ['270', '270° searah jarum jam']]}
  ]},
  page_numbers: {title: 'Tambah nomor halaman', description: 'Nomor dicetak di tengah bawah pada setiap halaman.', fields: [{name: 'start', label: 'Nomor awal', type: 'number', value: '1', min: '1', max: '999999', required: true}]},
  watermark: {title: 'Tambah tanda air', description: 'Tambahkan teks transparan di tengah setiap halaman.', fields: [
    {name: 'text', label: 'Teks tanda air', placeholder: 'Contoh: RAHASIA', required: true, full: true},
    {name: 'opacity', label: 'Transparansi (0,05–0,8)', type: 'number', value: '0.2', min: '0.05', max: '0.8', step: '0.05'},
    {name: 'angle', label: 'Sudut (-180–180°)', type: 'number', value: '45', min: '-180', max: '180', step: '1'}
  ]},
  crop: {title: 'Potong PDF', description: 'Isi margin dalam milimeter untuk halaman tertentu atau semua halaman.', fields: [
    {name: 'pages', label: 'Halaman (opsional)', placeholder: 'Kosong = semua halaman'},
    {name: 'left', label: 'Margin kiri (mm)', type: 'number', value: '0', min: '0', max: '500'},
    {name: 'top', label: 'Margin atas (mm)', type: 'number', value: '0', min: '0', max: '500'},
    {name: 'right', label: 'Margin kanan (mm)', type: 'number', value: '0', min: '0', max: '500'},
    {name: 'bottom', label: 'Margin bawah (mm)', type: 'number', value: '0', min: '0', max: '500'}
  ]},
  add_text: {title: 'Tambah teks PDF', description: 'Letakkan teks baru pada satu halaman. Posisi diukur dari kiri dan atas halaman dalam persen.', fields: [
    {name: 'text', label: 'Teks', type: 'textarea', placeholder: 'Teks yang ditambahkan', required: true, full: true},
    {name: 'page', label: 'Halaman', type: 'number', value: '1', min: '1', required: true},
    {name: 'x', label: 'Posisi dari kiri (%)', type: 'number', value: '10', min: '0', max: '100', step: '0.1'},
    {name: 'y', label: 'Posisi dari atas (%)', type: 'number', value: '10', min: '0', max: '100', step: '0.1'},
    {name: 'size', label: 'Ukuran teks (pt)', type: 'number', value: '12', min: '6', max: '72'}
  ]},
  fill_form: {title: 'Isi formulir PDF', description: 'Pilih PDF interaktif. Field yang tersedia akan ditampilkan setelah file dipilih.'},
  unlock: {title: 'Buka PDF terkunci', description: 'Masukkan kata sandi untuk membuat salinan PDF tanpa kata sandi.', fields: [{name: 'password', label: 'Kata sandi PDF', type: 'password', required: true}]},
  protect: {title: 'Proteksi PDF', description: 'Buat PDF dengan enkripsi AES-256. Simpan kata sandi di tempat aman.', fields: [
    {name: 'user_password', label: 'Kata sandi untuk membuka PDF', type: 'password', required: true},
    {name: 'owner_password', label: 'Kata sandi pemilik', type: 'password', required: true}
  ]},
  compare: {title: 'Bandingkan PDF', description: 'Bandingkan teks yang dapat dibaca dari dua file. Hasil berupa ringkasan perbedaan teks.'},
  document_screening: {title: 'Screening Dokumen', description: 'Sumber dicari dari jenis unggahan, nama file, dan isi PDF sebelum nilai dibandingkan.'},
  edit_text: {title: 'Edit Text PDF', description: 'Arahkan kursor ke teks pada pratinjau, lalu pilih Edit atau Hapus. Perubahan hanya berlaku di lokasi yang dipilih.'},
  screening_rules: {title: 'Acuan Data Screening', description: 'Kelola daftar data dan label yang akan dicocokkan saat screening.'},
  pdf_to_markdown: {title: 'PDF ke Markdown', description: 'Ambil teks PDF dan simpan ke berkas Markdown. PDF hasil pindai tanpa teks tidak akan terbaca.'}
};

function renderScreeningResults(payload) {
  screeningResult.replaceChildren();
  const labels = {match: 'COCOK', mismatch: 'TIDAK COCOK', missing: 'DATA TIDAK DITEMUKAN'};
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const date = new Date();
  const time = `${String(date.getDate()).padStart(2, '0')}-${months[date.getMonth()]}-${String(date.getFullYear()).slice(-2)}`;
  const heading = document.createElement('h3');
  heading.className = 'screening-results-heading';
  heading.textContent = 'Hasil Screening Dokumen';
  const wrap = document.createElement('div');
  wrap.className = 'screening-results-wrap';
  const table = document.createElement('table');
  table.className = 'screening-results-table';
  table.innerHTML = '<thead><tr><th>No</th><th>Waktu<br>Screening</th><th>Status</th><th>Sumber<br>File</th><th>Text<br>Permintaan</th><th>Text yang<br>didapat</th><th>Tingkat<br>Kecocokan (%)</th></tr></thead>';
  const body = document.createElement('tbody');
  for (const item of payload.results || []) {
    const state = labels[item.status] ? item.status : 'missing';
    const row = document.createElement('tr');
    row.dataset.status = state;
    const number = document.createElement('td');
    number.textContent = item.number;
    const screenedAt = document.createElement('td');
    screenedAt.textContent = time;
    const statusCell = document.createElement('td');
    statusCell.className = 'screening-results-status';
    const icon = document.createElement('span');
    icon.className = 'screening-result-icon';
    icon.setAttribute('aria-hidden', 'true');
    if (state === 'match') icon.innerHTML = '<svg viewBox="0 0 24 24"><path d="m5 12 4.5 4.5L19 7"/></svg>';
    else if (state === 'mismatch') icon.innerHTML = '<svg viewBox="0 0 24 24"><path d="m6 6 12 12M18 6 6 18"/></svg>';
    else icon.textContent = '!';
    const stateLabel = document.createElement('span');
    stateLabel.className = 'screening-result-state';
    stateLabel.textContent = labels[state];
    statusCell.append(icon, stateLabel);
    const source = document.createElement('td');
    source.className = 'screening-results-text screening-results-source';
    const requested = document.createElement('td');
    requested.className = 'screening-results-text';
    const found = document.createElement('td');
    found.className = 'screening-results-text screening-results-found';
    for (const [cell, values] of [
      [source, [item.left_source, item.right_source]],
      [requested, [item.left_label, item.right_label], false],
      [found, [item.left_value, item.right_value]],
    ]) {
      for (const [index, value] of values.entries()) {
        const line = document.createElement('div');
        line.textContent = value;
        cell.append(line);
      }
    }
    const score = document.createElement('td');
    score.className = 'screening-results-score';
    score.textContent = `${Number(item.match_percent || 0).toLocaleString('id-ID', {maximumFractionDigits: 2})}%`;
    row.append(number, screenedAt, statusCell, source, requested, found, score);
    body.append(row);
  }
  table.append(body);
  wrap.append(table);
  screeningResult.append(heading, wrap);
  screeningResult.hidden = false;
}

function pdfMenuItemKey(button, group) {
  const label = button.querySelector('.pdf-tool-label')?.childNodes[0]?.textContent.trim() || '';
  const slug = label.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  return `${group.dataset.menuGroup}:${button.dataset.tool || slug}`;
}

function applyPdfMenuVisibility() {
  catalog.querySelectorAll('.pdf-tool-group').forEach(group => {
    let visibleItems = 0;
    group.querySelectorAll('.pdf-tool').forEach(button => {
      button.hidden = hiddenPdfMenuItems.has(pdfMenuItemKey(button, group));
      if (!button.hidden) visibleItems += 1;
    });
    group.hidden = visibleItems === 0;
  });
}

function renderPdfMenuToggles() {
  pdfMenuToggles.replaceChildren();
  catalog.querySelectorAll('.pdf-tool-group').forEach(group => {
    const fieldset = document.createElement('fieldset');
    fieldset.className = 'pdf-menu-toggle-group';
    const legend = document.createElement('legend');
    legend.textContent = group.querySelector('h2')?.textContent.trim() || 'Menu PDF';
    fieldset.append(legend);
    group.querySelectorAll('.pdf-tool').forEach(button => {
      const row = document.createElement('label');
      row.className = 'pdf-menu-toggle-row';
      const toggle = document.createElement('input');
      toggle.type = 'checkbox';
      toggle.className = 'pdf-menu-switch';
      const key = pdfMenuItemKey(button, group);
      toggle.checked = !hiddenPdfMenuItems.has(key);
      toggle.setAttribute('aria-label', `Tampilkan ${button.querySelector('.pdf-tool-label')?.childNodes[0]?.textContent.trim() || 'menu PDF'}`);
      const name = document.createElement('span');
      name.textContent = button.querySelector('.pdf-tool-label')?.childNodes[0]?.textContent.trim() || 'Menu PDF';
      toggle.addEventListener('change', () => {
        if (toggle.checked) hiddenPdfMenuItems.delete(key);
        else hiddenPdfMenuItems.add(key);
        applyPdfMenuVisibility();
        try {
          localStorage.setItem(PDF_MENU_VISIBILITY_KEY, JSON.stringify([...hiddenPdfMenuItems]));
          window.SIGActionNotice?.show(`${name.textContent} ${toggle.checked ? 'ditampilkan' : 'disembunyikan'}.`, 'success');
        } catch {
          window.SIGActionNotice?.show('Pilihan diterapkan, tetapi tidak dapat disimpan di browser ini.', 'error');
        }
      });
      row.append(name, toggle);
      fieldset.append(row);
    });
    pdfMenuToggles.append(fieldset);
  });
}

let selectedTool = null;
let editedPdfBlob = null;
let editedPdfFilename = 'pdf-edit-text.pdf';
const downloadEditedPdf = document.getElementById('pdf-edit-download');
downloadEditedPdf.addEventListener('click', () => {
  if (editedPdfBlob) downloadBlob(editedPdfBlob, editedPdfFilename);
});
let updateScreeningProgress = () => {};
let pdfLibrary = null;
let pdfTask = null;
let pdfDocument = null;
let renderTask = null;
let loadToken = 0;
let mergeFiles = [];
let updateMergeProgress = () => {};
let mergeRenderToken = 0;
let mergeDragIndex = null;
const MERGE_RANKS_KEY = 'sig-pdf-merge-type-ranks-v1';
const MERGE_KEYWORDS_KEY = 'sig-pdf-merge-type-keywords-v1';
const MERGE_PROFILES_KEY = 'sig-pdf-merge-profiles-v1';
const MERGE_DOCUMENT_TYPES = [
  {id: 'surat_pengantar', label: 'Surat Pengantar'},
  {id: 'invoice', label: 'Invoice'},
  {id: 'bastb', label: 'BASTB'},
  {id: 'rekap_spj', label: 'Rekap SPJ'},
  {id: 'bap', label: 'BAP'},
  {id: 'baop', label: 'BAOP'},
  {id: 'lampiran_bastb', label: 'Lampiran BASTB'},
  {id: 'faktur_pajak', label: 'Faktur Pajak'},
  {id: 'faktur_barang', label: 'Faktur Barang'},
  {id: 'rekap_faktur_barang', label: 'Rekap Faktur Barang'},
  {id: 'lampiran_faktur_barang', label: 'Lampiran Faktur Barang'},
  {id: 'purchase_order', label: 'Purchase Order'}
];
const mergeRanks = (() => {
  const defaults = Object.fromEntries(MERGE_DOCUMENT_TYPES.map((type, index) => [type.id, index + 1]));
  try {
    const saved = JSON.parse(localStorage.getItem(MERGE_RANKS_KEY) || 'null');
    if (!saved || typeof saved !== 'object') return defaults;
    MERGE_DOCUMENT_TYPES.forEach(type => {
      if (!Object.prototype.hasOwnProperty.call(saved, type.id)) return;
      const value = saved[type.id] === null || saved[type.id] === '' ? null : Number(saved[type.id]);
      defaults[type.id] = value === null || (Number.isInteger(value) && value >= 1 && value <= 99)
        ? value : defaults[type.id];
    });
    if (!Object.prototype.hasOwnProperty.call(saved, 'lampiran_faktur_barang')) {
      defaults.lampiran_faktur_barang = Number.isInteger(defaults.rekap_faktur_barang)
        ? Math.min(99, defaults.rekap_faktur_barang + 1) : null;
    }
    return defaults;
  } catch {
    return defaults;
  }
})();
const mergeKeywords = (() => {
  const defaults = Object.fromEntries(MERGE_DOCUMENT_TYPES.map(type => [
    type.id, type.id === 'lampiran_faktur_barang' ? 'LAMPIRAN FAKTUR BARANG' : ''
  ]));
  try {
    const saved = JSON.parse(localStorage.getItem(MERGE_KEYWORDS_KEY) || 'null');
    if (!saved || typeof saved !== 'object') return defaults;
    MERGE_DOCUMENT_TYPES.forEach(type => {
      if (typeof saved[type.id] === 'string') defaults[type.id] = saved[type.id].slice(0, 300);
    });
    return defaults;
  } catch {
    return defaults;
  }
})();
const mergeProfiles = new Map();
try {
  const saved = JSON.parse(localStorage.getItem(MERGE_PROFILES_KEY) || 'null');
  if (Array.isArray(saved?.profiles)) {
    saved.profiles.forEach(profile => {
      const name = typeof profile.name === 'string' ? profile.name.trim().slice(0, 60) : '';
      if (!name || !profile.ranks || !profile.keywords) return;
      const ranks = Object.fromEntries(MERGE_DOCUMENT_TYPES.map(type => {
        const value = profile.ranks[type.id];
        const rank = value === null || value === '' ? null : Number(value);
        return [type.id, rank === null || (Number.isInteger(rank) && rank >= 1 && rank <= 99)
          ? rank : mergeRanks[type.id]];
      }));
      const keywords = Object.fromEntries(MERGE_DOCUMENT_TYPES.map(type => [
        type.id, typeof profile.keywords[type.id] === 'string'
          ? profile.keywords[type.id].slice(0, 300) : mergeKeywords[type.id]
      ]));
      mergeProfiles.set(name, {ranks, keywords});
    });
  }
} catch {}
if (!mergeProfiles.size) {
  mergeProfiles.set('Pengaturan awal', {ranks: {...mergeRanks}, keywords: {...mergeKeywords}});
}
const savedMergeStore = (() => {
  try { return JSON.parse(localStorage.getItem(MERGE_PROFILES_KEY) || 'null'); } catch { return null; }
})();
let activeMergeProfileName = savedMergeStore && mergeProfiles.has(savedMergeStore.active)
  ? savedMergeStore.active : [...mergeProfiles.keys()][0];
Object.assign(mergeRanks, mergeProfiles.get(activeMergeProfileName).ranks);
Object.assign(mergeKeywords, mergeProfiles.get(activeMergeProfileName).keywords);

function normalizePdfText(text) {
  return text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toUpperCase().replace(/\s+/g, ' ');
}

function detectMergeDocumentType(rawText, fileName = '') {
  const text = normalizePdfText(`${fileName} ${rawText}`);
  const rules = [
    ['lampiran_bastb', /\bLAMPIRAN\b.{0,50}\b(?:BASTB|BERITA ACARA SERAH TERIMA)\b/],
    ['rekap_faktur_barang', /\bREKAP\w*\b.{0,50}\bFAKTUR\b.{0,25}\bBARANG\b/],
    ['lampiran_faktur_barang', /\bLAMPIRAN\b.{0,50}\bFAKTUR\b.{0,25}\bBARANG\b/],
    ['rekap_spj', /\bREKAP\w*\b.{0,40}\bSPJ\b|\bSPJ\b.{0,40}\bREKAP\w*\b/],
    ['faktur_pajak', /\bFAKTUR\s+PAJAK\b/],
    ['faktur_barang', /\bFAKTUR\s+BARANG\b/],
    ['surat_pengantar', /\bSURAT\s+PENGANTAR\b/],
    ['bastb', /\bBASTB\b|\bBERITA ACARA SERAH TERIMA(?: BARANG)?\b/],
    ['bap', /\bBAP\b|\bBERITA ACARA PEMERIKSAAN\b/],
    ['baop', /\bBAOP\b|\bBERITA ACARA OPNAME PEKERJAAN\b/],
    ['purchase_order', /\bPURCHASE\s+ORDER\b|\bPO\s*(?:NO|NUMBER|NOMOR|#|:)/],
    ['invoice', /\bE[\s-]*INVOICE\b|\bINVOICE\b/]
  ];
  const matches = rules.map(([id, pattern], priority) => ({id, priority: priority + 1, index: text.search(pattern)}))
    .filter(match => match.index >= 0)
  MERGE_DOCUMENT_TYPES.forEach((type, priority) => {
    mergeKeywords[type.id].split(/[;,\n]+/).map(keyword => normalizePdfText(keyword.trim()))
      .filter(Boolean).forEach(keyword => {
        const index = text.indexOf(keyword);
        if (index >= 0) matches.push({id: type.id, priority: 0, index});
      });
  });
  matches.sort((left, right) => left.index - right.index || left.priority - right.priority);
  return matches[0]?.id || 'unknown';
}

function profileSnapshot() {
  return {ranks: {...mergeRanks}, keywords: {...mergeKeywords}};
}

function refreshMergeFileTypes() {
  mergeFiles.forEach(item => {
    if (item.typeManual) return;
    item.detectedType = detectMergeDocumentType(item.detectedText || '', item.file.name);
    item.documentType = item.detectedType;
  });
  mergeGrid.querySelectorAll('.pdf-merge-type-field select').forEach((select, index) => {
    select.value = mergeFiles[index]?.documentType || 'unknown';
  });
}

function persistMergeProfiles(profiles, active) {
  localStorage.setItem(MERGE_PROFILES_KEY, JSON.stringify({
    active,
    profiles: [...profiles].map(([name, settings]) => ({name, ...settings}))
  }));
}

function renderMergeProfiles() {
  mergeProfileSelect.replaceChildren(...[...mergeProfiles.keys()].map(name => new Option(name, name)));
  mergeProfileSelect.value = activeMergeProfileName;
  mergeProfileName.value = activeMergeProfileName;
}

function mergeProfileHasUnsavedChanges() {
  return mergeProfileName.value.trim() !== activeMergeProfileName ||
    JSON.stringify(profileSnapshot()) !== JSON.stringify(mergeProfiles.get(activeMergeProfileName));
}

function loadMergeProfile(name) {
  activeMergeProfileName = name;
  Object.assign(mergeRanks, mergeProfiles.get(name).ranks);
  Object.assign(mergeKeywords, mergeProfiles.get(name).keywords);
  refreshMergeFileTypes();
  mergeProfileName.value = name;
  renderMergeRankInputs();
  try {
    persistMergeProfiles(mergeProfiles, name);
    mergeSortStatus.textContent = `Profil "${name}" dimuat.`;
    window.SIGActionNotice?.show(mergeSortStatus.textContent, 'success');
  } catch {
    mergeSortStatus.textContent = `Profil "${name}" aktif, tetapi pilihan profil tidak dapat disimpan.`;
    window.SIGActionNotice?.show(mergeSortStatus.textContent, 'error');
  }
}

function saveMergeSettings(message = '') {
  const typedName = mergeProfileName.value.trim().replace(/\s+/g, ' ').slice(0, 60);
  if (!typedName) {
    mergeSortStatus.textContent = 'Isi nama profil sebelum menyimpan pengaturan.';
    window.SIGActionNotice?.show(mergeSortStatus.textContent, 'error');
    mergeProfileName.focus();
    return;
  }
  const name = [...mergeProfiles.keys()].find(existing => existing.toLowerCase() === typedName.toLowerCase()) || typedName;
  const profiles = new Map(mergeProfiles);
  profiles.set(name, profileSnapshot());
  try {
    persistMergeProfiles(profiles, name);
    mergeProfiles.clear();
    profiles.forEach((settings, profileName) => mergeProfiles.set(profileName, settings));
    activeMergeProfileName = name;
    renderMergeProfiles();
    mergeSortStatus.textContent = message || `Profil "${name}" berhasil disimpan.`;
    window.SIGActionNotice?.show(mergeSortStatus.textContent, 'success');
  } catch {
    mergeSortStatus.textContent = 'Pengaturan tidak dapat disimpan di browser ini.';
    window.SIGActionNotice?.show(mergeSortStatus.textContent, 'error');
  }
}

function resetMergeSettings() {
  mergeProfileName.value = activeMergeProfileName;
  MERGE_DOCUMENT_TYPES.forEach(type => {
    mergeRanks[type.id] = null;
    mergeKeywords[type.id] = type.id === 'lampiran_faktur_barang' ? 'LAMPIRAN FAKTUR BARANG' : '';
  });
  refreshMergeFileTypes();
  renderMergeRankInputs();
  saveMergeSettings(`Profil "${activeMergeProfileName}" direset dan disimpan.`);
}

function updateMergeSortReady() {
  mergeAutoSort.disabled = !mergeFiles.length || mergeFiles.some(item => !item.typeReadComplete);
  if (mergeFiles.length && !mergeAutoSort.disabled && mergeSortStatus.textContent.startsWith('Membaca jenis dokumen')) {
    mergeSortStatus.textContent = 'Pengenalan selesai. Periksa jenis pada setiap kartu; PDF scan yang tidak terbaca dapat dipilih manual.';
  }
}

function renderMergeRankInputs() {
  mergeRanksPanel.replaceChildren();
  MERGE_DOCUMENT_TYPES.forEach(type => {
    const label = document.createElement('label');
    label.className = 'pdf-merge-rank-field';
    const name = document.createElement('span');
    name.textContent = type.label;
    const input = document.createElement('input');
    input.type = 'number';
    input.min = '1';
    input.max = '99';
    input.step = '1';
    input.value = mergeRanks[type.id] == null ? '' : String(mergeRanks[type.id]);
    input.setAttribute('aria-label', `Nomor urut ${type.label}`);
    input.addEventListener('change', () => {
      if (input.value.trim() === '') {
        mergeRanks[type.id] = null;
        return;
      }
      const value = Number(input.value);
      if (!Number.isInteger(value) || value < 1 || value > 99) {
        input.value = mergeRanks[type.id] == null ? '' : String(mergeRanks[type.id]);
        return;
      }
      mergeRanks[type.id] = value;
    });
    const keywords = document.createElement('input');
    keywords.type = 'text';
    keywords.maxLength = 300;
    keywords.placeholder = 'Kata kunci nama file / isi PDF';
    keywords.value = mergeKeywords[type.id] || '';
    keywords.setAttribute('aria-label', `Kata kunci nama file atau isi PDF untuk ${type.label}`);
    keywords.addEventListener('input', () => { mergeKeywords[type.id] = keywords.value; });
    label.append(name, input, keywords);
    mergeRanksPanel.append(label);
  });
}

function formatFileSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

async function renderMergeThumbnail(item, canvas, metadata, typeSelect, token) {
  if (item.file.size > 10 * 1024 * 1024) {
    metadata.textContent = `${formatFileSize(item.file.size)} · Melebihi batas 10 MB`;
    item.typeReadComplete = true;
    updateMergeSortReady();
    return;
  }
  let task;
  try {
    pdfLibrary ||= await import('./vendor/pdfjs/pdf.mjs');
    pdfLibrary.GlobalWorkerOptions.workerSrc = new URL('./vendor/pdfjs/pdf.worker.mjs', import.meta.url).href;
    const vendor = new URL('./vendor/pdfjs/', import.meta.url).href;
    task = pdfLibrary.getDocument({data: new Uint8Array(await item.file.arrayBuffer()),
      cMapUrl: vendor + 'cmaps/', cMapPacked: true, standardFontDataUrl: vendor + 'standard_fonts/',
      wasmUrl: vendor + 'wasm/', isEvalSupported: false});
    const document = await task.promise;
    if (token !== mergeRenderToken) { await document.destroy(); return; }
    if (document.numPages > 200) throw new Error('Maksimal 200 halaman per PDF.');
    item.pageCount = document.numPages;
    const page = await document.getPage(1);
    try {
      const text = await page.getTextContent();
      item.detectedText = text.items.map(part => part.str || '').join(' ');
      item.detectedType = detectMergeDocumentType(item.detectedText, item.file.name);
      if (!item.typeManual) item.documentType = item.detectedType;
      typeSelect.value = item.documentType;
    } catch { /* Image-only PDFs can still be ordered manually. */ }
    item.typeReadComplete = true;
    updateMergeSortReady();
    const base = page.getViewport({scale: 1});
    const scale = Math.min(0.48, 135 / base.width, 165 / base.height);
    const viewport = page.getViewport({scale});
    canvas.width = Math.ceil(viewport.width * Math.min(window.devicePixelRatio || 1, 2));
    canvas.height = Math.ceil(viewport.height * Math.min(window.devicePixelRatio || 1, 2));
    canvas.style.width = `${viewport.width}px`;
    canvas.style.height = `${viewport.height}px`;
    await page.render({canvasContext: canvas.getContext('2d'),
      viewport: page.getViewport({scale: scale * Math.min(window.devicePixelRatio || 1, 2)})}).promise;
    if (token === mergeRenderToken) metadata.textContent = `${formatFileSize(item.file.size)} · ${document.numPages} halaman`;
    await document.destroy();
  } catch (error) {
    item.typeReadComplete = true;
    updateMergeSortReady();
    if (token === mergeRenderToken) metadata.textContent = `${formatFileSize(item.file.size)} · ${error.name === 'PasswordException' ? 'PDF terkunci' : error.message || 'Pratinjau tidak tersedia'}`;
    await task?.destroy();
  }
}

function updateMergeSelection() {
  const selected = mergeFiles.filter(item => item.checked).length;
  mergeCount.textContent = `${selected} PDF dipilih`;
  updateMergeProgress('ready');
  const total = mergeFiles.filter(item => item.checked).reduce((sum, item) => sum + item.file.size, 0);
  mergeNote.textContent = total > 12 * 1024 * 1024
    ? 'Total ukuran PDF yang dicentang melebihi batas 12 MB.'
    : selected < 2 ? 'Centang minimal 2 PDF untuk digabung.' : '';
}

function sortMergeFilesByDocumentType() {
  const checkedPositions = [];
  const checkedFiles = [];
  mergeFiles.forEach((item, index) => {
    if (item.checked) {
      checkedPositions.push(index);
      checkedFiles.push(item);
    }
  });
  if (!checkedFiles.length) {
    mergeSortStatus.textContent = 'Centang PDF yang ingin diurutkan.';
    window.SIGActionNotice?.show(mergeSortStatus.textContent, 'error');
    return;
  }
  const rank = item => item.documentType === 'unknown'
    ? Number.POSITIVE_INFINITY
    : Number.isInteger(mergeRanks[item.documentType])
      ? mergeRanks[item.documentType] : Number.POSITIVE_INFINITY;
  checkedFiles.sort((left, right) => rank(left) - rank(right));
  checkedPositions.forEach((position, index) => { mergeFiles[position] = checkedFiles[index]; });
  const unknownCount = checkedFiles.filter(item => item.documentType === 'unknown').length;
  mergeSortStatus.textContent = unknownCount
    ? `Urutan diterapkan. ${unknownCount} PDF belum dikenali dan ditempatkan setelah jenis yang dikenali; pilih jenisnya bila perlu.`
    : 'Urutan otomatis berhasil diterapkan.';
  window.SIGActionNotice?.show(mergeSortStatus.textContent, 'success');
  renderMergeFiles();
}

function renderMergeFiles() {
  const token = ++mergeRenderToken;
  mergeGrid.replaceChildren();
  mergeFiles.forEach((item, index) => {
    const card = document.createElement('article');
    card.className = 'pdf-merge-card';
    card.setAttribute('role', 'listitem');
    card.draggable = true;
    card.addEventListener('dragstart', event => {
      mergeDragIndex = index;
      event.dataTransfer.effectAllowed = 'move';
      event.dataTransfer.setData('text/plain', String(index));
      card.classList.add('is-dragging');
    });
    card.addEventListener('dragover', event => {
      event.preventDefault();
      event.dataTransfer.dropEffect = 'move';
      card.classList.add('is-drop-target');
    });
    card.addEventListener('dragleave', event => {
      if (!card.contains(event.relatedTarget)) card.classList.remove('is-drop-target');
    });
    card.addEventListener('drop', event => {
      event.preventDefault();
      const dragData = event.dataTransfer.getData('text/plain');
      const from = dragData ? Number(dragData) : mergeDragIndex;
      if (!Number.isInteger(from) || from < 0 || from >= mergeFiles.length || from === index) return;
      const [moved] = mergeFiles.splice(from, 1);
      mergeFiles.splice(index, 0, moved);
      renderMergeFiles();
      window.SIGActionNotice?.show('Urutan file diperbarui.', 'success');
    });
    card.addEventListener('dragend', () => {
      mergeDragIndex = null;
      mergeGrid.querySelectorAll('.is-dragging, .is-drop-target').forEach(item => item.classList.remove('is-dragging', 'is-drop-target'));
    });
    const thumbnail = document.createElement('div');
    thumbnail.className = 'pdf-merge-thumbnail';
    const canvas = document.createElement('canvas');
    thumbnail.append(canvas);
    const filename = document.createElement('span');
    filename.className = 'pdf-merge-filename';
    filename.textContent = item.file.name;
    filename.title = item.file.name;
    const metadata = document.createElement('small');
    metadata.className = 'pdf-merge-metadata';
    metadata.textContent = `${formatFileSize(item.file.size)} · Membaca PDF…`;
    const typeLabel = document.createElement('label');
    typeLabel.className = 'pdf-merge-type-field';
    const typeCaption = document.createElement('span');
    typeCaption.textContent = 'Jenis dokumen';
    const typeSelect = document.createElement('select');
    typeSelect.setAttribute('aria-label', `Jenis dokumen ${item.file.name}`);
    typeSelect.add(new Option('Belum dikenali', 'unknown'));
    MERGE_DOCUMENT_TYPES.forEach(type => typeSelect.add(new Option(type.label, type.id)));
    typeSelect.value = item.documentType || 'unknown';
    typeSelect.addEventListener('change', () => {
      item.documentType = typeSelect.value;
      item.typeManual = item.documentType !== item.detectedType;
      const selectedType = MERGE_DOCUMENT_TYPES.find(type => type.id === item.documentType)?.label || 'Belum dikenali';
      window.SIGActionNotice?.show(`Jenis ${item.file.name} diubah menjadi ${selectedType}.`, 'success');
    });
    typeLabel.append(typeCaption, typeSelect);
    const checkboxLabel = document.createElement('label');
    checkboxLabel.className = 'pdf-merge-check';
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    checkbox.checked = item.checked;
    checkbox.setAttribute('aria-label', `Gabungkan ${item.file.name}`);
    checkbox.addEventListener('change', () => { item.checked = checkbox.checked; updateMergeSelection(); });
    checkboxLabel.append(checkbox, document.createTextNode(' Gabungkan'));
    const controls = document.createElement('div');
    controls.className = 'pdf-merge-card-actions';
    const moveButton = (label, delta, disabled) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'outline';
      button.textContent = label;
      button.disabled = disabled;
      button.setAttribute('aria-label', `${label === '↑' ? 'Naikkan' : 'Turunkan'} ${item.file.name}`);
      button.addEventListener('click', () => {
        const target = index + delta;
        [mergeFiles[index], mergeFiles[target]] = [mergeFiles[target], mergeFiles[index]];
        renderMergeFiles();
        window.SIGActionNotice?.show('Urutan file diperbarui.', 'success');
      });
      return button;
    };
    controls.append(moveButton('↑', -1, index === 0), moveButton('↓', 1, index === mergeFiles.length - 1));
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'outline';
    remove.textContent = 'Hapus';
    remove.setAttribute('aria-label', `Hapus ${item.file.name}`);
    remove.addEventListener('click', () => { mergeFiles.splice(index, 1); renderMergeFiles(); });
    controls.append(remove);
    card.append(checkboxLabel, thumbnail, filename, metadata, typeLabel, controls);
    mergeGrid.append(card);
    renderMergeThumbnail(item, canvas, metadata, typeSelect, token);
  });
  updateMergeSortReady();
  updateMergeSelection();
}

function makeField(field) {
  const label = document.createElement('label');
  label.className = `field${field.full ? ' full' : ''}`;
  const caption = document.createElement('span');
  caption.textContent = field.label;
  label.append(caption);
  let control;
  if (field.type === 'textarea') {
    control = document.createElement('textarea');
    control.placeholder = field.placeholder || '';
  } else if (field.type === 'select') {
    control = document.createElement('select');
    for (const [value, text] of field.options || []) control.add(new Option(text, value));
  } else {
    control = document.createElement('input');
    control.type = field.type || 'text';
    if (field.placeholder) control.placeholder = field.placeholder;
    if (field.value !== undefined) control.value = field.value;
    for (const name of ['min', 'max', 'step']) if (field[name] !== undefined) control[name] = field[name];
  }
  control.name = field.name;
  control.required = Boolean(field.required);
  label.append(control);
  return label;
}

function makeFileField({name, label, accept, multiple = false, required = true}) {
  const field = document.createElement('label');
  field.className = 'field full';
  field.append(document.createTextNode(label));
  const input = document.createElement('input');
  input.type = 'file';
  input.name = name;
  input.accept = accept;
  input.multiple = multiple;
  input.required = required;
  field.append(input);
  return field;
}

function resetPreview() {
  ++loadToken;
  renderTask?.cancel();
  pdfTask?.destroy();
  pdfTask = null;
  pdfDocument = null;
  preview.hidden = true;
  previewCanvas.width = 0;
  previewCanvas.height = 0;
  previewCount.textContent = '';
  previewStatus.textContent = '';
  screeningPages.replaceChildren(); screeningPages.hidden = true; previewCanvas.hidden = false;
}

const SCREENING_KEY = 'sig-document-screening-rules-v1';
const LEGACY_SCREENING_RULES = [
  ['Faktur Pajak','Harga Jual / Penggantian / Uang Muka / Termin','nilainya pada baris label','Lampiran faktur barang','Sub Total Per Distributor','nilainya'],
  ['Faktur Pajak','Dasar Pengenaan Pajak','nilainya','Lampiran faktur barang','DPP','nilainya'],
  ['Faktur Pajak','Jumlah PPN (Pajak Pertambahan Nilai)','nilainya','Lampiran faktur barang','Pajak Pertambahan Nilai 12%','nilainya']
];
const DEFAULT_SCREENING_RULES = [
  ...LEGACY_SCREENING_RULES,
  ['Faktur Pajak','Harga Jual / Penggantian / Uang Muka / Termin','nilainya pada baris label','Rekap Faktur Barang','Grand Total','nilainya'],
  ['Faktur Pajak','Dasar Pengenaan Pajak','nilainya','Rekap Faktur Barang','DPP','nilainya'],
  ['Faktur Pajak','Jumlah PPN (Pajak Pertambahan Nilai)','nilainya','Rekap Faktur Barang','PPN 12 %','nilainya'],
  ['Invoice','HARGA JUAL','nilainya','Faktur Pajak','Harga Jual / Penggantian / Uang Muka / Termin','nilainya pada baris label'],
  ['Invoice','DPP','nilainya','Faktur Pajak','Dasar Pengenaan Pajak','nilainya'],
  ['Invoice','PPN 12%','nilainya','Faktur Pajak','Jumlah PPN (Pajak Pertambahan Nilai)','nilainya'],
  ['Surat Pengantar','Nilai Tagihan','nilainya','Invoice','Terbilang','nilainya']
];
screeningRulesToggle.addEventListener('click', () => {
  const isOpen = screeningRulesToggle.getAttribute('aria-expanded') === 'true';
  screeningRulesToggle.setAttribute('aria-expanded', String(!isOpen));
  screeningRulesContent.hidden = isOpen;
  screeningRulesToggle.textContent = isOpen ? 'Buka aturan' : 'Sembunyikan aturan';
});
const SCREENING_DOCUMENTS = [
  {name: 'pdf', label: 'Faktur Pajak'},
  {name: 'pdf_compare', label: 'Lampiran Faktur Barang'},
  {name: 'source_rekap_faktur_barang', label: 'Rekap Faktur Barang'},
  {name: 'source_invoice', label: 'Invoice'},
  {name: 'source_surat_pengantar', label: 'Surat Pengantar'},
  {name: 'source_po_spb', label: 'PO / SPB'},
  {name: 'source_faktur_barang', label: 'Faktur Barang'},
  {name: 'source_bap', label: 'BAP'},
  {name: 'source_baop', label: 'BAOP'},
  {name: 'source_bastb', label: 'BASTB'},
  {name: 'source_rekap_spj', label: 'Rekap SPJ'},
  {name: 'source_lampiran_bastb', label: 'Lampiran BASTB'},
];
const screeningSourceKey = value => String(value || '').toLocaleLowerCase('id-ID').replace(/[^a-z0-9]/g, '');
const canonicalScreeningSource = value => {
  const key = screeningSourceKey(value);
  return SCREENING_DOCUMENTS.find(source => screeningSourceKey(source.label) === key)?.label
    || SCREENING_DOCUMENTS.find(source => key.includes(screeningSourceKey(source.label)))?.label
    || String(value || '');
};
function loadScreeningRules() {
  let rules;
  try { rules = JSON.parse(localStorage.getItem(SCREENING_KEY) || 'null'); } catch { rules = null; }
  let rulesChanged = false;
  if (!Array.isArray(rules)) {
    rules = DEFAULT_SCREENING_RULES.map(rule => [...rule]);
    rulesChanged = true;
  }
  else if (JSON.stringify(rules) === JSON.stringify(LEGACY_SCREENING_RULES)) {
    rules = DEFAULT_SCREENING_RULES.map(rule => [...rule]);
    rulesChanged = true;
  }
  const separateLabels = ['Harga Jual', 'Penggantian', 'Uang Muka', 'Termin'];
  const separateRule = rules.findIndex((rule, index) => separateLabels.every((label, offset) =>
    rules[index + offset]?.[1] === label &&
    rules[index + offset]?.[0] === rule[0] &&
    rules[index + offset]?.[2] === rule[2] &&
    rules[index + offset]?.[3] === rule[3] &&
    rules[index + offset]?.[4] === rule[4] &&
    rules[index + offset]?.[5] === rule[5]));
  if (separateRule >= 0) {
    const [base] = rules.splice(separateRule, separateLabels.length);
    rules.splice(separateRule, 0, [base[0], separateLabels.join(' / '), base[2], base[3], base[4], base[5]]);
    rulesChanged = true;
  }
  for (const rule of rules) {
    if (rule[0] === 'Surat Pengantar' && rule[1] === 'Nilai Tagihan' && rule[3] === 'Invoice' && rule[4] === 'HARGA JUAL + PPN 12%') {
      rule[4] = 'Terbilang';
      rule[5] = 'nilainya';
      rulesChanged = true;
    }
    for (const index of [0, 3]) {
      const source = canonicalScreeningSource(rule[index]);
      if (source !== rule[index]) {
        rule[index] = source;
        rulesChanged = true;
      }
    }
  }
  for (const rule of DEFAULT_SCREENING_RULES.slice(3)) {
    if (!rules.some(saved => saved[0] === rule[0] && saved[1] === rule[1] && saved[3] === rule[3] && saved[4] === rule[4])) {
      rules.push([...rule]);
      rulesChanged = true;
    }
  }
  const uniqueRules = [...new Map(rules.map(rule => [JSON.stringify(rule), rule])).values()];
  if (uniqueRules.length !== rules.length) {
    rules = uniqueRules;
    rulesChanged = true;
  }
  if (rulesChanged) {
    try { localStorage.setItem(SCREENING_KEY, JSON.stringify(rules)); } catch { /* Keep the defaults for this page load. */ }
  }
  screeningRows.replaceChildren();
  const placeholders = ['Jenis dokumen pertama', 'Label yang dicari (boleh pakai /)', 'Contoh: Nilai DPP',
    'Jenis dokumen kedua', 'Label yang dicari (boleh pakai /)', 'Contoh: Nilai DPP'];
  for (const rule of rules) {
    const row = document.createElement('tr');
    const number = document.createElement('td'); number.textContent = String(screeningRows.children.length + 1); row.append(number);
    for (const [index, value] of rule.entries()) {
      const cell = document.createElement('td');
      const isSource = index === 0 || index === 3;
      const input = document.createElement(isSource ? 'select' : 'textarea');
      input.className = 'screening-rule-value';
      if (isSource) {
        input.add(new Option('Pilih sumber file', ''));
        for (const source of SCREENING_DOCUMENTS) input.add(new Option(source.label, source.label));
        if (value && !SCREENING_DOCUMENTS.some(source => source.label === value)) input.add(new Option(value, value));
        input.value = canonicalScreeningSource(value);
      } else {
        input.rows = 2;
        input.value = value || ''; input.placeholder = placeholders[index];
      }
      input.setAttribute('aria-label', placeholders[index]);
      cell.append(input); row.append(cell);
    }
    const removeCell = document.createElement('td'), remove = document.createElement('button');
    remove.type = 'button'; remove.className = 'outline'; remove.textContent = 'Hapus';
    remove.addEventListener('click', () => { row.remove(); [...screeningRows.children].forEach((r, i) => r.firstElementChild.textContent = i + 1); });
    removeCell.append(remove); row.append(removeCell); screeningRows.append(row);
  }
}
document.getElementById('screening-add-row').addEventListener('click', () => {
  const rules = [...screeningRows.children].map(row => [...row.querySelectorAll('.screening-rule-value')].map(input => input.value));
    rules.push(['','','','','','']); localStorage.setItem(SCREENING_KEY, JSON.stringify(rules)); loadScreeningRules();
});
document.getElementById('screening-save-rules').addEventListener('click', () => {
  const rules = [...screeningRows.children].map(row => [...row.querySelectorAll('.screening-rule-value')].map(input => input.value.trim()));
  localStorage.setItem(SCREENING_KEY, JSON.stringify(rules));
  document.getElementById('screening-rule-status').textContent = 'Acuan screening tersimpan di browser ini.';
});

function makeProgressOverview(progress, label) {
  const overview = document.createElement('li');
  overview.className = 'screening-progress-overview';
  const heading = document.createElement('div');
  heading.className = 'screening-progress-heading';
  const caption = document.createElement('span');
  caption.className = 'screening-progress-caption';
  const percent = document.createElement('strong');
  percent.className = 'screening-progress-percent';
  const track = document.createElement('div');
  track.className = 'screening-progress-track';
  track.setAttribute('role', 'progressbar');
  track.setAttribute('aria-label', label);
  track.setAttribute('aria-valuemin', '0');
  track.setAttribute('aria-valuemax', '100');
  const fill = document.createElement('span');
  fill.className = 'screening-progress-fill';
  track.append(fill);
  heading.append(caption, percent);
  overview.append(heading, track);
  progress.append(overview);
  return (value, message) => {
    const bounded = Math.max(0, Math.min(100, Math.round(value)));
    caption.textContent = message;
    percent.textContent = `${bounded}%`;
    track.setAttribute('aria-valuenow', String(bounded));
    track.setAttribute('aria-valuetext', `${bounded}% — ${message}`);
    fill.style.width = `${bounded}%`;
  };
}

function chooseTool(button) {
  selectedTool = button.dataset.tool;
  editedPdfBlob = null;
  downloadEditedPdf.hidden = true;
  updateScreeningProgress = () => {};
  updateMergeProgress = () => {};
  const spec = specs[selectedTool];
  if (!spec) return;
  form.reset();
  form.elements.namedItem('csrf').value = root.dataset.csrf;
  form.elements.namedItem('action').value = selectedTool;
  inputs.replaceChildren();
  mergeFiles = [];
  updateMergeSortReady();
  mergeSortStatus.textContent = '';
  mergeGrid.replaceChildren();
  mergePanel.hidden = selectedTool !== 'merge';
  screeningRules.hidden = !['document_screening', 'screening_rules'].includes(selectedTool);
  formFieldsPanel.replaceChildren();
  formFieldsPanel.hidden = true;
  result.hidden = true;
  result.textContent = '';
  screeningResult.hidden = true;
  screeningResult.replaceChildren();
  status.textContent = '';
  resetPreview();
  title.textContent = spec.title;
  description.textContent = spec.description;
  if (spec.images) {
    inputs.append(makeFileField({name: 'images', label: 'Gambar JPG/PNG (maks. 50 gambar, 5 MB per gambar; total unggahan 12 MB)', accept: 'image/png,image/jpeg,.png,.jpg,.jpeg', multiple: true}));
  } else if (selectedTool === 'merge') {
    const progress = document.createElement('ol');
    progress.className = 'screening-progress merge-progress';
    progress.setAttribute('aria-label', 'Tahapan penggabungan PDF');
    const progressOverview = makeProgressOverview(progress, 'Progres penggabungan PDF');
    const progressSteps = ['Pilih PDF', 'Atur urutan', 'Gabungkan', 'Hasil'];
    const progressItems = progressSteps.map((label, index) => {
      const item = document.createElement('li');
      item.className = 'screening-progress-step';
      item.dataset.step = `merge-${index + 1}`;
      const marker = document.createElement('span');
      marker.className = 'screening-progress-marker';
      marker.setAttribute('aria-hidden', 'true');
      marker.textContent = String(index + 1);
      const copy = document.createElement('span');
      copy.className = 'screening-progress-copy';
      const name = document.createElement('strong');
      name.textContent = label;
      const detail = document.createElement('small');
      copy.append(name, detail);
      item.append(marker, copy);
      progress.append(item);
      return item;
    });
    const syncMergeProgress = (phase = 'ready') => {
      const selectedFiles = mergeFiles.filter(item => item.checked);
      const selected = selectedFiles.length;
      const totalSize = selectedFiles.reduce((sum, item) => sum + item.file.size, 0);
      const canMerge = selected >= 2 && selected <= 10 && totalSize <= 12 * 1024 * 1024 &&
        selectedFiles.every(item => item.file.size <= 10 * 1024 * 1024);
      const currentStep = phase === 'done' ? progressSteps.length
        : phase === 'processing' || selected >= 2 ? 2
        : selected ? 1 : 0;
      const percent = phase === 'done' ? 100 : phase === 'processing' ? 75 : selected >= 2 ? 50 : selected ? 25 : 0;
      progressOverview(percent, phase === 'done' ? 'Penggabungan selesai'
        : phase === 'processing' ? 'Sedang menggabungkan PDF'
        : canMerge ? 'PDF siap digabung' : selected ? 'Pilih dan periksa file PDF' : 'Pilih PDF untuk mulai');
      const details = [
        selected ? `${selected} PDF dipilih` : 'Belum pilih PDF',
        selected ? 'Periksa susunan file' : 'Menunggu file',
        phase === 'processing' ? 'Sedang menggabungkan'
          : phase === 'done' ? 'Penggabungan selesai'
          : canMerge ? 'Siap digabung'
          : selected < 2 ? 'Pilih minimal 2 PDF'
          : selected > 10 ? 'Maksimal 10 PDF' : 'Periksa batas ukuran',
        phase === 'done' ? 'File siap diunduh' : 'Menunggu proses'
      ];
      progressItems.forEach((item, index) => {
        const state = phase === 'done' || index < currentStep ? 'complete'
          : index === currentStep ? 'active' : 'pending';
        item.dataset.state = state;
        item.querySelector('.screening-progress-marker').textContent = state === 'complete' ? '✓' : String(index + 1);
        item.querySelector('.screening-progress-copy small').textContent = details[index];
        if (state === 'active') item.setAttribute('aria-current', 'step');
        else item.removeAttribute('aria-current');
      });
    };
    updateMergeProgress = syncMergeProgress;
    syncMergeProgress();
    const field = makeFileField({name: 'pdfs', label: 'Pilih 2 sampai 10 file PDF sekaligus (maks. 10 MB per file, total 12 MB)', accept: 'application/pdf,.pdf', multiple: true});
    const picker = field.querySelector('input[type="file"]');
    picker.addEventListener('change', () => {
      mergeFiles = Array.from(picker.files, file => {
        const detectedType = detectMergeDocumentType('', file.name);
        return {file, checked: true, documentType: detectedType, detectedType, typeManual: false};
      });
      mergeSortStatus.textContent = 'Membaca jenis dokumen dari teks halaman pertama…';
      updateMergeSortReady();
      renderMergeFiles();
    });
    inputs.append(progress, field);
  } else if (selectedTool === 'document_screening') {
    const progress = document.createElement('ol');
    progress.className = 'screening-progress';
    progress.setAttribute('aria-label', 'Tahapan screening dokumen');
    const progressOverview = makeProgressOverview(progress, 'Progres screening dokumen');
    const progressSteps = [
      ['types', 'Jenis dokumen'],
      ['files', 'Pilih PDF'],
      ['screening', 'Screening'],
      ['results', 'Hasil']
    ];
    const progressItems = progressSteps.map(([key, label], index) => {
      const item = document.createElement('li');
      item.className = 'screening-progress-step';
      item.dataset.step = key;
      const marker = document.createElement('span');
      marker.className = 'screening-progress-marker';
      marker.setAttribute('aria-hidden', 'true');
      marker.textContent = String(index + 1);
      const copy = document.createElement('span');
      copy.className = 'screening-progress-copy';
      const name = document.createElement('strong');
      name.textContent = label;
      const detail = document.createElement('small');
      detail.dataset.stepDetail = key;
      copy.append(name, detail);
      item.append(marker, copy);
      progress.append(item);
      return item;
    });
    const selector = document.createElement('details');
    selector.className = 'screening-upload-selector';
    const summary = document.createElement('summary');
    const updateSummary = () => {
      const count = selector.querySelectorAll('input:checked').length;
      summary.textContent = count ? `Pilih jenis dokumen (${count} dipilih)` : 'Pilih jenis dokumen';
    };
    updateSummary();
    selector.append(summary);
    const choices = document.createElement('div');
    choices.className = 'screening-upload-choices';
    const uploadFields = document.createElement('div');
    uploadFields.className = 'screening-upload-fields';
    const syncScreeningProgress = (phase = 'ready') => {
      const selectedTypes = selector.querySelectorAll('.screening-upload-choices input:checked').length;
      const selectedFiles = [...uploadFields.querySelectorAll('input[type="file"]')].filter(input => input.files?.length);
      const fileCount = selectedFiles.length;
      const currentStep = phase === 'done' ? progressSteps.length
        : phase === 'processing' ? 2
        : fileCount ? 2
        : selectedTypes ? 1 : 0;
      const percent = phase === 'done' ? 100 : phase === 'processing' ? 75 : fileCount ? 50 : selectedTypes ? 25 : 0;
      progressOverview(percent, phase === 'done' ? 'Hasil screening tersedia'
        : phase === 'processing' ? 'Sedang memeriksa dokumen'
        : fileCount ? `${fileCount} PDF siap discreening`
        : selectedTypes ? 'Pilih PDF untuk diperiksa' : 'Pilih jenis dokumen untuk mulai');
      const details = [
        selectedTypes ? `${selectedTypes} jenis dipilih` : 'Pilih jenis dokumen',
        phase === 'done' ? `${fileCount} PDF berhasil diunggah`
          : phase === 'processing' ? `${fileCount} PDF sedang dikirim`
          : fileCount ? `${fileCount} PDF dipilih` : 'Belum upload PDF',
        phase === 'processing' ? 'Sedang memeriksa' : phase === 'done' ? 'Pemeriksaan selesai' : fileCount ? 'Siap discreening' : 'Menunggu PDF',
        phase === 'done' ? 'Hasil tersedia' : 'Menunggu proses'
      ];
      progressItems.forEach((item, index) => {
        const state = phase === 'done' || index < currentStep ? 'complete'
          : index === currentStep ? 'active' : 'pending';
        item.dataset.state = state;
        item.querySelector('.screening-progress-marker').textContent = state === 'complete' ? '✓' : String(index + 1);
        item.querySelector('[data-step-detail]').textContent = details[index];
        if (state === 'active') item.setAttribute('aria-current', 'step');
        else item.removeAttribute('aria-current');
      });
    };
    updateScreeningProgress = syncScreeningProgress;
    uploadFields.addEventListener('change', event => {
      if (event.target.matches('input[type="file"]')) syncScreeningProgress('ready');
    });
    for (const [index, source] of SCREENING_DOCUMENTS.entries()) {
      const option = document.createElement('label');
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.checked = index < 5;
      checkbox.addEventListener('change', () => {
        if (checkbox.checked) {
          uploadFields.append(makeFileField({name: source.name, label: `${source.label} (PDF, maks. 10 MB)`, accept: 'application/pdf,.pdf', multiple: false, required: false}));
        } else {
          uploadFields.querySelector(`input[name="${source.name}"]`)?.closest('.field')?.remove();
        }
        updateSummary();
        syncScreeningProgress('ready');
      });
      option.append(checkbox, document.createTextNode(source.label));
      choices.append(option);
    }
    SCREENING_DOCUMENTS.slice(0, 5).forEach(source => {
      uploadFields.append(makeFileField({name: source.name, label: `${source.label} (PDF, maks. 10 MB)`, accept: 'application/pdf,.pdf', multiple: false, required: false}));
    });
    selector.append(choices);
    updateSummary();
    syncScreeningProgress('ready');
    inputs.append(progress, selector, uploadFields);
  } else {
    inputs.append(makeFileField({name: 'pdf', label: 'Dokumen PDF (maks. 10 MB)', accept: 'application/pdf,.pdf', multiple: false}));
    if (selectedTool === 'compare') inputs.append(makeFileField({name: 'pdf_compare', label: 'PDF pembanding (maks. 10 MB)', accept: 'application/pdf,.pdf'}));
    }
  if (selectedTool === 'document_screening' || selectedTool === 'screening_rules') loadScreeningRules();
  const submitButton = document.getElementById('pdf-tool-submit');
  submitButton.hidden = ['screening_rules', 'edit_text'].includes(selectedTool);
  submitButton.textContent = selectedTool === 'document_screening' ? 'Screening Dokumen'
    : selectedTool === 'edit_text' ? 'Terapkan Edit' : 'Proses PDF';
  for (const field of spec.fields || []) inputs.append(makeField(field));
  if (selectedTool === 'fill_form') {
    formFieldsPanel.hidden = false;
    formFieldsPanel.innerHTML = '<h3>Field formulir</h3><p class="notice">Pilih file PDF untuk membaca field formulir.</p>';
  }
  catalog.hidden = true;
  panel.hidden = false;
  panel.scrollIntoView({behavior: 'smooth', block: 'start'});
  form.querySelector('input[type="file"]')?.focus({preventScroll: true});
}

document.querySelectorAll('.pdf-tool[data-tool]').forEach(button => button.addEventListener('click', () => chooseTool(button)));
renderPdfMenuToggles();
applyPdfMenuVisibility();
pdfMenuReset.addEventListener('click', () => {
  hiddenPdfMenuItems.clear();
  applyPdfMenuVisibility();
  renderPdfMenuToggles();
  try {
    localStorage.removeItem(PDF_MENU_VISIBILITY_KEY);
    window.SIGActionNotice?.show('Semua menu PDF ditampilkan kembali.', 'success');
  } catch {
    window.SIGActionNotice?.show('Semua menu ditampilkan, tetapi pilihan tidak dapat disimpan di browser ini.', 'error');
  }
});
renderMergeProfiles();
renderMergeRankInputs();
mergeSaveSettings.addEventListener('click', saveMergeSettings);
mergeResetSettings.addEventListener('click', resetMergeSettings);
mergeProfileSelect.addEventListener('change', () => {
  const name = mergeProfileSelect.value;
  if (name === activeMergeProfileName) return;
  if (mergeProfileHasUnsavedChanges() && !window.confirm('Perubahan profil belum disimpan. Pindah dan buang perubahan tersebut?')) {
    mergeProfileSelect.value = activeMergeProfileName;
    return;
  }
  loadMergeProfile(name);
});
mergeAutoSort.addEventListener('click', sortMergeFilesByDocumentType);
document.getElementById('pdf-tool-back').addEventListener('click', () => {
  panel.hidden = true;
  catalog.hidden = false;
  resetPreview();
  status.textContent = '';
});

async function loadPdf(file) {
  resetPreview();
  const token = loadToken;
  if (!file) return;
  if (file.size > 10 * 1024 * 1024) {
    preview.hidden = false;
    previewStatus.textContent = 'Ukuran PDF maksimal 10 MB.';
    return;
  }
  preview.hidden = false;
  previewStatus.textContent = 'Membaca PDF…';
  try {
    pdfLibrary ||= await import('./vendor/pdfjs/pdf.mjs');
    pdfLibrary.GlobalWorkerOptions.workerSrc = new URL('./vendor/pdfjs/pdf.worker.mjs', import.meta.url).href;
    const bytes = new Uint8Array(await file.arrayBuffer());
    if (token !== loadToken) return;
    if (new TextDecoder().decode(bytes.slice(0, 5)) !== '%PDF-') throw new Error('File bukan PDF.');
    const vendor = new URL('./vendor/pdfjs/', import.meta.url).href;
    pdfTask = pdfLibrary.getDocument({data: bytes, cMapUrl: vendor + 'cmaps/', cMapPacked: true,
      standardFontDataUrl: vendor + 'standard_fonts/', wasmUrl: vendor + 'wasm/', isEvalSupported: false});
    pdfDocument = await pdfTask.promise;
    if (token !== loadToken) return;
    if (pdfDocument.numPages > 200) throw new Error('PDF maksimal 200 halaman.');
    previewNumber.max = String(pdfDocument.numPages);
    previewNumber.value = '1';
    previewCount.textContent = `/ ${pdfDocument.numPages}`;
    if (selectedTool === 'document_screening') await renderScreeningPages(token);
    else await renderPreview(1, token);
    if (selectedTool === 'fill_form') await loadFormFields(file, token);
  } catch (error) {
    if (token !== loadToken) return;
    previewStatus.textContent = error.name === 'PasswordException'
      ? 'PDF terkunci. Gunakan fitur Buka PDF terkunci terlebih dahulu.'
      : error.message || 'PDF tidak dapat dibuka.';
  }
}

async function renderPreview(pageNumber, token = loadToken) {
  if (!pdfDocument) return;
  renderTask?.cancel();
  try {
    const page = await pdfDocument.getPage(pageNumber);
    if (token !== loadToken) return;
    const base = page.getViewport({scale: 1});
    const maxWidth = Math.min(900, Math.max(240, preview.clientWidth - 28));
    const scale = Math.min(1.5, maxWidth / base.width);
    const viewport = page.getViewport({scale});
    previewPage.style.width = `${viewport.width}px`;
    previewPage.style.height = `${viewport.height}px`;
    previewCanvas.width = Math.ceil(viewport.width * Math.min(window.devicePixelRatio || 1, 2));
    previewCanvas.height = Math.ceil(viewport.height * Math.min(window.devicePixelRatio || 1, 2));
    previewCanvas.style.width = `${viewport.width}px`;
    previewCanvas.style.height = `${viewport.height}px`;
    const context = previewCanvas.getContext('2d');
    renderTask = page.render({canvasContext: context, viewport: page.getViewport({scale: scale * Math.min(window.devicePixelRatio || 1, 2)})});
    await renderTask.promise;
    pdfTextLayer.replaceChildren();
    pdfTextChoice.hidden = true;
    if (selectedTool === 'edit_text') {
      const content = await page.getTextContent();
      const textStyles = content.styles || {};
      content.items.filter(item => item.str?.trim()).forEach(item => {
        const matrix = pdfLibrary.Util.transform(viewport.transform, item.transform);
        const height = Math.max(6, Math.hypot(matrix[2], matrix[3]));
        const span = document.createElement('span');
        span.className = 'pdf-editable-text';
        span.textContent = item.str;
        span.dataset.editText = item.str;
        span.style.left = `${matrix[4]}px`;
        span.style.top = `${matrix[5] - height}px`;
        span.style.fontSize = `${height}px`;
        span.style.fontFamily = textStyles[item.fontName]?.fontFamily || 'sans-serif';
        span.style.width = `${Math.max(2, item.width * viewport.scale)}px`;
        span.style.transform = `rotate(${Math.atan2(matrix[1], matrix[0])}rad)`;
        const pdfStart = viewport.convertToPdfPoint(matrix[4], matrix[5] - height);
        const pdfEnd = viewport.convertToPdfPoint(matrix[4] + item.width * viewport.scale, matrix[5]);
        span.dataset.page = String(pageNumber - 1);
        span.dataset.editRect = JSON.stringify([Math.min(pdfStart[0], pdfEnd[0]), Math.min(pdfStart[1], pdfEnd[1]), Math.max(pdfStart[0], pdfEnd[0]), Math.max(pdfStart[1], pdfEnd[1])]);
        pdfTextLayer.append(span);
      });
      previewStatus.textContent = pdfTextLayer.childElementCount
        ? `Halaman ${pageNumber} dari ${pdfDocument.numPages}. Arahkan kursor ke teks untuk memilih Edit atau Hapus.`
        : 'Teks tidak ditemukan di halaman ini. PDF hasil scan tidak mendukung pemilihan teks.';
    }
    if (token === loadToken && selectedTool !== 'edit_text') previewStatus.textContent = `Halaman ${pageNumber} dari ${pdfDocument.numPages}.`;
  } catch (error) {
    if (error.name !== 'RenderingCancelledException' && token === loadToken) previewStatus.textContent = 'Pratinjau halaman tidak tersedia.';
  }
}

let hoveredPdfText = '';
let selectedPdfTextRegion = null;
pdfTextLayer.addEventListener('pointerover', event => {
  const span = event.target.closest('.pdf-editable-text');
  if (!span) return;
  hoveredPdfText = span.dataset.editText;
  selectedPdfTextRegion = {page: Number(span.dataset.page), rect: JSON.parse(span.dataset.editRect)};
  const bounds = span.getBoundingClientRect(), pageBounds = previewPage.getBoundingClientRect();
  pdfTextChoice.style.left = `${Math.max(4, Math.min(bounds.left - pageBounds.left, pageBounds.width - 130))}px`;
  pdfTextChoice.style.top = `${Math.max(4, bounds.top - pageBounds.top - 34)}px`;
  pdfTextChoice.hidden = false;
});
previewPage.addEventListener('pointerleave', () => { pdfTextChoice.hidden = true; });
pdfTextChoice.querySelector('[data-edit-selected-text]').addEventListener('click', () => {
  if (!hoveredPdfText || !selectedPdfTextRegion) return;
  pdfTextChoice.hidden = true;
  pdfTextReplacement.value = '';
  pdfTextEditDialog.showModal();
  pdfTextReplacement.focus();
});
pdfTextEditDialog.querySelector('[data-pdf-edit-cancel]').addEventListener('click', () => pdfTextEditDialog.close());
pdfTextEditDialog.querySelector('[data-pdf-edit-apply]').addEventListener('click', () => {
  if (!hoveredPdfText || !selectedPdfTextRegion) return;
  form.elements.namedItem('find_text').value = hoveredPdfText;
  form.elements.namedItem('replacement').value = pdfTextReplacement.value;
  form.elements.namedItem('edit_location').value = JSON.stringify(selectedPdfTextRegion);
  pdfTextEditDialog.close();
  form.requestSubmit();
});
pdfTextChoice.querySelector('[data-delete-selected-text]').addEventListener('click', () => {
  if (!hoveredPdfText || !selectedPdfTextRegion) return;
  form.elements.namedItem('find_text').value = hoveredPdfText;
  form.elements.namedItem('replacement').value = '';
  form.elements.namedItem('edit_location').value = JSON.stringify(selectedPdfTextRegion);
  pdfTextChoice.hidden = true;
  form.requestSubmit();
});

async function renderScreeningPages(token) {
  previewCanvas.hidden = true; screeningPages.hidden = false; screeningPages.replaceChildren();
  const count = Math.min(pdfDocument.numPages, 48);
  previewStatus.textContent = `Memuat pratinjau ${count} dari ${pdfDocument.numPages} halaman…`;
  for (let number = 1; number <= count; number++) {
    if (token !== loadToken) return;
    const page = await pdfDocument.getPage(number);
    const base = page.getViewport({scale: 1});
    const viewport = page.getViewport({scale: Math.min(0.28, 180 / base.width)});
    const card = document.createElement('figure'), canvas = document.createElement('canvas');
    canvas.width = Math.ceil(viewport.width); canvas.height = Math.ceil(viewport.height);
    await page.render({canvasContext: canvas.getContext('2d'), viewport}).promise;
    const caption = document.createElement('figcaption'); caption.textContent = `Halaman ${number}`;
    card.append(canvas, caption); screeningPages.append(card);
  }
  if (token === loadToken) previewStatus.textContent = pdfDocument.numPages > count
    ? `Menampilkan ${count} halaman pertama dari ${pdfDocument.numPages}.` : `${count} halaman ditampilkan.`;
}

async function loadFormFields(file, token) {
  const data = new FormData();
  data.set('csrf', root.dataset.csrf);
  data.set('pdf', file);
  const password = form.elements.namedItem('password');
  if (password?.value) data.set('password', password.value);
  formFieldsPanel.replaceChildren();
  const heading = document.createElement('h3');
  heading.textContent = 'Field formulir';
  const note = document.createElement('p');
  note.className = 'notice';
  note.textContent = 'Membaca field formulir…';
  formFieldsPanel.append(heading, note);
  try {
    const response = await window.SIGTransfers.fetch(root.dataset.fieldsUrl, {method: 'POST', body: data});
    if (!response.ok) throw new Error('Field formulir tidak dapat dibaca.');
    const payload = await response.json();
    if (token !== loadToken) return;
    formFieldsPanel.replaceChildren(heading);
    if (!payload.fields.length) {
      note.textContent = 'PDF ini tidak memiliki field formulir interaktif.';
      formFieldsPanel.append(note);
      return;
    }
    const grid = document.createElement('div');
    grid.className = 'pdf-form-fields-grid';
    for (const item of payload.fields) {
      const field = makeField({name: `pdf-field-${item.name}`, label: item.name, value: item.value, full: false});
      field.dataset.pdfFieldName = item.name;
      grid.append(field);
    }
    formFieldsPanel.append(grid);
  } catch {
    if (token === loadToken) {
      note.textContent = 'Field formulir tidak dapat dibaca. PDF mungkin terkunci atau tidak berisi formulir interaktif.';
      formFieldsPanel.append(note);
    }
  }
}

form.addEventListener('change', event => {
  if (event.target.matches('input[type="file"][name="pdf"]')) {
    const file = event.target.files[0];
    editedPdfBlob = null;
    downloadEditedPdf.hidden = true;
    if (file) editedPdfFilename = `${file.name.replace(/\.pdf$/i, '')}-edit.pdf`;
    loadPdf(file);
  }
});
previewNumber.addEventListener('change', () => {
  const page = Math.max(1, Math.min(Number(previewNumber.max) || 1, Number(previewNumber.value) || 1));
  previewNumber.value = String(page);
  renderPreview(page);
});

function downloadBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

async function exportJpg() {
  const file = form.elements.namedItem('pdf')?.files[0];
  if (!file || !pdfDocument) throw new Error('Pilih PDF tanpa kata sandi terlebih dahulu.');
  const number = Math.max(1, Math.min(pdfDocument.numPages, Number(form.elements.namedItem('page')?.value || previewNumber.value) || 1));
  const page = await pdfDocument.getPage(number);
  const base = page.getViewport({scale: 1});
  const scale = Math.min(3, 2400 / Math.max(base.width, base.height));
  const viewport = page.getViewport({scale});
  const canvas = document.createElement('canvas');
  canvas.width = Math.ceil(viewport.width);
  canvas.height = Math.ceil(viewport.height);
  await page.render({canvasContext: canvas.getContext('2d'), viewport}).promise;
  const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', .92));
  if (!blob) throw new Error('Halaman tidak dapat dikonversi ke JPG.');
  downloadBlob(blob, `halaman-${number}.jpg`);
}

form.addEventListener('submit', async event => {
  event.preventDefault();
  if (!selectedTool) return;
  const submit = document.getElementById('pdf-tool-submit');
  const data = new FormData(form);
  if (selectedTool === 'edit_text' && editedPdfBlob) {
    data.set('pdf', editedPdfBlob, editedPdfFilename);
  }
  if (selectedTool === 'edit_text' && selectedPdfTextRegion) {
    data.set('edit_location', JSON.stringify(selectedPdfTextRegion));
  }
  if (selectedTool === 'merge') {
    const selected = mergeFiles.filter(item => item.checked);
    const totalSize = selected.reduce((sum, item) => sum + item.file.size, 0);
    if (selected.length < 2 || selected.length > 10) {
      status.textContent = 'Centang 2 sampai 10 PDF yang akan digabung.';
      window.SIGActionNotice?.show(status.textContent, 'error');
      return;
    }
    if (selected.some(item => item.file.size > 10 * 1024 * 1024) || totalSize > 12 * 1024 * 1024) {
      status.textContent = 'Ukuran setiap PDF maksimal 10 MB dan total pilihan maksimal 12 MB.';
      window.SIGActionNotice?.show(status.textContent, 'error');
      return;
    }
    data.delete('pdf');
    data.delete('pdfs');
    selected.forEach(item => data.append('pdfs', item.file, item.file.name));
  }
  if (selectedTool === 'fill_form') {
    const values = {};
    formFieldsPanel.querySelectorAll('[data-pdf-field-name] input').forEach(field => {
      if (field.value !== '') values[field.closest('[data-pdf-field-name]').dataset.pdfFieldName] = field.value;
    });
    data.set('form_values', JSON.stringify(values));
  }
  if (selectedTool === 'document_screening') {
    const rules = [...screeningRows.children]
      .map(row => [...row.querySelectorAll('.screening-rule-value')].map(input => input.value.trim()))
      .filter(rule => rule.some(Boolean));
    if (!rules.length || rules.some(rule => !rule[1] || !rule[4])) {
      status.textContent = 'Isi label pada kedua dokumen untuk setiap aturan yang digunakan.';
      return;
    }
    let screeningUploadSize = 0;
    let screeningFileCount = 0;
    for (const source of SCREENING_DOCUMENTS) {
      const file = form.querySelector(`input[name="${source.name}"]`)?.files?.[0];
      if (file) {
        screeningFileCount += 1;
        screeningUploadSize += file.size;
        if (file.size > 10 * 1024 * 1024) {
          status.textContent = `Ukuran ${source.label} melebihi batas 10 MB.`;
          return;
        }
      }
    }
    if (!screeningFileCount) {
      status.textContent = 'Pilih setidaknya satu PDF sumber untuk diperiksa.';
      return;
    }
    if (screeningUploadSize > 120 * 1024 * 1024) {
      status.textContent = 'Total unggahan Document Screening maksimal 120 MB.';
      return;
    }
    data.set('screening_rules', JSON.stringify(rules));
  }
  submit.disabled = true;
  if (selectedTool === 'document_screening') updateScreeningProgress('processing');
  if (selectedTool === 'merge') updateMergeProgress('processing');
  result.hidden = true;
  screeningResult.hidden = true;
  status.textContent = selectedTool === 'document_screening' ? 'Membaca dan mencocokkan dokumen…' : 'Memproses PDF…';
  try {
    if (selectedTool === 'pdf_to_jpg') {
      await exportJpg();
      status.textContent = 'Halaman berhasil diunduh sebagai JPG.';
    } else {
      const response = selectedTool === 'edit_text'
        ? await fetch(root.dataset.processUrl, {method: 'POST', body: data, credentials: 'same-origin'})
        : await window.SIGTransfers.fetch(root.dataset.processUrl, {method: 'POST', body: data});
      if (!response.ok) {
        const body = await response.text();
        const parsed = new DOMParser().parseFromString(body, 'text/html');
        throw new Error(parsed.querySelector('main p, p')?.textContent || 'PDF tidak dapat diproses.');
      }
      const contentType = response.headers.get('content-type') || '';
      if (selectedTool === 'document_screening') {
        renderScreeningResults(await response.json());
        updateScreeningProgress('done');
        status.textContent = 'Screening dokumen selesai.';
      } else if (selectedTool === 'edit_text') {
        editedPdfBlob = await response.blob();
        downloadEditedPdf.hidden = false;
        selectedPdfTextRegion = null;
        form.elements.namedItem('edit_location').value = '';
        await loadPdf(new File([editedPdfBlob], editedPdfFilename, {type: 'application/pdf'}));
        status.textContent = 'Edit diterapkan ke pratinjau. Anda dapat memilih dan mengedit teks lagi, atau klik Unduh hasil edit.';
      } else if (selectedTool === 'compare') {
        result.textContent = await response.text();
        result.hidden = false;
        status.textContent = 'Perbandingan teks selesai.';
      } else {
        const filename = response.headers.get('content-disposition')?.match(/filename="([^"]+)"/)?.[1] || 'hasil-pdf';
        const blob = await response.blob();
        if (selectedTool === 'merge') updateMergeProgress('done');
        downloadBlob(blob, filename);
        status.textContent = contentType.includes('application/zip') ? 'File hasil berhasil diunduh dalam ZIP.' : 'File hasil berhasil diproses dan diunduh.';
      }
    }
  } catch (error) {
    status.textContent = error.message || 'PDF tidak dapat diproses. Periksa file dan isian.';
    if (selectedTool === 'document_screening') updateScreeningProgress('ready');
    if (selectedTool === 'merge') updateMergeProgress('ready');
  } finally {
    submit.disabled = false;
  }
});

