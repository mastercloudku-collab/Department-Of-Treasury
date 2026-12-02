(() => {
  const body = document.getElementById('action-manual-rows');
  const add = document.getElementById('action-add-row');
  const count = document.getElementById('action-manual-row-count');
  const status = document.getElementById('action-manual-status');
  if (!body || !add || !count) return;

  function refresh() {
    const rows = [...body.querySelectorAll('tr')];
    count.value = rows.length;
    rows.forEach((row, index) => {
      row.dataset.rowIndex = index;
      row.querySelector('.action-row-number').textContent = index + 1;
      row.querySelector('.action-remove-row').setAttribute('aria-label', `Hapus baris ${index + 1}`);
      row.querySelectorAll('[name^="manual_field_"]').forEach(input => {
        input.name = input.name.replace(/^manual_field_\d+_/, `manual_field_${index}_`);
      });
    });
    status.textContent = `${rows.length} baris input tersedia`;
  }

  function clear(row) {
    row.querySelectorAll('input, select').forEach(input => {
      if (input.tagName === 'SELECT') input.selectedIndex = 0;
      else input.value = '';
    });
  }

  add.addEventListener('click', () => {
    const rows = [...body.querySelectorAll('tr')];
    const row = rows[rows.length - 1].cloneNode(true);
    clear(row);
    body.append(row);
    refresh();
    row.querySelector('input, select')?.focus();
  });

  body.addEventListener('click', event => {
    const button = event.target.closest('.action-remove-row');
    if (!button) return;
    const rows = body.querySelectorAll('tr');
    if (rows.length === 1) clear(button.closest('tr'));
    else button.closest('tr').remove();
    refresh();
  });

  document.getElementById('action-manual-form')?.addEventListener('submit', refresh);
  refresh();
})();
