// Shared worksheet interactions for billing and PO Direct Selling.
const isPO = Boolean(document.getElementById('po-sheet'));
const prefix = isPO ? 'po' : 'invoice';
const element = name => document.getElementById(`${prefix}-${name}`);
const sheet = element('sheet');
const body = element('body');
const status = element('status');
const selectedPoRows = new Set();
const FIELDS = isPO
  ? ['group', 'name_customer', 'soldto', 'project', 'wapu_status', 'tanggal_input_jaminan', 'tanggal_spb_po', 'nomor_spb_po', 'top', 'jenis_material', 'spesifikasi', 'volume_po', 'toleransi_qty', 'harga_satuan']
: ['group', 'name_customer', 'project', 'wapu_status', 'nomor_surat_npo', 'soldto', 'tpp_fp', 'invoice', 'spb', 'no_referensi', 'faktur_pajak', 'bulan_release', 'quantity', 'sisa_quantity', 'harga_jual'];
const LABELS = isPO
  ? ['GROUP', 'NAME 2', 'SOLDTO', 'Project', 'WAPU/NON WAPU', 'TANGGAL INPUT JAMINAN', 'TANGGAL SPB/PO', 'NOMOR SPB / PO', 'TOP', 'JENIS MATERIAL / BARANG', 'SPESIFIKASI', 'VOLUME PO (TON)', 'Toleransi Qty (%)', 'HARGA SATUAN']
  : ['GROUP', 'NAME 2', 'PROJECT', 'WAPU/NON WAPU', 'Nomer Surat/NPO', 'SOLDTO', 'TPP/FP', 'NO KWITANSI / INVOICE', 'NOMOR SPB', 'No Referensi', 'NOMOR FAKTUR PAJAK', 'BULAN RELEASE', 'QUANTITY (TON)', 'SISA QUANTITY (TON)', 'HARGA JUAL'];
const NUMERIC = isPO ? ['volume_po', 'toleransi_qty', 'harga_satuan'] : ['quantity', 'sisa_quantity', 'harga_jual', 'harga_per_ton'];
const CLIPBOARD_FIELDS = isPO ? [...FIELDS.slice(0, -1), null, 'harga_satuan'] : FIELDS;
const CUSTOMER_PICKER_FIELDS = isPO ? ['group', 'name_customer', 'soldto', 'project'] : ['group', 'name_customer', 'project', 'soldto'];
const INVOICE_DERIVED = ['sisa_quantity', 'harga_jual', 'harga_per_ton'];
const DATES = isPO ? ['tanggal_input_jaminan', 'tanggal_spb_po'] : [];
const CALENDAR_FIELDS = isPO ? DATES : ['tpp_fp', 'bulan_release'];
const RELEASE_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des'];
const VOLUMES = isPO ? ['volume_po'] : ['quantity', 'sisa_quantity'];
const FACTORS = isPO ? {harga_jual: 600n, dpp: 550n, ppn: 66n, nilai_total_spb: 666n}
  : {harga_jual: 600n, dpp: 550n, ppn: 66n, pph: 9n, nilai_piutang: 666n, tagihan_wapu_ppn: 657n, tagihan_wapu: 541n, tagihan_wapu_dpp_ppn: 607n};
const INVOICE_FILTERS = [
  {field: 'group', label: 'GROUP'},
  {field: 'name_customer', label: 'NAME 2'},
  {field: 'project', label: 'PROJECT'},
  {field: 'soldto', label: 'SOLDTO'},
  {field: 'tpp_fp', label: 'TPP/FP'},
  {field: 'invoice', label: 'NO KWITANSI / INVOICE'},
  {field: 'spb', label: 'NOMOR SPB / PO'},
];
const SCALE = 1000000n;
const TOLERANCE_SCALE = SCALE * SCALE * 100n;
const DENOMINATOR = 600n * SCALE * SCALE;
const MAX_ROWS = 500;
let rows = [], revision = null, busy = false, dirty = false, soldtoOptions = {};
let crossRevision = null, referenceBalances = [], draftBalances = new Map();
let soldtoMenu = null, activeSoldtoInput = null, activeSoldtoButton = null;
let soldtoSearch = null, soldtoList = null, activeSoldtoOption = -1;
const invoiceFilterSelections = new Map(INVOICE_FILTERS.map(({field}) => [field, null]));
const invoiceFilterOptionSearch = new Map(INVOICE_FILTERS.map(({field}) => [field, '']));
const SOLDTO_CASCADE_CHILDREN = {
  group: ['name_customer', 'project', 'soldto'],
  name_customer: ['project', 'soldto'],
  project: ['soldto'],
};

function cascadeText(value) {
  return String(value ?? '').normalize('NFKC').replace(/\s+/gu, ' ').trim().toLocaleLowerCase();
}

function isKnownSoldtoValue(field, value) {
  const normalized = cascadeText(value);
  return Boolean(normalized && (soldtoOptions[field] || []).some(option =>
    cascadeText(option.value) === normalized));
}

function poKey(value) {
  return String(value || '').normalize('NFKC').replace(/\s+/gu, '').toLowerCase();
}

function invoiceAllocations(row) {
  const raw = row?.values?.po_allocations;
  if (Array.isArray(raw) && raw.length) {
    return raw.map(item => ({number: String(item?.number || '').trim(),
      quantity: fixed(item?.quantity) ?? 0n})).filter(item => poKey(item.number));
  }
  const number = String(row?.values?.spb || '').trim();
  return number ? [{number, quantity: fixed(row?.values?.quantity) ?? 0n}] : [];
}

function invoicePricingReady(row) {
  const allocations = invoiceAllocations(row);
  return allocations.length > 0 && allocations.every(item =>
    draftBalances.get(poKey(item.number))?.pricingStatus === 'ready');
}

function poMatchesSoldto(po, soldto) {
  const selected = cascadeText(soldto);
  if (!selected) return true;
  // Keep compatibility with an older cached API response that does not yet
  // contain the Soldto mapping; the next reload receives the new field.
  if (!Object.hasOwn(po, 'soldtos')) return true;
  return (Array.isArray(po.soldtos) ? po.soldtos : [])
    .some(value => cascadeText(value) === selected);
}

function poOptionsForRow(row) {
  return referenceBalances.filter(po => poMatchesSoldto(po, row?.values?.soldto));
}

function refreshBalances() {
  const registered = new Map(referenceBalances.map(po => [po.key || poKey(po.number), po]));
  draftBalances = new Map();
  if (isPO) {
    for (const row of rows) {
      const key = poKey(row.values.nomor_spb_po);
      if (!key) continue;
      if (!draftBalances.has(key)) draftBalances.set(key, {volume: 0n, tolerance: 0n, used: fixed(registered.get(key)?.quantity_terpakai || '') ?? 0n});
      draftBalances.get(key).volume += fixed(row.values.volume_po) ?? 0n;
      draftBalances.get(key).tolerance += draftTolerance(row);
    }
  } else {
    for (const [key, po] of registered) draftBalances.set(key, {
      volume: fixed(po.volume_po) ?? 0n, used: 0n,
      unitPrice: po.harga_satuan ?? '', pricingStatus: po.pricing_status ?? 'missing',
    });
    for (const row of rows) {
      for (const allocation of invoiceAllocations(row)) {
        const balance = draftBalances.get(poKey(allocation.number));
        if (balance) balance.used += allocation.quantity;
      }
    }
  }
  for (const balance of draftBalances.values()) {
    const excess = balance.used > balance.volume ? balance.used - balance.volume : 0n;
    balance.remaining = excess ? 0n : balance.volume - balance.used;
    if (isPO) {
      const unused = balance.tolerance - excess * (TOLERANCE_SCALE / SCALE);
      balance.remainingTolerance = unused > 0n ? unused : 0n;
      balance.overdrawn = unused < 0n;
    }
  }
}

function draftTolerance(row) {
  const percentage = fixed(row.values.toleransi_qty) ?? 0n;
  return percentage <= 100n * SCALE ? (fixed(row.values.volume_po) ?? 0n) * percentage : 0n;
}

function formatTolerance(value) {
  return localized(decimalFromScaled(value, TOLERANCE_SCALE, 14));
}

function renderPoOptions(row = null) {
  const options = document.getElementById('invoice-po-options');
  if (!options) return;
  options.replaceChildren();
  for (const po of (row ? poOptionsForRow(row) : referenceBalances)) {
    const option = document.createElement('option');
    option.value = po.number;
    option.label = `Volume PO: ${localized(po.volume_po)} ton${po.pricing_status === 'ready' ? ` · Harga/ton Rp${localized(po.harga_satuan)}` : ''}`;
    options.append(option);
  }
}

function syncInvoicePoFromSoldto(input, row) {
  const choices = poOptionsForRow(row);
  const current = referenceBalances.find(po => poKey(po.number) === poKey(row.values.spb));
  if (current && !poMatchesSoldto(current, row.values.soldto)) {
    row.values.spb = '';
    const poInput = input.closest('tr')?.querySelector('[data-field="spb"]');
    if (poInput) poInput.value = '';
  }
  // A Soldto with one PO has an unambiguous source, so fill it immediately.
  if (choices.length === 1 && !poKey(row.values.spb)) {
    row.values.spb = choices[0].number;
    const poInput = input.closest('tr')?.querySelector('[data-field="spb"]');
    if (poInput) poInput.value = choices[0].number;
  }
  renderPoOptions(row);
}

function syncInvoiceSoldtoFromPo(input, row) {
  const selectedPo = referenceBalances.find(po => poKey(po.number) === poKey(row.values.spb));
  if (!selectedPo || !Array.isArray(selectedPo.soldtos)) return;
  const choices = selectedPo.soldtos.filter(value => cascadeText(value));
  if (choices.length === 1 && !cascadeText(row.values.soldto)) {
    row.values.soldto = choices[0];
    const soldtoInput = input.closest('tr')?.querySelector('[data-field="soldto"]');
    if (soldtoInput) soldtoInput.value = choices[0];
  }
}

function renderSoldtoCustomerOptions(options = {}) {
  soldtoOptions = options;
}

function syncPoProject(row, tr = null, soldtoChanged = false) {
  if (!isPO) return;
  const soldto = cascadeText(row.values.soldto);
  const projects = new Map((soldtoOptions.rows || []).filter(source =>
    soldto && cascadeText(source.soldto) === soldto && source.project &&
    ['group', 'name_customer'].every(parent => !cascadeText(row.values[parent]) ||
      cascadeText(source[parent]) === cascadeText(row.values[parent])))
    .map(source => [cascadeText(source.project), source.project]));
  const current = cascadeText(row.values.project);
  if (projects.has(current)) row.values.project = projects.get(current);
  else if (projects.size === 1) row.values.project = projects.values().next().value;
  else if (projects.size > 1 || soldtoChanged) row.values.project = '';
  const input = tr?.querySelector('[data-field="project"]');
  if (input) input.value = row.values.project || '';
}

