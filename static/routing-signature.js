(() => {
  const addButton = document.getElementById('signature-routing-add-row');
  const firstRow = document.querySelector('.signature-routing-inline-row');
  const toggles = [...document.querySelectorAll('[data-signature-toggle]')];

  const applyVisibility = (group, visible) => {
    document.querySelectorAll(`[data-signature-optional-group="${group}"], [data-signature-group-header="${group}"]`)
      .forEach(cell => { cell.hidden = !visible; });
    const toggle = document.querySelector(`[data-signature-toggle="${group}"]`);
    if (toggle) toggle.setAttribute('aria-pressed', String(visible));
  };

  let visibleGroups = [1, 2, 3];
  try {
    const saved = JSON.parse(localStorage.getItem('sig-routing-visible-optionals') || 'null');
    if (Array.isArray(saved)) visibleGroups = saved.map(Number).filter(group => group >= 1 && group <= 10);
  } catch (_) {}
  for (let group = 1; group <= 10; group++) applyVisibility(group, visibleGroups.includes(group));
  toggles.forEach(toggle => toggle.addEventListener('click', () => {
    const group = Number(toggle.dataset.signatureToggle);
    const visible = toggle.getAttribute('aria-pressed') !== 'true';
    applyVisibility(group, visible);
    visibleGroups = toggles.filter(button => button.getAttribute('aria-pressed') === 'true')
      .map(button => Number(button.dataset.signatureToggle));
    try { localStorage.setItem('sig-routing-visible-optionals', JSON.stringify(visibleGroups)); } catch (_) {}
  }));

  if (!addButton || !firstRow) return;

  let nextRow = 2;
  addButton.addEventListener('click', () => {
    const row = firstRow.cloneNode(true);
    const form = row.querySelector('form');
    const formId = `signature-routing-inline-form-${nextRow++}`;
    form.id = formId;
    row.querySelectorAll('input.signature-routing-input').forEach(input => {
      input.value = '';
      input.setAttribute('form', formId);
    });
    const savedRow = row.parentElement.querySelector('tr:not(.signature-routing-inline-row)');
    row.parentElement.insertBefore(row, savedRow);
    row.querySelector('input.signature-routing-input')?.focus();
  });
})();
