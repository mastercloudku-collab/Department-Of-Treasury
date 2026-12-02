(() => {
  const root = document.getElementById('ds-dashboard');
  if (!root) return;

  const filterForm = document.getElementById('ds-filters');
  const targetForm = document.getElementById('ds-target-form');
  const periodInput = document.getElementById('ds-period');
  const asOfInput = document.getElementById('ds-as-of');
  const currencySelect = document.getElementById('ds-currency');
  const agingGroupSelect = document.getElementById('ds-aging-group');
  const agingCustomerSelect = document.getElementById('ds-aging-customer');
  const groupYearSelect = document.getElementById('ds-group-year');
  const groupMonthSelect = document.getElementById('ds-group-month');
  const customerMovementYearSelect = document.getElementById('ds-customer-movement-year');
  const customerMovementGroupSelect = document.getElementById('ds-customer-movement-group');
  const customerMovementUnitSelect = document.getElementById('ds-customer-movement-unit');
  const customerMovementName2List = document.getElementById('ds-customer-movement-name2-list');
  const customerMovementName2Summary = document.getElementById('ds-customer-movement-name2-summary');
  const customerMovementName2Menu = document.getElementById('ds-customer-movement-name2-menu');
  const customerMovementName2All = document.getElementById('ds-customer-name2-all');
  const customerMovementName2None = document.getElementById('ds-customer-name2-none');
  const customerMovementName2Apply = document.getElementById('ds-customer-name2-apply');
  const status = document.getElementById('ds-status');
  const loadingIndicator = root.querySelector('.ds-loading-indicator');
  const loadingPercent = loadingIndicator?.querySelector('.ds-loading-percent');
  const loadingTrack = loadingIndicator?.querySelector('.ds-loading-track');
  const loadingFill = loadingIndicator?.querySelector('.ds-loading-fill');
  let progressTimer = null;
  let completeTimer = null;
  let loadingProgress = 0;
  const setLoadingProgress = (value) => {
    loadingProgress = value;
    if (loadingPercent) loadingPercent.textContent = `${value}%`;
    if (loadingFill) loadingFill.style.width = `${value}%`;
    loadingTrack?.setAttribute('aria-valuenow', String(value));
  };
  const startLoadingProgress = () => {
    clearInterval(progressTimer);
    clearTimeout(completeTimer);
    loadingIndicator?.classList.remove('is-complete');
    setLoadingProgress(8);
    progressTimer = setInterval(() => {
      if (loadingProgress < 94) setLoadingProgress(Math.min(94, loadingProgress + Math.max(1, Math.ceil((94 - loadingProgress) * 0.08))));
    }, 180);
  };
  const finishLoadingProgress = () => {
    clearInterval(progressTimer);
    progressTimer = null;
    setLoadingProgress(100);
    loadingIndicator?.classList.add('is-complete');
    completeTimer = setTimeout(() => loadingIndicator?.classList.remove('is-complete'), 450);
  };
  const loadingObserver = new MutationObserver(() => {
    if (root.getAttribute('aria-busy') === 'true') startLoadingProgress();
    else finishLoadingProgress();
  });
  loadingObserver.observe(root, {attributes: true, attributeFilter: ['aria-busy']});
  if (root.getAttribute('aria-busy') === 'true') startLoadingProgress();
  const format = new Intl.NumberFormat('id-ID', { maximumFractionDigits: 2 });
  const billionFormat = new Intl.NumberFormat('id-ID', { maximumFractionDigits: 2 });
  const fmtBillions = (value) => billionFormat.format(Number(value) / 1_000_000_000);
  let currentData = null;
  let customerMovementUnit = 'billion';
  const paymentRankFilters = {
    year: { mode: 'all', selected: new Set() },
    month: { mode: 'all', selected: new Set() },
    group: { mode: 'all', selected: new Set() },
    name2: { mode: 'all', selected: new Set() },
  };
  let selectedName2Values = new Set();
  let customerMovementName2Mode = 'all';
  const groupDonutVisibility = new Map();
  let requestNumber = 0;
  let reportPage = 1;
  let appliedReportQuery = '';
  let appliedReportSource = '';
  let appliedReportPageSize = '50';
  const reportForm = document.getElementById('ds-report-search');

  const fmt = (value) => {
    if (value === null || value === undefined || value === '') return '—';
    const number = Number(value);
    return Number.isFinite(number) ? format.format(number) : String(value);
  };
  const amount = (value) => value === null || value === undefined ? '—' : fmt(value);
  const fmtMovementValue = (value) => customerMovementUnit === 'original'
    ? fmt(value) : `${fmtBillions(value)} Miliar`;
  const updateText = (selector, value) => {
    const element = root.querySelector(selector);
    if (element) element.textContent = value;
  };
  const setStatus = (message, error = false) => {
    status.textContent = message;
    status.classList.toggle('is-error', error);
  };
  const currentParams = () => {
    const params = new URLSearchParams({
      period: periodInput.value,
      as_of: asOfInput.value,
      currency: currencySelect.value,
      group: agingGroupSelect.value,
      customer: agingCustomerSelect.value,
      customer_movement_year: customerMovementYearSelect.value,
      customer_movement_group: customerMovementGroupSelect.value,
      customer_movement_name2_mode: customerMovementName2Mode,
      page: String(reportPage),
      q: appliedReportQuery,
      source: appliedReportSource,
      page_size: appliedReportPageSize,
    });
    if (root.dataset.kpiAchievement === 'true') params.set('include_kpi_achievement', '1');
    selectedName2Values.forEach((value) => params.append('customer_movement_name2', value));
    Object.entries(paymentRankFilters).forEach(([key, filter]) => {
      params.set(`payment_rank_${key}_mode`, filter.mode);
      filter.selected.forEach((value) => params.append(`payment_rank_${key}`, value));
    });
    return params;
  };

  function populateCurrencies(currencies, selected) {
    const options = currencies.map((currency) => {
      const option = document.createElement('option');
      option.value = currency.code;
      option.textContent = `${currency.label} (${currency.count.toLocaleString('id-ID')} baris)`;
      return option;
    });
    currencySelect.replaceChildren(...options);
    currencySelect.value = selected;
  }

  function populateAgingFilters(filters = {}) {
    const groups = [new Option('Semua Group', ''), ...(filters.groups || []).map((item) =>
      new Option(item.label, item.value))];
    agingGroupSelect.replaceChildren(...groups);
    agingGroupSelect.value = filters.group || '';
    const customers = [new Option('Semua Customer', ''), ...(filters.customers || []).map((item) =>
      new Option(item.label, item.value))];
    agingCustomerSelect.replaceChildren(...customers);
    agingCustomerSelect.value = filters.customer || '';
  }

  function populateGroupPeriodFilters(periods, selectedPeriod) {
    const values = [...new Set([...(periods || []), selectedPeriod])].filter(Boolean);
    const years = [...new Set(values.map((value) => value.slice(0, 4)))].sort((left, right) => right.localeCompare(left));
    groupYearSelect.replaceChildren(...years.map((year) => new Option(year, year)));
    const [year, month] = selectedPeriod.split('-');
    groupYearSelect.value = year;
    const monthLabels = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
      'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'];
    groupMonthSelect.replaceChildren(...monthLabels.map((label, index) =>
      new Option(label, String(index + 1).padStart(2, '0'))));
    groupMonthSelect.value = month;
  }

  function renderWarnings(warnings) {
    const container = document.getElementById('ds-warnings');
    container.replaceChildren();
    container.hidden = warnings.length === 0;
    if (!warnings.length) return;
    const summary = document.createElement('strong');
    summary.textContent = 'Catatan kualitas data';
    const list = document.createElement('ul');
    warnings.forEach((warning) => {
      const item = document.createElement('li');
      const message = typeof warning === 'string' ? warning : warning.message;
      if (warning.url || warning.action === 'currency') {
        const control = document.createElement(warning.url ? 'a' : 'button');
        control.className = 'ds-warning-link';
        if (warning.url) control.href = warning.url;
        else {
          control.type = 'button';
          control.addEventListener('click', () => {
            currencySelect.focus();
            currencySelect.scrollIntoView({behavior: 'smooth', block: 'center'});
          });
        }
        const text = document.createElement('span');
        text.textContent = message;
        const action = document.createElement('span');
        action.className = 'ds-warning-action';
        action.textContent = warning.action === 'currency' ? 'Pilih mata uang →' : 'Periksa data →';
        control.append(text, action);
        item.append(control);
      } else item.textContent = message;
      list.append(item);
    });
    container.append(summary, list);
  }

  function renderSources(sources) {
    const box = document.getElementById('ds-sources');
    box.replaceChildren();
    sources.forEach((source) => {
      const card = document.createElement('article');
      card.className = 'ds-source';
      const link = document.createElement('a');
      link.href = source.dataset === 'fbl5n_open_item' ? root.dataset.openItemUrl : root.dataset.allItemUrl;
      link.textContent = source.label;
      const summary = document.createElement('p');
      const amountColumn = source.amount_column || 'kolom nominal belum dikenali';
      const currencyColumn = source.currency_column || 'mata uang belum tersedia';
      summary.textContent = `${source.rows.toLocaleString('id-ID')} baris · ${amountColumn} · ${currencyColumn}`;
      card.append(link, summary);
      box.append(card);
    });
  }

  function renderAging(rows) {
    const container = document.getElementById('ds-aging');
    container.replaceChildren();
    const values = rows.map((row) => Number(row.amount) || 0);
    const max = Math.max(0, ...values);
    rows.forEach((row) => {
      const line = document.createElement('div');
      line.className = `ds-aging-row ds-aging-row-${row.key}`;
      const label = document.createElement('div');
      label.className = 'ds-aging-label';
      const name = document.createElement('span');
      name.textContent = row.label;
      const total = document.createElement('strong');
      total.textContent = row.amount === null ? 'Tidak tersedia'
        : `${fmtBillions(row.amount)} Miliar · ${row.count.toLocaleString('id-ID')}`;
      if (row.amount !== null) total.title = `${fmt(row.amount)} ${currentData?.currency || ''}`;
      label.append(name, total);
      const track = document.createElement('div');
      track.className = 'ds-aging-track';
      track.setAttribute('aria-hidden', 'true');
      const fill = document.createElement('span');
      fill.style.width = `${max > 0 ? Math.max(0, Math.min(100, (Number(row.amount) || 0) / max * 100)) : 0}%`;
      if (row.amount !== null) track.title = `${row.label}: ${fmt(row.amount)} ${currentData?.currency || ''}`;
      track.append(fill);
      line.append(label, track);
      container.append(line);
    });
  }

  function renderAgingMix(rows) {
    const donut = document.getElementById('ds-aging-donut');
    const legend = document.getElementById('ds-aging-legend');
    const colors = ['#a3c9b4', '#70aa8b', '#428768', '#155e50', '#c18e51', '#aabcb2'];
    rows = rows.filter((row) => row.key !== 'total');
    const values = rows.map((row) => Math.max(0, Number(row.amount) || 0));
    const total = values.reduce((sum, value) => sum + value, 0);
    legend.replaceChildren();
    let cursor = 0;
    const stops = [];
    rows.forEach((row, index) => {
      const share = total ? values[index] / total * 100 : 0;
      const start = cursor;
      cursor += share;
      stops.push(`${colors[index % colors.length]} ${start}% ${cursor}%`);
      const item = document.createElement('div');
      item.className = 'ds-aging-legend-item';
      const swatch = document.createElement('i');
      swatch.style.backgroundColor = colors[index % colors.length];
      const label = document.createElement('span');
      label.textContent = row.label;
      const value = document.createElement('strong');
      value.textContent = row.amount === null ? 'Tidak tersedia'
        : `${fmtBillions(row.amount)} Miliar · ${fmt(share)}%`;
      if (row.amount !== null) value.title = `${fmt(row.amount)} ${currentData?.currency || ''}`;
      item.append(swatch, label, value);
      legend.append(item);
    });
    donut.style.background = total ? `conic-gradient(${stops.join(', ')})` : '#edf2ef';
    donut.replaceChildren();
    const totalCenter = document.createElement('span');
    totalCenter.className = 'ds-aging-donut-total';
    const totalValue = document.createElement('strong');
    totalValue.textContent = total ? fmtBillions(total) : '0';
    const totalUnit = document.createElement('small');
    totalUnit.textContent = 'Miliar';
    totalCenter.append(totalValue, totalUnit);
    donut.append(totalCenter);
    donut.title = `Total piutang debit: ${fmt(total)} ${currentData?.currency || ''}`;
    donut.setAttribute('aria-label', total
      ? `Total piutang debit ${fmtBillions(total)} miliar; komposisi ditampilkan menurut umur piutang`
      : 'Komposisi umur piutang tidak tersedia atau bernilai nol');
  }

  function renderGroupDonuts(rows) {
    const container = document.getElementById('ds-group-donuts');
    const visibilityMenu = document.getElementById('ds-group-donut-visibility-list');
    const colors = { opening: '#eab308', payment: '#15803d', invoice: '#dc2626' };
    const monthNames = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
      'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'];
    const period = currentData?.group_totals_period || currentData?.period || '';
    const [selectedYear, selectedMonth] = period.split('-').map(Number);
    const currentMonthLabel = selectedYear && selectedMonth
      ? `${monthNames[selectedMonth - 1]} ${selectedYear}` : 'bulan terpilih';
    const previousMonth = selectedMonth === 1 ? 12 : selectedMonth - 1;
    const previousYear = selectedMonth === 1 ? selectedYear - 1 : selectedYear;
    const previousMonthLabel = selectedYear && selectedMonth
      ? `${monthNames[previousMonth - 1]} ${previousYear}` : 'bulan sebelumnya';
    container.replaceChildren();
    visibilityMenu.replaceChildren();
    if (!rows.length) {
      const empty = document.createElement('p');
      empty.className = 'ds-empty';
      empty.textContent = 'Belum ada data per Group.';
      container.append(empty);
      return;
    }
    rows.forEach((row) => {
      const receivable = row.receivable === null ? null : Number(row.receivable) || 0;
      const opening = row.opening === null ? null : Number(row.opening) || 0;
      const payment = row.payment === null ? null : Number(row.payment) || 0;
      const invoice = row.invoice === null ? null : Number(row.invoice) || 0;
      const hasValue = (opening !== null && opening > 0) || (receivable !== null && receivable > 0)
        || (payment !== null && payment > 0)
        || (invoice !== null && invoice > 0);
      const choice = document.createElement('label');
      choice.className = 'ds-group-donut-visibility-option';
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.checked = groupDonutVisibility.has(row.group)
        ? groupDonutVisibility.get(row.group) : hasValue;
      checkbox.addEventListener('change', () => {
        groupDonutVisibility.set(row.group, checkbox.checked);
        renderGroupDonuts(rows);
      });
      const name = document.createElement('span');
      name.textContent = row.group + (hasValue ? '' : ' (kosong)');
      choice.append(checkbox, name);
      visibilityMenu.append(choice);
    });
    const visibleRows = rows.filter((row) => {
      const hasValue = (row.opening !== null && Number(row.opening) > 0)
        || (row.receivable !== null && Number(row.receivable) > 0)
        || (row.payment !== null && Number(row.payment) > 0)
        || (row.invoice !== null && Number(row.invoice) > 0);
      return groupDonutVisibility.has(row.group) ? groupDonutVisibility.get(row.group) : hasValue;
    });
    if (!visibleRows.length) {
      const empty = document.createElement('p');
      empty.className = 'ds-empty';
      empty.textContent = 'Semua donat disembunyikan. Pilih Group dari menu “Tampilkan donat” untuk membukanya.';
      container.append(empty);
    }
    visibleRows.forEach((row) => {
      const receivable = row.receivable === null ? null : Math.max(0, Number(row.receivable) || 0);
      const opening = row.opening === null ? null : Math.max(0, Number(row.opening) || 0);
      const payment = row.payment === null ? null : Math.max(0, Number(row.payment) || 0);
      const invoice = row.invoice === null ? null : Math.max(0, Number(row.invoice) || 0);
      const total = (opening || 0) + (payment || 0) + (invoice || 0);
      const openingShare = total && opening !== null ? opening / total * 100 : 0;
      const paymentShare = total && payment !== null ? payment / total * 100 : 0;
      const invoiceShare = total && invoice !== null ? invoice / total * 100 : 0;
      const paymentStop = openingShare + paymentShare;
      const card = document.createElement('article');
      card.className = 'ds-group-donut-card';
      card.setAttribute('role', 'listitem');
      const heading = document.createElement('h3');
      heading.textContent = row.group;
      heading.title = row.group;
      const layout = document.createElement('div');
      layout.className = 'ds-group-donut-layout';
      const donut = document.createElement('div');
      donut.className = 'ds-group-donut';
      donut.setAttribute('role', 'img');
      donut.setAttribute('aria-label', `${row.group}: saldo ${previousMonthLabel} ${amount(row.opening)}, invoice/release ${currentMonthLabel} ${amount(row.invoice)}, pembayaran ${currentMonthLabel} ${amount(row.payment)}, sisa saldo ${currentMonthLabel} ${amount(row.receivable)} ${currentData?.currency || ''}`);
      const hasKnownValue = opening !== null || payment !== null || invoice !== null;
      donut.style.background = total && hasKnownValue
        ? `conic-gradient(${colors.opening} 0 ${openingShare}%, ${colors.payment} ${openingShare}% ${paymentStop}%, ${colors.invoice} ${paymentStop}% 100%)`
        : '#edf2ef';
      const center = document.createElement('span');
      center.className = 'ds-group-donut-total';
      const centerValue = document.createElement('strong');
      centerValue.textContent = receivable !== null ? fmtBillions(receivable) : 'N/A';
      const centerUnit = document.createElement('small');
      centerUnit.textContent = receivable !== null ? `Sisa Saldo Bulan ${currentMonthLabel}` : '';
      center.append(centerValue, centerUnit);
      donut.append(center);
      const legend = document.createElement('div');
      legend.className = 'ds-group-donut-legend';
      [
        { label: `Saldo Bulan ${previousMonthLabel}`, key: 'opening', value: row.opening, share: openingShare },
        { label: `Pembayaran bulan ${currentMonthLabel}`, key: 'payment', value: row.payment, share: paymentShare },
        { label: `Invoice/Release bulan ${currentMonthLabel}`, key: 'invoice', value: row.invoice, share: invoiceShare },
      ].forEach((metric) => {
        const line = document.createElement('div');
        line.className = 'ds-group-donut-legend-item';
        const swatch = document.createElement('i');
        swatch.style.backgroundColor = colors[metric.key];
        const label = document.createElement('span');
        label.textContent = metric.label;
        const value = document.createElement('strong');
        value.textContent = metric.value === null ? 'Tidak tersedia'
          : `${fmtBillions(metric.value)} Miliar · ${fmt(metric.share)}%`;
        if (metric.value !== null) value.title = `${fmt(metric.value)} ${currentData?.currency || ''}`;
        line.append(swatch, label, value);
        legend.append(line);
      });
      layout.append(donut, legend);
      card.append(heading, layout);
      container.append(card);
    });
  }

  function renderTrend(rows, year) {
    const container = document.getElementById('ds-trend');
    container.replaceChildren();
    const previousYear = Number(year) - 1;
    const values = rows.flatMap((row) => [Number(row.release) || 0, Number(row.previous_release) || 0,
      Number(row.payment) || 0, Number(row.previous_payment) || 0]);
    const max = Math.max(0, ...values);
    if (!rows.length) {
      const empty = document.createElement('p');
      empty.className = 'ds-empty';
      empty.textContent = 'Belum ada periode untuk ditampilkan.';
      container.append(empty);
      return;
    }
    rows.forEach((row) => {
      const column = document.createElement('div');
      column.className = 'ds-trend-column';
      column.setAttribute('aria-label', `${row.label}: Release ${year} ${amount(row.release)}, Release ${previousYear} ${amount(row.previous_release)}, Payment ${year} ${amount(row.payment)}, Payment ${previousYear} ${amount(row.previous_payment)}`);
      const track = document.createElement('div');
      track.className = 'ds-trend-track';
      [['release', 'ds-release-bar', `Release ${year}`],
        ['previous_release', 'ds-release-prior-bar', `Release ${previousYear}`],
        ['payment', 'ds-payment-bar', `Payment ${year}`],
        ['previous_payment', 'ds-payment-prior-bar', `Payment ${previousYear}`]].forEach(([key, className, label]) => {
        const bar = document.createElement('span');
        bar.className = className;
        const numeric = Number(row[key]);
        bar.style.height = row[key] === null ? '0%' : `${max > 0 ? Math.max(2, Math.min(100, (numeric || 0) / max * 100)) : 0}%`;
        bar.title = `${label} ${row.label}: ${amount(row[key])}`;
        track.append(bar);
      });
      const label = document.createElement('span');
      label.className = 'ds-trend-label';
      label.textContent = row.label;
      column.append(track, label);
      container.append(column);
    });
  }

  function renderTrendLines(rows, year) {
    const container = document.getElementById('ds-trend-lines');
    container.replaceChildren();
    if (!rows.length) {
      const empty = document.createElement('p');
      empty.className = 'ds-empty';
      empty.textContent = 'Belum ada periode untuk ditampilkan.';
      container.append(empty);
      return;
    }
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 1000 280');
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', `Tren Release dan Payment bulanan tahun ${year} dibanding ${Number(year) - 1}`);
    const title = document.createElementNS(ns, 'title');
    title.textContent = `Tren Release dan Payment ${year} dan ${Number(year) - 1}`;
    svg.append(title);
    const left = 64; const right = 20; const top = 18; const bottom = 44;
    const width = 1000 - left - right; const height = 280 - top - bottom;
    const series = [
      { key: 'release', label: `Release ${year}`, color: '#155e50' },
      { key: 'previous_release', label: `Release ${Number(year) - 1}`, color: '#9ac6ad', dash: '7 5' },
      { key: 'payment', label: `Payment ${year}`, color: '#2e938f' },
      { key: 'previous_payment', label: `Payment ${Number(year) - 1}`, color: '#9bd1c8', dash: '7 5' },
    ];
    const numericValues = rows.flatMap((row) => series.map(({ key }) => row[key] === null ? null : Number(row[key])))
      .filter((value) => Number.isFinite(value));
    const max = Math.max(0, ...numericValues);
    const scaleMax = max || 1;
    const compact = new Intl.NumberFormat('id-ID', { notation: 'compact', maximumFractionDigits: 1 });
    for (let index = 0; index <= 4; index += 1) {
      const ratio = index / 4;
      const y = top + height - height * ratio;
      const line = document.createElementNS(ns, 'line');
      line.setAttribute('x1', left); line.setAttribute('x2', 1000 - right);
      line.setAttribute('y1', y); line.setAttribute('y2', y); line.setAttribute('class', 'ds-line-grid');
      const label = document.createElementNS(ns, 'text');
      label.setAttribute('x', left - 9); label.setAttribute('y', y + 4);
      label.setAttribute('text-anchor', 'end'); label.setAttribute('class', 'ds-line-axis-label');
      label.textContent = compact.format(scaleMax * ratio);
      svg.append(line, label);
    }
    rows.forEach((row, index) => {
      const x = rows.length === 1 ? left + width / 2 : left + width * index / (rows.length - 1);
      const label = document.createElementNS(ns, 'text');
      label.setAttribute('x', x); label.setAttribute('y', 264);
      label.setAttribute('text-anchor', 'middle'); label.setAttribute('class', 'ds-line-axis-label');
      label.textContent = row.label;
      svg.append(label);
    });
    series.forEach(({ key, label, color, dash }) => {
      const segments = [];
      let segment = [];
      rows.forEach((row, index) => {
        const raw = row[key];
        const value = raw === null || raw === undefined ? null : Number(raw);
        if (!Number.isFinite(value)) {
          if (segment.length) segments.push(segment);
          segment = [];
          return;
        }
        const x = rows.length === 1 ? left + width / 2 : left + width * index / (rows.length - 1);
        const y = top + height - height * Math.max(0, value) / scaleMax;
        segment.push({ x, y, value, month: row.label });
      });
      if (segment.length) segments.push(segment);
      segments.forEach((points) => {
        const path = document.createElementNS(ns, 'path');
        path.setAttribute('d', points.map((point, index) => `${index ? 'L' : 'M'}${point.x},${point.y}`).join(' '));
        path.setAttribute('fill', 'none'); path.setAttribute('stroke', color);
        path.setAttribute('stroke-width', key === 'release' || key === 'payment' ? '3' : '2');
        path.setAttribute('stroke-linecap', 'round'); path.setAttribute('stroke-linejoin', 'round');
        if (dash) path.setAttribute('stroke-dasharray', dash);
        svg.append(path);
        points.forEach((point) => {
          const circle = document.createElementNS(ns, 'circle');
          circle.setAttribute('cx', point.x); circle.setAttribute('cy', point.y); circle.setAttribute('r', '3.5');
          circle.setAttribute('fill', color); circle.setAttribute('class', 'ds-line-point');
          const pointTitle = document.createElementNS(ns, 'title');
          pointTitle.textContent = `${label} · ${point.month}: ${fmt(point.value)}`;
          circle.append(pointTitle); svg.append(circle);
        });
      });
    });
    container.append(svg);
  }

  function trendPercent(current, previous) {
    if (current === null || current === undefined || previous === null || previous === undefined) {
      return { label: '—', direction: '' };
    }
    const currentValue = Number(current);
    const previousValue = Number(previous);
    if (!Number.isFinite(currentValue) || !Number.isFinite(previousValue) || previousValue === 0) {
      return { label: '—', direction: '' };
    }
    const change = (currentValue - previousValue) / Math.abs(previousValue) * 100;
    const label = `${change > 0 ? '+' : ''}${new Intl.NumberFormat('id-ID', {
      minimumFractionDigits: 1, maximumFractionDigits: 1,
    }).format(change)}%`;
    return { label, direction: change > 0 ? 'ds-trend-up' : change < 0 ? 'ds-trend-down' : '' };
  }

  function renderTrendDetails(rows) {
    const body = document.getElementById('ds-trend-details');
    body.replaceChildren();
    rows.forEach((row) => {
      const tr = document.createElement('tr');
      const month = document.createElement('th');
      month.scope = 'row';
      month.textContent = row.label;
      tr.append(month);
      [row.release, row.previous_release].forEach((value) => {
        const cell = document.createElement('td');
        cell.className = 'ds-number';
        cell.textContent = amount(value);
        tr.append(cell);
      });
      const releaseChange = trendPercent(row.release, row.previous_release);
      const releasePercent = document.createElement('td');
      releasePercent.className = `ds-number ds-trend-percent ${releaseChange.direction}`.trim();
      releasePercent.textContent = releaseChange.label;
      releasePercent.title = releaseChange.label === '—'
        ? 'Persentase tidak tersedia jika data tahun lalu kosong atau nol.'
        : 'Perubahan Release dibanding bulan yang sama tahun lalu.';
      tr.append(releasePercent);
      [row.payment, row.previous_payment].forEach((value) => {
        const cell = document.createElement('td');
        cell.className = 'ds-number';
        cell.textContent = amount(value);
        tr.append(cell);
      });
      const paymentChange = trendPercent(row.payment, row.previous_payment);
      const paymentPercent = document.createElement('td');
      paymentPercent.className = `ds-number ds-trend-percent ${paymentChange.direction}`.trim();
      paymentPercent.textContent = paymentChange.label;
      paymentPercent.title = paymentChange.label === '—'
        ? 'Persentase tidak tersedia jika data tahun lalu kosong atau nol.'
        : 'Perubahan Payment dibanding bulan yang sama tahun lalu.';
      tr.append(paymentPercent);
      body.append(tr);
    });
  }

  function renderCustomerChart(rows) {
    const chart = document.getElementById('ds-customer-chart');
    chart.replaceChildren();
    const metric = document.getElementById('ds-customer-chart-metric').value;
    const metrics = {
      open_debit: {label: 'piutang debit', color: '#398264'},
      overdue_debit: {label: 'debit jatuh tempo', color: '#b7823f'},
      realization: {label: 'Payment & Clearing', color: '#378b89'},
    };
    const selectedMetric = metrics[metric] || metrics.open_debit;
    const rankedRows = [...rows].sort((a, b) => {
      const left = a[metric] === null ? -Infinity : Number(a[metric]) || 0;
      const right = b[metric] === null ? -Infinity : Number(b[metric]) || 0;
      return right - left;
    }).slice(0, 10);
    const values = rankedRows.map((row) => Number(row[metric]) || 0);
    const max = Math.max(0, ...values);
    if (!rankedRows.length) {
      const empty = document.createElement('p');
      empty.className = 'ds-empty';
      empty.textContent = 'Belum ada saldo pelanggan untuk ditampilkan.';
      chart.append(empty);
      return;
    }
    rankedRows.forEach((row, index) => {
      const line = document.createElement('div');
      line.className = 'ds-customer-bar-row';
      const name = document.createElement('span');
      name.className = 'ds-customer-bar-name';
      name.textContent = row.customer_name || row.customer || 'Tanpa nama';
      name.title = row.customer_name || row.customer || 'Tanpa nama';
      const track = document.createElement('span');
      track.className = 'ds-customer-bar-track';
      const fill = document.createElement('i');
      fill.style.width = `${max ? Math.max(0, Number(row[metric]) || 0) / max * 100 : 0}%`;
      fill.style.setProperty('--customer-bar-color', selectedMetric.color);
      fill.style.setProperty('--bar-index', index);
      track.append(fill);
      const value = document.createElement('strong');
      value.textContent = amount(row[metric]);
      line.append(name, track, value);
      chart.append(line);
    });
    chart.setAttribute('aria-label', `Grafik ${selectedMetric.label} per pelanggan, diurutkan dari nilai terbesar`);
  }

  function updateName2Summary(options) {
    if (customerMovementName2Mode === 'all') {
      customerMovementName2Summary.textContent = 'Semua Name 2';
      return;
    }
    const chosen = options.filter((item) => selectedName2Values.has(item.value));
    customerMovementName2Summary.textContent = chosen.length === 0 ? 'Tidak ada Name 2'
      : chosen.length === 1 ? chosen[0].label : `${chosen.length} Name 2 dipilih`;
  }

  function renderCustomerPaymentRanking(data, syncFilters = true) {
    const list = document.getElementById('ds-customer-payment-ranking-list');
    const releaseList = document.getElementById('ds-customer-release-ranking-list');
    const receivableList = document.getElementById('ds-customer-receivable-ranking-list');
    const period = document.getElementById('ds-customer-payment-ranking-period');
    const monthNames = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
      'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'];
    const options = {
      year: (data?.years || []).map((value) => ({ value: String(value), label: String(value) })),
      month: monthNames.map((label, index) => ({ value: String(index + 1), label })),
      group: data?.groups || [],
      name2: data?.customers || [],
    };
    const updateSummary = (key) => {
      const filter = paymentRankFilters[key];
      const summary = document.getElementById(`ds-payment-rank-${key}-summary`);
      const chosen = options[key].filter((item) => filter.selected.has(String(item.value)));
      const labels = { year: 'Tahun', month: 'Bulan', group: 'Group', name2: 'Name 2' };
      summary.textContent = filter.mode === 'all' ? `Semua ${labels[key]}`
        : chosen.length === 0 ? `Tidak ada ${labels[key]}`
          : chosen.length === 1 ? chosen[0].label : `${chosen.length} dipilih`;
    };
    const refreshRankName2Options = () => {
      const groupFilter = paymentRankFilters.group;
      options.name2 = groupFilter.mode === 'all'
        ? (data?.customers || [])
        : (data?.customers || []).filter((item) =>
          (item.groups || []).some((group) => groupFilter.selected.has(String(group))));
      const filter = paymentRankFilters.name2;
      const available = new Set(options.name2.map((item) => String(item.value)));
      if (filter.mode === 'selected')
        filter.selected = new Set([...filter.selected].filter((value) => available.has(value)));
      const container = document.getElementById('ds-payment-rank-name2-list');
      container.replaceChildren(...options.name2.map((item) => {
        const label = document.createElement('label');
        label.className = 'ds-payment-rank-option';
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.value = String(item.value);
        checkbox.checked = filter.mode === 'all' || filter.selected.has(String(item.value));
        checkbox.addEventListener('change', () => {
          if (filter.mode === 'all') {
            filter.selected = new Set(options.name2.map((option) => String(option.value)));
            filter.mode = 'selected';
          }
          if (checkbox.checked) filter.selected.add(String(item.value));
          else filter.selected.delete(String(item.value));
          updateSummary('name2');
        });
        const text = document.createElement('span');
        text.textContent = item.label;
        label.append(checkbox, text);
        return label;
      }));
      updateSummary('name2');
    };
    Object.keys(paymentRankFilters).forEach((key) => {
      const filter = paymentRankFilters[key];
      if (syncFilters) {
        filter.mode = data?.payment_rank_modes?.[key] === 'selected' ? 'selected' : 'all';
        filter.selected = new Set((data?.[`payment_rank_${key === 'name2' ? 'name2s' : `${key}s`}`] || []).map(String));
      }
      const optionsContainer = document.getElementById(`ds-payment-rank-${key}-list`);
      optionsContainer.replaceChildren(...options[key].map((item) => {
        const label = document.createElement('label');
        label.className = 'ds-payment-rank-option';
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.value = String(item.value);
        checkbox.checked = filter.mode === 'all' || filter.selected.has(String(item.value));
        checkbox.addEventListener('change', () => {
          if (filter.mode === 'all') {
            filter.selected = new Set(options[key].map((option) => String(option.value)));
            filter.mode = 'selected';
          }
          if (checkbox.checked) filter.selected.add(String(item.value));
          else filter.selected.delete(String(item.value));
          updateSummary(key);
          if (key === 'group') refreshRankName2Options();
        });
        const text = document.createElement('span');
        text.textContent = item.label;
        label.append(checkbox, text);
        return label;
      }));
      optionsContainer.parentElement.querySelectorAll('[data-rank-all], [data-rank-none]').forEach((button) => {
        button.onclick = () => {
          if (button.dataset.rankAll) {
            filter.mode = 'all';
            filter.selected.clear();
          } else {
            filter.mode = 'selected';
            filter.selected.clear();
          }
          optionsContainer.querySelectorAll('input[type="checkbox"]').forEach((checkbox) => {
            checkbox.checked = filter.mode === 'all';
          });
          updateSummary(key);
          if (key === 'group') refreshRankName2Options();
        };
      });
      updateSummary(key);
    });
    refreshRankName2Options();
    const rankSummary = Object.keys(paymentRankFilters).map((key) =>
      document.getElementById(`ds-payment-rank-${key}-summary`).textContent);
    period.textContent = `${rankSummary.join(' · ')} · ${currentData?.currency || ''}`;
    const renderList = (target, items, metric, label, ready = data?.ready) => {
      target.replaceChildren();
      if (!ready || !items?.length) {
        const empty = document.createElement('li');
        empty.className = 'ds-empty';
        empty.textContent = !ready
          ? (metric === 'open_debit' ? 'Sumber Open Item belum siap.' : 'Sumber All Item belum siap.')
          : `Tidak ada ${label} untuk filter ini.`;
        target.append(empty);
        return;
      }
      const maxValue = Math.max(...items.map((item) => Number(item[metric]) || 0));
      items.forEach((item) => {
        const line = document.createElement('li');
        if (metric === 'release') line.classList.add('is-release');
        if (metric === 'open_debit') line.classList.add('is-receivable');
        const name = document.createElement('span');
        name.className = 'ds-customer-payment-ranking-name';
        name.textContent = item.label;
        name.title = item.label;
        const track = document.createElement('span');
        track.className = 'ds-customer-payment-ranking-track';
        const fill = document.createElement('i');
        fill.style.width = maxValue ? `${Math.max(0, Number(item[metric]) || 0) / maxValue * 100}%` : '0%';
        track.append(fill);
        const amount = document.createElement('strong');
        amount.className = 'ds-customer-payment-ranking-value';
        amount.textContent = fmtMovementValue(item[metric]);
        amount.title = `${fmt(item[metric])} ${currentData?.currency || ''}`;
        line.append(name, track, amount);
        target.append(line);
      });
    };
    renderList(list, data?.payments, 'payment', 'pembayaran');
    renderList(releaseList, data?.releases, 'release', 'release');
    renderList(receivableList, data?.receivables, 'open_debit', 'piutang', data?.receivables_ready);
  }

  function renderCustomerMovement(data, syncRankFilters = true) {
    const chart = document.getElementById('ds-customer-movement-chart');
    const totalChart = document.getElementById('ds-customer-movement-total');
    const years = (data?.years || []).map(String);
    customerMovementYearSelect.replaceChildren(...years.map((year) => new Option(year, year)));
    customerMovementYearSelect.value = String(data?.year || '');
    customerMovementGroupSelect.replaceChildren(
      new Option('Semua Group', ''),
      ...(data?.groups || []).map((item) => new Option(item.label, item.value)),
    );
    customerMovementGroupSelect.value = data?.group || '';
    const selectedGroup = customerMovementGroupSelect.value;
    const name2Options = (data?.customers || [])
      .filter((item) => !selectedGroup || item.groups.includes(selectedGroup));
    customerMovementName2Mode = data?.name2_mode === 'selected' ? 'selected' : 'all';
    selectedName2Values = new Set(data?.name2s || []);
    customerMovementName2List.replaceChildren(...name2Options.map((item) => {
      const label = document.createElement('label');
      label.className = 'ds-customer-name2-option';
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.value = item.value;
      checkbox.checked = customerMovementName2Mode === 'all' || selectedName2Values.has(item.value);
      checkbox.addEventListener('change', () => {
        if (customerMovementName2Mode === 'all') {
          selectedName2Values = new Set(name2Options.map((option) => option.value));
          customerMovementName2Mode = 'selected';
        }
        if (checkbox.checked) selectedName2Values.add(item.value);
        else selectedName2Values.delete(item.value);
        updateName2Summary(name2Options);
      });
      const text = document.createElement('span');
      text.textContent = item.label;
      label.append(checkbox, text);
      return label;
    }));
    updateName2Summary(name2Options);
    renderCustomerPaymentRanking(data, syncRankFilters);
    totalChart.replaceChildren();
    chart.replaceChildren();
    if (!data?.ready || !data.rows?.length) {
      const empty = document.createElement('p');
      empty.className = 'ds-empty';
      empty.textContent = data?.ready === false
        ? 'Sumber All Item belum memiliki kolom untuk menghitung Release dan Payment.'
        : 'Belum ada data Release dan Payment untuk filter ini.';
      chart.append(empty);
      return;
    }
    const annualTotals = data.rows.reduce((totals, row) => {
      if (row.release !== null && row.release !== undefined) totals.release += Number(row.release) || 0;
      if (row.payment !== null && row.payment !== undefined) totals.payment += Number(row.payment) || 0;
      return totals;
    }, { release: 0, payment: 0 });
    const annualSum = annualTotals.release + annualTotals.payment;
    const annualMax = Math.max(annualTotals.release, annualTotals.payment);
    const annualOpening = data.opening === null || data.opening === undefined
      ? null : Number(data.opening);
    const annualAfterPayment = annualOpening === null
      ? null : annualOpening - annualTotals.payment;
    const annualClosing = annualAfterPayment === null
      ? null : annualAfterPayment + annualTotals.release;
    const annualCard = document.createElement('article');
    annualCard.className = 'ds-customer-movement-annual';
    const annualHeader = document.createElement('div');
    annualHeader.className = 'ds-customer-movement-annual-header';
    const annualTitle = document.createElement('h3');
    annualTitle.textContent = `Total tahun ${data.year}`;
    annualHeader.append(annualTitle);
    if (annualOpening !== null && annualClosing !== null) {
      const movement = annualClosing - annualOpening;
      const direction = movement > 0 ? 'up' : movement < 0 ? 'down' : 'same';
      const change = document.createElement('span');
      change.className = `ds-customer-movement-change is-${direction}`;
      change.setAttribute('aria-label', direction === 'up' ? 'Saldo piutang tahunan naik dari saldo awal'
        : direction === 'down' ? 'Saldo piutang tahunan turun dari saldo awal'
          : 'Saldo piutang tahunan tetap dari saldo awal');
      const arrow = document.createElement('i');
      arrow.setAttribute('aria-hidden', 'true');
      arrow.textContent = direction === 'up' ? '↑' : direction === 'down' ? '↓' : '→';
      const changeText = document.createElement('span');
      const sign = movement > 0 ? '+' : movement < 0 ? '−' : '';
      changeText.textContent = `Saldo Piutang · Selisih ${sign}${fmtMovementValue(Math.abs(movement))} vs saldo awal`;
      change.append(arrow, changeText);
      annualHeader.append(change);
    }
    annualCard.append(annualHeader);
    [
      { label: 'Release', key: 'release', value: annualTotals.release, color: '#eab308' },
      { label: 'Payment', key: 'payment', value: annualTotals.payment, color: '#15803d' },
    ].forEach((metric) => {
      const line = document.createElement('div');
      line.className = `ds-customer-movement-line ds-customer-movement-${metric.key}`;
      const name = document.createElement('span');
      name.className = 'ds-customer-movement-name';
      name.textContent = metric.label;
      const track = document.createElement('span');
      track.className = 'ds-customer-movement-track';
      const fill = document.createElement('i');
      fill.style.width = annualMax ? `${metric.value / annualMax * 100}%` : '0%';
      fill.style.backgroundColor = metric.color;
      track.append(fill);
      const percentage = annualSum ? metric.value / annualSum * 100 : 0;
      const value = document.createElement('strong');
      value.textContent = `${fmtMovementValue(metric.value)} · ${fmt(percentage)}%`;
      value.title = `${fmt(metric.value)} ${currentData?.currency || ''}`;
      line.append(name, track, value);
      annualCard.append(line);
    });
    const annualLedger = document.createElement('div');
    annualLedger.className = 'ds-customer-movement-ledger';
    const annualLedgerRows = [
      { label: `Saldo Bulan lalu (Desember - ${Number(data.year) - 1})`, value: annualOpening, opening: true },
      { label: `Pembayaran total tahun (${data.year})`, value: annualTotals.payment, sign: '−', movementType: 'payment' },
      { label: `Sisa saldo setelah pembayaran (${data.year})`, value: annualAfterPayment },
      { label: `Invoice/Release total tahun (${data.year})`, value: annualTotals.release, sign: '+', movementType: 'invoice' },
      { label: `Saldo sampai akhir tahun (${data.year})`, value: annualClosing, total: true },
    ];
    annualLedgerRows.forEach((ledgerRow) => {
      const line = document.createElement('div');
      line.className = `ds-customer-movement-ledger-row${ledgerRow.opening ? ' is-opening' : ''}${ledgerRow.total ? ' is-total' : ''}${ledgerRow.movementType ? ` is-${ledgerRow.movementType}` : ''}`;
      const label = document.createElement('span');
      label.textContent = ledgerRow.label;
      const value = document.createElement('strong');
      value.textContent = ledgerRow.value === null ? '—'
        : `${ledgerRow.sign ? `${ledgerRow.sign} ` : ''}${fmtMovementValue(ledgerRow.value)}`;
      if (ledgerRow.value !== null) value.title = `${fmt(ledgerRow.value)} ${currentData?.currency || ''}`;
      line.append(label, value);
      annualLedger.append(line);
    });
    annualCard.append(annualLedger);
    totalChart.append(annualCard);
    const values = data.rows.flatMap((row) => [row.release, row.payment])
      .filter((value) => value !== null).map((value) => Math.max(0, Number(value) || 0));
    const max = Math.max(0, ...values);
    const months = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
      'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'];
    data.rows.forEach((row, index) => {
      const release = row.release === null ? null : Math.max(0, Number(row.release) || 0);
      const payment = row.payment === null ? null : Math.max(0, Number(row.payment) || 0);
      const sum = (release || 0) + (payment || 0);
      const month = document.createElement('article');
      month.className = 'ds-customer-movement-month';
      const monthHeader = document.createElement('div');
      monthHeader.className = 'ds-customer-movement-month-header';
      const title = document.createElement('h3');
      title.textContent = months[index] || row.month;
      monthHeader.append(title);
      month.append(monthHeader);
      [
        { label: 'Release', key: 'release', value: release, color: '#eab308' },
        { label: 'Payment', key: 'payment', value: payment, color: '#15803d' },
      ].forEach((metric) => {
        const line = document.createElement('div');
        line.className = `ds-customer-movement-line ds-customer-movement-${metric.key}`;
        const name = document.createElement('span');
        name.className = 'ds-customer-movement-name';
        name.textContent = metric.label;
        const track = document.createElement('span');
        track.className = 'ds-customer-movement-track';
        const fill = document.createElement('i');
        fill.style.width = metric.value === null || !max ? '0%' : `${metric.value / max * 100}%`;
        fill.style.backgroundColor = metric.color;
        track.append(fill);
        const percentage = metric.value === null || !sum ? null : metric.value / sum * 100;
        const value = document.createElement('strong');
        value.textContent = metric.value === null ? '—'
          : `${fmtMovementValue(metric.value)} · ${percentage === null ? '0' : fmt(percentage)}%`;
        if (metric.value !== null) value.title = `${fmt(metric.value)} ${currentData?.currency || ''}`;
        line.append(name, track, value);
        month.append(line);
      });
      const monthIndex = Number(row.period.slice(5, 7)) - 1;
      const priorIndex = (monthIndex + 11) % 12;
      const priorYear = monthIndex === 0 ? Number(data.year) - 1 : Number(data.year);
      const priorMonthName = months[priorIndex];
      const openingBalance = data.opening === null || data.opening === undefined
        ? null : Number(data.opening);
      let lastBalance = openingBalance;
      for (let prior = 0; prior < index; prior += 1) {
        const previousRow = data.rows[prior];
        if (lastBalance !== null) {
          lastBalance -= Number(previousRow.payment) || 0;
          lastBalance += Number(previousRow.release) || 0;
        }
      }
      const paymentThisMonth = Number(row.payment) || 0;
      const releaseThisMonth = Number(row.release) || 0;
      const afterPayment = lastBalance === null ? null : lastBalance - paymentThisMonth;
      const endingBalance = afterPayment === null ? null : afterPayment + releaseThisMonth;
      if (lastBalance !== null && endingBalance !== null) {
        const movement = endingBalance - lastBalance;
        const direction = movement > 0 ? 'up' : movement < 0 ? 'down' : 'same';
        const indicator = document.createElement('span');
        indicator.className = `ds-customer-movement-change is-${direction}`;
        indicator.setAttribute('aria-label', direction === 'up' ? 'Saldo naik dibanding bulan lalu'
          : direction === 'down' ? 'Saldo turun dibanding bulan lalu' : 'Saldo tetap dibanding bulan lalu');
        const arrow = document.createElement('i');
        arrow.setAttribute('aria-hidden', 'true');
        arrow.textContent = direction === 'up' ? '↑' : direction === 'down' ? '↓' : '→';
        const movementText = document.createElement('span');
        movementText.textContent = `Saldo Piutang · ${fmtMovementValue(Math.abs(movement))} vs bulan lalu`;
        indicator.append(arrow, movementText);
        monthHeader.append(indicator);
      }
      const ledger = document.createElement('div');
      ledger.className = 'ds-customer-movement-ledger';
      const ledgerRows = [
        { label: `Saldo Bulan lalu (${priorMonthName} - ${priorYear})`, value: lastBalance },
        { label: `Pembayaran Bulan ini (${months[monthIndex]} - ${data.year})`, value: row.payment === null ? 0 : paymentThisMonth, sign: '−', movementType: 'payment' },
        { label: `Sisa Saldo Bulan (${months[monthIndex]} - ${data.year})`, value: afterPayment },
        { label: `Invoice/Release Bulan ini (${months[monthIndex]} - ${data.year})`, value: row.release === null ? 0 : releaseThisMonth, sign: '+', movementType: 'invoice' },
        { label: `Saldo sampai Bulan (${months[monthIndex]} - ${data.year})`, value: endingBalance, total: true },
      ];
      ledgerRows.forEach((ledgerRow) => {
        const line = document.createElement('div');
        line.className = `ds-customer-movement-ledger-row${ledgerRow.total ? ' is-total' : ''}${ledgerRow === ledgerRows[0] ? ' is-opening' : ''}${ledgerRow.movementType ? ` is-${ledgerRow.movementType}` : ''}`;
        const label = document.createElement('span');
        label.textContent = ledgerRow.label;
        const value = document.createElement('strong');
        value.textContent = ledgerRow.value === null ? '—'
          : `${ledgerRow.sign ? `${ledgerRow.sign} ` : ''}${fmtMovementValue(ledgerRow.value)}`;
        if (ledgerRow.value !== null) value.title = `${fmt(ledgerRow.value)} ${currentData?.currency || ''}`;
        line.append(label, value);
        ledger.append(line);
      });
      month.append(ledger);
      chart.append(month);
    });
  }

  function renderCustomers(rows, currency, chartRows = rows) {
    renderCustomerChart(chartRows);
    const body = document.getElementById('ds-customers');
    body.replaceChildren();
    if (!rows.length) {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = 5;
      td.className = 'ds-empty';
      td.textContent = 'Belum ada rincian pelanggan untuk mata uang dan periode terpilih.';
      tr.append(td);
      body.append(tr);
    } else {
      rows.forEach((row) => {
        const tr = document.createElement('tr');
        const name = document.createElement('th');
        name.scope = 'row';
        name.textContent = row.customer_name || row.customer || 'Tanpa nama';
        if (row.customer) {
          const code = document.createElement('small');
          code.textContent = row.customer;
          name.append(code);
        }
        tr.append(name);
        ['open_net', 'open_debit', 'overdue_debit', 'realization'].forEach((key) => {
          const cell = document.createElement('td');
          cell.className = 'ds-number';
          cell.textContent = amount(row[key]);
          tr.append(cell);
        });
        body.append(tr);
      });
    }
    const metricLabel = {
      open_debit: 'piutang debit terbesar',
      overdue_debit: 'debit jatuh tempo terbesar',
      realization: 'Payment & Clearing terbesar',
    }[document.getElementById('ds-customer-chart-metric').value] || 'piutang debit terbesar';
    document.getElementById('ds-customer-note').textContent = `Grafik menampilkan hingga 10 customer teratas untuk ${metricLabel}; tabel menampilkan hingga ${rows.length} customer dengan piutang debit terbesar · ${currency}.`;
  }

  function renderTarget(data) {
    const target = data.target;
    const metrics = data.metrics;
    const targetInput = document.getElementById('ds-target-amount');
    const saveButton = document.getElementById('ds-target-save');
    targetInput.disabled = root.dataset.readOnly === 'true';
    saveButton.disabled = root.dataset.readOnly === 'true';
    targetInput.value = target.amount === null ? '' : fmt(target.amount);
    document.getElementById('ds-target-revision').value = target.revision;
    document.getElementById('ds-target-period').textContent = data.period;
    const progress = document.getElementById('ds-target-progress');
    const percent = metrics.target_percent === null ? null : Number(metrics.target_percent);
    const gauge = document.getElementById('ds-target-gauge');
    const boundedPercent = percent === null ? 0 : Math.max(0, Math.min(100, percent));
    gauge.style.setProperty('--target-progress', `${boundedPercent}%`);
    document.getElementById('ds-target-gauge-value').textContent = percent === null ? '—' : `${fmt(percent)}%`;
    gauge.setAttribute('aria-label', percent === null ? 'Pencapaian target belum tersedia' : `Pencapaian target ${fmt(percent)} persen`);
    document.getElementById('ds-target-percent').textContent = percent === null ? (target.amount === null ? 'Isi target' : '—') : `${fmt(percent)}%`;
    document.getElementById('ds-target-comparison').textContent = target.amount === null
      ? 'Target belum diisi.'
      : `Payment & Clearing ${amount(metrics.realization)} · target ${fmt(target.amount)} ${data.currency}`;
    progress.setAttribute('aria-valuenow', String(percent === null ? 0 : Math.max(0, Math.min(100, percent))));
    document.getElementById('ds-target-progress-fill').style.width = `${percent === null ? 0 : Math.max(0, Math.min(100, percent))}%`;
  }

  function parseKpiValue(value) {
    let raw = String(value | '').trim();
    if (!raw) return null;
    const percent = raw.endsWith('%');
    if (percent) raw = raw.slice(0, -1).trim();
    if (raw.includes(',') && raw.includes('.')) {
      raw = raw.lastIndexOf(',') > raw.lastIndexOf('.')
        ? raw.replaceAll('.', '').replace(',', '.') : raw.replaceAll(',', '');
    } else if (raw.includes(',')) {
      raw = raw.replace(',', '.');
    }
    const number = Number(raw);
    return Number.isFinite(number) ? {number, percent} : null;
  }

  function renderKpiAchievement(rows, period) {
    const body = document.getElementById('ds-kpi-achievement-rows');
    if (!body) return;
    renderKpiGauges(rows, period);
    if (!Array.isArray(rows) || rows.length < 4) {
      const empty = document.createElement('tr');
      const cell = document.createElement('td');
      cell.colSpan = 15;
      cell.className = 'ds-empty';
      cell.textContent = 'Data pencapaian KPI belum tersedia.';
      empty.append(cell);
      body.replaceChildren(empty);
      return;
    }
    const metrics = ['Strategic Initiative Execution', 'Timely Task'];
    const result = [];
    metrics.forEach((metric, metricIndex) => {
      ['Target', 'Realisasi'].forEach((kind, typeIndex) => {
        const source = rows[metricIndex * 2 + typeIndex];
        if (!Array.isArray(source)) return;
        const tr = document.createElement('tr');
        if (typeIndex === 0) {
          const name = document.createElement('th');
          name.scope = 'rowgroup';
          name.rowSpan = 2;
          name.textContent = metric;
          tr.append(name);
        }
        const type = document.createElement('th');
        type.scope = 'row';
        type.textContent = kind;
        if (kind === 'Realisasi') type.className = 'is-actual';
        tr.append(type);
        for (let column = 0; column < 13; column += 1) {
          const cell = document.createElement('td');
          const parsed = parseKpiValue(source[column]);
          cell.textContent = parsed === null ? '—' : `${fmt(parsed.number)}${parsed.percent ? '%' : ''}`;
          if (kind === 'Realisasi') cell.classList.add('is-actual');
          if (column === 0) cell.classList.add('is-total');
          tr.append(cell);
        }
        result.push(tr);
      });
    });
    body.replaceChildren(...result);
  }

  function renderKpiGauges(rows, period) {
    const host = document.getElementById('ds-kpi-gauges');
    if (!host) return;
    const metrics = [
      {label: 'Strategic Initiative Execution', targetRow: 0, actualRow: 1},
      {label: 'Timely Task', targetRow: 2, actualRow: 3},
    ];
    const [year] = String(period || '').split('-');
    const periods = [
      {label: 'Tahunan', column: 0, dateLabel: `Januari - Desember ${year}`},
    ];
    const svgNS = 'http://www.w3.org/2000/svg';
    const createSvg = (name, attributes = {}, value = '') => {
      const element = document.createElementNS(svgNS, name);
      Object.entries(attributes).forEach(([key, item]) => element.setAttribute(key, String(item)));
      if (value) element.textContent = value;
      return element;
    };
    const cards = periods.flatMap(selectedPeriod => metrics.map(metric => {
      const card = document.createElement('article');
      card.className = 'ds-kpi-gauge';
      const heading = document.createElement('h3');
      heading.textContent = `${metric.label} · ${selectedPeriod.label}`;
      const target = parseKpiValue(rows?.[metric.targetRow]?.[selectedPeriod.column]);
      const actual = parseKpiValue(rows?.[metric.actualRow]?.[selectedPeriod.column]);
      const percent = target && actual && target.number > 0
        ? actual.number / target.number * 100 : null;
      const description = document.createElement('p');
      description.textContent = percent === null
        ? `${selectedPeriod.dateLabel} · Target atau realisasi belum tersedia di Data Base KPI.`
        : `${selectedPeriod.dateLabel} · Realisasi ${fmt(actual.number)} dari target ${fmt(target.number)}`;
      const svg = createSvg('svg', {viewBox: '0 0 320 162', role: 'img',
        'aria-label': percent === null ? `${metric.label} ${selectedPeriod.label}: pencapaian belum tersedia`
          : `${metric.label} ${selectedPeriod.label}: pencapaian ${fmt(percent)} persen`});
      svg.append(createSvg('title', {}, `${metric.label} ${selectedPeriod.label} — pencapaian terhadap target`));
      svg.append(createSvg('path', {d: 'M 52 140 A 108 108 0 0 1 268 140', class: 'ds-kpi-gauge-track'}));
      const gaugeSegments = [
        {start: 0, end: 0.33, className: 'ds-kpi-gauge-segment-low'},
        {start: 0.34, end: 0.66, className: 'ds-kpi-gauge-segment-mid'},
        {start: 0.67, end: 1, className: 'ds-kpi-gauge-segment-high'},
      ];
      gaugeSegments.forEach(({start, end, className}) => {
        const startAngle = Math.PI * start;
        const endAngle = Math.PI * end;
        const startX = 160 - 108 * Math.cos(startAngle);
        const startY = 140 - 108 * Math.sin(startAngle);
        const endX = 160 - 108 * Math.cos(endAngle);
        const endY = 140 - 108 * Math.sin(endAngle);
        const path = `M ${startX} ${startY} A 108 108 0 0 1 ${endX} ${endY}`;
        svg.append(createSvg('path', {d: path, class: `ds-kpi-gauge-segment ${className}`}));
      });
      for (let tick = 0; tick <= 5; tick += 1) {
        const angle = Math.PI * tick / 5;
        const x = 160 - 126 * Math.cos(angle);
        const y = 140 - 126 * Math.sin(angle);
        svg.append(createSvg('text', {x, y: tick === 0 || tick === 5 ? y + 13 : y + 4,
          'text-anchor': 'middle', class: 'ds-kpi-gauge-axis'}, String(tick * 100)));
      }
      const needleRatio = percent === null ? 0 : Math.max(0, Math.min(1, percent / 500));
      const needleX = 160 - 85 * Math.cos(Math.PI * needleRatio);
      const needleY = 140 - 85 * Math.sin(Math.PI * needleRatio);
      svg.append(createSvg('line', {x1: 160, y1: 140, x2: needleX, y2: needleY, class: 'ds-kpi-gauge-needle'}));
      svg.append(createSvg('circle', {cx: 160, cy: 140, r: 5, class: 'ds-kpi-gauge-hub'}));
      svg.append(createSvg('text', {x: 160, y: 126, class: 'ds-kpi-gauge-value'}, percent === null ? '—' : `${fmt(percent)}%`));
      svg.append(createSvg('text', {x: 160, y: 153, class: 'ds-kpi-gauge-unit'}, 'PENCAPAIAN'));
      card.append(heading, description, svg);
      return card;
    }));
    host.replaceChildren(...cards);
  }

  function renderReport(report) {
    if (!reportForm) return;
    reportPage = report.page;
    const rows = report.rows.map((row) => {
      const tr = document.createElement('tr');
      const statusLabels = { open: 'Terbuka', cleared: 'Clearing', unknown: 'Belum diketahui' };
      const values = [
        row.dataset === 'fbl5n_open_item' ? 'Open Item' : 'All Item',
        [row.customer, row.customer_name].filter(Boolean).join(' · '),
        row.document_number, row.posting_date, row.due_date, row.clearing_date,
        statusLabels[row.status] || row.status, row.currency, amount(row.amount),
      ];
      values.forEach((value, index) => {
        const td = document.createElement('td');
        td.textContent = value || '—';
        if (index === values.length - 1) td.className = 'ds-number';
        tr.append(td);
      });
      return tr;
    });
    if (!rows.length) {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = 9;
      td.className = 'ds-empty';
      td.textContent = 'Belum ada data yang sesuai dengan filter laporan.';
      tr.append(td);
      rows.push(tr);
    }
    document.getElementById('ds-report-rows').replaceChildren(...rows);
    document.getElementById('ds-report-info').textContent = `${report.total.toLocaleString('id-ID')} baris · Halaman ${report.page} dari ${report.pages}`;
    document.getElementById('ds-report-prev').disabled = report.page <= 1;
    document.getElementById('ds-report-next').disabled = report.page >= report.pages;
  }

  function render(data) {
    currentData = data;
    renderKpiAchievement(data.kpi_achievement, data.period);
    populateCurrencies(data.currencies, data.currency);
    populateGroupPeriodFilters(data.group_period_options, data.group_totals_period || data.period);
    const selectedYear = Number(data.period.slice(0, 4));
    root.querySelectorAll('[data-trend-current-year]').forEach((element) => { element.textContent = selectedYear; });
    root.querySelectorAll('[data-trend-previous-year]').forEach((element) => { element.textContent = selectedYear - 1; });
    root.querySelectorAll('[data-ds-currency]').forEach((element) => { element.textContent = data.currency; });
    root.querySelectorAll('[data-ds-metric]').forEach((element) => {
      const value = data.metrics[element.dataset.dsMetric];
      element.textContent = amount(value);
    });
    root.querySelectorAll('[data-ds-count]').forEach((element) => {
      const value = data.metrics[element.dataset.dsCount];
      element.textContent = value === null ? '—' : Number(value).toLocaleString('id-ID');
    });
    populateAgingFilters(data.aging_filters);
    const agingCredit = document.getElementById('ds-aging-credit');
    agingCredit.textContent = data.aging_credit === null ? '—' : `${fmtBillions(data.aging_credit)} Miliar`;
    if (data.aging_credit !== null) agingCredit.title = `${fmt(data.aging_credit)} ${data.currency || ''}`;
    renderAging(data.aging);
    renderAgingMix(data.aging);
    renderGroupDonuts(data.group_totals || []);
    renderTrend(data.trend || [], selectedYear);
    renderTrendLines(data.trend || [], selectedYear);
    renderTrendDetails(data.trend || []);
    renderCustomers(data.customers, data.currency, data.customer_chart || data.customers);
    renderCustomerMovement(data.customer_movement);
    renderSources(data.sources);
    renderWarnings(data.warning_details || data.warnings || []);
    renderTarget(data);
    renderReport(data.report);
    document.getElementById('ds-notes').replaceChildren(...data.notes.map((note) => {
      const paragraph = document.createElement('p');
      paragraph.textContent = note;
      return paragraph;
    }));
    setStatus(`Data FBL5N diperbarui · ${data.period} · ${data.currency}`);
    root.setAttribute('aria-busy', 'false');
  }

  async function load() {
    const thisRequest = ++requestNumber;
    root.setAttribute('data-skeleton-loading', '');
    root.setAttribute('aria-busy', 'true');
    setStatus('Memuat ringkasan FBL5N…');
    const button = document.getElementById('ds-apply');
    button.disabled = true;
    document.getElementById('ds-target-save').disabled = true;
    if (reportForm) {
      document.getElementById('ds-report-prev').disabled = true;
      document.getElementById('ds-report-next').disabled = true;
    }
    try {
      const response = await fetch(`${root.dataset.url}?${currentParams()}`, { headers: { Accept: 'application/json' } });
      if (!response.ok) throw new Error(response.status === 400 ? 'Filter tidak valid. Periksa periode, tanggal, dan mata uang.' : 'Data FBL5N tidak dapat dimuat.');
      const data = await response.json();
      if (thisRequest !== requestNumber) return;
      render(data);
    } catch (error) {
      if (thisRequest !== requestNumber) return;
      setStatus(error.message || 'Data FBL5N tidak dapat dimuat.', true);
      root.setAttribute('aria-busy', 'false');
    } finally {
      if (thisRequest === requestNumber) {
        root.removeAttribute('data-skeleton-loading');
        button.disabled = false;
      }
    }
  }

  const jakartaToday = Object.fromEntries(new Intl.DateTimeFormat('en', { timeZone: 'Asia/Jakarta', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date()).filter((part) => part.type !== 'literal').map((part) => [part.type, part.value]));
  periodInput.value = root.dataset.period || `${jakartaToday.year}-${jakartaToday.month}`;
  asOfInput.value = `${jakartaToday.year}-${jakartaToday.month}-${jakartaToday.day}`;
  filterForm.addEventListener('submit', (event) => { event.preventDefault(); reportPage = 1; load(); });
  document.getElementById('ds-reload').addEventListener('click', load);
  currencySelect.addEventListener('change', () => { reportPage = 1; load(); });
  const applyGroupPeriod = () => {
    periodInput.value = `${groupYearSelect.value}-${groupMonthSelect.value}`;
    reportPage = 1;
    load();
  };
  groupYearSelect.addEventListener('change', applyGroupPeriod);
  groupMonthSelect.addEventListener('change', applyGroupPeriod);
  customerMovementYearSelect.addEventListener('change', () => { reportPage = 1; load(); });
  customerMovementUnitSelect.addEventListener('change', () => {
    customerMovementUnit = customerMovementUnitSelect.value;
    if (currentData?.customer_movement) renderCustomerMovement(currentData.customer_movement, false);
  });
  document.getElementById('ds-payment-rank-apply').addEventListener('click', () => {
    document.querySelectorAll('.ds-payment-rank-filter details[open]').forEach((menu) => { menu.open = false; });
    reportPage = 1;
    load();
  });
  customerMovementGroupSelect.addEventListener('change', () => {
    customerMovementName2Mode = 'all';
    selectedName2Values.clear();
    reportPage = 1;
    load();
  });
  customerMovementName2All.addEventListener('click', () => {
    customerMovementName2Mode = 'all';
    selectedName2Values.clear();
    const options = [...customerMovementName2List.querySelectorAll('input[type="checkbox"]')];
    options.forEach((checkbox) => { checkbox.checked = true; });
    customerMovementName2Summary.textContent = 'Semua Name 2';
  });
  customerMovementName2None.addEventListener('click', () => {
    customerMovementName2Mode = 'selected';
    selectedName2Values.clear();
    customerMovementName2List.querySelectorAll('input[type="checkbox"]').forEach((checkbox) => {
      checkbox.checked = false;
    });
    customerMovementName2Summary.textContent = 'Tidak ada Name 2';
  });
  customerMovementName2Apply.addEventListener('click', () => {
    customerMovementName2Menu.open = false;
    reportPage = 1;
    load();
  });
  agingGroupSelect.addEventListener('change', () => { agingCustomerSelect.value = ''; load(); });
  agingCustomerSelect.addEventListener('change', load);
  document.getElementById('ds-customer-chart-metric').addEventListener('change', () => {
    if (currentData) renderCustomerChart(currentData.customer_chart || currentData.customers || []);
  });

  if (reportForm) {
    reportForm.addEventListener('submit', (event) => {
      event.preventDefault();
      appliedReportQuery = document.getElementById('ds-query').value.trim();
      appliedReportSource = document.getElementById('ds-report-source').value;
      appliedReportPageSize = document.getElementById('ds-report-page-size').value;
      reportPage = 1;
      load();
    });
    document.getElementById('ds-report-prev').addEventListener('click', () => { reportPage -= 1; load(); });
    document.getElementById('ds-report-next').addEventListener('click', () => { reportPage += 1; load(); });
  }

  targetForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!currentData || root.getAttribute('aria-busy') === 'true' || root.dataset.readOnly === 'true') return;
    const button = document.getElementById('ds-target-save');
    const targetStatus = document.getElementById('ds-target-status');
    button.disabled = true;
    root.setAttribute('aria-busy', 'true');
    targetStatus.classList.remove('is-error');
    targetStatus.textContent = 'Menyimpan target…';
    const body = new FormData(targetForm);
    body.set('period', currentData.period);
    body.set('as_of', currentData.as_of);
    body.set('currency', currentData.currency);
    body.set('group', agingGroupSelect.value);
    body.set('customer', agingCustomerSelect.value);
    body.set('csrf', root.dataset.csrf);
    body.set('page', String(reportPage));
    body.set('q', appliedReportQuery);
    body.set('source', appliedReportSource);
    body.set('page_size', appliedReportPageSize);
    try {
      const response = await fetch(root.dataset.targetUrl, { method: 'POST', body, headers: { Accept: 'application/json' } });
      if (response.status === 409) throw new Error('Target berubah di tab lain. Muat ulang ringkasan lalu coba kembali.');
      if (!response.ok) throw new Error('Target belum tersimpan. Periksa angka yang dimasukkan.');
      const data = await response.json();
      render(data);
      targetStatus.textContent = 'Target berhasil disimpan.';
    } catch (error) {
      targetStatus.classList.add('is-error');
      targetStatus.textContent = error.message || 'Target tidak dapat disimpan.';
    } finally {
      button.disabled = root.dataset.readOnly === 'true';
      root.setAttribute('aria-busy', 'false');
    }
  });

  load();
})();
