(() => {
  const root = document.getElementById('outstanding-visuals');
  if (!root) return;
  const data = JSON.parse(document.getElementById('outstanding-chart-data').textContent);
  const ns = 'http://www.w3.org/2000/svg';
  const colors = ['#75a99b', '#b4bd77', '#d7af61', '#c98253', '#93485d'];
  const fmt = new Intl.NumberFormat('id-ID', {minimumFractionDigits: 3, maximumFractionDigits: 3});
  const pct = new Intl.NumberFormat('id-ID', {maximumFractionDigits: 2});
  const numeric = value => value === null ? null : Number(value) / 1e9;
  const valueLabel = value => value === null ? 'Belum ada data' : `${fmt.format(numeric(value))} miliar`;
  const el = (tag, attrs = {}, text) => {
    const node = document.createElementNS(ns, tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
    if (text !== undefined) node.textContent = text;
    return node;
  };
  function accessibleAction(node, label, action) {
    node.setAttribute('role', 'button');
    node.setAttribute('tabindex', '0');
    node.setAttribute('aria-label', label);
    node.append(el('title', {}, label));
    node.addEventListener('click', action);
    node.addEventListener('focus', action);
    node.addEventListener('keydown', event => {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); action(); }
    });
  }
  function bounds(values) {
    const low = Math.min(0, ...values), high = Math.max(0, ...values);
    const space = (high - low || 1) * .06;
    return {low: low < 0 ? low - space : 0, high: high > 0 ? high + space : (low < 0 ? 0 : 1)};
  }
  function horizontal(container, rows, palette, select, label) {
    const width = 650, left = 166, right = 83, top = 24, rowHeight = 39;
    const height = top + rows.length * rowHeight + 33;
    const svg = el('svg', {viewBox: `0 0 ${width} ${height}`, role: 'group', 'aria-label': label});
    const limits = bounds(rows.flatMap(row => [row.values.reduce((sum, v) => sum + Math.min(0, v), 0),
                                                row.values.reduce((sum, v) => sum + Math.max(0, v), 0)]));
    const x = value => left + (value - limits.low) / (limits.high - limits.low) * (width - left - right);
    for (let tick = 0; tick <= 4; tick++) {
      const value = limits.low + (limits.high - limits.low) * tick / 4;
      svg.append(el('line', {x1: x(value), x2: x(value), y1: top - 5, y2: height - 28, class: 'outstanding-chart-gridline'}));
      svg.append(el('text', {x: x(value), y: height - 9, 'text-anchor': 'middle', class: 'outstanding-chart-axis'}, fmt.format(value)));
    }
    svg.append(el('line', {x1: x(0), x2: x(0), y1: top - 5, y2: height - 28, class: 'outstanding-chart-zero'}));
    rows.forEach((row, index) => {
      const y = top + index * rowHeight;
      const g = el('g', {'data-chart-group': row.index ?? index, class: 'outstanding-chart-bar'});
      g.append(el('rect', {x: 0, y: y - 5, width, height: rowHeight - 1, rx: 5, class: 'outstanding-chart-hit'}));
      const name = row.name.length > 23 ? row.name.slice(0, 21) + '…' : row.name;
      g.append(el('text', {x: left - 12, y: y + 15, 'text-anchor': 'end', class: 'outstanding-chart-label'}, name));
      let positive = 0, negative = 0;
      row.values.forEach((value, part) => {
        const start = value < 0 ? negative : positive;
        if (value < 0) negative += value; else positive += value;
        g.append(el('rect', {x: Math.min(x(start), x(start + value)), y, width: Math.abs(x(start + value) - x(start)),
                             height: 23, rx: 2, fill: palette[part % palette.length]}));
      });
      const total = row.values.reduce((sum, value) => sum + value, 0);
      g.append(el('text', {x: width - 2, y: y + 15, 'text-anchor': 'end', class: 'outstanding-chart-value'}, fmt.format(total)));
      const description = `${row.name}: ${fmt.format(total)} miliar`;
      if (select) accessibleAction(g, description + '. Pilih untuk melihat detail.', () => select(row, g));
      else g.append(el('title', {}, description));
      svg.append(g);
    });
    container.replaceChildren(svg);
  }

  const groupDetail = document.getElementById('outstanding-group-detail');
  const rowButton = document.getElementById('outstanding-show-row');
  let selectedGroup = null;
  function showGroup(row, node) {
    selectedGroup = data.groups.find(group => group.index === row.index);
    root.querySelectorAll('#outstanding-group-chart [data-chart-group]').forEach(g =>
      g.setAttribute('aria-pressed', String(g === node)));
    const name = document.createElement('strong');
    name.textContent = selectedGroup.name;
    const values = document.createElement('p');
    values.textContent = `136–365 hari: ${valueLabel(selectedGroup.amounts['136_365'])} · >365 hari: ${valueLabel(selectedGroup.amounts.over_365)} · Total >136 hari: ${valueLabel(selectedGroup.outstanding)}`;
    const changes = document.createElement('p');
    changes.textContent = `MoM: ${valueLabel(selectedGroup.mom)} · YoY: ${valueLabel(selectedGroup.yoy)}`;
    groupDetail.replaceChildren(name, values, changes);
    rowButton.hidden = false;
    document.querySelectorAll('[data-outstanding-group]').forEach(tr =>
      tr.classList.toggle('outstanding-row-selected', Number(tr.dataset.outstandingGroup) === row.index));
  }
  rowButton.addEventListener('click', () => {
    const row = document.querySelector(`[data-outstanding-group="${selectedGroup?.index}"]`);
    row?.focus();
    row?.scrollIntoView({behavior: 'smooth', block: 'center'});
  });
  function renderGroups() {
    const groups = [...data.groups].sort((a, b) => numeric(b.outstanding) - numeric(a.outstanding) || a.name.localeCompare(b.name));
    const limit = document.getElementById('outstanding-chart-limit').value;
    const rows = (limit === 'all' ? groups : groups.slice(0, 10)).map(group => ({name: group.name, index: group.index,
      values: [numeric(group.amounts['136_365']), numeric(group.amounts.over_365)]}));
    horizontal(document.getElementById('outstanding-group-chart'), rows, colors.slice(3), showGroup, 'Outstanding per Group dalam IDR miliar');
    if (selectedGroup) {
      const selected = rows.find(row => row.index === selectedGroup.index);
      if (selected) showGroup(selected, root.querySelector(`#outstanding-group-chart [data-chart-group="${selected.index}"]`));
      else {
        selectedGroup = null;
        groupDetail.textContent = 'Pilih Group untuk melihat saldo dan perubahan.';
        rowButton.hidden = true;
        document.querySelectorAll('.outstanding-row-selected').forEach(row => row.classList.remove('outstanding-row-selected'));
      }
    }
  }
  document.getElementById('outstanding-chart-limit').addEventListener('change', renderGroups);
  renderGroups();
  horizontal(document.getElementById('outstanding-aging-chart'), data.aging.map((row, index) =>
    ({name: row.label, values: data.aging.map((item, part) => part === index ? numeric(item.value) : 0)})),
    colors, null, 'Saldo per kelompok umur dalam IDR miliar');

  const trend = document.getElementById('outstanding-trend-chart');
  if (trend) {
  const width = 980, height = 242, left = 75, right = 35, top = 22, bottom = 42;
  const svg = el('svg', {viewBox: `0 0 ${width} ${height}`, role: 'group', 'aria-label': 'Tren outstanding 13 bulan dalam IDR miliar'});
  const limits = bounds(data.trend.filter(row => row.value !== null).map(row => numeric(row.value)));
  const y = value => top + (limits.high - value) / (limits.high - limits.low) * (height - top - bottom);
  const x = index => left + index / Math.max(1, data.trend.length - 1) * (width - left - right);
  for (let tick = 0; tick <= 4; tick++) {
    const value = limits.low + (limits.high - limits.low) * tick / 4;
    svg.append(el('line', {x1: left, x2: width - right, y1: y(value), y2: y(value), class: 'outstanding-chart-gridline'}));
    svg.append(el('text', {x: left - 10, y: y(value) + 4, 'text-anchor': 'end', class: 'outstanding-chart-axis'}, fmt.format(value)));
  }
  let path = '';
  data.trend.forEach((row, index) => {
    if (row.value === null) { path = ''; return; }
    const segment = `${x(index)},${y(numeric(row.value))}`;
    if (path) svg.append(el('line', {x1: x(index - 1), y1: y(numeric(data.trend[index - 1].value)), x2: x(index), y2: y(numeric(row.value)), class: 'outstanding-trend-line'}));
    path = segment;
  });
  data.trend.forEach((row, index) => {
    const g = el('g', {'data-trend-period': row.period, 'data-missing': row.value === null, class: 'outstanding-trend-point'});
    g.append(el('rect', {x: x(index) - 25, y: top - 7, width: 50, height: height - bottom - top + 15, fill: 'transparent'}));
    if (row.value !== null) {
      g.append(el('circle', {cx: x(index), cy: y(numeric(row.value)), r: 5, fill: '#217765', stroke: '#fff', 'stroke-width': 2}));
    } else g.append(el('text', {x: x(index), y: height - bottom - 6, 'text-anchor': 'middle', class: 'outstanding-chart-missing'}, '—'));
    g.append(el('text', {x: x(index), y: height - 17, 'text-anchor': 'middle', class: 'outstanding-chart-axis'}, row.label));
    const description = `${row.label}: ${valueLabel(row.value)}`;
    accessibleAction(g, description, () => {
      document.getElementById('outstanding-trend-detail').textContent = description;
      svg.querySelectorAll('[data-trend-period]').forEach(point => point.setAttribute('aria-pressed', String(point === g)));
    });
    svg.append(g);
  });
  trend.replaceChildren(svg);
  }
  const total = Number(data.total);
  root.querySelector('[data-outstanding-metric="share"]').textContent = total > 0 ? `${pct.format(Number(data.outstanding) / total * 100)}%` : 'Tidak tersedia';
  for (const key of ['mom', 'yoy']) {
    const node = root.querySelector(`[data-outstanding-metric="${key}"]`);
    const value = numeric(data[key]);
    node.textContent = value === null ? 'Belum ada data' : `${value > 0 ? '↑ ' : value < 0 ? '↓ ' : ''}${fmt.format(value)}`;
    node.classList.toggle('outstanding-change-up', value > 0);
    node.classList.toggle('outstanding-change-down', value < 0);
  }
})();
