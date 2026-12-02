(() => {
  const report = document.querySelector('[data-aging-report]');
  if (!report) return;

  const unitTables = [...report.querySelectorAll('.aging-movement-table, .aging-table')];
  const movementUnitButtons = [...report.querySelectorAll('[data-aging-unit-mode]')];
  const movementUnitLabel = report.querySelector('[data-aging-unit-label]');
  const applyUnit = unit => {
    unitTables.forEach(table => { table.dataset.agingUnit = unit; });
    movementUnitButtons.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.agingUnitMode === unit)));
    if (movementUnitLabel) movementUnitLabel.textContent = unit === 'billion'
      ? 'Nominal ditampilkan dalam miliar rupiah' : 'Nominal ditampilkan dalam rupiah penuh';
  };
  if (unitTables.length && movementUnitButtons.length) {
    movementUnitButtons.forEach(button => button.addEventListener('click', () => {
      const unit = button.dataset.agingUnitMode;
      applyUnit(unit);
      window.dispatchEvent(new CustomEvent('money-unit-preference', {detail: {unit}}));
    }));
    window.addEventListener('money-unit-change', event => applyUnit(event.detail?.unit === 'raw' ? 'raw' : 'billion'));
  }

  const chart = report.querySelector('[data-aging-chart]');
  if (chart) {
    const svg = chart.querySelector('[data-chart-svg]');
    const legend = chart.querySelector('[data-chart-legend]');
    const note = chart.querySelector('[data-chart-note]');
    const modes = [...chart.querySelectorAll('[data-chart-mode]')];
    const tableRows = [...report.querySelectorAll('.aging-table tbody tr')];
    const bucketInfo = [
      {label: 'Current', color: '#4d9275', index: 3},
      {label: '0–45 hari', color: '#75a987', index: 4},
      {label: '46–135 hari', color: '#a4bd83', index: 5},
      {label: '136–365 hari', color: '#c69b62', index: 6},
      {label: '>365 hari', color: '#ac6c7e', index: 7}
    ];
    const parseAmount = text => {
      const value = (text || '').trim().replace(/\s/g, '').replace(/\./g, '').replace(',', '.');
      return value && value !== '-' ? Number(value) : 0;
    };
    const money = value => new Intl.NumberFormat('id-ID', {
      maximumFractionDigits: 2, minimumFractionDigits: 0
    }).format(value);
    const compact = value => {
      const absolute = Math.abs(value);
      const divisor = absolute >= 1e12 ? 1e12 : absolute >= 1e9 ? 1e9 : absolute >= 1e6 ? 1e6 : 1;
      const suffix = divisor === 1e12 ? ' T' : divisor === 1e9 ? ' M' : divisor === 1e6 ? ' jt' : '';
      return divisor === 1 ? money(value) : `${new Intl.NumberFormat('id-ID', {maximumFractionDigits: 1}).format(value / divisor)}${suffix}`;
    };
    const valuesFor = row => [...row.cells].slice(2, 8).map(cell => parseAmount(cell.textContent));
    const grandRow = tableRows.find(row => row.classList.contains('grand-total'));
    const grandValues = grandRow ? valuesFor(grandRow) : [];
    const groups = tableRows.filter(row => row.classList.contains('subtotal')).map(row => ({
      name: row.cells[0]?.textContent.trim().replace(/\s+Total$/i, '') || 'Kelompok',
      total: parseAmount(row.cells[2]?.textContent)
    })).filter(item => item.total !== 0).sort((a, b) => b.total - a.total).slice(0, 10);
    let mode = 'buckets';

    const svgElement = (tag, attrs = {}, content = '') => {
      const element = document.createElementNS('http://www.w3.org/2000/svg', tag);
      Object.entries(attrs).forEach(([key, value]) => element.setAttribute(key, value));
      if (content) element.textContent = content;
      return element;
    };
    const drawChart = () => {
      const containerWidth = chart.querySelector('.aging-chart-scroll').clientWidth || 720;
      const width = Math.max(560, Math.min(containerWidth, 960));
      const labelWidth = mode === 'buckets' ? 112 : Math.min(205, Math.max(130, width * .25));
      const valueWidth = 80;
      const plotLeft = labelWidth + 12;
      const plotRight = width - valueWidth - 12;
      const plotWidth = Math.max(100, plotRight - plotLeft);
      const items = mode === 'buckets'
        ? bucketInfo.map(item => ({label: item.label, value: grandValues[item.index - 2] || 0, color: item.color}))
        : groups.map(item => ({label: item.name, value: item.total, color: '#398267'}));
      const rowHeight = 34;
      const top = 25;
      const height = Math.max(116, top + items.length * rowHeight + 25);
      const minValue = Math.min(0, ...items.map(item => item.value));
      const maxValue = Math.max(0, ...items.map(item => item.value));
      const magnitude = Math.max(Math.abs(minValue), Math.abs(maxValue));
      const tickStep = magnitude > 0 ? Math.pow(10, Math.floor(Math.log10(magnitude))) / 2 : 1;
      const axisMin = minValue < 0 ? -Math.ceil(Math.abs(minValue) / tickStep) * tickStep : 0;
      const axisMax = maxValue > 0 ? Math.ceil(maxValue / tickStep) * tickStep : 0;
      const axisRange = axisMax - axisMin || 1;
      const zeroX = plotLeft + plotWidth * (0 - axisMin) / axisRange;
      svg.replaceChildren();
      svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
      svg.setAttribute('height', height);
      svg.setAttribute('aria-label', mode === 'buckets' ? 'Saldo piutang menurut bucket umur' : 'Sepuluh kelompok dengan saldo piutang terbesar');
      if (!items.length || (mode === 'buckets' && !grandValues.length)) {
        svg.append(svgElement('text', {x: width / 2, y: 55, 'text-anchor': 'middle', class: 'aging-chart-empty'}, 'Tidak ada saldo untuk digambarkan.'));
        return;
      }
      for (let tick = 0; tick <= 4; tick += 1) {
        const tickValue = axisMin + axisRange * tick / 4;
        const x = plotLeft + plotWidth * tick / 4;
        svg.append(svgElement('line', {x1: x, y1: 12, x2: x, y2: height - 22, class: 'aging-chart-grid'}));
        svg.append(svgElement('text', {x, y: height - 5, 'text-anchor': 'middle', class: 'aging-chart-axis'}, compact(tickValue)));
      }
      items.forEach((item, index) => {
        const y = top + index * rowHeight;
        const label = item.label.length > 30 ? `${item.label.slice(0, 28)}…` : item.label;
        svg.append(svgElement('text', {x: labelWidth, y: y + 15, 'text-anchor': 'end', class: 'aging-chart-label'}, label));
        const valueX = plotLeft + plotWidth * (item.value - axisMin) / axisRange;
        const barWidth = Math.abs(valueX - zeroX);
        const bar = svgElement('rect', {x: Math.min(zeroX, valueX), y: y + 3, width: Math.max(1, barWidth), height: 17, rx: 4, fill: item.value < 0 ? '#b76565' : item.color});
        bar.append(svgElement('title', {}, `${item.label}: Rp ${money(item.value)}`));
        svg.append(bar);
        svg.append(svgElement('text', {x: width - 4, y: y + 16, 'text-anchor': 'end', class: 'aging-chart-value'}, compact(item.value)));
      });
    };
    const setMode = nextMode => {
      mode = nextMode;
      modes.forEach(button => {
        const active = button.dataset.chartMode === mode;
        button.classList.toggle('active', active);
        button.setAttribute('aria-pressed', String(active));
      });
      legend.replaceChildren();
      if (mode === 'buckets') {
        bucketInfo.forEach(item => {
          const entry = document.createElement('span');
          const swatch = document.createElement('i');
          swatch.style.background = item.color;
          entry.append(swatch, document.createTextNode(item.label));
          legend.append(entry);
        });
        note.textContent = 'Nilai menunjukkan saldo bersih per bucket. Arahkan kursor ke batang untuk melihat nominal lengkap.';
      } else {
        note.textContent = 'Menampilkan hingga 10 kelompok teratas berdasarkan total saldo bersih; subtotal mengikuti filter laporan.';
      }
      drawChart();
    };
    modes.forEach(button => button.addEventListener('click', () => setMode(button.dataset.chartMode)));
    if ('ResizeObserver' in window) new ResizeObserver(drawChart).observe(chart.querySelector('.aging-chart-scroll'));
    else window.addEventListener('resize', drawChart);
    setMode(mode);
  }

  const agingTable = report.querySelector('.aging-table');
  const agingBody = agingTable?.tBodies[0];
  if (agingBody) {
    const groupBlocks = [];
    let blockRows = [];
    for (const row of [...agingBody.rows]) {
      if (row.classList.contains('grand-total')) continue;
      blockRows.push(row);
      if (row.classList.contains('subtotal')) {
        const name = row.cells[0]?.textContent.trim().replace(/\s+Total$/i, '');
        if (name) groupBlocks.push({name, rows: blockRows});
        blockRows = [];
      }
    }
    if (report.id === 'aging-customer-project' && groupBlocks.length) {
      const segments = groupBlocks.map(group => ({
        name: group.name,
        rows: group.rows.filter(row => row.classList.contains('detail')),
        subtotal: group.rows.find(row => row.classList.contains('subtotal'))
      }));
      const orderKey = 'aging-customer-project-name-order-v1';
      const visibilityKey = 'aging-customer-project-hidden-names-v1';
      let savedOrder = [], hiddenNames = [];
      try { savedOrder = JSON.parse(localStorage.getItem(orderKey) || '[]'); } catch (_) {}
      try { hiddenNames = JSON.parse(localStorage.getItem(visibilityKey) || '[]'); } catch (_) {}
      const rowName = row => row.cells[1]?.textContent.trim() || '';
      segments.forEach(segment => segment.rows.sort((a, b) => {
        const aKey = `${segment.name}::${rowName(a)}`, bKey = `${segment.name}::${rowName(b)}`;
        const ai = savedOrder.indexOf(aKey), bi = savedOrder.indexOf(bKey);
        return (ai < 0 ? Number.MAX_SAFE_INTEGER : ai) - (bi < 0 ? Number.MAX_SAFE_INTEGER : bi);
      }));

      const heading = report.querySelector('.aging-table-heading');
      const controls = document.createElement('div');
      controls.className = 'aging-order-controls';
      const edit = document.createElement('button');
      edit.type = 'button'; edit.className = 'outline'; edit.textContent = 'Edit urutan';
      const save = document.createElement('button');
      save.type = 'button'; save.className = 'primary'; save.textContent = 'Simpan'; save.hidden = true;
      const visibility = document.createElement('details');
      visibility.className = 'aging-group-visibility';
      const summary = document.createElement('summary');
      const popover = document.createElement('div'); popover.className = 'aging-group-visibility-popover';
      const list = document.createElement('div'); list.className = 'aging-group-visibility-list';
      const checks = new Map();
      segments.forEach(segment => segment.rows.forEach(row => {
        const name = rowName(row), key = `${segment.name}::${name}`;
        if (checks.has(key)) return;
        const label = document.createElement('label');
        const checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.checked = !hiddenNames.includes(key);
        label.append(checkbox, document.createTextNode(`${segment.name} · ${name}`));
        list.append(label); checks.set(key, checkbox);
      }));
      const menuActions = document.createElement('div'); menuActions.className = 'aging-group-visibility-actions';
      const showAll = document.createElement('button'); showAll.type = 'button'; showAll.textContent = 'Tampilkan semua';
      const hideAll = document.createElement('button'); hideAll.type = 'button'; hideAll.textContent = 'Sembunyikan semua';
      menuActions.append(showAll, hideAll);
      const apply = document.createElement('button'); apply.type = 'button'; apply.className = 'primary'; apply.textContent = 'Terapkan';
      popover.append(menuActions, list, apply); visibility.append(summary, popover); controls.append(edit, save, visibility); heading?.append(controls);

      let editing = false, dragged = null;
      const render = () => {
        segments.forEach(segment => {
          segment.rows.forEach(row => agingBody.append(row));
          if (segment.subtotal) agingBody.append(segment.subtotal);
        });
        const grand = agingBody.querySelector('.grand-total'); if (grand) agingBody.append(grand);
      };
      const setEditing = value => {
        editing = value; edit.hidden = value; save.hidden = !value;
        agingBody.classList.toggle('aging-order-editing', value);
        segments.forEach(segment => segment.rows.forEach(row => { row.draggable = value; }));
      };
      edit.addEventListener('click', () => setEditing(true));
      save.addEventListener('click', () => {
        const order = segments.flatMap(segment => segment.rows.map(row => `${segment.name}::${rowName(row)}`));
        try { localStorage.setItem(orderKey, JSON.stringify(order)); } catch (_) {}
        setEditing(false);
      });
      segments.forEach(segment => segment.rows.forEach(row => {
        row.addEventListener('dragstart', event => {
          if (!editing) { event.preventDefault(); return; }
          dragged = {segment, row}; event.dataTransfer.effectAllowed = 'move';
          event.dataTransfer.setData('text/plain', rowName(row));
        });
        row.addEventListener('dragover', event => {
          if (!editing || !dragged || dragged.segment !== segment || dragged.row === row) return;
          event.preventDefault(); event.dataTransfer.dropEffect = 'move';
        });
        row.addEventListener('drop', event => {
          if (!editing || !dragged || dragged.segment !== segment || dragged.row === row) return;
          event.preventDefault();
          const from = segment.rows.indexOf(dragged.row), to = segment.rows.indexOf(row);
          segment.rows.splice(from, 1); segment.rows.splice(to, 0, dragged.row); dragged = null; render();
        });
        row.addEventListener('dragend', () => { dragged = null; });
      }));
      const applyVisibility = () => {
        segments.forEach(segment => segment.rows.forEach(row => {
          row.hidden = checks.get(`${segment.name}::${rowName(row)}`)?.checked === false;
        }));
        summary.textContent = `Pilih tampilan (${[...checks.values()].filter(input => input.checked).length}/${checks.size})`;
      };
      showAll.addEventListener('click', () => checks.forEach(input => { input.checked = true; }));
      hideAll.addEventListener('click', () => checks.forEach(input => { input.checked = false; }));
      apply.addEventListener('click', () => {
        const currentKeys = new Set(checks.keys());
        hiddenNames = [...hiddenNames.filter(key => !currentKeys.has(key)),
          ...[...checks].filter(([, input]) => !input.checked).map(([key]) => key)];
        try { localStorage.setItem(visibilityKey, JSON.stringify(hiddenNames)); } catch (_) {}
        applyVisibility(); visibility.open = false;
      });
      render(); applyVisibility();
    } else if (groupBlocks.length > 1) {
      const storageKey = `aging-group-order:${report.id || 'report'}`;
      try {
        const saved = JSON.parse(localStorage.getItem(storageKey) || '[]');
        groupBlocks.sort((a, b) => {
          const ai = saved.indexOf(a.name), bi = saved.indexOf(b.name);
          return (ai < 0 ? Number.MAX_SAFE_INTEGER : ai) - (bi < 0 ? Number.MAX_SAFE_INTEGER : bi);
        });
      } catch (_) { /* Ignore malformed local preferences. */ }

      const tableHeading = report.querySelector('.aging-table-heading');
      const controls = document.createElement('div');
      controls.className = 'aging-order-controls';
      const edit = document.createElement('button');
      edit.type = 'button';
      edit.className = 'outline';
      edit.textContent = 'Edit urutan';
      const save = document.createElement('button');
      save.type = 'button';
      save.className = 'primary';
      save.textContent = 'Simpan';
      save.hidden = true;
      const visibilityKey = `aging-hidden-groups:${report.id || 'report'}`;
      let hiddenNames = [];
      try { hiddenNames = JSON.parse(localStorage.getItem(visibilityKey) || '[]'); } catch (_) {}
      const visibility = document.createElement('details');
      visibility.className = 'aging-group-visibility';
      const visibilitySummary = document.createElement('summary');
      const visibilityPopover = document.createElement('div');
      visibilityPopover.className = 'aging-group-visibility-popover';
      const visibilityActions = document.createElement('div');
      visibilityActions.className = 'aging-group-visibility-actions';
      const showAll = document.createElement('button');
      showAll.type = 'button';
      showAll.textContent = 'Tampilkan semua';
      const hideAll = document.createElement('button');
      hideAll.type = 'button';
      hideAll.textContent = 'Sembunyikan semua';
      visibilityActions.append(showAll, hideAll);
      const visibilityList = document.createElement('div');
      visibilityList.className = 'aging-group-visibility-list';
      const visibilityChecks = new Map();
      groupBlocks.forEach(group => {
        const label = document.createElement('label');
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.checked = !hiddenNames.includes(group.name);
        label.append(checkbox, document.createTextNode(group.name));
        visibilityList.append(label);
        visibilityChecks.set(group.name, checkbox);
      });
      const applyVisibilityButton = document.createElement('button');
      applyVisibilityButton.type = 'button';
      applyVisibilityButton.className = 'primary';
      applyVisibilityButton.textContent = 'Terapkan';
      visibilityPopover.append(visibilityActions, visibilityList, applyVisibilityButton);
      visibility.append(visibilitySummary, visibilityPopover);
      controls.append(edit, save, visibility);
      tableHeading?.append(controls);

      const applyVisibility = () => {
        groupBlocks.forEach(group => group.rows.forEach(row => {
          row.hidden = visibilityChecks.get(group.name)?.checked === false;
        }));
        const count = [...visibilityChecks.values()].filter(input => input.checked).length;
        visibilitySummary.textContent = `Pilih tampilan (${count}/${visibilityChecks.size})`;
      };
      showAll.addEventListener('click', () => visibilityChecks.forEach(input => { input.checked = true; }));
      hideAll.addEventListener('click', () => visibilityChecks.forEach(input => { input.checked = false; }));
      applyVisibilityButton.addEventListener('click', () => {
        const currentNames = [...visibilityChecks.keys()];
        const hidden = new Set(hiddenNames.filter(name => !currentNames.includes(name)));
        visibilityChecks.forEach((input, name) => { if (!input.checked) hidden.add(name); });
        hiddenNames = [...hidden];
        try { localStorage.setItem(visibilityKey, JSON.stringify(hiddenNames)); } catch (_) {}
        applyVisibility();
        visibility.open = false;
      });
      applyVisibility();

      let editing = false;
      let dragged = null;
      const setEditing = active => {
        editing = active;
        edit.hidden = active;
        save.hidden = !active;
        agingBody.classList.toggle('aging-order-editing', active);
        groupBlocks.forEach(group => {
          const subtotal = group.rows.find(row => row.classList.contains('subtotal'));
          if (subtotal) subtotal.draggable = active;
        });
      };
      edit.addEventListener('click', () => setEditing(true));
      save.addEventListener('click', () => {
        try { localStorage.setItem(storageKey, JSON.stringify(groupBlocks.map(group => group.name))); } catch (_) {}
        setEditing(false);
      });

      const renderGroups = () => {
        groupBlocks.forEach(group => {
          const subtotal = group.rows.find(row => row.classList.contains('subtotal'));
          if (subtotal && !subtotal.querySelector('.aging-order-hint')) {
            const hint = document.createElement('span');
            hint.className = 'aging-order-hint';
            hint.textContent = 'Seret untuk memindahkan';
            subtotal.cells[0]?.append(hint);
            subtotal.addEventListener('dragstart', event => {
              if (!editing) { event.preventDefault(); return; }
              dragged = group;
              event.dataTransfer.effectAllowed = 'move';
              event.dataTransfer.setData('text/plain', group.name);
            });
            subtotal.addEventListener('dragover', event => {
              if (!editing || !dragged || dragged === group) return;
              event.preventDefault();
              event.dataTransfer.dropEffect = 'move';
            });
            subtotal.addEventListener('drop', event => {
              if (!editing || !dragged || dragged === group) return;
              event.preventDefault();
              const from = groupBlocks.indexOf(dragged), to = groupBlocks.indexOf(group);
              groupBlocks.splice(from, 1);
              groupBlocks.splice(to, 0, dragged);
              dragged = null;
              renderGroups();
            });
            subtotal.addEventListener('dragend', () => { dragged = null; });
          }
          if (subtotal) subtotal.draggable = editing;
          group.rows.forEach(row => agingBody.append(row));
        });
        const grandTotal = agingBody.querySelector('.grand-total');
        if (grandTotal) agingBody.append(grandTotal);
      };
      renderGroups();
    }
  }

  const form = report.querySelector('.aging-filters');
  const status = report.querySelector('.aging-live-status');
  const versionUrl = report.dataset.versionUrl;
  const displayedVersion = report.dataset.sourceVersion;
  if (!form || !status || !versionUrl || !displayedVersion) return;

  let checking = false;
  let pending = false;
  let filtersChanged = false;

  const notifyUpdate = () => {
    if (pending) return;
    pending = true;
    status.replaceChildren();
    const message = document.createElement('span');
    message.textContent = 'Data FBL5N atau Soldto Customer berubah. Muat ulang laporan untuk melihat data terbaru.';
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'outline';
    button.textContent = 'Muat ulang';
    button.addEventListener('click', () => {
      const url = new URL(form.action, window.location.href);
      url.search = new URLSearchParams(new FormData(form)).toString();
      window.location.assign(url);
    });
    status.append(message, button);
    status.hidden = false;
  };

  const checkForUpdates = async () => {
    if (checking || pending || document.hidden) return;
    checking = true;
    try {
      const response = await fetch(versionUrl, {
        cache: 'no-store',
        credentials: 'same-origin',
        headers: {'Accept': 'application/json'}
      });
      if (!response.ok) return;
      const data = await response.json();
      if (!data.version || data.version === displayedVersion) return;
      if (!filtersChanged && !form.matches(':focus-within')) {
        window.location.reload();
        return;
      }
      notifyUpdate();
    } catch {
      // Retry on the next interval if the server is temporarily unavailable.
    } finally {
      checking = false;
    }
  };

  form.addEventListener('input', () => { filtersChanged = true; });
  form.addEventListener('change', () => { filtersChanged = true; });
  form.addEventListener('focusout', () => window.setTimeout(checkForUpdates, 0));
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) checkForUpdates();
  });
  window.setInterval(checkForUpdates, 15000);
})();
