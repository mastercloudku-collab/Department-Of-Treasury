(() => {
  const form = document.getElementById('manual-ds-form');
  const sheets = document.getElementById('manual-ds-sheets');
  const template = document.getElementById('manual-ds-template');
  const addButton = document.getElementById('manual-ds-add');
  const printButton = document.getElementById('manual-ds-print');
  const deletions = document.getElementById('manual-ds-deletions');
  const panel = document.querySelector('.manual-ds-panel');
  const yearPicker = document.getElementById('manual-ds-year-select');
  if (!form || !sheets) return;

  const factor = 1000000000;
  const currentUnit = 'billion';
  let submittedInBaseUnit = false;
  const formatMoney = value => new Intl.NumberFormat('id-ID', {
    minimumFractionDigits: currentUnit === 'billion' ? 2 : 0,
    maximumFractionDigits: 2,
  }).format(value);
  const parseMoney = rawValue => {
    let raw = String(rawValue || '').trim().replace(/^(?:Rp\.?|IDR)\s*/i, '').replace(/\s/g, '');
    if (!raw) return null;
    let negative = false;
    if (raw.startsWith('(') && raw.endsWith(')')) {
      negative = true;
      raw = raw.slice(1, -1);
    }
    if (raw.endsWith('-')) {
      negative = !negative;
      raw = raw.slice(0, -1);
    }
    if (raw.includes(',') && raw.includes('.')) {
      raw = raw.lastIndexOf(',') > raw.lastIndexOf('.')
        ? raw.replace(/\./g, '').replace(',', '.')
        : raw.replace(/,/g, '');
    } else if (raw.includes(',')) {
      raw = raw.replace(',', '.');
    } else if (/\.\d{3,}$/.test(raw)) {
      raw = raw.replace(/\./g, '');
    }
    raw = raw.replace(/[^\d.+-]/g, '');
    if (!raw || /^[+-]$/.test(raw)) return null;
    const value = Number(raw);
    return Number.isFinite(value) ? (negative ? -value : value) : null;
  };
  const isAmountInput = input => /^(beginning_balance|payment_clearing|balance_after|new_invoice|ending_balance)_\d+$/.test(input.name);
  const rememberBaseAmount = input => {
    const amount = parseMoney(input.value);
    input.dataset.baseAmount = amount === null
      ? ''
      : String(Number((amount * factor).toFixed(2)));
  };
  const baseAmount = input => {
    if (input.dataset.baseAmount === '') return null;
    if (input.dataset.baseAmount !== undefined) return Number(input.dataset.baseAmount);
    const amount = parseMoney(input.value);
    return amount === null ? null : amount * factor;
  };
  const showBaseAmount = (input, amount) => {
    input.dataset.baseAmount = amount === null ? '' : String(Number(amount.toFixed(2)));
    input.value = amount === null ? '' : formatMoney(amount / factor);
  };

  const syncYearPicker = preferredYear => {
    if (!yearPicker) return;
    const cards = [...sheets.querySelectorAll('[data-report-card]')];
    const years = [...new Set(cards.map(card => card.querySelector('input[name="year"]')?.value.trim()).filter(Boolean))]
      .sort((a, b) => Number(b) - Number(a));
    const selected = preferredYear ?? yearPicker.value;
    yearPicker.replaceChildren();
    if (!years.length) years.push(String(new Date().getFullYear()));
    years.forEach(year => {
      const option = document.createElement('option');
      option.value = year;
      option.textContent = year;
      yearPicker.append(option);
    });
    yearPicker.value = years.includes(selected) ? selected : years[0];
    cards.forEach(card => {
      card.hidden = card.querySelector('input[name="year"]')?.value.trim() !== yearPicker.value;
    });
  };

  if (panel) panel.dataset.unit = currentUnit;

  sheets.querySelectorAll('input:not([readonly])').forEach(input => {
    if (!isAmountInput(input)) return;
    const amount = parseMoney(input.value);
    input.dataset.baseAmount = amount === null ? '' : String(amount);
    if (amount !== null) input.value = formatMoney(amount / factor);
  });

  const updateFormulas = card => {
    if (!card) return;
    const index = card.dataset.index;
    const read = (field, month) => card.querySelectorAll(`input[name="${field}_${index}"]`)[month];
    for (let month = 0; month < 12; month += 1) {
      const beginningInput = read('beginning_balance', month);
      const paymentInput = read('payment_clearing', month);
      const afterInput = read('balance_after', month);
      const invoiceInput = read('new_invoice', month);
      const endingInput = read('ending_balance', month);
      const manualModes = card.querySelectorAll(`input[name="beginning_balance_manual_${index}"]`);
      const modeInput = manualModes[month];
      const endingModes = card.querySelectorAll(`input[name="ending_balance_manual_${index}"]`);
      const endingModeInput = endingModes[month];
      const afterModes = card.querySelectorAll(`input[name="balance_after_manual_${index}"]`);
      const afterModeInput = afterModes[month];
      if (!beginningInput || !paymentInput || !afterInput || !invoiceInput || !endingInput) continue;
      endingInput.dataset.manualMode = endingModeInput?.value === '1' ? 'true' : 'false';
      afterInput.dataset.manualMode = afterModeInput?.value === '1' ? 'true' : 'false';
      if (month > 0 && modeInput?.value !== '1') {
        const previousEnding = baseAmount(read('ending_balance', month - 1));
        showBaseAmount(beginningInput, previousEnding);
        beginningInput.dataset.autoFilled = 'true';
      } else {
        delete beginningInput.dataset.autoFilled;
      }
      const beginning = baseAmount(beginningInput);
      const payment = baseAmount(paymentInput);
      const balanceAfter = beginning === null && payment === null ? null : (beginning || 0) - (payment || 0);
      if (afterModeInput?.value !== '1') showBaseAmount(afterInput, balanceAfter);
      const endingBase = baseAmount(afterInput);
      const invoice = baseAmount(invoiceInput);
      const ending = endingBase === null && invoice === null ? null : (endingBase || 0) + (invoice || 0);
      if (endingModeInput?.value !== '1') showBaseAmount(endingInput, ending);
    }
  };
  const updateAllFormulas = () => sheets.querySelectorAll('[data-report-card]').forEach(updateFormulas);
  updateAllFormulas();
  syncYearPicker();
  yearPicker?.addEventListener('change', () => syncYearPicker(yearPicker.value));
  sheets.addEventListener('input', event => {
    submittedInBaseUnit = false;
    if (isAmountInput(event.target) && !event.target.matches('[readonly]')) rememberBaseAmount(event.target);
    if (event.target.matches('.manual-balance-start')) {
      const input = event.target;
      if (input.value !== input.dataset.focusValue) {
        const card = input.closest('[data-report-card]');
        const index = card?.dataset.index;
        const month = [...card.querySelectorAll(`input[name="beginning_balance_${index}"]`)].indexOf(input);
        const mode = card.querySelectorAll(`input[name="beginning_balance_manual_${index}"]`)[month];
        if (mode) mode.value = '1';
      }
    }
    if (event.target.matches('.manual-ending-balance')) {
      const input = event.target;
      if (input.value !== input.dataset.focusValue) {
        const card = input.closest('[data-report-card]');
        const index = card?.dataset.index;
        const month = [...card.querySelectorAll(`input[name="ending_balance_${index}"]`)].indexOf(input);
        const mode = card.querySelectorAll(`input[name="ending_balance_manual_${index}"]`)[month];
        if (mode) mode.value = '1';
      }
    }
    if (event.target.matches('.manual-balance-after')) {
      const input = event.target;
      if (input.value !== input.dataset.focusValue) {
        const card = input.closest('[data-report-card]');
        const index = card?.dataset.index;
        const month = [...card.querySelectorAll(`input[name="balance_after_${index}"]`)].indexOf(input);
        const mode = card.querySelectorAll(`input[name="balance_after_manual_${index}"]`)[month];
        if (mode) mode.value = '1';
      }
    }
    if (event.target.matches('input:not([readonly])')) updateFormulas(event.target.closest('[data-report-card]'));
  });
  sheets.addEventListener('focusin', event => {
    const input = event.target.closest('.manual-balance-start, .manual-balance-after, .manual-ending-balance');
    if (!input) return;
    input.dataset.focusValue = input.value;
  });
  sheets.addEventListener('focusout', event => {
    const input = event.target.closest('input:not([readonly])');
    if (!input) return;
    const card = input.closest('[data-report-card]');
    if (input.matches('.manual-balance-start')) {
      const index = card?.dataset.index;
      const month = [...card.querySelectorAll(`input[name="beginning_balance_${index}"]`)].indexOf(input);
      const mode = card.querySelectorAll(`input[name="beginning_balance_manual_${index}"]`)[month];
      if (!input.value.trim() && mode) mode.value = '0';
      delete input.dataset.focusValue;
    }
    if (input.matches('.manual-ending-balance')) {
      const index = card?.dataset.index;
      const month = [...card.querySelectorAll(`input[name="ending_balance_${index}"]`)].indexOf(input);
      const mode = card.querySelectorAll(`input[name="ending_balance_manual_${index}"]`)[month];
      if (!input.value.trim() && mode) mode.value = '0';
      delete input.dataset.focusValue;
    }
    if (input.matches('.manual-balance-after')) {
      const index = card?.dataset.index;
      const month = [...card.querySelectorAll(`input[name="balance_after_${index}"]`)].indexOf(input);
      const mode = card.querySelectorAll(`input[name="balance_after_manual_${index}"]`)[month];
      if (!input.value.trim() && mode) mode.value = '0';
      delete input.dataset.focusValue;
    }
    if (/^(beginning_balance|payment_clearing|balance_after|new_invoice|ending_balance)_\d+$/.test(input.name)) {
      const amount = parseMoney(input.value);
      input.value = amount === null ? '' : formatMoney(amount);
      rememberBaseAmount(input);
    }
    updateFormulas(card);
  });

  sheets.addEventListener('change', event => {
    if (event.target.matches('input[name="year"]')) syncYearPicker(event.target.value.trim());
  });

  let nextIndex = Math.max(-1, ...[...sheets.querySelectorAll('[data-index]')]
    .map(card => Number(card.dataset.index) || 0)) + 1;

  addButton?.addEventListener('click', () => {
    if (!template) return;
    const content = template.innerHTML.replaceAll('__INDEX__', String(nextIndex));
    nextIndex += 1;
    sheets.insertAdjacentHTML('beforeend', content);
    const card = sheets.lastElementChild;
    const yearInput = card?.querySelector('input[name="year"]');
    if (yearInput) {
      const usedYears = new Set([...sheets.querySelectorAll('input[name="year"]')]
        .filter(input => input !== yearInput).map(input => input.value));
      let year = new Date().getFullYear();
      while (usedYears.has(String(year))) year += 1;
      yearInput.value = year;
      syncYearPicker(String(year));
      yearInput.focus();
    }
    if (card) updateFormulas(card);
    document.getElementById('manual-ds-empty')?.remove();
  });

  sheets.addEventListener('click', event => {
    const button = event.target.closest('.manual-ds-delete');
    if (!button) return;
    const card = button.closest('[data-report-card]');
    if (!card) return;
    const id = card.querySelector('input[name="row_id"]')?.value;
    const version = card.querySelector('input[name="version"]')?.value;
    if (id && deletions) {
      for (const [name, value] of [['delete_id', id], ['delete_version', version || '']]) {
        const input = document.createElement('input');
        input.type = 'hidden';
        input.name = name;
        input.value = value;
        deletions.append(input);
      }
    }
    card.remove();
    syncYearPicker();
  });

  form.addEventListener('submit', event => {
    const seen = new Set();
    for (const yearInput of form.querySelectorAll('input[name="year"]')) {
      const year = yearInput.value.trim();
      if (seen.has(year)) {
        event.preventDefault();
        yearInput.focus();
        window.alert(`Tahun ${year} dimasukkan lebih dari sekali.`);
        return;
      }
      seen.add(year);
    }
    if (!submittedInBaseUnit) {
      sheets.querySelectorAll('input:not([name="year"]):not([name="row_id"]):not([name="version"]):not([name="report_index"]):not([name^="beginning_balance_manual_"])').forEach(input => {
        if (!isAmountInput(input)) return;
        const amount = baseAmount(input);
        input.value = amount === null ? '' : String(Number(amount.toFixed(2)));
      });
      submittedInBaseUnit = true;
    }
  });

  printButton?.addEventListener('click', () => window.print());
})();
