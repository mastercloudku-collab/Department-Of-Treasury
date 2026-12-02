document.addEventListener('DOMContentLoaded', () => {
  document.querySelector('[data-ar-print]')?.addEventListener('click', () => window.print());
  const period = document.getElementById('ar-period');
  period?.addEventListener('change', () => period.form?.requestSubmit());

  const table = document.querySelector('.ar-table');
  const body = table?.tBodies[0];
  if (!body) return;

  const blocks = [];
  let rows = [];
  for (const row of [...body.rows]) {
    if (row.classList.contains('ar-row-grand-total')) continue;
    rows.push(row);
    if (row.classList.contains('ar-row-subtotal')) {
      const name = row.querySelector('.ar-group-name')?.textContent.trim();
      if (name) blocks.push({ name, rows });
      rows = [];
    }
  }
  if (blocks.length < 2) return;

  const storageKey = 'ar-direct-selling-group-order-v1';
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) || '[]');
    blocks.sort((a, b) => {
      const ai = saved.indexOf(a.name), bi = saved.indexOf(b.name);
      return (ai < 0 ? Number.MAX_SAFE_INTEGER : ai) - (bi < 0 ? Number.MAX_SAFE_INTEGER : bi);
    });
  } catch (_) { /* Ignore malformed local preferences. */ }

  const grandTotal = body.querySelector('.ar-row-grand-total');
  const actions = document.querySelector('.ar-table-actions');
  const editButton = document.createElement('button');
  editButton.type = 'button';
  editButton.className = 'outline ar-order-edit';
  editButton.textContent = 'Edit urutan';
  const saveButton = document.createElement('button');
  saveButton.type = 'button';
  saveButton.className = 'primary ar-order-save';
  saveButton.textContent = 'Simpan';
  saveButton.hidden = true;
  actions?.prepend(saveButton);
  actions?.prepend(editButton);

  const visibility = document.createElement('details');
  visibility.className = 'ar-group-visibility';
  const visibilitySummary = document.createElement('summary');
  const visibilityPopover = document.createElement('div');
  visibilityPopover.className = 'ar-group-visibility-popover';
  const visibilityList = document.createElement('div');
  visibilityList.className = 'ar-group-visibility-list';
  const visibilityChecks = new Map();
  let hiddenGroups = [];
  try { hiddenGroups = JSON.parse(localStorage.getItem('ar-direct-selling-hidden-groups-v1') || '[]'); } catch (_) {}
  blocks.forEach(block => {
    const label = document.createElement('label');
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    checkbox.checked = !hiddenGroups.includes(block.name);
    label.append(checkbox, document.createTextNode(block.name));
    visibilityList.append(label);
    visibilityChecks.set(block.name, checkbox);
  });
  const visibilityActions = document.createElement('div');
  visibilityActions.className = 'ar-group-visibility-actions';
  const showAll = document.createElement('button');
  showAll.type = 'button';
  showAll.textContent = 'Tampilkan semua';
  const hideAll = document.createElement('button');
  hideAll.type = 'button';
  hideAll.textContent = 'Sembunyikan semua';
  const applyVisibilityButton = document.createElement('button');
  applyVisibilityButton.type = 'button';
  applyVisibilityButton.className = 'primary';
  applyVisibilityButton.textContent = 'Terapkan';
  visibilityActions.append(showAll, hideAll);
  visibilityPopover.append(visibilityActions, visibilityList, applyVisibilityButton);
  visibility.append(visibilitySummary, visibilityPopover);
  actions?.prepend(visibility);
  const applyVisibility = () => {
    blocks.forEach(block => block.rows.forEach(row => {
      row.hidden = visibilityChecks.get(block.name)?.checked === false;
    }));
    const count = [...visibilityChecks.values()].filter(input => input.checked).length;
    visibilitySummary.textContent = `Pilih tampilan (${count}/${visibilityChecks.size})`;
  };
  showAll.addEventListener('click', () => visibilityChecks.forEach(input => { input.checked = true; }));
  hideAll.addEventListener('click', () => visibilityChecks.forEach(input => { input.checked = false; }));
  applyVisibilityButton.addEventListener('click', () => {
    const currentNames = [...visibilityChecks.keys()];
    const hidden = new Set(hiddenGroups.filter(name => !currentNames.includes(name)));
    visibilityChecks.forEach((input, name) => { if (!input.checked) hidden.add(name); });
    hiddenGroups = [...hidden];
    try { localStorage.setItem('ar-direct-selling-hidden-groups-v1', JSON.stringify(hiddenGroups)); } catch (_) {}
    applyVisibility();
    visibility.open = false;
  });
  applyVisibility();

  let editing = false;
  let draggedBlock = null;
  const setEditing = value => {
    editing = value;
    editButton.hidden = value;
    saveButton.hidden = !value;
    body.classList.toggle('ar-order-editing', value);
    blocks.forEach(block => {
      const subtotal = block.rows.find(row => row.classList.contains('ar-row-subtotal'));
      if (subtotal) subtotal.draggable = value;
    });
  };
  editButton.addEventListener('click', () => setEditing(true));
  saveButton.addEventListener('click', () => {
    try { localStorage.setItem(storageKey, JSON.stringify(blocks.map(block => block.name))); } catch (_) {}
    setEditing(false);
  });

  const render = () => {
    blocks.forEach(block => {
      const subtotal = block.rows.find(row => row.classList.contains('ar-row-subtotal'));
      const cell = subtotal?.querySelector('th');
      if (cell && !cell.querySelector('.ar-order-controls')) {
        const hint = document.createElement('span');
        hint.className = 'ar-order-controls';
        hint.textContent = 'Seret untuk memindahkan';
        cell.append(hint);
        subtotal.addEventListener('dragstart', event => {
          if (!editing) { event.preventDefault(); return; }
          draggedBlock = block;
          event.dataTransfer.effectAllowed = 'move';
          event.dataTransfer.setData('text/plain', block.name);
        });
        subtotal.addEventListener('dragover', event => {
          if (!editing || !draggedBlock || draggedBlock === block) return;
          event.preventDefault();
          event.dataTransfer.dropEffect = 'move';
        });
        subtotal.addEventListener('drop', event => {
          if (!editing || !draggedBlock || draggedBlock === block) return;
          event.preventDefault();
          const from = blocks.indexOf(draggedBlock), to = blocks.indexOf(block);
          blocks.splice(from, 1);
          blocks.splice(to, 0, draggedBlock);
          draggedBlock = null;
          render();
        });
        subtotal.addEventListener('dragend', () => { draggedBlock = null; });
      }
      if (subtotal) subtotal.draggable = editing;
      block.rows.forEach(row => body.append(row));
    });
    if (grandTotal) body.append(grandTotal);
  };
  render();
});
