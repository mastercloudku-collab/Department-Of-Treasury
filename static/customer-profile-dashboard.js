(() => {
  const root = document.querySelector('.profile-dashboard');
  if (!root) return;
  const profileRows = [...root.querySelectorAll('[data-profile-row]')];
  const groupRows = [...root.querySelectorAll('[data-profile-group-row]')];
  const filters = [
    {id: 'profile-filter-group', key: 'group', values: profileRows.map(row => row.dataset.group)},
    {id: 'profile-filter-customer', key: 'customer', values: profileRows.map(row => row.dataset.customer)},
    {id: 'profile-filter-soldto', key: 'soldto', values: profileRows.map(row => row.dataset.soldto)},
    {id: 'profile-filter-project', key: 'projects', values: profileRows.flatMap(row => {
      try { return JSON.parse(row.dataset.projects || '[]'); } catch { return []; }
    })},
  ];
  const selected = Object.fromEntries(filters.map(filter => [filter.key, new Set()]));

  function refresh() {
    profileRows.forEach(row => {
      let projects = [];
      try { projects = JSON.parse(row.dataset.projects || '[]'); } catch { /* malformed row data */ }
      const matches = filters.every(filter => {
        const choices = selected[filter.key];
        if (!choices.size) return true;
        if (filter.key === 'projects') return projects.some(project => choices.has(project));
        return choices.has(row.dataset[filter.key] || '');
      });
      row.hidden = !matches;
    });
    const groups = selected.group;
    groupRows.forEach(row => { row.hidden = groups.size > 0 && !groups.has(row.dataset.group || ''); });
  }

  filters.forEach(filter => {
    const details = root.querySelector(`#${filter.id}`);
    const list = details.querySelector('[data-filter-options]');
    const choices = selected[filter.key];
    [...new Set(filter.values.filter(Boolean))].sort((a, b) => a.localeCompare(b, 'id-ID', {numeric: true})).forEach((value, index) => {
      const label = document.createElement('label');
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.value = value;
      checkbox.id = `${filter.id}-item-${index}`;
      checkbox.addEventListener('change', () => {
        checkbox.checked ? choices.add(value) : choices.delete(value);
        details.querySelector('[data-filter-count]').textContent = choices.size ? `${choices.size} dipilih` : 'Semua';
        refresh();
      });
      const text = document.createElement('span');
      text.textContent = value;
      label.append(checkbox, text);
      list.append(label);
    });
    details.querySelector('[data-clear-filter]').addEventListener('click', () => {
      choices.clear();
      list.querySelectorAll('input').forEach(input => { input.checked = false; });
      details.querySelector('[data-filter-count]').textContent = 'Semua';
      refresh();
    });
  });
})();
