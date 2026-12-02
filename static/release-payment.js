(() => {
  const root = document.querySelector('.release-payment');
  if (!root) return;
  const form = root.querySelector('#release-payment-form');
  const sheets = root.querySelector('#release-payment-sheets');
  const template = document.querySelector('#release-payment-template');
  const yearFilter = root.querySelector('#release-payment-year-filter');
  const groupFilter = root.querySelector('#release-payment-group-filter');
  const customerFilter = root.querySelector('#release-payment-customer-filter');
  let entryMode = root.dataset.entryMode === 'true';
  const selectedGroups = new Set();
  const selectedCustomers = new Set();
  let currentUnit = document.documentElement.dataset.moneyUnit || 'billion';
  const moneyInputs = card => [...card.querySelectorAll('[data-opening-balance], [name^="release_"], [name^="payment_"]')];
  const parse = raw => {
    let value = String(raw || '').trim().replace(/\s/g, '');
    if (!value || value === '—' || value === '-') return 0;
    const negative = value.startsWith('-') || /^\(.*\)$/.test(value);
    value = value.replace(/[()−-]/g, '').replace(/\./g, '').replace(',', '.').replace(/[^\d.]/g, '');
    const number = Number(value);
    return Number.isFinite(number) ? (negative ? -number : number) : 0;
  };
  const format = value => value === 0 ? '—' : new Intl.NumberFormat('id-ID', {
    maximumFractionDigits: 9, minimumFractionDigits: 0
  }).format(value);
  const formatPercent = value => new Intl.NumberFormat('id-ID', { maximumFractionDigits: 2, minimumFractionDigits: 0 }).format(value);
  const cards = () => [...sheets.querySelectorAll('[data-release-payment-card]')];

  function syncPreviousBalances() {
    const ordered = cards().sort((a, b) => Number(a.dataset.year) - Number(b.dataset.year));
    ordered.forEach(card => {
      const year = Number(card.querySelector('[name^="year_"]')?.value);
      const group = (card.querySelector('[name^="group_"]')?.value || '').trim().toLocaleLowerCase('id-ID');
      const customer = (card.querySelector('[name^="customer_"]')?.value || '').trim().toLocaleLowerCase('id-ID');
      const input = card.querySelector('[data-opening-balance]');
      if (!input || !Number.isFinite(year)) return;
      const label = input.closest('label');
      if (label) label.firstChild.textContent = `Saldo ${year - 1}`;
      if (input.dataset.openingManual === 'true' || !group || !customer) return;
      const previous = ordered.find(candidate => Number(candidate.querySelector('[name^="year_"]')?.value) === year - 1 &&
        (candidate.querySelector('[name^="group_"]')?.value || '').trim().toLocaleLowerCase('id-ID') === group &&
        (candidate.querySelector('[name^="customer_"]')?.value || '').trim().toLocaleLowerCase('id-ID') === customer);
      if (!previous) {
        if (input.dataset.openingAuto === 'true') {
          input.value = '';
          input.dataset.openingAuto = 'false';
          updateCard(card);
        }
        return;
      }
      const previousYear = Number(previous.querySelector('[name^="year_"]')?.value);
      const previousOpening = parse(previous.querySelector('[data-opening-balance]')?.value);
      const totalRelease = [...previous.querySelectorAll('[name^="release_"]')].reduce((sum, item) => sum + parse(item.value), 0);
      const totalPayment = [...previous.querySelectorAll('[name^="payment_"]')].reduce((sum, item) => sum + parse(item.value), 0);
      const balance = previousOpening + totalRelease - totalPayment;
      if (parse(input.value) !== balance || !input.value.trim()) {
        input.value = balance ? format(balance) : '';
        input.dataset.openingAuto = 'true';
        updateCard(card);
      }
    });
  }

  function optionsForYears() {
    const selected = yearFilter.value;
    const years = [...new Set(cards().map(card => card.dataset.year))].sort((a, b) => Number(b) - Number(a));
    yearFilter.replaceChildren(new Option('Semua tahun', 'all'));
    years.forEach(year => yearFilter.add(new Option(year, year)));
    yearFilter.value = years.includes(selected) ? selected : years[0] || 'all';
  }

  function refreshMultiFilter(filter, field, selected, title) {
    const options = filter.querySelector('[data-filter-options]');
    const values = new Map();
    cards().forEach(card => {
      const original = card.querySelector(`[name^="${field}_"]`)?.value.trim();
      const key = (original || '').toLocaleLowerCase('id-ID');
      if (key) values.set(key, original);
    });
    options.replaceChildren();
    [...values.entries()].sort((a, b) => a[1].localeCompare(b[1], 'id-ID')).forEach(([key, label], index) => {
      const item = document.createElement('label');
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.value = key;
      checkbox.checked = selected.has(key);
      checkbox.id = `${filter.id}-option-${index}`;
      checkbox.addEventListener('change', () => {
        checkbox.checked ? selected.add(key) : selected.delete(key);
        updateFilterCount(filter, selected, title);
        applyFilter();
      });
      const text = document.createElement('span');
      text.textContent = label;
      item.append(checkbox, text);
      options.append(item);
    });
    for (const key of [...selected]) if (!values.has(key)) selected.delete(key);
    updateFilterCount(filter, selected, title);
  }

  function updateFilterCount(filter, selected, title) {
    const label = filter.querySelector('[data-filter-count]');
    label.textContent = selected.size ? `${selected.size} dipilih` : `Semua ${title}`;
  }

  function applyFilter() {
    const choosingSaved = selectedGroups.size > 0 || selectedCustomers.size > 0;
    cards().forEach(card => {
      const matchesYear = yearFilter.value === 'all' || card.dataset.year === yearFilter.value;
      const matchesGroup = !selectedGroups.size || selectedGroups.has(card.dataset.group || '');
      const matchesCustomer = !selectedCustomers.size || selectedCustomers.has(card.dataset.customer || '');
      const isBlankEntry = card.dataset.unsaved === 'true';
      const showEntry = !choosingSaved && isBlankEntry;
      const showSaved = choosingSaved && !isBlankEntry && matchesYear && matchesGroup && matchesCustomer;
      card.hidden = entryMode ? !(showEntry || showSaved) : !(matchesYear && matchesGroup && matchesCustomer);
      card.querySelectorAll('[name^="group_"], [name^="customer_"]').forEach(input => {
        if (input.dataset.originalRequired === undefined) input.dataset.originalRequired = String(input.required);
        input.required = input.dataset.originalRequired === 'true' && !card.hidden;
      });
    });
  }

  function updateCard(card) {
    const year = card.querySelector('[name^="year_"]')?.value || '';
    const group = card.querySelector('[name^="group_"]')?.value || '';
    const customer = card.querySelector('[name^="customer_"]')?.value || '';
    card.dataset.year = year;
    card.dataset.group = group.toLocaleLowerCase('id-ID');
    card.dataset.customer = customer.toLocaleLowerCase('id-ID');
    const title = card.querySelector('.release-payment-card-heading > span');
    if (title) title.textContent = `Release Vs Payment · ${year}`;
    const opening = parse(card.querySelector('[data-opening-balance]')?.value);
    let totalRelease = 0;
    let totalPayment = 0;
    card.querySelectorAll('tbody tr:not(.release-payment-total)').forEach(row => {
      const release = parse(row.querySelector('[name^="release_"]')?.value);
      const payment = parse(row.querySelector('[name^="payment_"]')?.value);
      totalRelease += release;
      totalPayment += payment;
      const percent = row.querySelector('[data-percent-input]');
      if (percent && (percent.dataset.percentAuto === 'true' || !percent.value.trim())) {
        percent.value = release ? formatPercent((payment - release) / release * 100) : '0';
        percent.dataset.percentAuto = 'true';
      } else if (percent) percent.dataset.percentAuto = 'false';
    });
    const totalPercent = card.querySelector('[data-total-percent-input]');
    if (totalPercent && (totalPercent.dataset.percentAuto === 'true' || !totalPercent.value.trim())) {
      totalPercent.value = totalRelease ? formatPercent((totalPayment - totalRelease) / totalRelease * 100) : '0';
      totalPercent.dataset.percentAuto = 'true';
    } else if (totalPercent) totalPercent.dataset.percentAuto = 'false';
    const releaseCell = card.querySelector('[data-total-release]');
    const paymentCell = card.querySelector('[data-total-payment]');
    if (releaseCell) releaseCell.textContent = format(totalRelease);
    if (paymentCell) paymentCell.textContent = format(totalPayment);
    const closing = card.querySelector('[data-closing-balance]');
    if (closing) closing.textContent = format(opening + totalRelease - totalPayment);
    card.querySelectorAll('.release-payment-input-wrap small').forEach(label => {
      label.textContent = label.closest('label')?.textContent.trim().startsWith('Saldo')
        ? (currentUnit === 'raw' ? 'IDR' : 'IDR Miliar') : '%';
    });
    const closingUnit = card.querySelector('.release-payment-closing small');
    if (closingUnit) closingUnit.textContent = currentUnit === 'raw' ? 'IDR' : 'IDR Miliar';
    const rowMonthLabels = [...card.querySelectorAll('tbody tr:not(.release-payment-total) th')];
    const shortYear = year.length === 4 ? year.slice(-2) : '';
    rowMonthLabels.forEach(label => {
      const month = label.textContent.trim().split('-')[0];
      label.textContent = `${month}-${shortYear}`;
    });
    optionsForYears();
    refreshMultiFilter(groupFilter, 'group', selectedGroups, 'Group');
    refreshMultiFilter(customerFilter, 'customer', selectedCustomers, 'Customer');
    applyFilter();
  }

  function bindCard(card) {
    card.querySelectorAll('[data-percent-input], [data-total-percent-input]').forEach(input => {
      input.dataset.percentAuto = input.value.trim() ? 'false' : 'true';
      input.addEventListener('input', () => {
        if (!input.value.trim()) input.dataset.percentAuto = 'true';
        else input.dataset.percentAuto = 'false';
      });
    });
    card.querySelectorAll('input').forEach(input => {
      if (input.matches('[data-opening-balance], [name^="release_"], [name^="payment_"]') && input.value.trim()) {
        input.value = format(parse(input.value));
      }
      input.addEventListener('input', () => {
        if (input.matches('[data-opening-balance]')) input.dataset.openingManual = 'true';
        if (input.matches('[name^="year_"], [name^="group_"], [name^="customer_"]')) {
          card.querySelector('[data-opening-balance]').dataset.openingManual = 'false';
        }
        updateCard(card);
        if (input.matches('[name^="year_"], [name^="group_"], [name^="customer_"], [name^="release_"], [name^="payment_"]')) syncPreviousBalances();
      });
      if (input.matches('[data-opening-balance], [name^="release_"], [name^="payment_"]')) {
        input.addEventListener('blur', () => {
          if (input.value.trim()) input.value = format(parse(input.value));
          updateCard(card);
        });
      }
    });
    card.querySelector('.release-payment-delete')?.addEventListener('click', () => {
      const id = card.querySelector('[name^="row_id_"]')?.value;
      if (id) {
        const deletions = root.querySelector('#release-payment-deletions');
        const version = card.querySelector('[name^="version_"]')?.value || '';
        deletions.insertAdjacentHTML('beforeend', `<input type="hidden" name="delete_id" value="${Number(id)}"><input type="hidden" name="delete_version" value="${Number(version)}">`);
      }
      card.remove();
      if (!cards().length) addCard(Number(yearFilter.value) || new Date().getFullYear());
      optionsForYears();
      applyFilter();
    });
  }

  function addCard(year) {
    const index = Math.max(-1, ...cards().map(card => Number(card.dataset.index) || 0)) + 1;
    const markup = template.innerHTML
      .replaceAll('__INDEX__', String(index))
      .replaceAll('__YEAR__', String(year))
      .replaceAll('__PREVIOUS_YEAR__', String(year - 1))
      .replaceAll('__YEAR_SHORT__', String(year % 100).padStart(2, '0'));
    const wrapper = document.createElement('div');
    wrapper.innerHTML = markup.trim();
    const card = wrapper.firstElementChild;
    if (entryMode) card.dataset.unsaved = 'true';
    sheets.append(card);
    bindCard(card);
    yearFilter.value = String(year);
    optionsForYears();
    yearFilter.value = String(year);
    updateCard(card);
    card.scrollIntoView({behavior: 'smooth', block: 'center'});
    return card;
  }

  function changeUnit(unit) {
    const nextUnit = unit === 'raw' ? 'raw' : 'billion';
    if (nextUnit === currentUnit) return;
    const factor = nextUnit === 'raw' ? 1_000_000_000 : 1 / 1_000_000_000;
    cards().forEach(card => moneyInputs(card).forEach(input => {
      if (input.value.trim()) input.value = format(parse(input.value) * factor);
    }));
    currentUnit = nextUnit;
    const unitLabel = root.querySelector('.release-payment-unit strong');
    if (unitLabel) unitLabel.textContent = currentUnit === 'raw' ? 'IDR' : 'IDR Miliar';
    cards().forEach(updateCard);
  }

  cards().forEach(bindCard);
  cards().forEach(updateCard);
  syncPreviousBalances();
  if (entryMode) {
    cards().forEach(card => { card.hidden = true; });
    addCard(Number(yearFilter.value) || new Date().getFullYear());
  }
  window.addEventListener('money-unit-change', event => changeUnit(event.detail?.unit));
  form.addEventListener('submit', () => {
    cards().forEach(card => card.querySelectorAll('[data-percent-auto="true"]').forEach(input => { input.value = ''; }));
    if (currentUnit !== 'raw') return;
    cards().forEach(card => moneyInputs(card).forEach(input => {
      if (input.value.trim()) input.value = format(parse(input.value) / 1_000_000_000);
    }));
  });
  yearFilter.addEventListener('change', applyFilter);
  [groupFilter, customerFilter].forEach(filter => {
    filter.querySelector('[data-clear-filter]').addEventListener('click', () => {
      const selected = filter === groupFilter ? selectedGroups : selectedCustomers;
      selected.clear();
      refreshMultiFilter(filter, filter === groupFilter ? 'group' : 'customer', selected,
        filter === groupFilter ? 'Group' : 'Customer');
      applyFilter();
    });
  });
  root.querySelector('#release-payment-add')?.addEventListener('click', () => {
    entryMode = true;
    selectedGroups.clear();
    selectedCustomers.clear();
    refreshMultiFilter(groupFilter, 'group', selectedGroups, 'Group');
    refreshMultiFilter(customerFilter, 'customer', selectedCustomers, 'Customer');
    const existingEntry = cards().find(card => card.dataset.unsaved === 'true');
    if (existingEntry) {
      applyFilter();
      existingEntry.hidden = false;
      existingEntry.scrollIntoView({behavior: 'smooth', block: 'center'});
      existingEntry.querySelector('[name^="group_"]')?.focus();
      return;
    }
    const year = Number(yearFilter.value) || new Date().getFullYear();
    const card = addCard(year);
    if (card) {
      card.hidden = false;
      card.querySelector('[name^="group_"]')?.focus({preventScroll: true});
      card.scrollIntoView({behavior: 'smooth', block: 'center'});
    }
  });
  root.querySelector('#release-payment-print')?.addEventListener('click', () => window.print());
})();
