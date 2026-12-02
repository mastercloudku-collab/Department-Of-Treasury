(() => {
  const body = document.getElementById('payment-database-rows');
  const form = document.getElementById('payment-database-form');
  const addButton = document.getElementById('payment-add-row');
  const printButton = document.getElementById('payment-print');
  if (!body || !form) return;

  let sourceOptions = {};
  try {
    sourceOptions = JSON.parse(document.getElementById('payment-database-options')?.textContent || '{}');
  } catch (error) {
    sourceOptions = {};
  }
  const sourceRows = Array.isArray(sourceOptions.rows) ? sourceOptions.rows : [];

  const fieldNames = ['updated_date', 'group_name', 'name2', 'project', 'customer',
    'payment_date', 'nominal', 'description', 'payment_type'];
  const canEdit = Boolean(addButton);
  const multiFields = {
    group_name: 'Group', name2: 'Name 2', project: 'Project', customer: 'Customer'
  };
  const dependentFields = {
    group_name: [], name2: ['group_name'], project: ['group_name', 'name2'],
    customer: ['group_name', 'name2', 'project']
  };
  const keyOf = value => String(value || '').trim().toLocaleLowerCase();
  const selectedValues = details => {
    const menu = details?._paymentMenu || details?.querySelector('.payment-multi-options');
    return menu ? [...menu.querySelectorAll('input[type="checkbox"]:checked')].map(input => input.value) : [];
  };
  const valuesFor = (field, selections) => {
    const parents = dependentFields[field];
    const values = new Map();
    sourceRows.forEach(sourceRow => {
      const matches = parents.every(parent => !selections[parent]?.length ||
        selections[parent].some(value => keyOf(value) === keyOf(sourceRow[parent])));
      const value = String(sourceRow[field] || '').trim();
      if (matches && value && !values.has(keyOf(value))) values.set(keyOf(value), value);
    });
    return [...values.values()].sort((left, right) => left.localeCompare(right));
  };

  const renderMultiOptions = (details, field, options, selected) => {
    const menu = details._paymentMenu || details.querySelector('.payment-multi-options');
    if (!menu) return;
    const picked = new Set(selected.map(keyOf));
    menu.replaceChildren();
    options.forEach(value => {
      const label = document.createElement('label');
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.value = value;
      checkbox.checked = picked.has(keyOf(value));
      const title = document.createElement('span');
      title.textContent = value;
      label.append(checkbox, title);
      menu.append(label);
    });
    if (!options.length) {
      const empty = document.createElement('span');
      empty.className = 'payment-multi-empty';
      empty.textContent = 'Tidak ada pilihan untuk Group ini.';
      menu.append(empty);
    }
    const hidden = details.closest('[data-payment-multi]')?.querySelector('[data-payment-multi-value]');
    if (hidden) hidden.value = JSON.stringify(selected);
    const summary = details.querySelector('summary');
    if (summary) {
      summary.textContent = selected.length ? selected.join(', ') : 'Pilih satu atau lebih';
      summary.setAttribute('aria-label', `${multiFields[field]}: ${summary.textContent}`);
    }
  };

  const refreshDependentOptions = (row, changedField = null) => {
    if (!row) return;
    const detailsByField = {};
    const selections = {};
    Object.keys(multiFields).forEach(field => {
      detailsByField[field] = row.querySelector(`[data-payment-multi-value][name="${field}"]`)
        ?.closest('[data-payment-multi]')?.querySelector('.payment-multi-details');
      selections[field] = selectedValues(detailsByField[field]);
    });
    const descendants = changedField === 'group_name' ? ['name2', 'project', 'customer']
      : changedField === 'name2' ? ['project', 'customer']
        : changedField === 'project' ? ['customer'] : [];
    Object.keys(multiFields).forEach(field => {
      const allowed = valuesFor(field, selections);
      const allowedKeys = new Set(allowed.map(keyOf));
      if (descendants.includes(field))
        selections[field] = selections[field].filter(value => allowedKeys.has(keyOf(value)));
      const options = [...allowed];
      selections[field].forEach(value => {
        if (!allowedKeys.has(keyOf(value))) options.push(value);
      });
      if (detailsByField[field]) renderMultiOptions(detailsByField[field], field, options, selections[field]);
    });
  };

  const updateMultiChoice = details => {
    const wrapper = details.closest('[data-payment-multi]');
    const hidden = wrapper?.querySelector('[data-payment-multi-value]');
    const summary = details.querySelector('summary');
    const menu = details._paymentMenu || details.querySelector('.payment-multi-options');
    if (!hidden || !summary) return;
    const selected = [...(menu || details).querySelectorAll('input[type="checkbox"]:checked')].map(input => input.value);
    hidden.value = JSON.stringify(selected);
    summary.textContent = selected.length ? selected.join(', ') : 'Pilih satu atau lebih';
    summary.setAttribute('aria-label', `${multiFields[hidden.name]}: ${summary.textContent}`);
  };

  const renumber = () => {
    [...body.querySelectorAll('tr[data-payment-row]')].forEach((row, index) => {
      const number = row.querySelector('.payment-row-number span');
      if (number) number.textContent = String(index + 1);
      row.querySelectorAll('[aria-label]').forEach(element => {
        element.setAttribute('aria-label', element.getAttribute('aria-label').replace(/baris \d+$/, `baris ${index + 1}`));
      });
    });
  };

  const makeCellInput = (name, type, label, rowNumber) => {
    const cell = document.createElement('td');
    let input;
    if (Object.hasOwn(multiFields, name)) {
      const wrapper = document.createElement('div');
      wrapper.className = 'payment-multi-choice';
      wrapper.dataset.paymentMulti = '';
      input = document.createElement('input');
      input.type = 'hidden';
      input.name = name;
      input.value = '[]';
      input.dataset.paymentMultiValue = '';
      const details = document.createElement('details');
      details.className = 'payment-multi-details';
      const summary = document.createElement('summary');
      summary.textContent = 'Pilih satu atau lebih';
      summary.setAttribute('aria-label', `${label} baris ${rowNumber}`);
      details.append(summary);
      const optionsPanel = document.createElement('div');
      optionsPanel.className = 'payment-multi-options';
      optionsPanel.setAttribute('role', 'group');
      optionsPanel.setAttribute('aria-label', `Pilihan ${label}`);
      const options = Array.isArray(sourceOptions[name]) ? sourceOptions[name] : [];
      options.forEach(value => {
        const optionLabel = document.createElement('label');
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.value = value;
        const text = document.createElement('span');
        text.textContent = value;
        optionLabel.append(checkbox, text);
        optionsPanel.append(optionLabel);
      });
      if (!options.length) {
        const empty = document.createElement('span');
        empty.className = 'payment-multi-empty';
        empty.textContent = 'Belum ada pilihan. Isi Data Soldto Customer.';
        optionsPanel.append(empty);
      }
      details.append(optionsPanel);
      wrapper.append(input, details);
      cell.append(wrapper);
      return cell;
    }
    if (name === 'payment_type') {
      input = document.createElement('select');
      [['', 'Pilih tipe'], ...['TT', 'SKBDN', 'SCF', 'KMK', 'BG'].map(value => [value, value])]
        .forEach(([value, title]) => {
          const option = document.createElement('option');
          option.value = value;
          option.textContent = title;
          input.append(option);
        });
    } else {
      input = document.createElement('input');
      input.type = type;
      input.maxLength = name === 'nominal' ? 40 : 2000;
      if (name === 'nominal') input.inputMode = 'decimal';
    }
    input.name = name;
    input.setAttribute('aria-label', `${label} baris ${rowNumber}`);
    cell.append(input);
    return cell;
  };

  const addRow = () => {
    const rowNumber = body.querySelectorAll('tr[data-payment-row]').length + 1;
    const row = document.createElement('tr');
    row.dataset.paymentRow = '';
    const numberCell = document.createElement('td');
    numberCell.className = 'payment-row-number';
    const number = document.createElement('span');
    number.textContent = String(rowNumber);
    const id = document.createElement('input');
    id.type = 'hidden';
    id.name = 'row_id';
    id.value = '';
    const version = document.createElement('input');
    version.type = 'hidden';
    version.name = 'version';
    version.value = '';
    numberCell.append(number, id, version);
    row.append(numberCell);
    const labels = ['Tanggal Update', 'Group', 'Name 2', 'Project', 'Customer',
      'Tanggal payment', 'Nominal', 'Keterangan', 'Type Payment'];
    const types = ['date', 'select', 'select', 'select', 'select', 'date', 'text', 'text', 'select'];
    fieldNames.forEach((name, index) => row.append(makeCellInput(name, types[index], labels[index], rowNumber)));
    const action = document.createElement('td');
    action.className = 'no-print';
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'delete payment-remove-row';
    remove.textContent = 'Hapus';
    remove.setAttribute('aria-label', `Hapus baris ${rowNumber}`);
    action.append(remove);
    row.append(action);
    body.append(row);
    return row;
  };

  if (canEdit && !body.querySelector('tr[data-payment-row]')) addRow();
  addButton?.addEventListener('click', () => {
    const row = addRow();
    row.querySelector('[name="updated_date"]')?.focus();
  });

  body.addEventListener('click', event => {
    const summary = event.target.closest('.payment-multi-details > summary');
    if (summary) return;
    const button = event.target.closest('.payment-remove-row');
    if (!button) return;
    const row = button.closest('tr[data-payment-row]');
    const id = row?.querySelector('[name="row_id"]')?.value;
    if (!row) return;
    if (id && !window.confirm('Hapus baris ini? Penghapusan akan berlaku setelah menyimpan perubahan.')) return;
    if (id) {
      const deleted = document.createElement('input');
      deleted.type = 'hidden';
      deleted.name = 'delete_id';
      deleted.value = id;
      form.append(deleted);
      const deletedVersion = document.createElement('input');
      deletedVersion.type = 'hidden';
      deletedVersion.name = 'delete_version';
      deletedVersion.value = row.querySelector('[name="version"]')?.value || '';
      form.append(deletedVersion);
    }
    row.remove();
    renumber();
    if (!body.querySelector('tr[data-payment-row]')) addRow();
  });

  body.addEventListener('toggle', event => {
    const details = event.target;
    if (!details.matches?.('.payment-multi-details')) return;
    const cell = details.closest('td');
    cell?.classList.toggle('payment-multi-open', details.open);
    const menu = details._paymentMenu || details.querySelector('.payment-multi-options');
    if (!menu) return;
    details._paymentMenu = menu;
    menu._paymentOwner = details;
    if (!details.open) {
      menu.classList.remove('payment-multi-popup-open');
      menu.removeAttribute('style');
      details.append(menu);
      return;
    }
    document.body.append(menu);
    menu.classList.add('payment-multi-popup-open');
    Object.assign(menu.style, {
      position: 'fixed', display: 'grid', zIndex: '10000', border: '1px solid #d6e2dc',
      borderRadius: '7px', padding: '7px', background: '#fff', boxShadow: '0 8px 22px #183b2c26',
      gap: '2px', overflow: 'auto', maxWidth: 'calc(100vw - 16px)'
    });
    const placeMenu = () => {
      if (!details.open || !menu.isConnected) return;
      const summary = details.querySelector('summary');
      const rect = summary.getBoundingClientRect();
      const width = Math.min(Math.max(220, rect.width), window.innerWidth - 16);
      menu.style.width = `${width}px`;
      menu.style.maxHeight = `${Math.max(100, Math.min(220, window.innerHeight - 16))}px`;
      menu.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - width - 8))}px`;
      const height = menu.getBoundingClientRect().height;
      const top = rect.bottom + height + 8 <= window.innerHeight
        ? rect.bottom + 3 : Math.max(8, rect.top - height - 3);
      menu.style.top = `${top}px`;
    };
    placeMenu();
    details._paymentPlaceMenu = placeMenu;
  }, true);

  document.addEventListener('click', event => {
    body.querySelectorAll('.payment-multi-details[open]').forEach(details => {
      const summary = details.querySelector('summary');
      const menu = details._paymentMenu;
      if (!summary?.contains(event.target) && !menu?.contains(event.target)) details.open = false;
    });
  });
  document.addEventListener('change', event => {
    if (!event.target.matches('.payment-multi-options input[type="checkbox"]')) return;
    const details = event.target.closest('.payment-multi-options')?._paymentOwner;
    if (!details) return;
    updateMultiChoice(details);
    refreshDependentOptions(details.closest('[data-payment-row]'), details.closest('[data-payment-multi]')
      ?.querySelector('[data-payment-multi-value]')?.name);
  });
  window.addEventListener('resize', () => {
    body.querySelectorAll('.payment-multi-details[open]').forEach(details => details._paymentPlaceMenu?.());
  });
  document.addEventListener('scroll', () => {
    body.querySelectorAll('.payment-multi-details[open]').forEach(details => details._paymentPlaceMenu?.());
  }, true);

  body.querySelectorAll('tr[data-payment-row]').forEach(row => refreshDependentOptions(row));

  printButton?.addEventListener('click', () => window.print());
})();
