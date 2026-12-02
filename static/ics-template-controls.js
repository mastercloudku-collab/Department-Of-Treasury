document.addEventListener('DOMContentLoaded', () => {
  const selector = document.querySelector('[data-ics-record-form] select[name="record"]');
  if (selector) {
    selector.addEventListener('change', () => {
      if (selector.value) selector.form.requestSubmit();
    });
  }
  document.querySelector('[data-ics-print]')?.addEventListener('click', () => window.print());
});
