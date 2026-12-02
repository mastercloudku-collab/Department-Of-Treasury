(() => {
  const description = document.getElementById('data-field-1');
  if (!description) return;
  let activeSource = null;

  const columns = {
    'No.': 0,
    Description: 1,
    Type: 2,
    'Kode Company': 3,
    'Work Unit': 4,
    Classification: 5,
    Title: 6,
    Date: 7,
    To: 8,
    'Other Info': 9,
  };

  const dateParts = value => {
    const match = String(value || '').match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (match) return { month: match[2], year: match[1] };
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return null;
    return { month: String(parsed.getMonth() + 1).padStart(2, '0'), year: String(parsed.getFullYear()) };
  };

  const updateNumber = () => {
    if (!activeSource) return;
    const sequence = String(activeSource['No.'] || '').split('/')[0].trim();
    const type = document.getElementById('data-field-2')?.value || activeSource.Type || '';
    const date = dateParts(document.getElementById('data-field-7')?.value || activeSource.Date);
    const parts = [sequence, activeSource['Kode Class'], type, activeSource['Kode Unit'],
      activeSource['Kode Company'], date && `${date.month}.${date.year}`];
    if (parts.some(part => !part)) return;
    const number = document.getElementById('data-field-0');
    if (number) number.value = parts.join('/');
  };

  description.addEventListener('change', () => {
    const option = description.selectedOptions[0];
    if (!option?.dataset.sourceFields) return;
    let fields;
    try {
      fields = JSON.parse(option.dataset.sourceFields);
    } catch {
      return;
    }
    activeSource = fields;
    for (const [column, index] of Object.entries(columns)) {
      const input = document.getElementById(`data-field-${index}`);
      if (input && Object.hasOwn(fields, column)) input.value = fields[column];
    }
    updateNumber();
  });

  document.getElementById('data-field-2')?.addEventListener('input', updateNumber);
  document.getElementById('data-field-7')?.addEventListener('input', updateNumber);

  if (description.value && !document.getElementById('data-field-0')?.value) {
    description.dispatchEvent(new Event('change'));
  }
})();
