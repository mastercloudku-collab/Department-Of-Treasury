const report = document.getElementById('kpi-report');

if (report) {
  const monthSelect = document.getElementById('kpi-report-month');
  const unitSelect = document.getElementById('kpi-report-unit');
  const rawValues = new Map();
  const yearInput = document.getElementById('kpi-report-year');
  const status = document.getElementById('kpi-report-status');
  const saveButton = document.getElementById('kpi-report-save');
  const viewButton = document.getElementById('kpi-report-view');
  const printButton = document.getElementById('kpi-report-print');
  const excelButton = document.getElementById('kpi-report-excel');
  const buttons = [saveButton, viewButton, printButton, excelButton];
  const monthNames = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
    'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'];
  const fields = [...report.querySelectorAll('input[data-section]')];
  let revision = 0;
  let loaded = false;
  let dirty = false;
  let busy = false;

  function setStatus(message, kind = '') {
    status.textContent = message;
    status.className = `kpi-report-status${kind ? ` ${kind}` : ''}`;
  }

  function setBusy(value) {
    busy = value;
    buttons.forEach(button => { button.disabled = value || !loaded; });
  }

  function markDirty() {
    dirty = true;
    saveButton.disabled = busy || !loaded;
    setStatus('Ada perubahan yang belum disimpan.', 'dirty');
  }

  function numericCell(value) {
    let raw = value.trim();
    if (!raw || raw === '-') return null;
    const percent = raw.endsWith('%');
    if (percent) raw = raw.slice(0, -1);
    const comma = raw.lastIndexOf(',');
    const dot = raw.lastIndexOf('.');
    if (comma >= 0 && dot >= 0) {
      raw = comma > dot ? raw.replaceAll('.', '').replace(',', '.') : raw.replaceAll(',', '');
    } else if (comma >= 0) {
      raw = raw.split(',').length > 2
        ? raw.replaceAll(',', '') : raw.replace(',', '.');
    } else if (dot >= 0 && (raw.split('.').length > 2 || raw.length - dot - 1 === 3)) {
      raw = raw.replaceAll('.', '');
    }
    if (!/^-?(?:\d+(?:\.\d+)?|\.\d+)$/.test(raw)) return null;
    const number = Number(raw);
    return Number.isFinite(number) ? number / (percent ? 100 : 1) : null;
  }

  function isPercentage(field) {
    return (field.dataset.section.startsWith('summary') && Number(field.dataset.col) >= 3)
      || (rawValues.get(field) || '').endsWith('%');
  }

  function formatNominal(field) {
    const raw = rawValues.get(field) ?? '';
    const number = numericCell(raw);
    if (number === null) { field.value = raw; return; }
    const percent = raw.endsWith('%');
    const divisor = unitSelect.value === 'billion' && !isPercentage(field) ? 1e9 : 1;
    field.value = new Intl.NumberFormat('id-ID', {
      minimumFractionDigits: percent ? 0 : (divisor === 1e9 ? 2 : 0),
      maximumFractionDigits: percent ? 0 : (divisor === 1e9 ? 2 : 10)
    })
      .format((percent ? number * 100 : number) / divisor) + (percent ? '%' : '');
  }

  function captureValue(field) {
    const raw = field.value.trim();
    const number = numericCell(raw);
    if (number === null || unitSelect.value !== 'billion' || isPercentage(field) || raw.endsWith('%')) {
      rawValues.set(field, raw);
    } else {
      rawValues.set(field, new Intl.NumberFormat('id-ID', {useGrouping: false, maximumFractionDigits: 10}).format(number * 1e9));
    }
  }

  function renderSourceCharts() {
    const host = document.getElementById('kpi-source-charts');
    if (!host) return;
    const metrics = [
      {label: 'Strategic Initiative Execution', targetRow: 0, actualRow: 1,
        source: 'Monitoring KPI Penerimaan'},
      {label: 'Timely Task', targetRow: 2, actualRow: 3,
        source: 'FBL5N ALL ITEM (AB, DZ, DA)'},
    ];
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const svgNS = 'http://www.w3.org/2000/svg';
    const makeSvg = (name, attributes = {}, text = '') => {
      const node = document.createElementNS(svgNS, name);
      Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, String(value)));
      if (text) node.textContent = text;
      return node;
    };
    const divisor = unitSelect.value === 'billion' ? 1e9 : 1;
    const numberFormat = new Intl.NumberFormat('id-ID', {maximumFractionDigits: 2});
    const axisFormat = new Intl.NumberFormat('id-ID', {notation: 'compact', maximumFractionDigits: 1});
    const cards = metrics.map((metric) => {
      const valuesForRow = row => months.map((_, monthIndex) => {
        const field = fields.find(item => item.dataset.section === 'main'
          && Number(item.dataset.row) === row && Number(item.dataset.col) === monthIndex + 1);
        const value = field ? numericCell(rawValues.get(field) || '') : null;
        return value === null ? null : value / divisor;
      });
      const target = valuesForRow(metric.targetRow);
      const actual = valuesForRow(metric.actualRow);
      const card = document.createElement('article');
      card.className = 'kpi-source-chart-card';
      const title = document.createElement('h4');
      title.textContent = metric.label;
      const source = document.createElement('p');
      source.textContent = `Sumber realisasi: ${metric.source}`;
      card.append(title, source);
      if (![...target, ...actual].some(value => value !== null)) {
        const empty = document.createElement('div');
        empty.className = 'kpi-source-chart-empty';
        empty.textContent = 'Belum ada target atau realisasi untuk ditampilkan.';
        card.append(empty);
        return card;
      }

      const width = 720;
      const height = 240;
      const left = 52;
      const right = 10;
      const top = 12;
      const bottom = 198;
      const plotWidth = width - left - right;
      const plotHeight = bottom - top;
      const all = [...target, ...actual].filter(value => value !== null);
      let min = Math.min(0, ...all);
      let max = Math.max(0, ...all);
      if (min === max) max = min + 1;
      const y = value => top + (max - value) / (max - min) * plotHeight;
      const zeroY = y(0);
      const svg = makeSvg('svg', {viewBox: `0 0 ${width} ${height}`, role: 'img',
        'aria-label': `${metric.label}: target dan realisasi bulanan dalam ${unitSelect.value === 'billion' ? 'miliar' : 'nilai asli'}`});
      svg.append(makeSvg('title', {}, `${metric.label} — target dan realisasi per bulan`));
      for (let tick = 0; tick <= 4; tick += 1) {
        const value = max - (max - min) * tick / 4;
        const tickY = y(value);
        svg.append(makeSvg('line', {x1: left, y1: tickY, x2: width - right, y2: tickY,
          class: tick === 4 * (zeroY - top) / plotHeight ? 'kpi-source-chart-zero' : 'kpi-source-chart-grid'}));
        const label = makeSvg('text', {x: left - 7, y: tickY + 3, 'text-anchor': 'end', class: 'kpi-source-chart-axis'}, axisFormat.format(value));
        svg.append(label);
      }
      const groupWidth = plotWidth / months.length;
      const barWidth = Math.min(16, groupWidth * .28);
      months.forEach((month, index) => {
        const center = left + groupWidth * (index + .5);
        [[target[index], 'target', center - barWidth - 1],
          [actual[index], 'actual', center + 1]].forEach(([value, kind, x]) => {
          if (value === null) return;
          const valueY = y(value);
          const rect = makeSvg('rect', {x, y: Math.min(valueY, zeroY), width: barWidth,
            height: Math.max(1, Math.abs(zeroY - valueY)), rx: 2, class: `kpi-source-chart-bar ${kind}`});
          rect.append(makeSvg('title', {}, `${month}: ${kind === 'target' ? 'Target' : 'Realisasi'} ${numberFormat.format(value)}`));
          svg.append(rect);
        });
        svg.append(makeSvg('text', {x: center, y: 220, 'text-anchor': 'middle', class: 'kpi-source-chart-month'}, month));
      });
      card.append(svg);
      return card;
    });
    host.replaceChildren(...cards);
  }

  function updateTotals() {
    for (let row = 0; row < 4; row++) {
      const rowFields = fields.filter(field => field.dataset.section === 'main' && Number(field.dataset.row) === row);
      const values = rowFields.filter(field => Number(field.dataset.col) > 0)
        .map(field => numericCell(rawValues.get(field) || '')).filter(value => value !== null);
      const total = rowFields.find(field => Number(field.dataset.col) === 0);
      rawValues.set(total, values.length ? new Intl.NumberFormat('id-ID', {useGrouping: false, maximumFractionDigits: 10})
        .format(values.reduce((sum, value) => sum + value, 0)) : '');
      formatNominal(total);
    }
    updateSummary();
    renderSourceCharts();
  }

  function updateSummary() {
    const number = field => numericCell(rawValues.get(field) || '') ?? 0;
    const text = value => new Intl.NumberFormat('id-ID', {useGrouping: false, maximumFractionDigits: 10}).format(value);
    for (const [section, start, end] of [['summary', 1, 6], ['summary_s2', 7, 12], ['summary_year', 1, 12]]) {
    for (let metric = 0; metric < 2; metric++) {
      const main = fields.filter(field => field.dataset.section === 'main');
      const sum = row => main.filter(field => Number(field.dataset.row) === row
        && Number(field.dataset.col) >= start && Number(field.dataset.col) <= end)
        .reduce((total, field) => total + number(field), 0);
      const actual = sum(metric * 2 + 1);
      const target = sum(metric * 2);
      const endYear = number(main.find(field => Number(field.dataset.row) === metric * 2 && Number(field.dataset.col) === 0));
      const values = [text(actual), text(target), text(endYear),
        target ? text(actual / target * 100) + '%' : '', endYear ? text(actual / endYear * 100) + '%' : ''];
      fields.filter(field => field.dataset.section === section && Number(field.dataset.row) === metric)
        .forEach(field => { rawValues.set(field, values[Number(field.dataset.col)]); formatNominal(field); });
    }
  }
  }

  unitSelect.addEventListener('change', () => {
    fields.forEach(formatNominal);
    renderSourceCharts();
    document.querySelector('.kpi-report-title .report-unit').textContent = unitSelect.value === 'billion'
      ? 'Satuan: Miliar (nilai asli ? 1.000.000.000)' : 'Satuan: Nilai asli tanpa Rp';
  });

  function selectedPeriod() {
    return {year: Number(yearInput.value), month: Number(monthSelect.value)};
  }

  function updateTitle() {
    document.getElementById('kpi-report-year-title').textContent = yearInput.value;
  }

  async function loadReport(force = false) {
    if (dirty && !force && !window.confirm('Perubahan belum disimpan. Buang perubahan dan pindah periode?')) {
      return false;
    }
    const {year, month} = selectedPeriod();
    if (!Number.isInteger(year) || year < 2000 || year > 2100) {
      setStatus('Tahun harus antara 2000 dan 2100.', 'error');
      return false;
    }
    setBusy(true);
    loaded = false;
    updateTitle();
    setStatus('Memuat data laporan…');
    try {
      const response = await fetch(`/database-kpi/report?year=${year}&month=${month}`, {headers: {'Accept': 'application/json'}});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Laporan tidak dapat dimuat.');
      revision = data.revision;
      fields.forEach(field => {
        const value = data.report[field.dataset.section][Number(field.dataset.row)][Number(field.dataset.col)];
        rawValues.set(field, value ?? '');
        formatNominal(field);
      });
      updateTotals();
      dirty = false;
      loaded = true;
      setBusy(false);
      setStatus('Data siap. Perubahan tersimpan untuk bulan dan tahun yang dipilih.');
      return true;
    } catch (error) {
      setBusy(false);
      loaded = false;
      setStatus(error.message || 'Terjadi kesalahan saat memuat data.', 'error');
      return false;
    }
  }

  function collectReport() {
    fields.forEach(formatNominal);
    updateTotals();
    const result = {main: Array.from({length: 4}, () => Array(13).fill('')),
      summary: Array.from({length: 2}, () => Array(5).fill('')),
      summary_s2: Array.from({length: 2}, () => Array(5).fill('')),
      summary_year: Array.from({length: 2}, () => Array(5).fill(''))};
    fields.forEach(field => {
      result[field.dataset.section][Number(field.dataset.row)][Number(field.dataset.col)] = rawValues.get(field) ?? '';
    });
    return result;
  }

  async function saveReport() {
    if (!loaded || busy) return false;
    if (!dirty) return true;
    setBusy(true);
    setStatus('Menyimpan laporan…');
    try {
      const response = await fetch('/database-kpi/save', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-CSRF-Token': report.dataset.csrf},
        body: JSON.stringify({...selectedPeriod(), revision, report: collectReport()})
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Laporan tidak dapat disimpan.');
      revision = data.revision;
      fields.forEach(field => {
        rawValues.set(field, data.report[field.dataset.section][Number(field.dataset.row)][Number(field.dataset.col)] ?? '');
        formatNominal(field);
      });
      updateTotals();
      dirty = false;
      setBusy(false);
      setStatus('Laporan berhasil disimpan.');
      return true;
    } catch (error) {
      setBusy(false);
      setStatus(error.message || 'Terjadi kesalahan saat menyimpan.', 'error');
      return false;
    }
  }

  fields.forEach(field => {
    if (field.dataset.section.startsWith('summary') || (field.dataset.section === 'main' && (Number(field.dataset.col) === 0 || [1, 3].includes(Number(field.dataset.row))))) {
      field.readOnly = true;
      field.title = field.dataset.section.startsWith('summary') ? 'Dihitung otomatis dari bulan semester terkait dan target tahunan' : Number(field.dataset.col) === 0 ? 'Total otomatis dari Jan?Des'
        : Number(field.dataset.row) === 1
          ? 'Otomatis dari Monitoring KPI Penerimaan: bulan sebelumnya dikurangi bulan berjalan'
          : 'Otomatis dari FBL5N ALL ITEM: AB, DZ, DA berdasarkan Tanggal Penarikan SAP';
    } else {
      field.addEventListener('input', () => { captureValue(field); updateTotals(); markDirty(); });
      field.addEventListener('blur', () => { formatNominal(field); updateTotals(); });
    }
  });
  saveButton.addEventListener('click', saveReport);
  monthSelect.addEventListener('change', () => loadReport());
  yearInput.addEventListener('change', () => loadReport());
  yearInput.addEventListener('keydown', event => {
    if (event.key === 'Enter') { event.preventDefault(); loadReport(); }
  });

  async function openReport(path, print = false) {
    const windowTab = window.open('about:blank', '_blank');
    if (!windowTab) {
      setStatus('Izinkan pop-up untuk membuka tampilan laporan.', 'error');
      return;
    }
    if (!(await saveReport())) {
      windowTab.close();
      return;
    }
    const {year, month} = selectedPeriod();
    windowTab.location = `${path}?year=${year}&month=${month}&unit=${unitSelect.value}${print ? '&print=1' : ''}`;
  }

  viewButton.addEventListener('click', () => openReport('/database-kpi/view'));
  printButton.addEventListener('click', () => openReport('/database-kpi/view', true));
  excelButton.addEventListener('click', async () => {
    if (!(await saveReport())) return;
    const {year, month} = selectedPeriod();
    window.location = `/database-kpi/excel?year=${year}&month=${month}&unit=${unitSelect.value}`;
  });

  loadReport(true);
}
