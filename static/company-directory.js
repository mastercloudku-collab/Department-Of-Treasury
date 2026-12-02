const sheet = document.getElementById('directory-sheet');

if (sheet) {
  const MAX_ROWS = 1000;
  const SOURCE_ROW_HEIGHT = 22;
  const SOURCE_OVERSCAN = 5;
  const MAX_CELL_LENGTH = 500;
  const columns = JSON.parse(document.getElementById('directory-columns').textContent);
  const triggerColumnIndex = columns.findIndex(([, label]) => label.toUpperCase() === 'TRIGGER');
  const comparisonColumnIndex = columns.findIndex(([, label]) => label.includes(' - '));
  const dateColumnIndex = columns.findIndex(([, label]) => label === 'Tanggal Penarikan SAP');
  const monthFilter = sheet.dataset.kind === 'kpi-bulanan'
    ? document.getElementById('directory-month-filter') : null;
  const filterField = sheet.dataset.kind === 'kpi-bulanan'
    ? document.getElementById('directory-filter-field') : null;
  const filterPicker = sheet.dataset.kind === 'kpi-bulanan'
    ? document.getElementById('directory-filter-picker') : null;
  const filterSummary = sheet.dataset.kind === 'kpi-bulanan'
    ? document.getElementById('directory-filter-summary') : null;
  const filterOptions = sheet.dataset.kind === 'kpi-bulanan'
    ? document.getElementById('directory-filter-options') : null;
  const filterListSearch = sheet.dataset.kind === 'kpi-bulanan'
    ? document.getElementById('directory-filter-list-search') : null;
  const filterSelectAll = sheet.dataset.kind === 'kpi-bulanan'
    ? document.getElementById('directory-filter-select-all') : null;
  const filterUncheckAll = sheet.dataset.kind === 'kpi-bulanan'
    ? document.getElementById('directory-filter-uncheck-all') : null;
  const filterSearch = sheet.dataset.kind === 'kpi-bulanan'
    ? document.getElementById('directory-filter-search') : null;
  const filterClear = sheet.dataset.kind === 'kpi-bulanan'
    ? document.getElementById('directory-filter-clear') : null;
  const body = document.getElementById('directory-body');
  const status = document.getElementById('directory-status');
  const count = document.getElementById('directory-count');
  const scroll = document.getElementById('directory-scroll');
  const addButton = document.getElementById('directory-add-row');
  const saveButton = document.getElementById('directory-save');
  const reloadButton = document.getElementById('directory-reload');
  const viewPdfButton = document.getElementById('directory-view-pdf');
  const printPdfButton = document.getElementById('directory-print-pdf');
  let rows = [];
  let sourceRows = [];
  let displayedRows = [];
  let sourceMode = false;
  let sourceRequest = 0;
  let sourceRenderScheduled = false;
  let filterRenderTimer = 0;
  let pdfBusy = false;
  let revision = 0;
  let loaded = false;
  let dirty = false;
  let busy = false;
  let renderedBusy = null;
  let navigationApproved = false;
  let filterOptionValues = [];
  // null means every value is selected; a Set contains the explicit selection.
  let selectedFilterValues = null;
  const filterDefinitions = [
    ['Company Code', ['Company Code']],
    ['Customer', ['Customer', 'Cust']],
    ['Name 1', ['Name 1', 'Name1']],
    ['Invoice reference', ['Invoice reference', 'Invoice Reference']],
    ['Document Type', ['Document Type', 'Doc Type']],
    ['Amount in local currency', ['Amount in local currency', 'Amount in Local Currency']],
    ['Trigger', ['TRIGGER', 'Trigger']],
  ];
  const filterColumns = filterDefinitions.map(([label, aliases]) => {
    const normalizedAliases = aliases.map(value => value.toLocaleLowerCase().replace(/[^a-z0-9]/g, ''));
    const column = columns.find(([field, name]) =>
      normalizedAliases.includes(name.toLocaleLowerCase().replace(/[^a-z0-9]/g, '')));
    return column ? { label, field: column[0] } : null;
  }).filter(Boolean);
  if (filterField) {
    filterField.replaceChildren(new Option('Pilih kolom', ''),
      ...filterColumns.map(column => new Option(column.label, column.field)));
  }

  function isCalculatedField(field) {
    const index = Number(field);
    return sheet.dataset.kind === 'kpi-bulanan' && Number.isInteger(index) &&
      ((index >= 0 && index < triggerColumnIndex) || index > triggerColumnIndex);
  }

  function isNumericCalculatedField(field) {
    const index = Number(field);
    const label = columns[index]?.[1] || '';
    const isAmountDetail = ['Arrears after net due date', 'Amount in doc. curr.',
      'Amount in local currency'].includes(label);
    const isMonthAmount = index > triggerColumnIndex && index < comparisonColumnIndex;
    const isComparisonAmount = index >= comparisonColumnIndex;
    return sheet.dataset.kind === 'kpi-bulanan' &&
      (isAmountDetail || isMonthAmount || isComparisonAmount);
  }

  function formatCalculatedAmount(value) {
    const match = String(value).match(/^(-?)(\d+)(?:\.(\d+))?$/);
    if (!match) return value;
    const whole = match[2].replace(/\B(?=(\d{3})+(?!\d))/g, '.');
    return `${match[1]}${whole}${match[3] ? `,${match[3]}` : ''}`;
  }

  function blankRow() {
    return { id: null, values: Object.fromEntries(columns.map(([field]) => [field, ''])), month_dates: {} };
  }

  function hasValues(row) {
    return columns.some(([field]) => row.values[field].trim() !== '');
  }

  function formatFilterValue(field, value) {
    return isNumericCalculatedField(field) ? formatCalculatedAmount(value) : value;
  }

  function visibleFilterOptions() {
    const query = filterListSearch?.value.trim().toLocaleLowerCase('id-ID') || '';
    return query
      ? filterOptionValues.filter(option => option.label.toLocaleLowerCase('id-ID').includes(query))
      : filterOptionValues;
  }

  function updateFilterSummary() {
    if (!filterSummary) return;
    const total = filterOptionValues.length;
    if (selectedFilterValues === null || selectedFilterValues.size === total) {
      filterSummary.textContent = `Semua nilai (${total.toLocaleString('id-ID')})`;
      return;
    }
    filterSummary.textContent = `${selectedFilterValues.size.toLocaleString('id-ID')} nilai dipilih dari ${total.toLocaleString('id-ID')}`;
  }

  function renderFilterOptions() {
    if (!filterOptions) return;
    const items = visibleFilterOptions();
    const fragment = document.createDocumentFragment();
    if (!items.length) {
      const empty = document.createElement('p');
      empty.className = 'directory-filter-empty';
      empty.textContent = filterOptionValues.length ? 'Nilai tidak ditemukan.' : 'Tidak ada nilai untuk kolom ini.';
      fragment.append(empty);
    } else {
      for (const option of items) {
        const label = document.createElement('label');
        label.className = 'directory-filter-option';
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.value = option.value;
        checkbox.checked = selectedFilterValues === null || selectedFilterValues.has(option.value);
        checkbox.disabled = busy || !loaded || !filterField?.value;
        const text = document.createElement('span');
        text.textContent = option.label;
        label.append(checkbox, text);
        fragment.append(label);
      }
    }
    filterOptions.replaceChildren(fragment);
    updateFilterSummary();
  }

  function updateFilterPickerControls() {
    if (!filterPicker) return;
    const enabled = !busy && loaded && Boolean(filterField?.value);
    filterPicker.classList.toggle('is-disabled', !enabled);
    filterPicker.dataset.disabled = String(!enabled);
    filterSummary?.setAttribute('aria-disabled', String(!enabled));
    if (filterSummary) filterSummary.tabIndex = enabled ? 0 : -1;
    if (!enabled) filterPicker.open = false;
    if (filterListSearch) filterListSearch.disabled = !enabled;
    if (filterSelectAll) filterSelectAll.disabled = !enabled || !filterOptionValues.length;
    if (filterUncheckAll) filterUncheckAll.disabled = !enabled || !filterOptionValues.length;
    filterOptions?.querySelectorAll('input[type="checkbox"]').forEach(input => { input.disabled = !enabled; });
  }

  function hasActiveFilter() {
    const valueFilterActive = selectedFilterValues !== null &&
      selectedFilterValues.size < filterOptionValues.length;
    return Boolean(filterField?.value && (valueFilterActive || filterSearch?.value.trim()));
  }

  function updateFilterValues() {
    if (!filterField || !filterOptions || !filterSearch) return;
    const field = filterField.value;
    const uniqueValues = new Map();
    if (field) {
      const activeRows = sourceMode ? sourceRows : rows;
      activeRows.forEach(row => {
        const value = row.values[field] ?? '';
        if (value.trim() !== '' && !uniqueValues.has(value)) {
          uniqueValues.set(value, formatFilterValue(field, value));
        }
      });
    }
    const sortedValues = Array.from(uniqueValues.entries()).sort((left, right) =>
      left[1].localeCompare(right[1], 'id-ID', { numeric: true, sensitivity: 'base' }));
    const availableValues = new Set(uniqueValues.keys());
    if (selectedFilterValues !== null) {
      selectedFilterValues = new Set([...selectedFilterValues].filter(value => availableValues.has(value)));
      if (selectedFilterValues.size === availableValues.size) selectedFilterValues = null;
    }
    filterOptionValues = sortedValues.map(([value, label]) => ({ value, label }));
    filterSearch.disabled = busy || !loaded || !field;
    if (filterClear) filterClear.disabled = busy || !loaded || !field;
    renderFilterOptions();
    updateFilterPickerControls();
  }

  function getDisplayedRows() {
    const activeRows = sourceMode ? sourceRows : rows;
    const field = filterField?.value || '';
    const query = filterSearch?.value.trim().toLocaleLowerCase('id-ID') || '';
    return activeRows.reduce((result, row, index) => {
      if (field) {
        const value = row.values[field] ?? '';
        if (selectedFilterValues !== null && !selectedFilterValues.has(value)) return result;
        if (query) {
          const searchable = `${value} ${formatFilterValue(field, value)}`.toLocaleLowerCase('id-ID');
          if (!searchable.includes(query)) return result;
        }
      }
      result.push({ row, index });
      return result;
    }, []);
  }

  function setStatus(message, tone = '') {
    status.textContent = message;
    status.classList.toggle('is-error', tone === 'error');
    status.classList.toggle('is-dirty', tone === 'dirty');
  }

  function updateControls() {
    addButton.disabled = busy || !loaded || sourceMode || rows.length >= MAX_ROWS;
    saveButton.disabled = busy || !loaded || sourceMode || !dirty;
    reloadButton.disabled = busy;
    if (viewPdfButton) viewPdfButton.disabled = busy || pdfBusy || !loaded;
    if (printPdfButton) printPdfButton.disabled = busy || pdfBusy || !loaded;
    if (monthFilter) monthFilter.disabled = busy || !loaded;
    if (filterField) filterField.disabled = busy || !loaded;
    updateFilterPickerControls();
    if (filterSearch) filterSearch.disabled = busy || !loaded || !filterField?.value;
    if (filterClear) filterClear.disabled = busy || !loaded || !filterField?.value;
    scroll.setAttribute('aria-busy', String(busy));
    if (renderedBusy !== busy) {
      body.querySelectorAll('input').forEach(input => {
        input.readOnly = busy || sourceMode || isCalculatedField(input.dataset.field);
      });
      body.querySelectorAll('button').forEach(button => { button.disabled = busy; });
      renderedBusy = busy;
    }
    const dataCount = sourceMode ? sourceRows.length : rows.filter(row => row.id !== null || hasValues(row)).length;
    const rowCount = sourceMode ? sourceRows.length : rows.length;
    const matchedCount = displayedRows.length;
    const filtered = hasActiveFilter();
    count.textContent = !loaded ? '' : filtered
      ? `${matchedCount.toLocaleString('id-ID')} dari ${dataCount.toLocaleString('id-ID')} data cocok`
      : `${dataCount.toLocaleString('id-ID')} data · ${rowCount.toLocaleString('id-ID')} baris`;
  }

  function markDirty(message = 'Ada perubahan yang belum disimpan.') {
    dirty = true;
    window.sigSetUnsavedChanges?.('company-directory', true);
    setStatus(message, 'dirty');
    updateControls();
  }

  function createRow(row, rowIndex, readOnlyMode = false, displayIndex = rowIndex) {
    const tr = document.createElement('tr');
    tr.dataset.row = String(rowIndex);
    if (readOnlyMode) tr.classList.add('directory-source-row');
    const number = document.createElement('th');
    number.scope = 'row';
    number.className = 'directory-number';
    number.textContent = String(displayIndex + 1);
    tr.append(number);
    columns.forEach(([field, label]) => {
      const td = document.createElement('td');
      td.dataset.field = field;
      if (isCalculatedField(field)) td.classList.add('directory-calculated');
      if (Number(field) === dateColumnIndex && monthFilter?.value) td.classList.add('is-month-date-selection');
      const input = document.createElement('input');
      input.type = 'text';
      input.className = 'directory-cell';
      input.dataset.field = field;
      input.dataset.row = String(rowIndex);
      input.maxLength = MAX_CELL_LENGTH;
      input.autocomplete = 'off';
      input.spellcheck = false;
      input.setAttribute('aria-label', `${label} baris ${displayIndex + 1}`);
      const value = Number(field) === dateColumnIndex && monthFilter?.value
        ? (row.month_dates?.[monthFilter.value] || '') : row.values[field];
      input.value = isNumericCalculatedField(field) ? formatCalculatedAmount(value) : value;
      input.readOnly = busy || readOnlyMode || isCalculatedField(field);
      if (Number(field) >= comparisonColumnIndex) {
        input.title = 'Selisih otomatis: nilai bulan pada kolom kiri dikurangi nilai bulan pada kolom kanan.';
      } else if (isNumericCalculatedField(field)) {
        input.title = 'Nominal otomatis tanpa Rp dari Data base KPI Penerimaan.';
      } else if (Number(field) === dateColumnIndex && monthFilter?.value) {
        input.title = `Tanggal Penarikan SAP untuk ${monthFilter.selectedOptions[0]?.textContent || 'bulan terpilih'}.`;
      } else if (isCalculatedField(field)) {
        input.title = 'Detail otomatis dari Data base KPI Penerimaan berdasarkan TRIGGER.';
      }
      td.append(input);
      tr.append(td);
    });
    const action = document.createElement('td');
    action.className = 'directory-action-column';
    if (!readOnlyMode) {
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'directory-row-delete';
      remove.dataset.row = String(rowIndex);
      remove.dataset.deleteRow = String(rowIndex);
      remove.setAttribute('aria-label', `Hapus baris ${displayIndex + 1}`);
      remove.textContent = 'Hapus';
      remove.disabled = busy;
      action.append(remove);
    }
    tr.append(action);
    return tr;
  }

  function updateMonthTotals() {
    if (sheet.dataset.kind !== 'kpi-bulanan') return;
    columns.forEach(([field, label], index) => {
      const cell = sheet.querySelector(`[data-total-field="${field}"]`);
      if (!cell) return;
      if (index === triggerColumnIndex) {
        cell.textContent = 'TOTAL';
        cell.title = 'Total baris sesuai filter aktif';
        return;
      }
      if (index <= triggerColumnIndex) return;
      const values = displayedRows.map(({row}) => String(row.values[field] ?? '').trim())
        .filter(value => /^-?\d+(?:\.\d+)?$/.test(value));
      const precision = Math.max(0, ...values.map(value => (value.split('.')[1] || '').length));
      const total = values.reduce((sum, value) => {
        const negative = value.startsWith('-');
        const [whole, fraction = ''] = value.replace(/^-/, '').split('.');
        const scaled = BigInt(whole + fraction.padEnd(precision, '0'));
        return sum + (negative ? -scaled : scaled);
      }, 0n);
      const digits = (total < 0n ? -total : total).toString().padStart(precision + 1, '0');
      const raw = (total < 0n ? '-' : '') + (precision
        ? digits.slice(0, -precision) + '.' + digits.slice(-precision) : digits);
      cell.textContent = formatCalculatedAmount(raw);
      cell.title = `${label}: ${cell.textContent} (sesuai filter aktif)`;
    });
  }

  function render() {
    displayedRows = getDisplayedRows();
    updateMonthTotals();
    if (sourceMode) {
      renderSourceRows();
      return;
    }
    const fragment = document.createDocumentFragment();
    displayedRows.forEach(({ row, index }, displayIndex) =>
      fragment.append(createRow(row, index, false, displayIndex)));
    body.replaceChildren(fragment);
    updateControls();
  }

  function appendSourceSpacer(fragment, rowCount) {
    if (rowCount <= 0) return;
    const tr = document.createElement('tr');
    tr.className = 'directory-virtual-spacer';
    tr.setAttribute('aria-hidden', 'true');
    const cell = document.createElement('td');
    cell.colSpan = columns.length + 2;
    cell.style.height = `${rowCount * SOURCE_ROW_HEIGHT}px`;
    cell.style.padding = '0';
    cell.style.border = '0';
    tr.append(cell);
    fragment.append(tr);
  }

  function renderSourceRows() {
    const fragment = document.createDocumentFragment();
    const headerHeight = document.getElementById('directory-grid').tHead.getBoundingClientRect().height;
    const firstVisible = Math.max(0, Math.floor(Math.max(0, scroll.scrollTop - headerHeight) / SOURCE_ROW_HEIGHT));
    const visibleCount = Math.ceil(scroll.clientHeight / SOURCE_ROW_HEIGHT) + SOURCE_OVERSCAN * 2;
    const start = Math.max(0, firstVisible - SOURCE_OVERSCAN);
    const end = Math.min(displayedRows.length, start + visibleCount);
    appendSourceSpacer(fragment, start);
    for (let rowIndex = start; rowIndex < end; rowIndex += 1) {
      const displayed = displayedRows[rowIndex];
      fragment.append(createRow(displayed.row, displayed.index, true, rowIndex));
    }
    appendSourceSpacer(fragment, displayedRows.length - end);
    body.replaceChildren(fragment);
    updateControls();
  }

  function focusCell(rowIndex, columnIndex, select = false) {
    const row = body.querySelector(`tr[data-row="${rowIndex}"]`);
    const input = row?.querySelectorAll('input')[columnIndex];
    if (!input) return;
    input.focus({ preventScroll: true });
    if (select) input.select();
    input.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }

  function appendRow() {
    if (rows.length >= MAX_ROWS) return false;
    rows.push(blankRow());
    render();
    return true;
  }

  function validateState(state) {
    if (!state || !Number.isInteger(state.revision) || !Array.isArray(state.rows) || state.rows.length > MAX_ROWS) {
      throw new Error('Data dari server tidak valid. Coba muat ulang.');
    }
    return state.rows.map(row => {
      if (!Number.isInteger(row.id) || row.id < 1 || !row.values || typeof row.values !== 'object') {
        throw new Error('Data dari server tidak valid. Coba muat ulang.');
      }
      const values = {};
      for (const [field] of columns) {
        const value = row.values[field] ?? '';
        if (typeof value !== 'string' || value.length > MAX_CELL_LENGTH) {
          throw new Error('Data dari server tidak valid. Coba muat ulang.');
        }
        values[field] = value;
      }
      const monthDates = {};
      if (row.month_dates && typeof row.month_dates === 'object') {
        for (const [field, value] of Object.entries(row.month_dates)) {
          if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(field) || typeof value !== 'string' || value.length > 100) {
            throw new Error('Tanggal bulanan dari server tidak valid. Coba muat ulang.');
          }
          monthDates[field] = value;
        }
      }
      return { id: row.id, values, month_dates: monthDates };
    });
  }

  function validateSourceState(state) {
    if (!state || !Array.isArray(state.rows) || !Number.isInteger(state.total) ||
        state.total !== state.rows.length || state.rows.length > 50000) {
      throw new Error('Data bulan dari server tidak valid. Coba pilih ulang bulan tersebut.');
    }
    return state.rows.map(row => {
      if (!row || !row.values || typeof row.values !== 'object') {
        throw new Error('Data bulan dari server tidak valid. Coba pilih ulang bulan tersebut.');
      }
      const values = {};
      for (const [field] of columns) {
        const value = row.values[field] ?? '';
        if (typeof value !== 'string' || value.length > 20000) {
          throw new Error('Isi data bulan dari server tidak valid. Coba pilih ulang bulan tersebut.');
        }
        values[field] = value;
      }
      const monthDates = {};
      if (row.month_dates && typeof row.month_dates === 'object') {
        for (const [field, value] of Object.entries(row.month_dates)) {
          if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(field) || typeof value !== 'string' || value.length > 100) {
            throw new Error('Tanggal bulanan dari server tidak valid. Coba pilih ulang bulan tersebut.');
          }
          monthDates[field] = value;
        }
      }
      return { id: null, values, month_dates: monthDates };
    });
  }

  function updateMonthOptions(state) {
    if (!monthFilter) return;
    if (!Array.isArray(state.available_months)) {
      throw new Error('Daftar bulan dari Data base KPI Penerimaan tidak valid. Coba muat ulang.');
    }
    const previousValue = monthFilter.value;
    const options = [new Option('Tanggal pertama', '')];
    const seen = new Set();
    for (const month of state.available_months) {
      if (!month || !/^\d{4}-(0[1-9]|1[0-2])$/.test(month.value) ||
          typeof month.label !== 'string' || seen.has(month.value)) {
        throw new Error('Daftar bulan dari Data base KPI Penerimaan tidak valid. Coba muat ulang.');
      }
      seen.add(month.value);
      options.push(new Option(month.label, month.value));
    }
    monthFilter.replaceChildren(...options);
    monthFilter.value = seen.has(previousValue) ? previousValue : '';
  }

  async function requestData(url, options = {}) {
    const response = await window.SIGTransfers.fetch(url, { credentials: 'same-origin', ...options, headers: { Accept: 'application/json', ...options.headers } });
    if (!response.headers.get('content-type')?.includes('application/json')) {
      throw new Error('Data tidak dapat dimuat. Muat ulang halaman untuk memeriksa sesi masuk Anda.');
    }
    const state = await response.json();
    if (!response.ok) throw new Error(state.error || 'Data belum berhasil disimpan. Silakan coba kembali.');
    return state;
  }

  async function loadData() {
    if (busy) return;
    if (dirty && !window.confirm('Muat ulang akan membuang perubahan yang belum disimpan. Lanjutkan?')) return;
    busy = true;
    scroll.setAttribute('data-skeleton-loading', '');
    setStatus('Memuat data…');
    updateControls();
    try {
      const state = await requestData(sheet.dataset.url);
      updateMonthOptions(state);
      if (monthFilter) monthFilter.value = '';
      sourceMode = false;
      sourceRows = [];
      const loadedRows = validateState(state);
      rows = loadedRows.length ? loadedRows : Array.from({ length: 5 }, blankRow);
      if (filterField) filterField.value = '';
      selectedFilterValues = null;
      if (filterListSearch) filterListSearch.value = '';
      if (filterSearch) filterSearch.value = '';
      updateFilterValues();
      revision = state.revision;
      loaded = true;
      dirty = false;
      window.sigSetUnsavedChanges?.('company-directory', false);
      render();
      setStatus(loadedRows.length ? 'Data sudah dimuat. Siap diedit.' : 'Belum ada data. Isi sel untuk mulai mencatat.');
    } catch (error) {
      setStatus(error.message || 'Data gagal dimuat. Periksa koneksi dan coba kembali.', 'error');
    } finally {
      scroll.removeAttribute('data-skeleton-loading');
      busy = false;
      updateControls();
    }
  }

  async function saveData() {
    if (busy || !loaded || sourceMode || !dirty) return;
    busy = true;
    setStatus('Menyimpan perubahan…');
    updateControls();
    const snapshot = rows.map(row => ({ id: row.id, values: { ...row.values } }));
    const form = new FormData();
    form.set('csrf', sheet.dataset.csrf);
    form.set('revision', String(revision));
    form.set('rows', JSON.stringify(snapshot));
    try {
      const state = await requestData(sheet.dataset.saveUrl, { method: 'POST', body: form });
      updateMonthOptions(state);
      const savedRows = validateState(state);
      // Keep blank draft rows in their positions while accepting the IDs assigned by the server.
      let savedIndex = 0;
      const retained = snapshot.filter(row => row.id !== null || hasValues(row)).length;
      if (retained === savedRows.length) {
        rows = snapshot.map(row => (row.id !== null || hasValues(row)) ? savedRows[savedIndex++] : blankRow());
      } else {
        rows = savedRows;
      }
      if (!rows.length) rows = Array.from({ length: 5 }, blankRow);
      updateFilterValues();
      revision = state.revision;
      dirty = false;
      window.sigSetUnsavedChanges?.('company-directory', false);
      render();
      setStatus('Semua perubahan sudah disimpan.');
    } catch (error) {
      setStatus(error.message || 'Perubahan gagal disimpan. Data Anda masih ada di tabel; coba kembali.', 'error');
    } finally {
      busy = false;
      updateControls();
    }
  }

  async function selectMonthSource() {
    if (!monthFilter || busy) return;
    const month = monthFilter.value;
    sourceRequest += 1;
    const requestNumber = sourceRequest;
    if (!month) {
      sourceMode = false;
      sourceRows = [];
      updateFilterValues();
      scroll.scrollTop = 0;
      render();
      setStatus(dirty ? 'Perubahan tabel masih belum disimpan.' : 'Menampilkan tabel yang bisa diedit.');
      return;
    }

    sourceMode = true;
    sourceRows = [];
    scroll.scrollTop = 0;
    busy = true;
    setStatus(`Memuat semua TRIGGER untuk ${monthFilter.selectedOptions[0]?.textContent || 'bulan terpilih'}…`);
    render();
    try {
      const url = new URL(sheet.dataset.sourceUrl, window.location.href);
      url.searchParams.set('month', month);
      const state = await requestData(url.toString());
      if (requestNumber !== sourceRequest) return;
      sourceRows = validateSourceState(state);
      updateFilterValues();
      const label = state.month || monthFilter.selectedOptions[0]?.textContent || month;
      const unsaved = dirty ? ' Perubahan tabel manual tetap tersimpan sebagai draf.' : '';
      setStatus(`${sourceRows.length.toLocaleString('id-ID')} baris dengan TRIGGER pada ${label} dimuat.${unsaved}`);
    } catch (error) {
      if (requestNumber !== sourceRequest) return;
      sourceMode = false;
      sourceRows = [];
      monthFilter.value = '';
      updateFilterValues();
      setStatus(error.message || 'Data bulan gagal dimuat. Coba pilih bulan lagi.', 'error');
    } finally {
      if (requestNumber === sourceRequest) {
        busy = false;
        render();
      }
    }
  }

  async function openMonthlyPdf(autoPrint = false) {
    if (busy || pdfBusy || !loaded) return;
    window.clearTimeout(filterRenderTimer);
    render();
    const popup = window.open('', '_blank');
    if (!popup) {
      setStatus('Izinkan pop-up untuk membuka PDF.', 'error');
      return;
    }
    popup.opener = null;
    popup.document.open();
    popup.document.write('<!doctype html><html lang="id"><meta charset="utf-8"><title>Menyiapkan PDF</title><body style="font:16px Arial,sans-serif;padding:32px;color:#243b35"><p>PDF sedang dibuat…</p></body></html>');
    popup.document.close();

    const outputRows = displayedRows
      .filter(({ row }) => sourceMode || row.id !== null || hasValues(row))
      .map(({ row }) => columns.map(([field]) => {
        if (Number(field) === dateColumnIndex && monthFilter?.value) {
          return row.month_dates?.[monthFilter.value] || '';
        }
        return row.values[field] ?? '';
      }));
    const selectedColumn = filterColumns.find(column => column.field === filterField?.value)?.label || '';
    const searchParts = [];
    if (selectedColumn && selectedFilterValues !== null && selectedFilterValues.size < filterOptionValues.length) {
      const selectedLabels = filterOptionValues
        .filter(option => selectedFilterValues.has(option.value))
        .map(option => option.label);
      const summary = selectedLabels.slice(0, 5).join(', ');
      const remaining = selectedLabels.length - Math.min(selectedLabels.length, 5);
      searchParts.push(`${selectedColumn}: ${summary || '(tidak ada nilai)'}${remaining ? `, dan ${remaining} nilai lainnya` : ''}`);
    }
    if (selectedColumn && filterSearch?.value.trim()) {
      searchParts.push(`Cari ${selectedColumn}: ${filterSearch.value.trim()}`);
    }
    if (dirty && !sourceMode) searchParts.push('Termasuk draf yang belum disimpan');
    const period = sourceMode ? (monthFilter.selectedOptions[0]?.textContent || '') : '';

    pdfBusy = true;
    setStatus('Membuat PDF dari baris yang sedang ditampilkan…');
    updateControls();
    try {
      const response = await window.SIGTransfers.fetch(sheet.dataset.pdfUrl, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          Accept: 'application/pdf, application/json',
          'Content-Type': 'application/json',
          'X-CSRF-Token': sheet.dataset.csrf,
        },
        body: JSON.stringify({ rows: outputRows, period, search: searchParts.join(' · ').slice(0, 300) }),
      });
      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.error || 'PDF gagal dibuat. Coba kembali.');
      }
      if (!response.headers.get('content-type')?.includes('application/pdf')) {
        throw new Error('Server tidak mengembalikan file PDF. Coba muat ulang halaman.');
      }
      const pdfUrl = URL.createObjectURL(await response.blob());
      let printStarted = false;
      const startPrint = () => {
        if (!autoPrint || printStarted || popup.closed) return;
        printStarted = true;
        popup.focus();
        popup.print();
      };
      popup.addEventListener('load', () => {
        if (popup.location.href !== pdfUrl) return;
        popup.addEventListener('beforeunload', () => URL.revokeObjectURL(pdfUrl), { once: true });
        if (autoPrint) window.setTimeout(startPrint, 350);
      });
      popup.location.replace(pdfUrl);
      if (autoPrint) window.setTimeout(startPrint, 3000);
      setStatus(autoPrint ? 'PDF siap; dialog cetak dibuka.' : 'PDF siap ditampilkan di tab baru.');
    } catch (error) {
      if (!popup.closed) {
        const message = popup.document.createElement('p');
        message.textContent = error.message || 'PDF gagal dibuat. Coba kembali.';
        popup.document.body.replaceChildren(message);
      }
      setStatus(error.message || 'PDF gagal dibuat. Coba kembali.', 'error');
    } finally {
      pdfBusy = false;
      updateControls();
    }
  }

  // Read Excel's TSV clipboard, including quoted cells, CRLF, and its final newline.
  function parseClipboard(text) {
    const normalized = text.replace(/\r\n?/g, '\n');
    const matrix = [];
    let row = [];
    let value = '';
    let quoted = false;
    for (let index = 0; index < normalized.length; index += 1) {
      const character = normalized[index];
      if (quoted) {
        if (character === '"' && normalized[index + 1] === '"') { value += '"'; index += 1; }
        else if (character === '"') quoted = false;
        else value += character;
      } else if (character === '"' && value === '') {
        quoted = true;
      } else if (character === '\t') {
        row.push(value);
        value = '';
      } else if (character === '\n') {
        row.push(value);
        matrix.push(row);
        row = [];
        value = '';
      } else {
        value += character;
      }
    }
    if (quoted) throw new Error('Format tempelan belum lengkap. Salin ulang sel dari Excel.');
    row.push(value);
    matrix.push(row);
    if (normalized.endsWith('\n') && matrix[matrix.length - 1].length === 1 && matrix[matrix.length - 1][0] === '') matrix.pop();
    return matrix;
  }

  body.addEventListener('input', event => {
    const input = event.target.closest('input[data-field]');
    if (!input || busy || sourceMode) return;
    const row = rows[Number(input.dataset.row)];
    if (!row) return;
    const field = input.dataset.field;
    const tooLong = input.value.length > MAX_CELL_LENGTH;
    row.values[field] = input.value.slice(0, MAX_CELL_LENGTH);
    if (tooLong) input.value = row.values[input.dataset.field];
    if (filterField?.value === field) {
      const selectionStart = input.selectionStart;
      const selectionEnd = input.selectionEnd;
      updateFilterValues();
      render();
      const refreshedInput = body.querySelector(`input[data-row="${input.dataset.row}"][data-field="${field}"]`);
      if (refreshedInput) {
        refreshedInput.focus({ preventScroll: true });
        if (selectionStart !== null && selectionEnd !== null) refreshedInput.setSelectionRange(selectionStart, selectionEnd);
      }
    }
    markDirty(tooLong ? 'Maksimum 500 karakter per sel. Perubahan belum disimpan.' : undefined);
  });

  body.addEventListener('click', event => {
    const button = event.target.closest('button.directory-row-delete');
    if (!button || busy) return;
    const rowIndex = Number(button.dataset.row);
    const row = rows[rowIndex];
    if (!row) return;
    if ((row.id !== null || hasValues(row)) && !window.confirm(`Hapus baris ${rowIndex + 1}? Penghapusan berlaku setelah menekan Simpan.`)) return;
    rows.splice(rowIndex, 1);
    if (!rows.length) rows.push(blankRow());
    updateFilterValues();
    render();
    markDirty('Baris dihapus. Klik Simpan untuk menyimpan perubahan.');
    focusCell(Math.min(rowIndex, rows.length - 1), 0);
  });

  body.addEventListener('keydown', event => {
    const input = event.target.closest('input[data-field]');
    if (!input || busy || sourceMode || hasActiveFilter() || event.isComposing || event.ctrlKey || event.metaKey || event.altKey || !['Tab', 'Enter', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(event.key)) return;
    const isArrow = event.key.startsWith('Arrow');
    if (isArrow && event.shiftKey) return;
    if (event.key === 'ArrowLeft' && (input.selectionStart !== 0 || input.selectionEnd !== 0)) return;
    if (event.key === 'ArrowRight' && (input.selectionStart !== input.value.length || input.selectionEnd !== input.value.length)) return;
    const currentRow = Number(input.dataset.row);
    const currentColumn = columns.findIndex(([field]) => field === input.dataset.field);
    let nextRow = currentRow;
    let nextColumn = currentColumn;
    if (event.key === 'ArrowUp') nextRow -= 1;
    else if (event.key === 'ArrowDown') nextRow += 1;
    else if (event.key === 'Enter') nextRow += event.shiftKey ? -1 : 1;
    else {
      nextColumn += (event.shiftKey || event.key === 'ArrowLeft') ? -1 : 1;
      if (nextColumn >= columns.length) { nextColumn = 0; nextRow += 1; }
      if (nextColumn < 0) { nextColumn = columns.length - 1; nextRow -= 1; }
    }
    if (nextRow < 0) {
      if (event.key !== 'Tab') event.preventDefault();
      return;
    }
    if (nextRow >= rows.length) {
      if (!appendRow()) {
        if (event.key !== 'Tab') event.preventDefault();
        setStatus('Maksimum 1.000 baris. Hapus baris kosong sebelum menambah data.', 'error');
        return;
      }
      markDirty();
    }
    event.preventDefault();
    focusCell(nextRow, nextColumn, true);
  });

  body.addEventListener('paste', event => {
    const input = event.target.closest('input[data-field]');
    if (!input) return;
    if (busy || sourceMode) { event.preventDefault(); return; }
    const text = event.clipboardData?.getData('text/plain');
    if (text === undefined) return;
    if (hasActiveFilter() && /[\t\r\n]/.test(text)) {
      event.preventDefault();
      setStatus('Hapus filter sebelum menempelkan beberapa sel.', 'error');
      return;
    }
    if (!/[\t\r\n]/.test(text)) {
      const candidateLength = input.value.length - ((input.selectionEnd ?? 0) - (input.selectionStart ?? 0)) + text.length;
      if (candidateLength > MAX_CELL_LENGTH) {
        event.preventDefault();
        setStatus('Tempelan terlalu panjang. Maksimum 500 karakter per sel.', 'error');
      }
      return;
    }
    event.preventDefault();
    const startRow = Number(input.dataset.row);
    const startColumn = columns.findIndex(([field]) => field === input.dataset.field);
    try {
      const matrix = parseClipboard(text);
      if (startRow + matrix.length > MAX_ROWS) throw new Error('Tempelan melebihi maksimum 1.000 baris. Kurangi jumlah baris yang disalin.');
      if (matrix.some(row => startColumn + row.length > columns.length)) throw new Error('Kolom tempelan melebihi tabel. Mulai dari kolom yang sesuai atau salin lebih sedikit kolom.');
      if (matrix.some(row => row.some(value => value.length > MAX_CELL_LENGTH))) throw new Error('Tempelan terlalu panjang. Maksimum 500 karakter per sel.');
      if (matrix.some(row => row.some(value => /[\r\n]/.test(value)))) throw new Error('Satu sel hanya dapat berisi satu baris teks. Hapus baris baru di dalam sel Excel lalu salin ulang.');
      while (rows.length < startRow + matrix.length) rows.push(blankRow());
      matrix.forEach((values, rowOffset) => {
        const rowIndex = startRow + rowOffset;
        values.forEach((value, columnOffset) => {
          const columnIndex = startColumn + columnOffset;
          if (isCalculatedField(columns[columnIndex][0])) return;
          rows[rowIndex].values[columns[columnIndex][0]] = value;
        });
      });
      if (filterField?.value) updateFilterValues();
      render();
      const cells = matrix.reduce((sum, row) => sum + row.length, 0);
      markDirty(`${cells.toLocaleString('id-ID')} sel ditempel. Klik Simpan untuk menyimpan perubahan.`);
    } catch (error) {
      setStatus(error.message || 'Tempelan gagal dibaca. Salin ulang sel dari Excel.', 'error');
    }
  });

  addButton.addEventListener('click', () => {
    if (busy || !loaded) return;
    if (filterField?.value) {
      filterField.value = '';
      selectedFilterValues = null;
      if (filterListSearch) filterListSearch.value = '';
      filterSearch.value = '';
      updateFilterValues();
    }
    scroll.scrollTop = 0;
    if (!appendRow()) return;
    markDirty('Baris baru ditambahkan. Isi data, lalu klik Simpan.');
    focusCell(rows.length - 1, triggerColumnIndex >= 0 ? triggerColumnIndex : 0);
  });

  monthFilter?.addEventListener('change', selectMonthSource);
  viewPdfButton?.addEventListener('click', () => openMonthlyPdf(false));
  printPdfButton?.addEventListener('click', () => openMonthlyPdf(true));
  filterField?.addEventListener('change', () => {
    selectedFilterValues = null;
    if (filterListSearch) filterListSearch.value = '';
    filterSearch.value = '';
    updateFilterValues();
    scroll.scrollTop = 0;
    render();
  });
  filterSummary?.addEventListener('click', event => {
    if (filterPicker?.dataset.disabled === 'true') {
      event.preventDefault();
      event.stopPropagation();
    }
  });
  document.addEventListener('click', event => {
    if (filterPicker?.open && !filterPicker.contains(event.target)) filterPicker.open = false;
  });
  filterOptions?.addEventListener('change', event => {
    const checkbox = event.target.closest('input[type="checkbox"]');
    if (!checkbox || busy || !filterField?.value) return;
    if (selectedFilterValues === null) selectedFilterValues = new Set(filterOptionValues.map(option => option.value));
    if (checkbox.checked) selectedFilterValues.add(checkbox.value);
    else selectedFilterValues.delete(checkbox.value);
    if (selectedFilterValues.size === filterOptionValues.length) selectedFilterValues = null;
    renderFilterOptions();
    scroll.scrollTop = 0;
    render();
  });
  filterListSearch?.addEventListener('input', () => {
    renderFilterOptions();
  });
  filterSelectAll?.addEventListener('click', () => {
    if (busy || !filterField?.value) return;
    const visibleValues = visibleFilterOptions().map(option => option.value);
    if (visibleValues.length === filterOptionValues.length) selectedFilterValues = null;
    else {
      if (selectedFilterValues === null) selectedFilterValues = new Set(filterOptionValues.map(option => option.value));
      visibleValues.forEach(value => selectedFilterValues.add(value));
      if (selectedFilterValues.size === filterOptionValues.length) selectedFilterValues = null;
    }
    renderFilterOptions();
    scroll.scrollTop = 0;
    render();
  });
  filterUncheckAll?.addEventListener('click', () => {
    if (busy || !filterField?.value) return;
    const visibleValues = visibleFilterOptions().map(option => option.value);
    if (visibleValues.length === filterOptionValues.length) selectedFilterValues = new Set();
    else {
      if (selectedFilterValues === null) selectedFilterValues = new Set(filterOptionValues.map(option => option.value));
      visibleValues.forEach(value => selectedFilterValues.delete(value));
    }
    renderFilterOptions();
    scroll.scrollTop = 0;
    render();
  });
  filterSearch?.addEventListener('input', () => {
    window.clearTimeout(filterRenderTimer);
    filterRenderTimer = window.setTimeout(() => {
      scroll.scrollTop = 0;
      render();
    }, 100);
  });
  filterClear?.addEventListener('click', () => {
    filterField.value = '';
    selectedFilterValues = null;
    if (filterListSearch) filterListSearch.value = '';
    filterSearch.value = '';
    updateFilterValues();
    scroll.scrollTop = 0;
    render();
  });
  scroll.addEventListener('scroll', () => {
    if (!sourceMode || busy || sourceRenderScheduled) return;
    sourceRenderScheduled = true;
    window.requestAnimationFrame(() => {
      sourceRenderScheduled = false;
      if (sourceMode && !busy) renderSourceRows();
    });
  });

  saveButton.addEventListener('click', saveData);
  reloadButton.addEventListener('click', loadData);

  function approveNavigation() {
    if (!dirty) return true;
    if (!window.confirm('Ada perubahan yang belum disimpan. Tinggalkan halaman ini?')) return false;
    navigationApproved = true;
    window.setTimeout(() => { navigationApproved = false; }, 1500);
    return true;
  }

  document.addEventListener('click', event => {
    const link = event.target.closest('a[href]');
    if (!link || !dirty || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const href = link.getAttribute('href');
    if (!href || href.startsWith('#') || link.target === '_blank') return;
    if (link.id === 'directory-download') {
      if (!window.confirm('Ada perubahan yang belum disimpan. File Excel hanya memuat data yang sudah disimpan. Lanjutkan unduhan?')) event.preventDefault();
      return;
    }
    if (!approveNavigation()) event.preventDefault();
  });
  document.addEventListener('submit', event => {
    if (dirty && !approveNavigation()) event.preventDefault();
  });
  window.addEventListener('beforeunload', event => {
    if (!dirty || navigationApproved || window.sigNavigationApproved) return;
    event.preventDefault();
    event.returnValue = '';
  });

  loadData();
}