function syncPoSoldto(row, tr = null) {
  if (!isPO) return;
  const project = cascadeText(row.values.project);
  const candidates = new Map((soldtoOptions.rows || []).filter(source =>
    project && cascadeText(source.project) === project &&
    ['group', 'name_customer'].every(parent => !cascadeText(row.values[parent]) ||
      cascadeText(source[parent]) === cascadeText(row.values[parent])) && cascadeText(source.soldto)
  ).map(source => [cascadeText(source.soldto), source.soldto]));
  const current = cascadeText(row.values.soldto);
  if (candidates.has(current)) row.values.soldto = candidates.get(current);
  else if (candidates.size === 1) row.values.soldto = candidates.values().next().value;
  else if (current && isKnownSoldtoValue('soldto', row.values.soldto)) row.values.soldto = '';
  const input = tr?.querySelector('[data-field="soldto"]');
  if (input) input.value = row.values.soldto || '';
}

function invoiceFilterText(value) {
  return String(value ?? '').normalize('NFKC').toLocaleLowerCase().trim();
}

function invoiceFilterValues(field) {
  return [...new Set(rows.map(row => String(row.values[field] ?? '')))]
    .sort((a, b) => a.localeCompare(b, undefined, {numeric: true, sensitivity: 'base'}));
}

function updateInvoiceFilterSummary(field) {
  const details = document.querySelector(`[data-invoice-filter="${field}"]`);
  if (!details) return;
  const selected = invoiceFilterSelections.get(field);
  const summary = details.querySelector('[data-invoice-filter-summary]');
  summary.textContent = selected === null ? 'Semua' : selected.size ? `${selected.size} dipilih` : '0 dipilih';
  details.classList.toggle('has-selection', selected !== null);
}

function renderInvoiceFilterOptions() {
  const panel = document.getElementById('invoice-filter-panel');
  if (isPO || !panel) return;
  for (const {field} of INVOICE_FILTERS) {
    const options = panel.querySelector(`[data-invoice-filter-options="${field}"]`);
    if (!options) continue;
    const query = invoiceFilterText(invoiceFilterOptionSearch.get(field));
    const selected = invoiceFilterSelections.get(field);
    options.replaceChildren();
    for (const value of invoiceFilterValues(field)) {
      const label = document.createElement('label');
      label.className = 'invoice-filter-option';
      label.hidden = Boolean(query && !invoiceFilterText(value || 'Kosong').includes(query));
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.value = value;
      checkbox.dataset.invoiceFilterField = field;
      checkbox.checked = selected === null || selected.has(value);
      const text = document.createElement('span');
      text.textContent = value || '(Kosong)';
      label.append(checkbox, text);
      options.append(label);
    }
    updateInvoiceFilterSummary(field);
  }
}

function applyInvoiceFilters() {
  const panel = document.getElementById('invoice-filter-panel');
  if (isPO || !panel) return;
  const query = invoiceFilterText(document.getElementById('invoice-filter-search')?.value)
    .split(/\s+/u).filter(Boolean);
  let visible = 0;
  for (const tr of body.querySelectorAll('tr[data-row]')) {
    const row = rows[Number(tr.dataset.row)];
    const matchesSelections = INVOICE_FILTERS.every(({field}) => {
      const selected = invoiceFilterSelections.get(field);
      return selected === null || selected.has(String(row.values[field] ?? ''));
    });
    const searchable = invoiceFilterText(INVOICE_FILTERS
      .map(({field}) => row.values[field] ?? '').join(' '));
    const matchesSearch = query.every(token => searchable.includes(token));
    tr.hidden = !(matchesSelections && matchesSearch);
    if (!tr.hidden) visible++;
  }
  const count = document.getElementById('invoice-filter-count');
  const empty = document.getElementById('invoice-filter-empty');
  if (count) count.textContent = `${visible} dari ${rows.length} baris ditampilkan; total tetap mencakup semua data`;
  if (empty) empty.hidden = visible > 0;
}

function resetInvoiceFilters() {
  for (const {field} of INVOICE_FILTERS) {
    invoiceFilterSelections.set(field, null);
    invoiceFilterOptionSearch.set(field, '');
  }
  const search = document.getElementById('invoice-filter-search');
  if (search) search.value = '';
  document.querySelectorAll('[data-invoice-filter-search]').forEach(input => { input.value = ''; });
  renderInvoiceFilterOptions();
  applyInvoiceFilters();
}

function closeSoldtoMenu() {
  if (!soldtoMenu) return;
  soldtoMenu.hidden = true;
  activeSoldtoButton?.setAttribute('aria-expanded', 'false');
  activeSoldtoInput?.setAttribute('aria-expanded', 'false');
  activeSoldtoInput?.removeAttribute('aria-activedescendant');
  soldtoSearch?.removeAttribute('aria-activedescendant');
  activeSoldtoOption = -1;
  activeSoldtoInput = activeSoldtoButton = null;
}

function populateSoldtoMenu() {
  if (!soldtoMenu || !activeSoldtoInput) return;
  const field = activeSoldtoInput.dataset.field;
  const query = soldtoSearch.value.normalize('NFKC').toLocaleLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ').trim().split(/\s+/u).filter(Boolean);
  const rowIndex = Number(activeSoldtoInput.closest('tr[data-row]')?.dataset.row);
  const row = rows[rowIndex];
  const allOptions = field === 'spb'
    ? poOptionsForRow(row).map(po => ({
      value: po.number,
      label: `${po.number} · Volume ${localized(po.volume_po)} ton${po.pricing_status === 'ready' ? ` · Harga/ton Rp${localized(po.harga_satuan)}` : ''}`,
    }))
    : soldtoOptions[field] || [];
  const parents = (isPO ? {
    group: [], name_customer: ['group'], soldto: ['group', 'name_customer', 'project'],
    project: ['group', 'name_customer', 'soldto']
  } : {
    group: [], name_customer: ['group'], project: ['group', 'name_customer'],
    soldto: ['group', 'name_customer', 'project']
  })[field] || [];
  const sourceRows = Array.isArray(soldtoOptions.rows) ? soldtoOptions.rows : [];
  const allowed = new Set(sourceRows.filter(sourceRow => parents.every(parent =>
    !cascadeText(row?.values[parent]) ||
    cascadeText(sourceRow[parent]) === cascadeText(row.values[parent])))
    .map(sourceRow => cascadeText(sourceRow[field])).filter(Boolean));
  let filteredOptions = parents.length
    ? allOptions.filter(item => allowed.has(cascadeText(item.value)))
    : [...allOptions];
  if (field === 'soldto' && row?.values?.spb) {
    const selectedPo = referenceBalances.find(po => poKey(po.number) === poKey(row.values.spb));
    if (selectedPo && Array.isArray(selectedPo.soldtos)) {
      const poSoldtos = new Set(selectedPo.soldtos.map(cascadeText));
      filteredOptions = filteredOptions.filter(item => poSoldtos.has(cascadeText(item.value)));
      for (const value of selectedPo.soldtos) {
        if (!filteredOptions.some(item => cascadeText(item.value) === cascadeText(value))) {
          filteredOptions.push({value, label: value});
        }
      }
    }
  }
  const matches = filteredOptions.filter(item =>
    query.every(token => String(item.value).normalize('NFKC').toLocaleLowerCase()
      .replace(/[^\p{L}\p{N}]+/gu, ' ').includes(token)));
  soldtoList.replaceChildren();
  activeSoldtoOption = -1;
  activeSoldtoInput.removeAttribute('aria-activedescendant');
  soldtoSearch.removeAttribute('aria-activedescendant');
  if (!matches.length) {
    const empty = document.createElement('div');
    empty.className = 'invoice-soldto-empty';
    empty.textContent = filteredOptions.length
      ? `Tidak ada ${field === 'spb' ? 'PO' : 'nama'} yang cocok. Anda tetap bisa mengisi manual.`
      : field === 'spb' ? 'Belum ada PO yang sesuai dengan SOLDTO ini.'
        : 'Data Soldto Customer belum memiliki pilihan untuk kolom ini.';
    soldtoList.append(empty);
  }
  for (const item of matches) {
    const option = document.createElement('button');
    option.type = 'button';
    option.className = 'invoice-soldto-option';
    option.setAttribute('role', 'option');
    option.id = `invoice-soldto-option-${soldtoList.children.length}`;
    option.setAttribute('aria-selected', 'false');
    option.textContent = item.label || item.value;
    option.addEventListener('pointerdown', event => event.preventDefault());
    option.addEventListener('click', () => {
      const selectedInput = activeSoldtoInput;
      selectedInput.value = item.value;
      selectedInput.dispatchEvent(new Event('input', {bubbles: true}));
      closeSoldtoMenu();
      selectedInput.focus();
    });
    soldtoList.append(option);
  }
}

