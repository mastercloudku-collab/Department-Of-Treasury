(() => {
  const root = document.getElementById('ds-receipts');
  if (!root) return;

  const receiptTable = root.querySelector('.receipt-table');
  const receiptBody = receiptTable?.tBodies[0];
  const customerRows = receiptBody ? [...receiptBody.rows].filter(row => row.cells.length > 1) : [];
  if (customerRows.length) {
    const orderKey = 'ds-receipts-customer-order-v1';
    let orderedRows = customerRows;
    try {
      const savedNames = JSON.parse(localStorage.getItem(orderKey) || '[]');
      orderedRows = [...customerRows].sort((a, b) => {
        const ai = savedNames.indexOf(a.cells[0]?.textContent.trim());
        const bi = savedNames.indexOf(b.cells[0]?.textContent.trim());
        return (ai < 0 ? Number.MAX_SAFE_INTEGER : ai) - (bi < 0 ? Number.MAX_SAFE_INTEGER : bi);
      });
    } catch (_) { /* Ignore malformed local preferences. */ }

    const meta = root.querySelector('.receipt-sheet-meta');
    const controls = document.createElement('div');
    controls.className = 'receipt-order-controls';
    const edit = document.createElement('button');
    edit.type = 'button';
    edit.className = 'outline';
    edit.textContent = 'Edit urutan';
    const save = document.createElement('button');
    save.type = 'button';
    save.className = 'primary';
    save.textContent = 'Simpan';
    save.hidden = true;
    const hint = document.createElement('span');
    hint.className = 'receipt-order-hint';
    hint.textContent = 'Seret baris customer untuk mengatur urutan';
    edit.hidden = customerRows.length < 2;
    const visibilityKey = 'ds-receipts-hidden-customers-v1';
    let hiddenNames = [];
    try { hiddenNames = JSON.parse(localStorage.getItem(visibilityKey) || '[]'); } catch (_) {}
    const visibility = document.createElement('details');
    visibility.className = 'receipt-visibility-menu';
    const summary = document.createElement('summary');
    summary.textContent = 'Pilih tampilan';
    const menu = document.createElement('div');
    menu.className = 'receipt-visibility-popover';
    const menuActions = document.createElement('div');
    menuActions.className = 'receipt-visibility-actions';
    const showAll = document.createElement('button');
    showAll.type = 'button';
    showAll.textContent = 'Tampilkan semua';
    const hideAll = document.createElement('button');
    hideAll.type = 'button';
    hideAll.textContent = 'Sembunyikan semua';
    menuActions.append(showAll, hideAll);
    const options = document.createElement('div');
    options.className = 'receipt-visibility-options';
    const checkboxes = new Map();
    orderedRows.forEach(row => {
      const name = row.cells[0]?.textContent.trim();
      const label = document.createElement('label');
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.checked = !hiddenNames.includes(name);
      checkbox.dataset.customer = name;
      label.append(checkbox, document.createTextNode(name));
      options.append(label);
      checkboxes.set(name, checkbox);
    });
    const applyVisibility = () => {
      orderedRows.forEach(row => {
        const name = row.cells[0]?.textContent.trim();
        row.hidden = checkboxes.get(name)?.checked === false;
      });
      const visibleCount = [...checkboxes.values()].filter(input => input.checked).length;
      summary.textContent = `Pilih tampilan (${visibleCount}/${checkboxes.size})`;
    };
    const applyButton = document.createElement('button');
    applyButton.type = 'button';
    applyButton.className = 'primary';
    applyButton.textContent = 'Terapkan';
    showAll.addEventListener('click', () => checkboxes.forEach(input => { input.checked = true; }));
    hideAll.addEventListener('click', () => checkboxes.forEach(input => { input.checked = false; }));
    applyButton.addEventListener('click', () => {
      const currentNames = [...checkboxes.keys()];
      const hidden = new Set(hiddenNames.filter(name => !currentNames.includes(name)));
      checkboxes.forEach((input, name) => { if (!input.checked) hidden.add(name); });
      hiddenNames = [...hidden];
      try { localStorage.setItem(visibilityKey, JSON.stringify(hiddenNames)); } catch (_) {}
      applyVisibility();
      visibility.open = false;
    });
    menu.append(menuActions, options, applyButton);
    visibility.append(summary, menu);
    controls.append(edit, save, visibility, hint);
    meta?.append(controls);
    applyVisibility();

    let editing = false;
    let draggedRow = null;
    const render = () => orderedRows.forEach(row => receiptBody.append(row));
    const setEditing = active => {
      editing = active;
      edit.hidden = active;
      save.hidden = !active;
      receiptBody.classList.toggle('receipt-order-editing', active);
      orderedRows.forEach(row => { row.draggable = active; });
    };
    edit.addEventListener('click', () => setEditing(true));
    save.addEventListener('click', () => {
      try { localStorage.setItem(orderKey, JSON.stringify(orderedRows.map(row => row.cells[0]?.textContent.trim()))); } catch (_) {}
      setEditing(false);
    });
    orderedRows.forEach(row => {
      row.addEventListener('dragstart', event => {
        if (!editing) { event.preventDefault(); return; }
        draggedRow = row;
        event.dataTransfer.effectAllowed = 'move';
        event.dataTransfer.setData('text/plain', row.cells[0]?.textContent.trim() || 'customer');
      });
      row.addEventListener('dragover', event => {
        if (!editing || !draggedRow || draggedRow === row) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = 'move';
      });
      row.addEventListener('drop', event => {
        if (!editing || !draggedRow || draggedRow === row) return;
        event.preventDefault();
        const from = orderedRows.indexOf(draggedRow), to = orderedRows.indexOf(row);
        orderedRows.splice(from, 1);
        orderedRows.splice(to, 0, draggedRow);
        draggedRow = null;
        render();
      });
      row.addEventListener('dragend', () => { draggedRow = null; });
    });
    render();
  }

  const analytics = root.querySelector('.receipt-analytics');
  if (analytics) {
    const ns = 'http://www.w3.org/2000/svg';
    const parseAmount = text => {
      const value = (text || '').trim().replace(/\s/g, '').replace(/\./g, '').replace(',', '.');
      return value && value !== '-' ? Number(value) : 0;
    };
    const money = value => new Intl.NumberFormat('id-ID', {maximumFractionDigits: 2}).format(value);
    const compact = value => new Intl.NumberFormat('id-ID', {notation: 'compact', maximumFractionDigits: 1}).format(value);
    const element = (tag, attrs = {}, text = '') => {
      const node = document.createElementNS(ns, tag);
      Object.entries(attrs).forEach(([key, value]) => node.setAttribute(key, value));
      if (text) node.textContent = text;
      return node;
    };
    const monthLabels = [...root.querySelectorAll('.receipt-table thead tr:nth-child(2) th')].map(cell => cell.textContent.trim());
    const totalsRow = root.querySelector('.receipt-table tfoot tr');
    const monthlyValues = totalsRow ? [...totalsRow.cells].slice(1, 13).map(cell => parseAmount(cell.textContent)) : [];
    const forecastMonth = Number(analytics.dataset.forecastMonth) - 1;
    const monthChart = document.getElementById('receipt-month-chart');
    const monthInsight = document.getElementById('receipt-month-insight');
    const monthWidth = 760, monthHeight = 280, left = 58, right = 18, top = 18, bottom = 48;
    const plotWidth = monthWidth - left - right, plotHeight = monthHeight - top - bottom;
    const minValue = Math.min(0, ...monthlyValues);
    const maxValue = Math.max(0, ...monthlyValues);
    const magnitude = Math.max(Math.abs(minValue), Math.abs(maxValue));
    const step = magnitude ? 10 ** Math.floor(Math.log10(magnitude)) / 2 : 1;
    const axisMin = minValue < 0 ? -Math.ceil(Math.abs(minValue) / step) * step : 0;
    const axisMax = maxValue > 0 ? Math.ceil(maxValue / step) * step : 0;
    const range = axisMax - axisMin || 1;
    const yFor = value => top + plotHeight * (axisMax - value) / range;
    monthChart.setAttribute('viewBox', `0 0 ${monthWidth} ${monthHeight}`);
    monthChart.setAttribute('height', monthHeight);
    monthChart.setAttribute('aria-label', `Realisasi penerimaan bulanan tahun ${root.querySelector('.receipt-sheet-heading h3 span')?.textContent || ''}`);
    for (let tick = 0; tick <= 4; tick += 1) {
      const value = axisMin + range * tick / 4;
      const y = yFor(value);
      monthChart.append(element('line', {x1: left, x2: monthWidth - right, y1: y, y2: y, class: 'receipt-chart-grid'}));
      monthChart.append(element('text', {x: left - 9, y: y + 4, 'text-anchor': 'end', class: 'receipt-chart-axis'}, compact(value)));
    }
    const zeroY = yFor(0);
    const slotWidth = plotWidth / Math.max(monthLabels.length, 1);
    monthlyValues.forEach((value, index) => {
      const barX = left + slotWidth * index + slotWidth * .22;
      const valueY = yFor(value);
      const bar = element('rect', {x: barX, y: Math.min(zeroY, valueY), width: slotWidth * .56,
        height: Math.max(2, Math.abs(zeroY - valueY)), rx: 5,
        class: `${index === forecastMonth ? 'receipt-chart-bar receipt-chart-bar-forecast' : 'receipt-chart-bar'}${value < 0 ? ' receipt-chart-bar-negative' : ''}`});
      bar.append(element('title', {}, `${monthLabels[index] || ''}: Rp ${money(value)}${index === forecastMonth ? ' · bulan prognose terpilih' : ''}`));
      monthChart.append(bar);
      monthChart.append(element('text', {x: left + slotWidth * (index + .5), y: monthHeight - 18,
        'text-anchor': 'middle', class: 'receipt-chart-month-label'}, monthLabels[index] || ''));
    });
    if (monthlyValues.length) {
      const total = monthlyValues.reduce((sum, value) => sum + value, 0);
      const peakIndex = monthlyValues.reduce((best, value, index, values) => value > values[best] ? index : best, 0);
      monthInsight.textContent = `Total realisasi ${money(total)} · tertinggi ${monthLabels[peakIndex]} (${money(monthlyValues[peakIndex])}) · ${monthLabels[forecastMonth] || 'Bulan terpilih'}: ${money(monthlyValues[forecastMonth] || 0)}.`;
    } else {
      monthInsight.textContent = 'Data realisasi bulanan belum tersedia.';
    }

    const customerMetric = document.getElementById('receipt-customer-metric');
    const customerChart = document.getElementById('receipt-customer-chart');
    const customerInsight = document.getElementById('receipt-customer-insight');
    const customerRows = [...root.querySelectorAll('.receipt-table tbody tr')].filter(row => row.cells.length >= 15).map(row => ({
      name: row.cells[0].textContent.trim(), annual: parseAmount(row.cells[13].textContent),
      forecast: parseAmount(row.cells[14].textContent)
    }));
    const drawCustomers = () => {
      const key = customerMetric.value;
      const metricName = key === 'forecast' ? `prognose ${analytics.dataset.forecastLabel}` : 'total setahun';
      const items = customerRows.slice().sort((a, b) => b[key] - a[key]).slice(0, 10);
      const width = 760, rowHeight = 31, topOffset = 14, height = Math.max(105, topOffset + items.length * rowHeight + 26);
      const labelWidth = 180, valueWidth = 92, plotLeft = labelWidth + 10, plotRight = width - valueWidth - 10;
      const barWidth = plotRight - plotLeft;
      const min = Math.min(0, ...items.map(item => item[key]));
      const max = Math.max(0, ...items.map(item => item[key]));
      const magnitude = Math.max(Math.abs(min), Math.abs(max));
      const step = magnitude ? 10 ** Math.floor(Math.log10(magnitude)) / 2 : 1;
      const axisMin = min < 0 ? -Math.ceil(Math.abs(min) / step) * step : 0;
      const axisMax = max > 0 ? Math.ceil(max / step) * step : 0;
      const range = axisMax - axisMin || 1;
      const zeroX = plotLeft + barWidth * (0 - axisMin) / range;
      customerChart.replaceChildren();
      customerChart.setAttribute('viewBox', `0 0 ${width} ${height}`);
      customerChart.setAttribute('height', height);
      customerChart.setAttribute('aria-label', `Sepuluh customer teratas berdasarkan ${metricName}`);
      if (!items.length) {
        customerChart.append(element('text', {x: width / 2, y: 48, 'text-anchor': 'middle', class: 'receipt-chart-empty'}, 'Belum ada data customer untuk digambarkan.'));
        customerInsight.textContent = 'Belum ada data yang cocok dengan filter.';
        return;
      }
      for (let tick = 0; tick <= 4; tick += 1) {
        const tickValue = axisMin + range * tick / 4;
        const x = plotLeft + barWidth * tick / 4;
        customerChart.append(element('line', {x1: x, x2: x, y1: 4, y2: height - 20, class: 'receipt-chart-grid-vertical'}));
        customerChart.append(element('text', {x, y: height - 3, 'text-anchor': 'middle', class: 'receipt-chart-axis'}, compact(tickValue)));
      }
      items.forEach((item, index) => {
        const y = topOffset + index * rowHeight;
        const label = item.name.length > 25 ? `${item.name.slice(0, 23)}…` : item.name;
        customerChart.append(element('text', {x: labelWidth, y: y + 14, 'text-anchor': 'end', class: 'receipt-chart-customer-label'}, label));
        const valueX = plotLeft + barWidth * (item[key] - axisMin) / range;
        const fillWidth = Math.abs(valueX - zeroX);
        const bar = element('rect', {x: Math.min(valueX, zeroX), y: y + 2, width: Math.max(fillWidth ? 2 : 0, fillWidth), height: 16, rx: 5,
          class: `${key === 'forecast' ? 'receipt-chart-bar receipt-chart-bar-forecast' : 'receipt-chart-bar'}${item[key] < 0 ? ' receipt-chart-bar-negative' : ''}`});
        bar.append(element('title', {}, `${item.name}: Rp ${money(item[key])}`));
        customerChart.append(bar);
        customerChart.append(element('text', {x: width - 4, y: y + 15, 'text-anchor': 'end', class: 'receipt-chart-value'}, compact(item[key])));
      });
      customerInsight.textContent = `Menampilkan hingga ${items.length} customer teratas · total ${money(items.reduce((sum, item) => sum + item[key], 0))} pada daftar.`;
    };
    customerMetric.addEventListener('change', drawCustomers);
    drawCustomers();
  }

  const picker = root.querySelector('.receipt-type-picker');
  picker.addEventListener('change', () => {
    picker.querySelector('summary span').textContent = [...picker.querySelectorAll('input:checked')]
      .map(input => input.value).join(' + ') || 'Pilih Document Type';
  });
  document.addEventListener('click', event => { if (!picker.contains(event.target)) picker.open = false; });
  picker.addEventListener('keydown', event => {
    if (event.key === 'Escape') { picker.open = false; picker.querySelector('summary').focus(); }
  });
  root.querySelector('#receipt-reload').addEventListener('click', () => window.location.reload());

  let checking = false;
  async function check() {
    if (document.hidden || checking) return;
    checking = true;
    try {
      const response = await fetch(root.dataset.versionUrl, {cache: 'no-store', credentials: 'same-origin'});
      if (!response.ok) return;
      const data = await response.json();
      if (data.version !== root.dataset.version) root.querySelector('.receipt-live-status').hidden = false;
    } catch { /* Retry on the next interval. */ }
    finally { checking = false; }
  }
  window.setInterval(check, 15000);
  document.addEventListener('visibilitychange', check);
})();
