(() => {
  const form = document.getElementById('manual-receipts-form');
  const sheets = document.getElementById('manual-receipts-sheets');
  const template = document.getElementById('manual-receipts-template');
  const addButton = document.getElementById('manual-receipts-add');
  const printButton = document.getElementById('manual-receipts-print');
  const deletions = document.getElementById('manual-receipts-deletions');
  const yearSelect = document.getElementById('manual-receipts-year-select');
  if (!form || !sheets || !template) return;

  const formatter = new Intl.NumberFormat('id-ID', {maximumFractionDigits: 10});

  function numberValue(raw) {
    let value = String(raw || '').trim().replace(/^(?:Rp\.?|IDR)\s*/i, '').replace(/\s/g, '');
    if (!value) return 0;
    let negative = false;
    if (value.startsWith('(') && value.endsWith(')')) {
      negative = true;
      value = value.slice(1, -1);
    }
    if (value.endsWith('-')) {
      negative = !negative;
      value = value.slice(0, -1);
    }
    if (value.includes(',')) value = value.replace(/\./g, '').replace(',', '.');
    else if (/^-?\d{1,3}(\.\d{3})+$/.test(value)) value = value.replace(/\./g, '');
    const parsed = Number(value.replace(/[^\d.-]/g, ''));
    return Number.isFinite(parsed) ? (negative ? -parsed : parsed) : 0;
  }

  function recalculate(card) {
    const monthlyTotals = Array(12).fill(0);
    let overall = 0;
    let forecastTotal = 0;
    card.querySelectorAll('[data-receipts-row]').forEach((row) => {
      let rowTotal = 0;
      row.querySelectorAll('[data-receipts-amount]').forEach((input, index) => {
        const value = numberValue(input.value);
        rowTotal += value;
        monthlyTotals[index] += value;
      });
      overall += rowTotal;
      row.querySelector('[data-receipts-total]').textContent = formatter.format(rowTotal);
      forecastTotal += numberValue(row.querySelector('[data-receipts-pronose]')?.value);
    });
    card.querySelectorAll('[data-receipts-month-total]').forEach((output, index) => {
      output.textContent = formatter.format(monthlyTotals[index]);
    });
    card.querySelector('[data-receipts-overall-total]').textContent = formatter.format(overall);
    card.querySelector('[data-receipts-pronose-total]').textContent = formatter.format(forecastTotal);
  }

  function formatInput(input) {
    if (/\d/.test(input.value) && /^[\d.,+()\-\s]+$/.test(input.value.trim())) {
      input.value = formatter.format(numberValue(input.value));
    }
  }

  function refreshYears(selectedYear) {
    if (!yearSelect) return;
    const cards = [...sheets.querySelectorAll('[data-receipts-card]')];
    const years = [...new Set(cards.map((card) => card.querySelector('[name="year"]').value).filter(Boolean))]
      .sort((left, right) => Number(right) - Number(left));
    yearSelect.replaceChildren(...years.map((year) => {
      const option = document.createElement('option');
      option.value = year;
      option.textContent = year;
      return option;
    }));
    if (years.includes(String(selectedYear))) yearSelect.value = String(selectedYear);
    else if (years.length) yearSelect.value = years[0];
    showSelectedYear();
  }

  function showSelectedYear() {
    const selectedYear = yearSelect?.value;
    sheets.querySelectorAll('[data-receipts-card]').forEach((card) => {
      card.hidden = Boolean(selectedYear) && card.querySelector('[name="year"]').value !== selectedYear;
    });
  }

  function reindex() {
    sheets.querySelectorAll('[data-receipts-card]').forEach((card, index) => {
      card.dataset.index = String(index);
      card.querySelector('[name="report_index"]').value = String(index);
      card.querySelectorAll('[name]').forEach((input) => {
        input.name = input.name.replace(/___INDEX__|_\d+$/, (match) => match === '___INDEX__' ? `_${index}` : `_${index}`);
      });
      card.querySelectorAll('[data-receipts-row]').forEach((row, rowIndex) => {
        const name = row.querySelector('[name^="row_name_"]');
        const pronose = row.querySelector('[name^="row_pronose_"]');
        if (name) name.name = `row_name_${index}`;
        if (pronose) pronose.name = `row_pronose_${index}`;
        row.querySelectorAll('[data-receipts-amount]').forEach((input, monthIndex) => {
          input.name = `month_${rowIndex}_${index}`;
        });
      });
    });
  }

  sheets.querySelectorAll('[data-receipts-card]').forEach((card) => {
    card.querySelectorAll('[data-receipts-amount], [data-receipts-pronose]').forEach(formatInput);
    const yearInput = card.querySelector('[name="year"]');
    yearInput.dataset.lastYear = yearInput.value;
    recalculate(card);
  });
  refreshYears(yearSelect?.value);
  yearSelect?.addEventListener('change', showSelectedYear);
  sheets.addEventListener('input', (event) => {
    const card = event.target.closest('[data-receipts-card]');
    if (card && (event.target.matches('[data-receipts-amount], [data-receipts-pronose]'))) recalculate(card);
  });
  sheets.addEventListener('blur', (event) => {
    if (!event.target.matches('[data-receipts-amount], [data-receipts-pronose]')) return;
    formatInput(event.target);
    recalculate(event.target.closest('[data-receipts-card]'));
  }, true);
  sheets.addEventListener('change', (event) => {
    const yearInput = event.target.closest('[name="year"]');
    if (!yearInput) return;
    const card = yearInput.closest('[data-receipts-card]');
    const duplicate = [...sheets.querySelectorAll('[data-receipts-card] [name="year"]')]
      .some((other) => other !== yearInput && other.value === yearInput.value);
    if (duplicate) {
      window.alert(`Data tahun ${yearInput.value} sudah ada. Pilih tahun tersebut dari menu Tampilkan data tahun.`);
      yearInput.value = yearInput.dataset.lastYear || '';
      yearInput.focus();
      return;
    }
    yearInput.dataset.lastYear = yearInput.value;
    refreshYears(yearInput.value);
    card.hidden = false;
  });
  addButton?.addEventListener('click', () => {
    const index = sheets.querySelectorAll('[data-receipts-card]').length;
    sheets.insertAdjacentHTML('beforeend', template.innerHTML.replaceAll('__INDEX__', String(index)));
    const card = sheets.lastElementChild;
    const yearInput = card.querySelector('[name="year"]');
    const years = [...sheets.querySelectorAll('[name="year"]')].map((input) => Number(input.value)).filter(Number.isFinite);
    yearInput.value = String(Math.max(new Date().getFullYear(), ...years) + (years.length ? 1 : 0));
    yearInput.dataset.lastYear = yearInput.value;
    reindex();
    recalculate(card);
    refreshYears(yearInput.value);
    document.getElementById('manual-receipts-empty')?.remove();
    yearInput.focus();
  });
  sheets.addEventListener('click', (event) => {
    const button = event.target.closest('.manual-receipts-delete');
    if (!button) return;
    const card = button.closest('[data-receipts-card]');
    const id = card.querySelector('[name="row_id"]').value;
    if (id) {
      const idInput = document.createElement('input');
      idInput.type = 'hidden';
      idInput.name = 'delete_id';
      idInput.value = id;
      const versionInput = document.createElement('input');
      versionInput.type = 'hidden';
      versionInput.name = 'delete_version';
      versionInput.value = card.querySelector('[name="version"]').value;
      deletions.append(idInput, versionInput);
    }
    card.remove();
    reindex();
    refreshYears(yearSelect?.value);
  });
  printButton?.addEventListener('click', () => window.print());
})();
