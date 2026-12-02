(() => {
  'use strict';
  const root = document.getElementById('top-ten-ds');
  if (!root) return;
  const customerPicker = root.querySelector('.topten-customer-picker');
  if (customerPicker) {
    const summary = customerPicker.querySelector('summary');
    const checks = [...customerPicker.querySelectorAll('input[name="customer"]')];
    const updateCount = () => {
      summary.textContent = `Customer (${checks.filter(input => input.checked).length}/${checks.length})`;
    };
    customerPicker.querySelector('[data-topten-customer-all]')?.addEventListener('click', () => {
      checks.forEach(input => { input.checked = true; }); updateCount();
    });
    customerPicker.querySelector('[data-topten-customer-none]')?.addEventListener('click', () => {
      checks.forEach(input => { input.checked = false; }); updateCount();
    });
    checks.forEach(input => input.addEventListener('change', updateCount));
    updateCount();
  }
  const chart = root.querySelector('#topten-chart');
  const table = root.querySelector('#topten-table');
  if (!chart || !table) return;
  const toggle = root.querySelector('.topten-view-switch');
  toggle.hidden = false;
  toggle.querySelectorAll('button').forEach(button => {
    button.addEventListener('click', () => {
      const showChart = button.dataset.toptenView === 'chart';
      chart.hidden = !showChart;
      table.hidden = showChart;
      toggle.querySelectorAll('button').forEach(item => {
        item.setAttribute('aria-pressed', String(item === button));
      });
    });
  });
})();
