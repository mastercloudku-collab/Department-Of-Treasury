(() => {
  const root = document.getElementById('customer-flow-chart');
  if (!root) return;
  const data = JSON.parse(document.getElementById('customer-chart-data').textContent);
  const compare = document.getElementById('customer-chart-compare');
  const comparison = document.getElementById('customer-comparison-chart');
  const netChart = document.getElementById('customer-net-chart');
  const detail = document.getElementById('customer-chart-detail');
  const ns = 'http://www.w3.org/2000/svg';
  const colors = { release: '#6288cd', payment: '#258d78', positive: '#c99a52', negative: '#4b9b85' };
  const latestCurrent = data.rows.findLastIndex(row => row.release !== null);
  let selected = latestCurrent >= 0 ? latestCurrent : Math.max(0, data.rows.findLastIndex(row => row.previous_release !== null));
  const numeric = value => value === null || value === '' || !Number.isFinite(Number(value)) ? null : Number(value);
  const element = (tag, attrs = {}, text) => {
    const node = document.createElementNS(ns, tag);
    Object.entries(attrs).forEach(([key, value]) => node.setAttribute(key, String(value)));
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const line = (svg, x1, y1, x2, y2, attrs = {}) => svg.append(element('line', { x1, y1, x2, y2, ...attrs }));

  function scale(values, height, top, bottom) {
    const minimum = Math.min(0, ...values);
    const maximum = Math.max(0, ...values);
    const rough = (maximum - minimum || 1) / 4;
    const power = 10 ** Math.floor(Math.log10(rough));
    const factor = [1, 2, 2.5, 5, 10].find(value => value * power >= rough) || 10;
    const step = factor * power;
    const low = Math.floor(minimum / step) * step;
    const high = Math.ceil(maximum / step) * step || step;
    const size = Math.max(Math.abs(low), Math.abs(high));
    const unit = size >= 1e12 ? [1e12, 'triliun'] : size >= 1e9 ? [1e9, 'miliar'] : size >= 1e6 ? [1e6, 'juta'] : size >= 1e3 ? [1e3, 'ribu'] : [1, 'IDR'];
    return { low, high, step, unit, y: value => top + (high - value) / (high - low) * (height - top - bottom) };
  }

  function axes(svg, axis, width, height, left, right, top, bottom) {
    const format = new Intl.NumberFormat('id-ID', { maximumFractionDigits: 2 });
    svg.append(element('text', { x: left, y: 15, class: 'customer-axis-unit' }, axis.unit[1] === 'IDR' ? 'IDR' : `IDR · ${axis.unit[1]}`));
    for (let tick = axis.low, index = 0; tick <= axis.high + axis.step / 100 && index < 12; tick += axis.step, index++) {
      const y = axis.y(tick);
      line(svg, left, y, width - right, y, { class: Math.abs(tick) < axis.step / 100 ? 'customer-zero-line' : 'customer-grid-line' });
      svg.append(element('text', { x: left - 12, y: y + 4, 'text-anchor': 'end', class: 'customer-axis-label' }, format.format(tick / axis.unit[0])));
    }
  }

  function empty(container, text) {
    const paragraph = document.createElement('p');
    paragraph.className = 'customer-chart-empty';
    paragraph.textContent = text;
    container.replaceChildren(paragraph);
  }

  function showDetail(index, announce = true) {
    selected = index;
    const row = data.rows[index];
    if (!row) return;
    root.querySelectorAll('[data-chart-month]').forEach(node => {
      const active = Number(node.dataset.chartMonth) === index;
      node.setAttribute('aria-pressed', String(active));
    });
    root.querySelectorAll('[data-month-highlight]').forEach(node => {
      node.setAttribute('opacity', Number(node.dataset.monthHighlight) === index ? '1' : '0');
    });
    detail.setAttribute('aria-live', announce ? 'polite' : 'off');
    const heading = document.createElement('div');
    heading.className = 'customer-detail-month';
    const label = document.createElement('span');
    label.textContent = 'BULAN PILIHAN';
    const month = document.createElement('strong');
    month.textContent = `${row.month} ${data.year}`;
    heading.append(label, month);
    const values = document.createElement('div');
    values.className = 'customer-detail-values';
    const fields = [['release', `Release ${data.year}`], ['payment', `Payment ${data.year}`]];
    if (compare.checked) fields.push(['previous_release', `Release ${data.previous_year}`], ['previous_payment', `Payment ${data.previous_year}`]);
    fields.push(['net', 'Arus bersih']);
    fields.forEach(([key, title]) => {
      const item = document.createElement('div');
      item.className = `customer-detail-${key}`;
      const name = document.createElement('span');
      name.textContent = title;
      const value = document.createElement('strong');
      value.textContent = row[key] === null ? 'Belum ada data' : row[`${key}_label`];
      item.append(name, value);
      values.append(item);
    });
    detail.replaceChildren(heading, values);
  }

  function interaction(svg, index, x, band, top, height, bottom, month, label) {
    const group = element('g', { tabindex: 0, role: 'button', 'aria-label': label, 'aria-pressed': 'false', 'data-chart-month': index, class: 'customer-month-target' });
    group.append(element('rect', { x: x - band / 2 + 2, y: top, width: Math.max(1, band - 4), height: height - top - bottom, rx: 5, class: 'customer-month-hit' }));
    group.append(element('text', { x, y: height - 15, 'text-anchor': 'middle', class: 'customer-month-label' }, month));
    group.addEventListener('pointerenter', () => showDetail(index, false));
    group.addEventListener('click', () => showDetail(index));
    group.addEventListener('focus', () => showDetail(index));
    group.addEventListener('keydown', event => {
      if (['Enter', ' '].includes(event.key)) { event.preventDefault(); showDetail(index); }
      if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) {
        event.preventDefault();
        const target = event.key === 'Home' ? 0 : event.key === 'End' ? data.rows.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : -1) + data.rows.length) % data.rows.length;
        svg.querySelector(`[data-chart-month="${target}"]`)?.focus();
      }
    });
    return group;
  }

  function drawComparison() {
    comparison.replaceChildren();
    const keys = compare.checked ? ['release', 'payment', 'previous_release', 'previous_payment'] : ['release', 'payment'];
    const numbers = data.rows.flatMap(row => keys.map(key => numeric(row[key]))).filter(value => value !== null);
    if (!numbers.length) { empty(comparison, 'Belum ada data Release atau Payment untuk filter ini.'); return; }
    const width = 960, height = 320, left = 72, right = 20, top = 32, bottom = 38;
    const svg = element('svg', { viewBox: `0 0 ${width} ${height}`, role: 'group', 'aria-label': `Perbandingan Release dan Payment ${data.year}${compare.checked ? ` dengan ${data.previous_year}` : ''}` });
    svg.append(element('title', {}, 'Release dan Payment bulanan. Pilih bulan untuk melihat angka lengkap.'));
    const axis = scale(numbers, height, top, bottom);
    axes(svg, axis, width, height, left, right, top, bottom);
    const band = (width - left - right) / data.rows.length;
    const barWidth = Math.min(24, band * .25);
    const center = index => left + band * (index + .5);
    data.rows.forEach((row, index) => {
      const x = center(index);
      svg.append(element('rect', { x: x - band / 2 + 2, y: top, width: Math.max(1, band - 4), height: height - top - bottom, rx: 5, opacity: 0, class: 'customer-month-highlight', 'data-month-highlight': index }));
      ['release', 'payment'].forEach((key, position) => {
        const value = numeric(row[key]);
        if (value === null) return;
        const barX = x + (position ? 3 : -barWidth - 3);
        const y = axis.y(value);
        const baseline = axis.y(0);
        if (value === 0) line(svg, barX, baseline, barX + barWidth, baseline, { stroke: colors[key], 'stroke-width': 3, 'stroke-linecap': 'round' });
        else svg.append(element('rect', { x: barX, y: Math.min(y, baseline), width: barWidth, height: Math.abs(baseline - y), rx: 3, fill: colors[key] }));
      });
    });
    if (compare.checked) {
      ['release', 'payment'].forEach((key, position) => {
        let path = '', connected = false;
        data.rows.forEach((row, index) => {
          const value = numeric(row[`previous_${key}`]);
          if (value === null) { connected = false; return; }
          const x = center(index) + (position ? barWidth / 2 + 3 : -barWidth / 2 - 3);
          const y = axis.y(value);
          path += `${connected ? 'L' : 'M'}${x},${y} `;
          connected = true;
          svg.append(element('circle', { cx: x, cy: y, r: 3, fill: '#fff', stroke: colors[key], 'stroke-width': 1.7, class: 'customer-previous-line' }));
        });
        svg.append(element('path', { d: path, fill: 'none', stroke: colors[key], 'stroke-width': 1.8, 'stroke-dasharray': '5 5', opacity: .8, class: 'customer-previous-line' }));
      });
    }
    data.rows.forEach((row, index) => svg.append(interaction(svg, index, center(index), band, top, height, bottom, row.month,
      `${row.month} ${data.year}: Release ${row.release_label}, Payment ${row.payment_label}. Arus bersih ${row.net_label}.`)));
    comparison.append(svg);
  }

  function drawNet() {
    netChart.replaceChildren();
    const numbers = data.rows.map(row => numeric(row.net)).filter(value => value !== null);
    if (!numbers.length) { empty(netChart, 'Arus bersih belum tersedia karena belum ada data pada tahun pilihan.'); return; }
    const width = 960, height = 220, left = 72, right = 20, top = 28, bottom = 38;
    const svg = element('svg', { viewBox: `0 0 ${width} ${height}`, role: 'group', 'aria-label': `Arus bersih bulanan ${data.year}: Release dikurangi Payment` });
    const axis = scale(numbers, height, top, bottom);
    axes(svg, axis, width, height, left, right, top, bottom);
    const band = (width - left - right) / data.rows.length;
    data.rows.forEach((row, index) => {
      const x = left + band * (index + .5);
      const value = numeric(row.net);
      const barWidth = Math.min(34, band * .5);
      svg.append(element('rect', { x: x - band / 2 + 2, y: top, width: Math.max(1, band - 4), height: height - top - bottom, opacity: 0, rx: 5, class: 'customer-month-highlight', 'data-month-highlight': index }));
      if (value !== null) {
        const y = axis.y(value), baseline = axis.y(0);
        if (value === 0) line(svg, x - barWidth / 2, baseline, x + barWidth / 2, baseline, { stroke: '#97aaa0', 'stroke-width': 3, 'stroke-linecap': 'round' });
        else svg.append(element('rect', { x: x - barWidth / 2, y: Math.min(y, baseline), width: barWidth, height: Math.abs(y - baseline), rx: 3, fill: value > 0 ? colors.positive : colors.negative, 'data-net-sign': value > 0 ? 'positive' : 'negative' }));
      }
      svg.append(interaction(svg, index, x, band, top, height, bottom, row.month, `${row.month} ${data.year}: arus bersih ${row.net_label} IDR`));
    });
    netChart.append(svg);
  }

  compare.addEventListener('change', () => {
    root.querySelector('[data-previous-legend]').hidden = !compare.checked;
    drawComparison();
    showDetail(selected);
  });
  drawComparison();
  drawNet();
  showDetail(selected, false);
})();
