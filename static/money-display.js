(() => {
  const preferenceKey = 'sig-money-unit';
  const buttons = [...document.querySelectorAll('[data-global-money-unit]')];
  const localTables = () => [...document.querySelectorAll('.aging-table, .aging-movement-table')];
  const records = new Map();
  const moneyTerms = /saldo|amount|nominal|nilai|payment|pembayaran|invoice|tagihan|balance|receivable|piutang|realisasi|penerimaan|clearing|kliring|outstanding|current|0\s*[-–]\s*45|46\s*[-–]\s*135|136\s*[-–]\s*365|>\s*365|total/i;
  const nonMoneyTerms = /persen|percentage|share|kontribusi|rasio|margin|jumlah baris|quantity|qty/i;

  function parseAmount(text) {
    let value = String(text || '').trim().replace(/^(?:Rp\.?|IDR)\s*/i, '').replace(/\s*(?:IDR|Rp\.?)$/i, '').trim();
    if (!value || /^[-–—]+$/.test(value)) return null;
    const negative = /^\(.*\)$/.test(value) || value.startsWith('-') || value.startsWith('−');
    value = value.replace(/[()−-]/g, '').replace(/\./g, '').replace(',', '.').replace(/[^\d.]/g, '');
    if (!value || !/^\d+(?:\.\d+)?$/.test(value)) return null;
    const number = Number(value);
    return Number.isFinite(number) ? (negative ? -number : number) : null;
  }

  function formatAmount(value) {
    const negative = value < 0;
    const text = new Intl.NumberFormat('id-ID', {maximumFractionDigits: 2, minimumFractionDigits: 0})
      .format(Math.abs(value));
    return negative ? `-${text}` : text;
  }

  function inEditableOrDocument(node) {
    if (node.closest('.billing-document-workspace[data-kind="e_invoice_2"]')) return true;
    return Boolean(node.closest('input, textarea, select, [contenteditable="true"], .billing-document, .billing-document-preview, .billing-ndo-source, #billing-document-source, .invoice-preview, .document-preview, [data-document-preview]'));
  }

  function headerMatrix(table) {
    const rows = [...(table.tHead?.rows || [])];
    const matrix = [];
    rows.forEach((row, rowIndex) => {
      matrix[rowIndex] ||= [];
      let column = 0;
      [...row.cells].forEach(cell => {
        while (matrix[rowIndex][column]) column += 1;
        const text = cell.textContent.trim();
        for (let down = 0; down < cell.rowSpan; down += 1) {
          matrix[rowIndex + down] ||= [];
          for (let across = 0; across < cell.colSpan; across += 1) {
            matrix[rowIndex + down][column + across] = text;
          }
        }
        column += cell.colSpan;
      });
    });
    return matrix;
  }

  function tableColumnHeaders(cell) {
    const table = cell.closest('table');
    if (!table || !table.tHead || table.classList.contains('aging-table') || table.classList.contains('aging-movement-table')) return '';
    const matrix = headerMatrix(table);
    const index = cell.cellIndex;
    return [...new Set(matrix.map(row => row[index]).filter(Boolean))].join(' ').toLowerCase();
  }

  function surroundingText(element) {
    const scope = element.closest('article, .stat, .metric, .kpi, .panel, .card, figure') || element.parentElement;
    return (scope?.textContent || '').slice(0, 1200).toLowerCase();
  }

  function isMoneyTextNode(node) {
    if (node.nodeType !== Node.TEXT_NODE || !node.nodeValue.trim()) return false;
    const element = node.parentElement;
    if (!element || inEditableOrDocument(element) || element.closest('[hidden], script, style, .global-money-unit')) return false;
    if (element.closest('.release-payment')) return false;
    if (element.closest('.release-dashboard')) return false;
    if (element.closest('.aging-unit-number')) return false;
    if (element.closest('[data-dataset="ics_register"]')) return false;
    const text = node.nodeValue.trim();
    if (text.includes('%')) return false;
    if (parseAmount(text) === null) return false;
    const cell = element.closest('td');
    if (cell) {
      const header = tableColumnHeaders(cell);
      return Boolean(header && moneyTerms.test(header) && !nonMoneyTerms.test(header));
    }
    const valueElement = element.closest('strong, b, .stat-value, .metric-value, .kpi-value, .topten-bar-value, .outstanding-value, .receipt-value, .analysis-customer-amount, [data-ds-metric], [data-outstanding-metric], [data-closing-balance]');
    if (!valueElement) return false;
    if (valueElement.matches('.topten-bar-value, .outstanding-value, .receipt-value')) return true;
    const context = surroundingText(valueElement);
    return moneyTerms.test(context) && !nonMoneyTerms.test(context);
  }

  function originalUnit(node) {
    const element = node.parentElement;
    const table = element?.closest('table');
    const context = table
      ? `${table.caption?.textContent || ''} ${table.closest('section, .panel, article')?.textContent.slice(0, 500) || ''}`
      : surroundingText(element?.closest('strong, b, .stat-value, .metric-value, .kpi-value, .topten-bar-value, .outstanding-value, .receipt-value, .analysis-customer-amount, [data-ds-metric], [data-outstanding-metric], [data-closing-balance]') || element);
    return /miliar|billion/i.test(context) ? 'billion' : 'raw';
  }

  function scan() {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let node;
    while ((node = walker.nextNode())) {
      if (!records.has(node) && isMoneyTextNode(node)) {
        records.set(node, {original: node.nodeValue, value: parseAmount(node.nodeValue), unit: originalUnit(node)});
      }
    }
  }

  function setUnit(unit) {
    const safeUnit = unit === 'raw' ? 'raw' : 'billion';
    document.documentElement.dataset.moneyUnit = safeUnit;
    buttons.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.globalMoneyUnit === safeUnit)));
    localTables().forEach(table => { table.dataset.agingUnit = safeUnit; });
    for (const [node, record] of records) {
      if (!node.isConnected) { records.delete(node); continue; }
      const value = record.unit === safeUnit ? record.value
        : safeUnit === 'billion' ? record.value / 1_000_000_000
          : record.value * 1_000_000_000;
      node.nodeValue = record.original.replace(record.original.trim(), formatAmount(value));
    }
    const movementLabel = document.querySelector('[data-aging-unit-label]');
    if (movementLabel) movementLabel.textContent = safeUnit === 'billion'
      ? 'Nominal ditampilkan dalam miliar rupiah' : 'Nominal ditampilkan dalam rupiah penuh';
    window.dispatchEvent(new CustomEvent('money-unit-change', {detail: {unit: safeUnit}}));
  }

  buttons.forEach(button => button.addEventListener('click', () => {
    window.dispatchEvent(new CustomEvent('money-unit-preference', {detail: {unit: button.dataset.globalMoneyUnit}}));
  }));

  window.addEventListener('money-unit-preference', event => {
    const unit = event.detail?.unit === 'raw' ? 'raw' : 'billion';
    localStorage.setItem(preferenceKey, unit);
    scan();
    setUnit(unit);
  });

  scan();
  setUnit(localStorage.getItem(preferenceKey) || 'billion');
  new MutationObserver(mutations => {
    // Dashboard renders its own values when the unit changes. Ignore those
    // mutations so the dashboard and this observer cannot trigger each other.
    const outsideDashboard = mutations.some(mutation => {
      const target = mutation.target.nodeType === Node.ELEMENT_NODE
        ? mutation.target : mutation.target.parentElement;
      return !target?.closest('.release-dashboard');
    });
    if (!outsideDashboard) return;
    scan();
    setUnit(document.documentElement.dataset.moneyUnit || 'billion');
  })
    .observe(document.body, {childList: true, subtree: true});
})();