function soldtoMenuKeydown(event) {
  if (!soldtoMenu || soldtoMenu.hidden) return false;
  if (event.key === 'Escape') {
    event.preventDefault();
    const input = activeSoldtoInput;
    closeSoldtoMenu();
    input.focus();
    return true;
  }
  const options = [...soldtoList.querySelectorAll('[role="option"]')];
  if (event.key === 'Enter' && activeSoldtoOption >= 0) {
    event.preventDefault();
    options[activeSoldtoOption]?.click();
    return true;
  }
  if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return false;
  event.preventDefault();
  if (!options.length) return true;
  activeSoldtoOption = activeSoldtoOption < 0
    ? (event.key === 'ArrowDown' ? 0 : options.length - 1)
    : (activeSoldtoOption + (event.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length;
  options.forEach((option, index) => option.setAttribute('aria-selected', String(index === activeSoldtoOption)));
  const option = options[activeSoldtoOption];
  event.target.setAttribute('aria-activedescendant', option.id);
  option.scrollIntoView({block: 'nearest'});
  return true;
}

function openSoldtoMenu(field, input, button, typing = false) {
  if (!soldtoMenu) {
    soldtoMenu = document.createElement('div');
    soldtoMenu.className = 'invoice-soldto-menu';
    soldtoMenu.hidden = true;
    soldtoSearch = document.createElement('input');
    soldtoSearch.type = 'search';
    soldtoSearch.className = 'invoice-soldto-search';
    soldtoSearch.autocomplete = 'off';
    soldtoSearch.setAttribute('role', 'combobox');
    soldtoSearch.setAttribute('aria-controls', 'invoice-soldto-options');
    soldtoSearch.setAttribute('aria-expanded', 'true');
    soldtoSearch.setAttribute('aria-autocomplete', 'list');
    soldtoSearch.addEventListener('input', populateSoldtoMenu);
    soldtoSearch.addEventListener('keydown', soldtoMenuKeydown);
    soldtoList = document.createElement('div');
    soldtoList.id = 'invoice-soldto-options';
    soldtoList.className = 'invoice-soldto-options';
    soldtoList.setAttribute('role', 'listbox');
    soldtoMenu.append(soldtoSearch, soldtoList);
    document.body.append(soldtoMenu);
    document.addEventListener('pointerdown', event => {
      if (!soldtoMenu.contains(event.target) && !event.target.closest('.invoice-input-with-list')) closeSoldtoMenu();
    });
    document.addEventListener('focusin', event => {
      if (!soldtoMenu.hidden && !soldtoMenu.contains(event.target)
          && !activeSoldtoInput?.closest('.invoice-input-with-list').contains(event.target)) closeSoldtoMenu();
    });
    window.addEventListener('resize', closeSoldtoMenu);
    document.querySelector('.invoice-grid-scroll')?.addEventListener('scroll', closeSoldtoMenu);
  }
  if (!typing && activeSoldtoInput === input && !soldtoMenu.hidden) {
    closeSoldtoMenu();
    return;
  }
  if (activeSoldtoInput && activeSoldtoInput !== input) closeSoldtoMenu();
  activeSoldtoInput = input;
  activeSoldtoButton = button;
  input.setAttribute('aria-expanded', 'true');
  button.setAttribute('aria-expanded', 'true');
  soldtoSearch.value = typing ? input.value : '';
  soldtoSearch.placeholder = `Cari ${LABELS[FIELDS.indexOf(field)]}…`;
  soldtoSearch.setAttribute('aria-label', `Cari pilihan ${LABELS[FIELDS.indexOf(field)]}`);
  soldtoList.setAttribute('aria-label', `Saran ${LABELS[FIELDS.indexOf(field)]}`);
  populateSoldtoMenu();
  const anchor = button.closest('.invoice-input-with-list').getBoundingClientRect();
  const width = Math.min(Math.max(anchor.width, 240), window.innerWidth - 16);
  const height = Math.min(240, window.innerHeight - 24);
  const left = Math.max(8, Math.min(anchor.left, window.innerWidth - width - 8));
  const top = anchor.bottom + height <= window.innerHeight - 8 ? anchor.bottom : Math.max(8, anchor.top - height);
  soldtoMenu.style.left = `${left}px`;
  soldtoMenu.style.top = `${top}px`;
  soldtoMenu.style.width = `${width}px`;
  soldtoMenu.style.maxHeight = `${height}px`;
  soldtoMenu.hidden = false;
  if (!typing) soldtoSearch.focus();
}

function openInvoicePoPicker(input, picker) {
  if (busy || revision === null) return;
  const row = rows[Number(input.closest('tr[data-row]')?.dataset.row)];
  if (!row) return;
  closeSoldtoMenu();
  refreshBalances();
  const currentAllocations = new Map(invoiceAllocations(row).map(item => [poKey(item.number), item.quantity]));
  const choices = poOptionsForRow(row).map(po => {
    const balance = draftBalances.get(poKey(po.number));
    const existing = currentAllocations.get(poKey(po.number)) ?? 0n;
    const available = (balance?.remaining ?? 0n) + existing;
    return {po, available, quantity: existing > 0n ? existing : available,
      enabled: po.pricing_status === 'ready' && available > 0n};
  });
  const selected = new Set(choices.filter(item => item.enabled && currentAllocations.has(poKey(item.po.number))).map(item => poKey(item.po.number)));
  const dialog = document.createElement('dialog');
  dialog.className = 'invoice-po-multiple';
  dialog.setAttribute('aria-labelledby', 'invoice-po-multiple-title');
  dialog.innerHTML = '<div class="invoice-po-multiple-heading"><h2 id="invoice-po-multiple-title">Pilih Nomor SPB / PO</h2><button type="button" class="outline" data-po-cancel>Tutup</button></div><p class="small">Centang satu atau beberapa PO. Setiap PO akan dibuat pada baris tersendiri dengan rincian quantity dan Harga Jual masing-masing.</p><label class="field">Cari PO<input type="search" data-po-search placeholder="Nomor PO"></label><div class="invoice-po-multiple-tools"><button type="button" class="outline" data-po-all>Centang hasil pencarian</button><button type="button" class="outline" data-po-clear>Kosongkan pilihan</button></div><div class="invoice-po-multiple-options" data-po-options></div><div class="invoice-po-multiple-summary" data-po-summary role="status" aria-live="polite"></div><p class="invoice-po-multiple-error" data-po-error role="alert"></p><div class="invoice-po-multiple-actions"><button type="button" class="outline" data-po-cancel>Batal</button><button type="button" class="primary" data-po-apply>Terapkan pilihan</button></div>';
  const search = dialog.querySelector('[data-po-search]');
  const options = dialog.querySelector('[data-po-options]');
  const summary = dialog.querySelector('[data-po-summary]');
  const error = dialog.querySelector('[data-po-error]');
  const apply = dialog.querySelector('[data-po-apply]');
  function matching() {
    const query = cascadeText(search.value);
    return choices.filter(item => cascadeText(item.po.number).includes(query));
  }
  function updateSummary() {
    const entries = choices.filter(item => selected.has(poKey(item.po.number)));
    const quantity = entries.reduce((sum, item) => sum + item.quantity, 0n);
    const amount = entries.reduce((sum, item) => sum + item.quantity * (fixed(item.po.harga_satuan) ?? 0n) * 600n, 0n);
    summary.replaceChildren();
    if (entries.length) {
      const table = document.createElement('table');
      table.className = 'invoice-po-multiple-summary-table';
      const head = table.createTHead().insertRow();
      for (const label of ['SOLDTO', 'NOMOR PO', 'QUANTITY (TON)', 'HARGA JUAL']) {
        const cell = document.createElement('th');
        cell.scope = 'col';
        cell.textContent = label;
        head.append(cell);
      }
      const body = table.createTBody();
      for (const item of entries) {
        const line = body.insertRow();
        const soldto = line.insertCell();
        soldto.textContent = row.values.soldto || (item.po.soldtos || []).join(', ') || '—';
        line.insertCell().textContent = item.po.number;
        const quantityCell = line.insertCell();
        const quantityInput = document.createElement('input');
        quantityInput.className = 'invoice-po-summary-quantity';
        quantityInput.type = 'text';
        quantityInput.inputMode = 'decimal';
        quantityInput.value = localized(decimalFromScaled(item.quantity));
        quantityInput.setAttribute('aria-label', `Quantity tagihan untuk PO ${item.po.number}`);
        quantityInput.addEventListener('change', () => {
          const normalized = normalizeInput(quantityInput.value);
          const parsed = normalized === null || normalized === '' ? null : fixed(normalized);
          if (parsed === null || parsed <= 0n || parsed > item.available) {
            error.textContent = `Quantity PO ${item.po.number} harus lebih dari 0 dan tidak boleh melebihi sisa tersedia ${localized(decimalFromScaled(item.available))} ton.`;
            quantityInput.value = localized(decimalFromScaled(item.quantity));
            return;
          }
          item.quantity = parsed;
          error.textContent = '';
          updateSummary();
        });
        quantityCell.append(quantityInput);
        const itemAmount = item.quantity * (fixed(item.po.harga_satuan) ?? 0n) * 600n;
        line.insertCell().textContent = `Rp${localized(money(itemAmount))}`;
      }
      const foot = table.createTFoot().insertRow();
      const totalLabel = foot.insertCell();
      totalLabel.colSpan = 2;
      totalLabel.textContent = 'TOTAL';
      foot.insertCell().textContent = localized(decimalFromScaled(quantity));
      foot.insertCell().textContent = `Rp${localized(money(amount))}`;
      summary.append(table);
    } else {
      summary.textContent = 'Belum ada PO dipilih.';
    }
    apply.disabled = !entries.length;
  }
  function renderOptions() {
    options.replaceChildren();
    const visible = matching();
    if (!visible.length) {
      const empty = document.createElement('p');
      empty.className = 'small';
      empty.textContent = choices.length ? 'Tidak ada PO yang cocok dengan pencarian.' : 'Belum ada PO yang sesuai dengan SOLDTO pada baris ini.';
      options.append(empty);
    }
    for (const item of visible) {
      const label = document.createElement('div');
      label.className = 'invoice-po-multiple-option';
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.value = item.po.number;
      checkbox.checked = selected.has(poKey(item.po.number));
      checkbox.disabled = !item.enabled;
      const copy = document.createElement('span');
      const title = document.createElement('strong');
      title.textContent = item.po.number;
      const detail = document.createElement('small');
      detail.textContent = item.po.pricing_status !== 'ready'
        ? 'Harga PO belum lengkap atau berbeda. Periksa Monitoring PO.'
        : `Sisa tersedia ${localized(decimalFromScaled(item.available))} ton · Harga/ton Rp${localized(item.po.harga_satuan)}`;
      copy.append(title, detail);
      const quantityLabel = document.createElement('label');
      quantityLabel.className = 'invoice-po-multiple-quantity';
      quantityLabel.append(document.createTextNode('Quantity (ton)'));
      const quantityInput = document.createElement('input');
      quantityInput.type = 'text';
      quantityInput.inputMode = 'decimal';
      quantityInput.value = localized(decimalFromScaled(item.quantity));
      quantityInput.setAttribute('aria-label', `Quantity tagihan untuk PO ${item.po.number}`);
      quantityInput.disabled = !item.enabled;
      quantityLabel.append(quantityInput);
      label.append(checkbox, copy, quantityLabel);
      checkbox.addEventListener('change', () => {
        if (checkbox.checked) selected.add(poKey(item.po.number));
        else selected.delete(poKey(item.po.number));
        error.textContent = '';
        updateSummary();
      });
      quantityInput.addEventListener('change', () => {
        const normalized = normalizeInput(quantityInput.value);
        const quantity = normalized === null || normalized === '' ? null : fixed(normalized);
        if (quantity === null || quantity <= 0n || quantity > item.available) {
          error.textContent = `Quantity PO ${item.po.number} harus lebih dari 0 dan tidak boleh melebihi sisa tersedia ${localized(decimalFromScaled(item.available))} ton.`;
          quantityInput.value = localized(decimalFromScaled(item.quantity));
          return;
        }
        item.quantity = quantity;
        quantityInput.value = localized(decimalFromScaled(quantity));
        error.textContent = '';
        updateSummary();
      });
      options.append(label);
    }
    updateSummary();
  }
  search.addEventListener('input', renderOptions);
  dialog.querySelector('[data-po-all]').addEventListener('click', () => {
    for (const item of matching()) if (item.enabled) selected.add(poKey(item.po.number));
    renderOptions();
  });
  dialog.querySelector('[data-po-clear]').addEventListener('click', () => { selected.clear(); renderOptions(); });
  dialog.querySelectorAll('[data-po-cancel]').forEach(button => button.addEventListener('click', () => dialog.close()));
  apply.addEventListener('click', () => {
    if (busy || !rows.includes(row)) return;
    const entries = choices.filter(item => selected.has(poKey(item.po.number)));
    if (!entries.length) return;
    if (rows.length + entries.length - 1 > MAX_ROWS) {
      error.textContent = `Pilihan ini membutuhkan ${entries.length} baris. Maksimal ${MAX_ROWS} baris per lembar.`;
      return;
    }
    const original = {...row.values};
    if (!cascadeText(original.soldto) && entries.every(item => item.po.soldtos?.length === 1)) {
      const soldtos = new Set(entries.map(item => cascadeText(item.po.soldtos[0])));
      if (soldtos.size === 1) original.soldto = entries[0].po.soldtos[0];
    }
    const index = rows.indexOf(row);
    const separateRows = entries.map(item => ({
      number: item.po.number,
      quantity: decimalFromScaled(item.quantity),
      values: {...original,
        spb: item.po.number,
        quantity: decimalFromScaled(item.quantity),
        sisa_quantity: '', harga_jual: '', harga_per_ton: '',
        po_allocations: [{number: item.po.number, quantity: decimalFromScaled(item.quantity)}]},
    }));
    row.values = separateRows[0].values;
    const newRows = separateRows.slice(1).map(item => ({id: null, attachment: null, values: item.values}));
    rows.splice(index + 1, 0, ...newRows);
    dialog.close();
    renderRows();
    changed();
    message(entries.length > 1
      ? `${entries.length} PO dibuat menjadi baris terpisah. Quantity, sisa PO, Harga Jual, DPP, dan PPN dihitung untuk masing-masing PO; baris TOTAL menjumlahkan semuanya. Klik Simpan untuk menyimpan.`
      : 'PO ditampilkan pada baris tersendiri. Quantity dan nilai dihitung untuk PO tersebut. Klik Simpan untuk menyimpan.');
    focusCell(index, 'quantity');
  });
  dialog.addEventListener('close', () => { picker.setAttribute('aria-expanded', 'false'); dialog.remove(); }, {once: true});
  picker.setAttribute('aria-expanded', 'true');
  document.body.append(dialog);
  renderOptions();
  dialog.showModal();
  search.focus();
}

function createSoldtoPicker(field, input) {
  const picker = document.createElement('button');
  picker.type = 'button';
  picker.className = 'invoice-list-picker';
  const source = field === 'spb' ? 'PO Direct Selling' : 'Data Soldto Customer';
  picker.setAttribute('aria-label', `Pilih ${LABELS[FIELDS.indexOf(field)]} dari ${source}`);
  picker.setAttribute('aria-haspopup', !isPO && field === 'spb' ? 'dialog' : 'listbox');
  picker.setAttribute('aria-expanded', 'false');
  picker.title = `Pilih ${LABELS[FIELDS.indexOf(field)]} dari ${source}`;
  picker.textContent = '▾';
  picker.addEventListener('click', () => {
    if (!isPO && field === 'spb') openInvoicePoPicker(input, picker);
    else openSoldtoMenu(field, input, picker);
  });
  return picker;
}

function createDatePicker(field, input, row) {
  const releaseMonth = field === 'bulan_release';
  const wrapper = document.createElement('span');
  wrapper.className = 'invoice-date-picker-wrap';
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'invoice-date-picker-button';
  button.setAttribute('aria-label', `Pilih ${LABELS[FIELDS.indexOf(field)]} baris`);
  button.title = 'Pilih tanggal dari kalender';
  button.textContent = '▣';
  const picker = document.createElement('input');
  picker.type = releaseMonth ? 'month' : 'date';
  if (picker.type === 'text') picker.type = 'date';
  picker.className = 'invoice-date-picker-native';
  picker.tabIndex = -1;
  if (releaseMonth) {
    const period = row.values[field].trim();
    const named = period.match(/^([a-z]+)[\s/-]+(\d{2}|\d{4})$/i);
    const month = named ? RELEASE_MONTHS.findIndex(label => label.toLowerCase() === named[1].toLowerCase()) + 1 : 0;
    const year = named?.[2].length === 2 ? `20${named[2]}` : named?.[2];
    const iso = month ? `${year}-${String(month).padStart(2, '0')}` : period;
    picker.value = /^\d{4}-(0[1-9]|1[0-2])$/.test(iso) ? iso + (picker.type === 'date' ? '-01' : '') : '';
  } else picker.value = normalizeDate(row.values[field]) || '';
  picker.setAttribute('aria-label', `Pilih ${LABELS[FIELDS.indexOf(field)]} baris`);
  picker.addEventListener('change', () => {
    const [year, month] = picker.value.split('-');
    input.value = releaseMonth && picker.value ? `${RELEASE_MONTHS[Number(month) - 1]}-${year}` : picker.value;
    input.dispatchEvent(new Event('input', {bubbles: true}));
    if (!releaseMonth) input.value = formatDateDisplay(picker.value);
  });
  const openCalendar = () => {
    if (typeof picker.showPicker === 'function') picker.showPicker();
    else picker.focus();
  };
  button.addEventListener('click', openCalendar);
  if (!isPO) input.addEventListener('click', openCalendar);
  wrapper.append(button, picker);
  return wrapper;
}

function updateBalanceCells() {
  for (const tr of body.querySelectorAll('tr[data-row]')) {
    const row = rows[Number(tr.dataset.row)];
    const key = poKey(isPO ? row.values.nomor_spb_po : row.values.spb);
    const balance = draftBalances.get(key);
    if (isPO) {
      const used = tr.querySelector('[data-computed="quantity_terpakai"]');
      const remaining = tr.querySelector('[data-computed="sisa_po"]');
      if (used) used.textContent = localized(decimalFromScaled(balance?.used ?? 0n));
      if (remaining) {
        remaining.textContent = localized(decimalFromScaled(balance?.remaining ?? (fixed(row.values.volume_po) ?? 0n)));
        remaining.classList.toggle('is-overdrawn', Boolean(balance?.overdrawn));
      }
      const tolerance = tr.querySelector('[data-computed="sisa_qty_toleransi"]');
      if (tolerance) tolerance.textContent = formatTolerance(balance?.remainingTolerance ?? draftTolerance(row));
    } else {
      const allocations = invoiceAllocations(row);
      const allocationBalances = allocations.map(item => draftBalances.get(poKey(item.number)));
      const hasAllBalances = allocations.length > 0 && allocationBalances.every(Boolean);
      row.values.sisa_quantity = hasAllBalances
        ? decimalFromScaled(allocationBalances.reduce((sum, item) => sum + item.remaining, 0n)) : '';
      const remaining = tr.querySelector('[data-field="sisa_quantity"]');
      remaining.value = localized(row.values.sisa_quantity);
      remaining.classList.toggle('is-overdrawn', Boolean(balance && balance.remaining < 0n));
      const hint = tr.querySelector('.po-reference-status');
      if (hint) {
        if (allocations.length > 1) {
          hint.textContent = `Gabungan ${allocations.length} PO · Quantity ${localized(row.values.quantity)} ton`;
          hint.classList.toggle('is-missing', !hasAllBalances || !invoicePricingReady(row));
          continue;
        }
        hint.textContent = balance ? (balance.pricingStatus === 'ready'
          ? `Volume: ${localized(decimalFromScaled(balance.volume))} ton · Harga/ton Rp${localized(balance.unitPrice)}`
          : balance.pricingStatus === 'conflict' ? 'Harga PO berbeda. Periksa sumber di Monitoring PO.'
            : 'Harga satuan PO belum lengkap. Isi di Monitoring PO.')
          : key ? 'Nomor PO belum ditemukan' : 'Pilih Nomor SPB/PO';
        hint.classList.toggle('is-missing', Boolean(key && (!balance || balance.pricingStatus !== 'ready')));
      }
    }
  }
}

function message(text, error = false) {
  status.textContent = text;
  status.classList.toggle('is-error', error);
}

function blankRow() {
  return {id: null, values: Object.fromEntries((isPO ? FIELDS : [...FIELDS, 'harga_per_ton']).map(field => [field, '']))};
}

function fixed(value) {
  const text = String(value ?? '');
  if (!/^\d+(?:\.\d{1,6})?$/.test(text)) return text === '' ? 0n : null;
  const [whole, fraction = ''] = text.split('.');
  if (Number(text) > 1e15) return null;
  return BigInt(whole) * SCALE + BigInt(fraction.padEnd(6, '0'));
}

function normalizeInput(raw) {
  let text = raw.trim().replace(/\s/g, '');
  if (isPO) text = text.replace(/^Rp\.?/i, '');
  if (text === '') return '';
  if (text.includes(',')) {
    if (!/^(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{0,6})?$/.test(text)) return null;
    text = text.replaceAll('.', '').replace(',', '.').replace(/\.$/, '');
  } else if ((text.match(/\./g) || []).length > 1 || /^\d{1,3}\.\d{3}$/.test(text)) {
    if (!/^\d{1,3}(?:\.\d{3})+$/.test(text)) return null;
    text = text.replaceAll('.', '');
  }
  if (fixed(text) === null) return null;
  return text;
}

function normalizeDate(raw) {
  const value = raw.trim();
  if (!value) return '';
  let iso = value;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) {
    const match = value.match(/^(\d{1,2})[\s./-]+([a-z]+|\d{1,2})[\s./-]+(\d{4}|\d{2})$/i);
    if (!match) return null;
    const months = {jan: 1, januari: 1, january: 1, feb: 2, februari: 2, february: 2, mar: 3, maret: 3, march: 3,
      apr: 4, april: 4, mei: 5, may: 5, jun: 6, juni: 6, june: 6, jul: 7, juli: 7, july: 7, agu: 8, agt: 8, agustus: 8,
      aug: 8, august: 8, sep: 9, september: 9, okt: 10, oktober: 10, oct: 10, october: 10, nov: 11, november: 11,
      des: 12, desember: 12, dec: 12, december: 12};
    const month = months[match[2].toLowerCase()] || Number(match[2]);
    const year = match[3].length === 2 ? `20${match[3]}` : match[3];
    iso = `${year}-${String(month).padStart(2, '0')}-${match[1].padStart(2, '0')}`;
  }
  const date = new Date(`${iso}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === iso ? iso : null;
}

function formatDateDisplay(value) {
  const iso = normalizeDate(value);
  if (!iso) return String(value || '');
  const [year, month, day] = iso.split('-');
  return `${day}-${month}-${year}`;
}

function normalizeCell(field, raw) {
  if (field === 'wapu_status') {
    const value = String(raw ?? '').toUpperCase().replace(/-/gu, ' ').replace(/\s+/gu, ' ').trim();
    const aliases = {'': '', '1': 'WAPU', WAPU: 'WAPU', 'WAPU 1': 'WAPU',
      '0': 'NON WAPU', NONWAPU: 'NON WAPU', 'NON WAPU': 'NON WAPU',
      'NONWAPU 0': 'NON WAPU', 'NON WAPU 0': 'NON WAPU'};
    return Object.hasOwn(aliases, value) ? aliases[value] : null;
  }
  if (field === 'toleransi_qty') {
    const value = normalizeInput(raw);
    return Number(value) > 100 ? null : value;
  }
  return NUMERIC.includes(field) ? normalizeInput(raw) : DATES.includes(field) ? normalizeDate(raw) : raw;
}

function decimalFromScaled(value, scale = SCALE, precision = 6, trim = true) {
  const sign = value < 0n ? '-' : '';
  if (value < 0n) value = -value;
  const whole = value / scale;
  let fraction = String(value % scale).padStart(precision, '0');
  if (trim) fraction = fraction.replace(/0+$/, '');
  return sign + String(whole) + (fraction ? '.' + fraction : '');
}

function localized(canonical) {
  if (canonical === '') return '';
  const [whole, fraction] = String(canonical).split('.');
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, '.') + (fraction ? ',' + fraction : '');
}

function money(numerator) {
  const cents = (numerator * 100n + DENOMINATOR / 2n) / DENOMINATOR;
  return decimalFromScaled(cents, 100n, 2, false);
}

function calculate(row) {
  if (isPO) {
    const volume = fixed(row.values.volume_po) ?? 0n;
    const price = fixed(row.values.harga_satuan) ?? 0n;
    const total = volume * price;
    return {volume_po: volume, harga_satuan: price * SCALE * 600n,
      ...Object.fromEntries(Object.entries(FACTORS).map(([key, factor]) => [key, total * factor]))};
  }
  const quantity = fixed(row.values.quantity) ?? 0n;
  const sisa = fixed(row.values.sisa_quantity) ?? 0n;
  const allocations = invoiceAllocations(row);
  const total = allocations.reduce((sum, item) => {
    const source = draftBalances.get(poKey(item.number));
    const unit = source?.pricingStatus === 'ready' ? fixed(source.unitPrice) ?? 0n : 0n;
    return sum + item.quantity * unit;
  }, 0n);
  const pph = normalizeCell('wapu_status', row.values.wapu_status) === 'NON WAPU' ? 0n : FACTORS.pph;
  const factors = {...FACTORS, pph, tagihan_wapu: 550n - pph,
    tagihan_wapu_ppn: FACTORS.nilai_piutang - pph, tagihan_wapu_dpp_ppn: FACTORS.dpp + FACTORS.ppn - pph};
  return {quantity, sisa_quantity: sisa, ...Object.fromEntries(Object.entries(factors).map(([key, factor]) => [key, total * factor]))};
}

function updateRow(tr, row) {
  const computed = calculate(row);
  if (isPO) {
    const volume = fixed(row.values.volume_po);
    const percent = fixed(row.values.toleransi_qty);
    tr.querySelector('[data-computed="qty_toleransi"]').textContent =
      row.values.volume_po !== '' && row.values.toleransi_qty && volume !== null && percent !== null && percent <= 100n * SCALE
        ? formatTolerance(draftTolerance(row))
        : '';
  }
  const source = !isPO ? draftBalances.get(poKey(row.values.spb)) : null;
  const ready = isPO || invoicePricingReady(row);
  if (!isPO) {
    const total = tr.querySelector('[data-field="harga_jual"]');
    const unit = tr.querySelector('[data-field="harga_per_ton"]');
    total.readOnly = true;
    unit.readOnly = true;
    if (ready) {
      total.value = localized(money(computed.harga_jual));
      unit.value = invoiceAllocations(row).length === 1 ? localized(source.unitPrice) : '';
      unit.title = invoiceAllocations(row).length === 1 ? unit.title : 'Harga Jual dihitung dari rincian harga setiap PO.';
      row.values.harga_jual = money(computed.harga_jual);
      row.values.harga_per_ton = invoiceAllocations(row).length === 1 ? source.unitPrice : '';
    } else {
      total.value = '';
      unit.value = '';
    }
  }
  for (const output of tr.querySelectorAll('output[data-computed]')) {
    if (Object.hasOwn(FACTORS, output.dataset.computed)) output.textContent = ready ? localized(money(computed[output.dataset.computed])) : '';
  }
}

function updateTotals() {
  const keys = isPO ? [...VOLUMES, 'harga_satuan', ...Object.keys(FACTORS)] : [...VOLUMES, ...Object.keys(FACTORS)];
  const totals = Object.fromEntries(keys.map(key => [key, 0n]));
  for (const row of rows) {
    const computed = calculate(row);
    for (const key of Object.keys(totals)) totals[key] += computed[key];
  }
  if (!isPO) {
    totals.sisa_quantity = 0n;
    const referenced = new Set(rows.flatMap(row => invoiceAllocations(row)
      .map(allocation => poKey(allocation.number))).filter(Boolean));
    for (const key of referenced) totals.sisa_quantity += draftBalances.get(key)?.remaining ?? 0n;
  }
  for (const cell of element('total').querySelectorAll('[data-total]')) {
    const key = cell.dataset.total;
    if (!Object.hasOwn(totals, key)) continue;
    cell.textContent = localized(VOLUMES.includes(key) ? decimalFromScaled(totals[key]) : money(totals[key]));
  }
  if (isPO) {
    const used = [...draftBalances.values()].reduce((sum, po) => sum + po.used, 0n);
    const remaining = [...draftBalances.values()].reduce((sum, po) => sum + po.remaining, 0n)
      + rows.filter(row => !poKey(row.values.nomor_spb_po)).reduce((sum, row) => sum + (fixed(row.values.volume_po) ?? 0n), 0n);
    const usedCell = element('total').querySelector('[data-total="quantity_terpakai"]');
    const remainingCell = element('total').querySelector('[data-total="sisa_po"]');
    if (usedCell) usedCell.textContent = localized(decimalFromScaled(used));
    if (remainingCell) remainingCell.textContent = localized(decimalFromScaled(remaining));
    const toleranceCell = element('total').querySelector('[data-total="sisa_qty_toleransi"]');
    if (toleranceCell) {
      const grouped = [...draftBalances.values()].reduce((sum, po) => sum + po.remainingTolerance, 0n);
      const ungrouped = rows.filter(row => !poKey(row.values.nomor_spb_po))
        .reduce((sum, row) => sum + draftTolerance(row), 0n);
      toleranceCell.textContent = formatTolerance(grouped + ungrouped);
    }
  }
}

function setBusy(value) {
  busy = value;
  sheet.setAttribute('aria-busy', String(value));
  for (const input of sheet.querySelectorAll('input, textarea, button, select')) input.disabled = value || (revision === null && input.id !== `${prefix}-reload`);
  if (isPO) {
    const excelFile = element('import-file');
    const pdfFile = document.getElementById('po-import-pdf-file');
    const pdfButton = document.getElementById('po-import-pdf');
    element('import').disabled = value || revision === null || !excelFile?.files?.length;
    if (pdfButton) pdfButton.disabled = value || revision === null || !pdfFile?.files?.length;
  }
  updatePoSelection();
}

function updatePoSelection() {
  const selectAll = document.getElementById('po-select-all');
  const removeSelected = document.getElementById('po-delete-selected');
  if (!selectAll || !removeSelected) return;
  const count = selectedPoRows.size;
  selectAll.checked = rows.length > 0 && count === rows.length;
  selectAll.indeterminate = count > 0 && count < rows.length;
  removeSelected.disabled = busy || revision === null || count === 0;
  removeSelected.textContent = count ? `Hapus pilihan (${count})` : 'Hapus pilihan';
}

function changed() {
  dirty = true;
  window.sigSetUnsavedChanges?.('invoice-items', true);
  message(`Ada perubahan belum disimpan. Klik Simpan untuk menyimpan ${isPO ? 'PO Direct Selling' : 'data tagihan'}.`);
}

function createInput(field, index, row) {
  const input = document.createElement(field === 'wapu_status' ? 'select' : field === 'no_referensi' ? 'textarea' : 'input');
  if (field === 'wapu_status') {
    for (const value of ['', 'WAPU', 'NON WAPU']) {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = value === 'WAPU' ? 'WAPU - 1' : value === 'NON WAPU' ? 'NONWAPU - 0' : 'Pilih status';
      input.append(option);
    }
  } else if (field !== 'no_referensi') input.type = 'text';
  input.dataset.field = field;
  if (field === 'top') {
    input.inputMode = 'numeric';
    input.setAttribute('list', 'po-top-options');
  }
  input.dataset.gridCol = field === 'harga_per_ton' ? 11 : CLIPBOARD_FIELDS.indexOf(field) + 1;
  input.maxLength = field === 'no_referensi' ? 20000 : NUMERIC.includes(field) ? 40 : 500;
  if (field === 'no_referensi') {
    input.rows = 3;
    input.className = 'invoice-reference-input';
    input.placeholder = 'Tempel daftar nomor di sini\nSatu nomor per baris';
    input.spellcheck = false;
  }
  input.setAttribute('aria-label', `${field === 'harga_per_ton' ? 'Harga per ton' : LABELS[FIELDS.indexOf(field)]} baris ${index + 1}`);
  if (NUMERIC.includes(field)) {
    input.inputMode = 'decimal';
    input.className = 'invoice-numeric';
    input.value = localized(row.values[field] || '');
    input.setAttribute('aria-invalid', String(fixed(row.values[field]) === null));
  } else input.value = CALENDAR_FIELDS.includes(field) && field !== 'bulan_release'
    ? formatDateDisplay(row.values[field]) : row.values[field] || '';
  if (CALENDAR_FIELDS.includes(field)) {
    input.classList.add('invoice-date-input');
    input.inputMode = 'numeric';
    input.placeholder = field === 'bulan_release' ? 'Pilih bulan' : 'DD-MM-YYYY';
    if (field !== 'bulan_release') input.setAttribute('aria-invalid', String(normalizeDate(row.values[field]) === null));
  }
  if (!isPO && CALENDAR_FIELDS.includes(field)) input.readOnly = true;
  if (field === 'harga_jual') input.dataset.computed = 'harga_jual';
  if (!isPO && ['harga_jual', 'harga_per_ton'].includes(field)) {
    input.readOnly = true;
    input.title = 'Otomatis dari Harga Satuan Monitoring PO berdasarkan Nomor SPB/PO.';
  }
  if (!isPO && field === 'sisa_quantity') {
    input.readOnly = true;
    input.dataset.computed = 'sisa_quantity';
    input.title = 'Volume PO dikurangi total quantity tagihan untuk Nomor SPB/PO yang sama.';
  }
  if (!isPO && field === 'quantity' && invoiceAllocations(row).length > 1) {
    input.readOnly = true;
    input.title = 'Quantity gabungan mengikuti rincian PO yang dipilih. Ubah pilihan PO untuk mengubah Quantity.';
  }
  if (!isPO && field === 'spb') input.setAttribute('list', 'invoice-po-options');
  if (!isPO && field === 'spb') {
    input.addEventListener('focus', () => renderPoOptions(row));
    input.addEventListener('click', () => renderPoOptions(row));
  }
  if (CUSTOMER_PICKER_FIELDS.includes(field)) {
    input.placeholder = 'Ketik untuk mencari';
    input.autocomplete = 'off';
    input.setAttribute('role', 'combobox');
    input.setAttribute('aria-autocomplete', 'list');
    input.setAttribute('aria-controls', 'invoice-soldto-options');
    input.setAttribute('aria-expanded', 'false');
  }
  input.addEventListener('input', () => {
    if (!isPO && INVOICE_DERIVED.includes(field)) return;
    const previousValue = row.values[field] || '';
    const value = normalizeCell(field, input.value);
    row.values[field] = value === null ? input.value : value;
    if (!isPO && field === 'spb') delete row.values.po_allocations;
    input.setAttribute('aria-invalid', String(value === null));
    if (DATES.includes(field)) {
      const picker = input.closest('td')?.querySelector('.invoice-date-picker-native');
      if (picker) picker.value = normalizeDate(row.values[field]) || '';
    }
    if (!isPO && field === 'soldto') syncInvoicePoFromSoldto(input, row);
    if (!isPO && field === 'spb') syncInvoiceSoldtoFromPo(input, row);
    const children = ((isPO ? {
      group: ['name_customer', 'soldto', 'project'],
      name_customer: ['soldto', 'project'], soldto: ['project'], project: ['soldto']
    } : SOLDTO_CASCADE_CHILDREN)[field] || [])
      .filter(child => CUSTOMER_PICKER_FIELDS.includes(child));
    if (children.length
        && cascadeText(previousValue) !== cascadeText(row.values[field])) {
      for (const child of children) {
        // Keep free-form legacy/manual entries intact. Values selected from
        // Data Soldto Customer are cleared so the row remains consistent
        // with the newly selected parent.
        if (!isPO && !isKnownSoldtoValue(child, row.values[child])) continue;
        if (isPO && child === 'soldto' && soldtoOptions.rows?.some(source =>
          cascadeText(source.soldto) === cascadeText(row.values.soldto) &&
          ['group', 'name_customer'].every(parent =>
            !cascadeText(row.values[parent]) || cascadeText(source[parent]) === cascadeText(row.values[parent])) &&
          (!cascadeText(row.values.project) || cascadeText(source.project) === cascadeText(row.values.project))
        )) continue;
        row.values[child] = '';
        const childInput = input.closest('tr')?.querySelector(`[data-field="${child}"]`);
        if (childInput) {
          childInput.value = '';
          childInput.setAttribute('aria-invalid', 'false');
        }
      }
    }
    if (isPO && ['group', 'name_customer', 'soldto', 'project'].includes(field)) {
      syncPoProject(row, input.closest('tr'), field === 'soldto' &&
        cascadeText(previousValue) !== cascadeText(row.values.soldto));
      syncPoSoldto(row, input.closest('tr'));
    }
    changed();
    refreshBalances();
    updateRow(input.closest('tr'), row);
    updateBalanceCells();
    updateTotals();
    if (CUSTOMER_PICKER_FIELDS.includes(field)) {
      if (isPO && field === 'project') {
        const soldtoInput = input.closest('tr')?.querySelector('[data-field="soldto"]');
        if (soldtoInput) {
          openSoldtoMenu('soldto', soldtoInput,
            soldtoInput.parentElement.querySelector('.invoice-list-picker'), true);
        }
      } else {
        openSoldtoMenu(field, input, input.parentElement.querySelector('.invoice-list-picker'), true);
      }
    }
  });
  input.addEventListener('blur', () => {
    if (!isPO && ['harga_jual', 'harga_per_ton'].includes(field)) return;
    if (NUMERIC.includes(field) && fixed(row.values[field]) !== null) input.value = localized(row.values[field]);
    if (DATES.includes(field) && normalizeDate(row.values[field]) !== null) input.value = formatDateDisplay(row.values[field]);
    if (!isPO && INVOICE_FILTERS.some(filter => filter.field === field)) {
      renderInvoiceFilterOptions();
      applyInvoiceFilters();
    }
  });
  input.addEventListener('keydown', event => {
    if (activeSoldtoInput === input && soldtoMenuKeydown(event)) return;
    if (field === 'no_referensi' && !event.ctrlKey && !event.metaKey) return;
    navigateCell(event, index, field);
  });
  input.addEventListener('paste', event => pasteCells(event, index, field));
  return input;
}

function createPoAttachmentCell(row) {
  const cell = document.createElement('td');
  cell.className = 'po-attachment-cell';
  if (row.id === null) {
    cell.textContent = 'Simpan baris untuk unggah';
    return cell;
  }
  const url = new URL(`attachment/${row.id}`, new URL(sheet.dataset.url, document.baseURI));
  const canUpload = sheet.dataset.readOnly !== 'true';
  if (!canUpload && !row.attachment) {
    cell.textContent = '—';
    return cell;
  }
  const menu = document.createElement('select');
  menu.className = 'po-attachment-select';
  menu.setAttribute('aria-label', `File SPB/PO baris ${rows.indexOf(row) + 1}`);
  menu.add(new Option('Pilih tindakan', ''));
  const showAttachment = () => {
    menu.length = 1;
    if (canUpload) menu.add(new Option('Unggah', 'upload'));
    if (row.attachment) {
      menu.add(new Option('Unduh', 'download'));
      menu.add(new Option('Lihat', 'view'));
      menu.add(new Option('Cetak', 'print'));
    }
    menu.title = row.attachment || '';
  };
  const picker = document.createElement('input');
  if (canUpload) {
    picker.type = 'file';
    picker.hidden = true;
    picker.addEventListener('change', async () => {
      const file = picker.files[0];
      picker.value = '';
      if (!file || busy) return;
      if (file.size > 10 * 1024 * 1024) {
        message('Ukuran file bukti maksimal 10 MB.', true);
        return;
      }
      if (row.attachment && !window.confirm('Ganti file bukti yang sudah ada?')) return;
      const data = new FormData();
      data.set('csrf', sheet.dataset.csrf);
      data.set('attachment', file);
      setBusy(true);
      try {
        const result = await requestState(url.href, {method: 'POST', body: data});
        row.attachment = result.attachment;
        showAttachment();
        message(dirty ? 'Bukti tersimpan. Perubahan tabel masih perlu disimpan.' : 'Bukti berhasil diunggah.');
      } catch (error) {
        message(error.message, true);
      } finally {
        setBusy(false);
      }
    });
    cell.append(picker);
  }
  menu.addEventListener('change', () => {
    const action = menu.value;
    menu.value = '';
    if (busy) return;
    if (action === 'upload') picker.click();
    else if (action === 'download') window.SIGTransfers.download(url.href, row.attachment?.filename || 'Bukti tagihan');
    else if (action === 'view' || action === 'print') {
      const target = new URL(url);
      target.searchParams.set('mode', action);
      window.open(target.href, '_blank', 'noopener');
    }
  });
  showAttachment();
  cell.append(menu);
  return cell;
}

function renderRows() {
  closeSoldtoMenu();
  refreshBalances();
  body.replaceChildren();
  rows.forEach((row, index) => {
    syncPoProject(row);
    syncPoSoldto(row);
    const tr = document.createElement('tr');
    tr.dataset.row = index;
    const number = document.createElement('td');
    number.className = 'invoice-row-number';
    number.textContent = index + 1;
    tr.append(number);
    for (const field of FIELDS) {
      const cell = document.createElement('td');
      const input = createInput(field, index, row);
      if (CUSTOMER_PICKER_FIELDS.includes(field) || (!isPO && field === 'spb')) {
        const control = document.createElement('div');
        control.className = 'invoice-input-with-list';
        control.append(input, createSoldtoPicker(field, input));
        cell.append(control);
      } else cell.append(input);
      if (CALENDAR_FIELDS.includes(field)) cell.append(createDatePicker(field, input, row));
      if (!isPO && field === 'spb') {
        const hint = document.createElement('small');
        hint.className = 'po-reference-status';
        cell.append(hint);
      }
      if (field === 'harga_jual') {
        const label = document.createElement('label');
        label.className = 'invoice-unit-price';
        label.append('Harga PO/ton ', createInput('harga_per_ton', index, row));
        cell.append(label);
      }
      tr.append(cell);
      if (field === 'toleransi_qty') {
        const resultCell = document.createElement('td');
        resultCell.className = 'invoice-calculated';
        const result = document.createElement('output');
        result.dataset.computed = 'qty_toleransi';
        result.setAttribute('aria-label', `Qty Toleransi baris ${index + 1}`);
        resultCell.append(result);
        tr.append(resultCell);
      }
    }
    for (const field of (isPO ? Object.keys(FACTORS) : Object.keys(FACTORS).slice(1))) {
      const cell = document.createElement('td');
      cell.className = 'invoice-calculated';
      const output = document.createElement('output');
      output.dataset.computed = field;
      output.setAttribute('aria-label', `${field === 'tagihan_wapu_ppn' ? 'Nilai Piutang (Tagihan)' : field} baris ${index + 1}`);
      cell.append(output);
      tr.append(cell);
    }
    if (isPO) {
      for (const field of ['quantity_terpakai', 'sisa_po', 'sisa_qty_toleransi']) {
        const cell = document.createElement('td');
        cell.className = 'invoice-calculated';
        const output = document.createElement('output');
        output.dataset.computed = field;
        output.setAttribute('aria-label', `${field} baris ${index + 1}`);
        cell.append(output);
        tr.append(cell);
      }
    }
    if (isPO) tr.append(createPoAttachmentCell(row));
    const actions = document.createElement('td');
    actions.className = 'invoice-row-actions';
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'delete';
    remove.dataset.deleteRow = index;
    remove.textContent = 'Hapus';
    remove.setAttribute('aria-label', `Hapus baris ${index + 1}`);
    remove.addEventListener('click', () => {
      if (row.id !== null && !window.confirm(`Hapus baris ${index + 1}? Klik Simpan untuk menyimpan penghapusan.`)) return;
      selectedPoRows.delete(row);
      rows.splice(index, 1);
      if (!rows.length) rows.push(blankRow());
      renderRows();
      changed();
    });
    if (isPO && sheet.dataset.readOnly !== 'true') {
      const menu = document.createElement('ul');
      menu.className = 'po-attachment-menu';
      const selection = document.createElement('input');
      selection.type = 'checkbox';
      selection.dataset.poSelectRow = index;
      selection.checked = selectedPoRows.has(row);
      selection.setAttribute('aria-label', `Pilih PO baris ${index + 1}`);
      selection.addEventListener('change', () => {
        if (selection.checked) selectedPoRows.add(row);
        else selectedPoRows.delete(row);
        updatePoSelection();
      });
      const edit = document.createElement('button');
      edit.type = 'button';
      edit.className = 'outline';
      edit.textContent = 'Edit';
      edit.setAttribute('aria-label', `Edit PO baris ${index + 1}`);
      edit.addEventListener('click', () => focusCell(index, 'nomor_spb_po'));
      for (const control of [edit, remove, selection]) {
        const item = document.createElement('li');
        item.append(control);
        menu.append(item);
      }
      actions.append(menu);
    } else if (!isPO) {
      actions.append(remove);
    }
    tr.append(actions);
    body.append(tr);
    updateRow(tr, row);
  });
  updateBalanceCells();
  updateTotals();
  renderInvoiceFilterOptions();
  applyInvoiceFilters();
  updatePoSelection();
}

function focusCell(index, field) {
  const input = body.querySelector(`tr[data-row="${index}"] [data-field="${field}"]`);
  if (input) { input.focus(); input.select(); }
}

function navigateCell(event, index, field) {
  if (field === 'wapu_status' && ['ArrowDown', 'ArrowUp'].includes(event.key)) return;
  if (event.key === 'Enter' || event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault();
    const target = index + (event.key === 'ArrowUp' || (event.key === 'Enter' && event.shiftKey) ? -1 : 1);
    if (target >= rows.length && rows.length < MAX_ROWS) { rows.push(blankRow()); renderRows(); }
    focusCell(target, field);
  }
}

function parseTSV(text) {
  const result = [], row = [];
  let value = '', quoted = false;
  for (let i = 0; i < text.length; i++) {
    const character = text[i];
    if (character === '"' && (quoted || value === '')) {
      if (quoted && text[i + 1] === '"') { value += '"'; i++; }
      else quoted = !quoted;
    } else if (!quoted && (character === '\t' || character === '\n' || character === '\r')) {
      row.push(value); value = '';
      if (character !== '\t') {
        if (character === '\r' && text[i + 1] === '\n') i++;
        result.push(row.splice(0));
      }
    } else value += character;
  }
  row.push(value);
  if (row.some(cell => cell !== '')) result.push(row);
  return result;
}

function pasteCells(event, startRow, field) {
  const text = event.clipboardData?.getData('text/plain');
  if (field === 'no_referensi' && text) {
    event.preventDefault();
    const input = event.target;
    const value = parseTSV(text).flat().map(part => part.trim()).filter(Boolean).join('\n');
    const start = input.selectionStart;
    const end = input.selectionEnd;
    if (input.value.length - (end - start) + value.length > 20000) {
      message('No Referensi maksimal 20.000 karakter. Kurangi daftar yang ditempel.', true);
      return;
    }
    input.setRangeText(value, start, end, 'end');
    input.dispatchEvent(new Event('input', {bubbles: true}));
    return;
  }
  if (!text || !/[\t\r\n]/.test(text)) return;
  event.preventDefault();
  const pasted = parseTSV(text);
  if (pasted.length + startRow > MAX_ROWS) { message('Maksimal 500 baris. Tempel data dalam jumlah lebih kecil.', true); return; }
  while (rows.length < pasted.length + startRow) rows.push(blankRow());
  const startCol = field === 'harga_per_ton' ? 23 : CLIPBOARD_FIELDS.indexOf(field) + 1;
  pasted.forEach((cells, offset) => {
    const numericNo = /^\d+$/.test(cells[0]);
    const oldPoRow = isPO && field === 'soldto' && numericNo && cells.length >= 13;
    const includesNo = oldPoRow || (numericNo && startCol === 1 && cells.length >= (isPO ? 21 : 20));
    // Older invoice exports begin with No + Nomor Surat/NPO, before the
    // three customer description columns were added to the worksheet.
    const legacyNo = !isPO && field === 'nomor_surat_npo' && numericNo && [17, 18].includes(cells.length);
    const columnStart = includesNo ? 0 : startCol;
    const legacyPo = oldPoRow && (cells.length <= 15 ||
      (cells.length === 16 && normalizeCell('toleransi_qty', cells[9] || '') === null));
    if (legacyPo && [13, 15].includes(cells.length)) {
      cells = [...cells.slice(0, 5), rows[startRow + offset].values.top || '', ...cells.slice(5)];
    }
    if (legacyPo) {
      cells = [...cells.slice(0, 9), rows[startRow + offset].values.toleransi_qty || '', '', ...cells.slice(9)];
    }
    if (oldPoRow) {
      const {group, name_customer} = rows[startRow + offset].values;
      cells = [cells[0], group, name_customer, ...cells.slice(1)];
    }
    // Previous PO exports have no Project column. Keep their later cells aligned.
    const withoutProject = isPO && (oldPoRow || (includesNo && cells.length === 21));
    if (withoutProject) {
      cells = [...cells.slice(0, 4), '', ...cells.slice(4)];
    }
    if (isPO && (withoutProject || (includesNo && cells.length === 22))) {
      cells = [...cells.slice(0, 5), '', ...cells.slice(5)];
    }
    if (legacyNo) cells = cells.slice(1);
    if (!isPO && includesNo && (cells.length === 20 ||
        (cells.length === 21 && !['WAPU', 'NON WAPU'].includes(normalizeCell('wapu_status', cells[4]))))) {
      cells = [...cells.slice(0, 4), '', ...cells.slice(4)];
    }
    if (!isPO && includesNo && cells.length === 22) {
      cells = [...cells.slice(0, 21), '', ...cells.slice(21)];
    }
    if (!isPO && includesNo && !legacyNo && cells.length === 23) {
      cells = [...cells.slice(0, 10), '', ...cells.slice(10)];
    }
    if (!isPO && !includesNo && startCol === 1 && [14, 22].includes(cells.length)) {
      cells = [...cells.slice(0, 9), '', ...cells.slice(9)];
    }
    cells.forEach((raw, column) => {
      const gridCol = columnStart + column;
      const key = !isPO && gridCol === 23 ? 'harga_per_ton' : CLIPBOARD_FIELDS[gridCol - 1];
      if (!key) return;
      if (!isPO && INVOICE_DERIVED.includes(key)) return;
      const value = normalizeCell(key, raw);
      rows[startRow + offset].values[key] = value === null ? raw : value;
    });
  });
  renderRows();
  changed();
  focusCell(startRow, field);
}

async function requestState(url, options = {}) {
  const response = await window.SIGTransfers.fetch(url, options);
  if (response.redirected) throw new Error('Sesi berakhir. Muat ulang halaman dan masuk kembali.');
  if (!response.headers.get('content-type')?.includes('application/json')) {
    const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
    throw new Error(doc.querySelector('main p, p')?.textContent || 'Data tidak dapat diproses. Coba lagi.');
  }
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Data tidak dapat disimpan. Muat ulang untuk memeriksa versi terbaru.');
  return result;
}

function applyState(state) {
  selectedPoRows.clear();
  revision = state.revision;
  crossRevision = isPO ? state.invoice_revision ?? null : state.po_revision ?? null;
  referenceBalances = state.po_balances || [];
  renderSoldtoCustomerOptions(state.soldto_options || []);
  rows = state.rows.map(row => ({id: row.id, attachment: row.attachment, values: {...blankRow().values, ...row.values}}));
  if (!rows.length) rows = Array.from({length: 5}, blankRow);
  dirty = false;
  window.sigSetUnsavedChanges?.('invoice-items', false);
  renderRows();
  renderPoOptions();
}

async function loadSheet() {
  if (busy || (dirty && !window.confirm('Muat ulang dan batalkan perubahan yang belum disimpan?'))) return;
  sheet.setAttribute('data-skeleton-loading', '');
  setBusy(true);
  try {
    applyState(await requestState(sheet.dataset.url));
    message('Data siap diisi. Klik sel untuk mengedit, lalu tekan Simpan.');
  } catch (error) { message(error.message, true); }
  finally {
    sheet.removeAttribute('data-skeleton-loading');
    setBusy(false);
  }
}

function validatePriceSources() {
  if (isPO) return true;
  for (let index = 0; index < rows.length; index++) {
    const row = rows[index];
    if ((fixed(row.values.quantity) ?? 0n) <= 0n) continue;
    const source = draftBalances.get(poKey(row.values.spb));
    if (source?.pricingStatus !== 'ready') {
      message(`Baris ${index + 1}: pilih Nomor SPB/PO dengan Harga Satuan yang sudah lengkap dan sama di Monitoring PO.`, true);
      focusCell(index, 'spb');
      return false;
    }
  }
  return true;
}

async function saveSheet() {
  if (busy || revision === null) return false;
  if (!validatePriceSources()) return false;
  for (let i = 0; i < rows.length; i++) {
    if (isPO && Number(rows[i].values.toleransi_qty) > 100) {
      message(`Toleransi Qty pada baris ${i + 1} harus antara 0 dan 100.`, true);
      focusCell(i, 'toleransi_qty');
      return false;
    }
    for (const field of NUMERIC) {
      if (!isPO && INVOICE_DERIVED.includes(field)) continue;
      if (fixed(rows[i].values[field]) === null) {
        message(`Periksa angka pada baris ${i + 1}. Gunakan koma untuk desimal dan maksimal 6 angka desimal.`, true);
        focusCell(i, field);
        return false;
      }
    }
    for (const field of DATES) {
      if (normalizeDate(rows[i].values[field]) === null) {
        message(`Periksa tanggal pada baris ${i + 1}. Contoh: 10 Mei 2026 atau 2026-05-10.`, true);
        focusCell(i, field);
        return false;
      }
    }
  }
  setBusy(true);
  const data = new FormData();
  data.set('csrf', sheet.dataset.csrf);
  data.set('revision', revision);
  data.set('workspace', sheet.dataset.workspace || 'default');
  if (crossRevision !== null) data.set(isPO ? 'invoice_revision' : 'po_revision', crossRevision);
  data.set('rows', JSON.stringify(rows));
  try {
    applyState(await requestState(sheet.dataset.saveUrl, {method: 'POST', body: data}));
    message(isPO ? 'PO Direct Selling berhasil disimpan.' : 'Data tagihan berhasil disimpan.');
    return true;
  } catch (error) { message(error.message, true); return false; }
  finally { setBusy(false); }
}

element('add-row').addEventListener('click', () => {
  if (rows.length >= MAX_ROWS) { message('Maksimal 500 baris per lembar.', true); return; }
  rows.push(blankRow()); renderRows(); changed(); focusCell(rows.length - 1, FIELDS[0]);
});
element('save').addEventListener('click', saveSheet);
element('reload').addEventListener('click', loadSheet);
document.getElementById('po-print')?.addEventListener('click', () => window.print());
const poGuideToggle = document.getElementById('po-guide-toggle');
const poGuidePanel = document.getElementById('po-guide-panel');
if (poGuideToggle && poGuidePanel) {
  const storageKey = 'po-direct-selling-guide-hidden-v1';
  const poGuideItems = [...poGuidePanel.querySelectorAll('.invoice-guide')];
  const setGuideVisibility = hidden => {
    poGuideItems.forEach(item => { item.hidden = hidden; });
    poGuideToggle.textContent = hidden ? 'Tampilkan keterangan' : 'Sembunyikan keterangan';
    poGuideToggle.setAttribute('aria-expanded', String(!hidden));
  };
  try { setGuideVisibility(localStorage.getItem(storageKey) === 'true'); }
  catch (_) { setGuideVisibility(false); }
  poGuideToggle.addEventListener('click', () => {
    const hidden = !poGuideItems[0]?.hidden;
    setGuideVisibility(hidden);
    try { localStorage.setItem(storageKey, String(hidden)); }
    catch (_) { /* Browser storage is unavailable; keep the current page state. */ }
  });
}
const invoiceGuideToggle = document.getElementById('invoice-guide-toggle');
const invoiceGuidePanel = document.getElementById('invoice-guide-panel');
if (invoiceGuideToggle && invoiceGuidePanel) {
  const storageKey = 'invoice-items-guide-hidden-v1';
  const invoiceGuideItems = [...invoiceGuidePanel.querySelectorAll('.invoice-guide')];
  const setGuideVisibility = hidden => {
    invoiceGuideItems.forEach(item => { item.hidden = hidden; });
    invoiceGuideToggle.textContent = hidden ? 'Tampilkan panduan' : 'Sembunyikan panduan';
    invoiceGuideToggle.setAttribute('aria-expanded', String(!hidden));
  };
  try { setGuideVisibility(localStorage.getItem(storageKey) === 'true'); }
  catch (_) { setGuideVisibility(false); }
  invoiceGuideToggle.addEventListener('click', () => {
    const hidden = !invoiceGuideItems[0]?.hidden;
    setGuideVisibility(hidden);
    try { localStorage.setItem(storageKey, String(hidden)); }
    catch (_) { /* Browser storage is unavailable; keep the current page state. */ }
  });
}
element('download').addEventListener('click', async event => {
  if (!validatePriceSources()) { event.preventDefault(); return; }
  if (!dirty) return;
  event.preventDefault();
  if (await saveSheet()) window.SIGTransfers.download(element('download').href, 'Rincian tagihan.xlsx');
});
element('import').addEventListener('click', async () => {
  const fileInput = element('import-file');
  const file = fileInput.files[0];
  if (!file) { message('Pilih file Excel untuk diunggah.', true); return; }
  if (file.size > 10 * 1024 * 1024) { message('File Excel maksimal 10 MB.', true); return; }
  if (dirty && !(await saveSheet())) return;
  setBusy(true);
  const data = new FormData();
  data.set('csrf', sheet.dataset.csrf);
  data.set('revision', revision);
  data.set('workspace', sheet.dataset.workspace || 'default');
  if (crossRevision !== null) data.set(isPO ? 'invoice_revision' : 'po_revision', crossRevision);
  data.set('excel_file', file);
  try {
    const state = await requestState(sheet.dataset.importUrl, {method: 'POST', body: data});
    applyState(state);
    fileInput.value = '';
    message('Data Excel ditambahkan dan disimpan.');
  } catch (error) { message(error.message, true); }
  finally { setBusy(false); }
});
const poPdfInput = document.getElementById('po-import-pdf-file');
const poPdfImportButton = document.getElementById('po-import-pdf');
const poPdfPreview = document.getElementById('po-pdf-preview');
if (isPO && poPdfInput && poPdfImportButton && poPdfPreview) {
  const previewRows = document.getElementById('po-pdf-preview-rows');
  const previewNote = document.getElementById('po-pdf-preview-note');
  const previewConfirm = document.getElementById('po-pdf-preview-confirm');
  let pendingPdf = null;
  let pendingRows = 0;
  const closePreview = () => {
    pendingPdf = null;
    pendingRows = 0;
    poPdfInput.value = '';
    poPdfImportButton.disabled = revision === null || busy;
    poPdfPreview.close();
  };
  poPdfInput.addEventListener('change', () => { poPdfImportButton.disabled = !poPdfInput.files?.length || busy || revision === null; });
  poPdfImportButton.addEventListener('click', async () => {
    const file = poPdfInput.files?.[0];
    if (!file) { message('Pilih file PDF PO terlebih dahulu.', true); return; }
    if (file.size > 10 * 1024 * 1024) { message('Ukuran PDF PO maksimal 10 MB.', true); return; }
    if (dirty && !(await saveSheet())) return;
    setBusy(true);
    try {
      const data = new FormData();
      data.set('csrf', sheet.dataset.csrf);
      data.set('pdf_file', file);
      const preview = await requestState(sheet.dataset.previewPdfUrl, {method: 'POST', body: data});
      if (!Array.isArray(preview.rows) || !preview.rows.length) throw new Error('Baris material tidak ditemukan pada PDF PO.');
      previewRows.replaceChildren();
      preview.rows.forEach(({values}, index) => {
        const row = document.createElement('tr');
        const customer = [values.group, values.name_customer].filter(Boolean).join(' / ') || '\u2014';
        const cells = [String(index + 1), customer, values.project || '\u2014', values.soldto || 'Pilih setelah impor',
          values.nomor_spb_po || '\u2014', values.tanggal_spb_po || '\u2014', `${values.jenis_material || '\u2014'}\n${values.spesifikasi || '\u2014'}` ,
          values.volume_po ? `${values.volume_po} ton` : '\u2014', values.harga_satuan || '\u2014',
          values.toleransi_qty ? `${values.toleransi_qty}%` : '\u2014', values.top || '\u2014'];
        for (const text of cells) {
          const cell = document.createElement('td');
          cell.textContent = text;
          row.append(cell);
        }
        previewRows.append(row);
      });
      pendingPdf = file;
      pendingRows = preview.rows.length;
      previewNote.textContent = `${pendingRows} baris material ditemukan dari ${file.name}. Periksa data sebelum menambahkannya.`;
      poPdfPreview.showModal();
    } catch (error) { message(error.message, true); }
    finally { setBusy(false); }
  });
  previewConfirm.addEventListener('click', async () => {
    if (!pendingPdf || !pendingRows || revision === null) return;
    setBusy(true);
    const data = new FormData();
    data.set('csrf', sheet.dataset.csrf);
    data.set('revision', revision);
    if (crossRevision !== null) data.set('invoice_revision', crossRevision);
    data.set('pdf_file', pendingPdf);
    try {
      applyState(await requestState(sheet.dataset.importPdfUrl, {method: 'POST', body: data}));
      const count = pendingRows;
      closePreview();
      message(`${count} baris PO dari PDF berhasil ditambahkan.`);
    } catch (error) { message(error.message, true); }
    finally { setBusy(false); }
  });
  document.getElementById('po-pdf-preview-close').addEventListener('click', closePreview);
  document.getElementById('po-pdf-preview-cancel').addEventListener('click', closePreview);
  poPdfPreview.addEventListener('cancel', () => {
    pendingPdf = null;
    pendingRows = 0;
    poPdfInput.value = '';
    poPdfImportButton.disabled = revision === null || busy;
  });
  poPdfPreview.addEventListener('click', event => { if (event.target === poPdfPreview) closePreview(); });
}
const invoiceFilterPanel = document.getElementById('invoice-filter-panel');
if (!isPO && invoiceFilterPanel) {
  document.getElementById('invoice-filter-search').addEventListener('input', applyInvoiceFilters);
  document.getElementById('invoice-filter-reset').addEventListener('click', resetInvoiceFilters);
  invoiceFilterPanel.addEventListener('input', event => {
    const input = event.target.closest('[data-invoice-filter-search]');
    if (!input) return;
    const field = input.dataset.invoiceFilterSearch;
    const query = invoiceFilterText(input.value);
    invoiceFilterOptionSearch.set(field, input.value);
    for (const option of invoiceFilterPanel.querySelectorAll(`[data-invoice-filter-options="${field}"] .invoice-filter-option`)) {
      option.hidden = Boolean(query && !invoiceFilterText(option.textContent).includes(query));
    }
  });
  invoiceFilterPanel.addEventListener('change', event => {
    const checkbox = event.target.closest('input[type="checkbox"][data-invoice-filter-field]');
    if (!checkbox) return;
    const field = checkbox.dataset.invoiceFilterField;
    let selected = invoiceFilterSelections.get(field);
    const values = invoiceFilterValues(field);
    if (selected === null) selected = new Set(values);
    if (checkbox.checked) selected.add(checkbox.value);
    else selected.delete(checkbox.value);
    const hasAllValues = selected.size === values.length && values.every(value => selected.has(value));
    invoiceFilterSelections.set(field, hasAllValues ? null : selected);
    updateInvoiceFilterSummary(field);
    applyInvoiceFilters();
  });
  invoiceFilterPanel.addEventListener('click', event => {
    const button = event.target.closest('[data-invoice-filter-action]');
    if (!button) return;
    const field = button.dataset.invoiceFilterField;
    const selected = button.dataset.invoiceFilterAction === 'select-all' ? null : new Set();
    invoiceFilterSelections.set(field, selected);
    for (const checkbox of invoiceFilterPanel.querySelectorAll(`input[data-invoice-filter-field="${field}"]`)) {
      checkbox.checked = selected === null;
    }
    updateInvoiceFilterSummary(field);
    applyInvoiceFilters();
  });
}
window.addEventListener('beforeunload', event => {
  if (dirty && !window.sigNavigationApproved) { event.preventDefault(); event.returnValue = ''; }
});
document.getElementById('po-select-all')?.addEventListener('change', event => {
  const checked = event.currentTarget.checked;
  selectedPoRows.clear();
  if (checked) rows.forEach(row => selectedPoRows.add(row));
  for (const input of body.querySelectorAll('[data-po-select-row]')) input.checked = checked;
  updatePoSelection();
});
document.getElementById('po-delete-selected')?.addEventListener('click', () => {
  const count = selectedPoRows.size;
  if (busy || !count || !window.confirm(`Hapus ${count} baris yang dipilih? Klik Simpan untuk menerapkan penghapusan.`)) return;
  rows = rows.filter(row => !selectedPoRows.has(row));
  selectedPoRows.clear();
  if (!rows.length) rows.push(blankRow());
  renderRows();
  changed();
});
loadSheet();
