(() => {
  const contactList = document.getElementById('reminder-contact-list');
  const search = document.getElementById('reminder-contact-search');
  const summary = document.getElementById('reminder-recipient-summary');
  const selectVisible = document.getElementById('reminder-select-visible');
  const recurrence = document.getElementById('reminder-recurrence');
  const repeatUntil = document.getElementById('reminder-repeat-until');
  const options = [...(contactList?.querySelectorAll('.reminder-contact-option') || [])];

  const syncRecipientSummary = () => {
    const count = contactList?.querySelectorAll('input[name="contact_ids"]:checked').length || 0;
    if (summary) summary.textContent = count ? `${count} penerima dipilih` : 'Belum ada penerima dipilih';
  };

  contactList?.addEventListener('change', syncRecipientSummary);
  search?.addEventListener('input', () => {
    const query = search.value.trim().toLocaleLowerCase('id');
    options.forEach((option) => {
      option.hidden = !option.dataset.search.toLocaleLowerCase('id').includes(query);
    });
  });
  selectVisible?.addEventListener('click', () => {
    options.filter((option) => !option.hidden).forEach((option) => {
      const checkbox = option.querySelector('input[name="contact_ids"]');
      checkbox.checked = true;
    });
    syncRecipientSummary();
  });

  const syncRepeatDate = () => {
    if (!recurrence || !repeatUntil) return;
    const repeats = recurrence.value !== 'none';
    repeatUntil.disabled = !repeats;
    repeatUntil.required = repeats;
    if (!repeats) repeatUntil.value = '';
  };
  recurrence?.addEventListener('change', syncRepeatDate);
  syncRepeatDate();
})();
