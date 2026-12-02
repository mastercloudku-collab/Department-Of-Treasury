(() => {
  const grid = document.getElementById('ds-layout-grid');
  const editButton = document.getElementById('ds-layout-edit');
  const resetButton = document.getElementById('ds-layout-reset');
  if (!grid || !editButton || !resetButton) return;

  const storageKey = 'sig-ds-dashboard-layout-v1';
  const widgets = () => [...grid.querySelectorAll(':scope > [data-dashboard-widget]')];
  const initialOrder = widgets().map(widget => widget.id);
  let draggedWidget = null;

  const saveLayout = () => {
    try {
      localStorage.setItem(storageKey, JSON.stringify({
        order: widgets().map(widget => widget.id),
        spans: Object.fromEntries(widgets().map(widget => [widget.id, widget.classList.contains('is-half') ? 1 : 2])),
      }));
    } catch { /* Tata letak tetap berfungsi untuk sesi ini bila penyimpanan browser dibatasi. */ }
  };

  const setWidgetSpan = (widget, span) => {
    const half = Number(span) === 1;
    widget.classList.toggle('is-half', half);
    const button = widget.querySelector('.ds-layout-size-toggle');
    if (button) {
      button.textContent = half ? 'Lebar penuh' : 'Setengah lebar';
      button.setAttribute('aria-label', half
        ? `Jadikan ${widget.dataset.layoutTitle} selebar layar`
        : `Jadikan ${widget.dataset.layoutTitle} setengah layar`);
    }
  };

  widgets().forEach((widget, index) => {
    if (!widget.id) widget.id = `ds-dashboard-widget-${index + 1}`;
    const title = widget.querySelector('h2, h3')?.textContent.trim() || `Panel ${index + 1}`;
    widget.dataset.layoutTitle = title;
    const controls = document.createElement('div');
    controls.className = 'ds-layout-widget-controls';
    const handle = document.createElement('button');
    handle.type = 'button';
    handle.className = 'ds-layout-handle';
    handle.textContent = 'Geser';
    handle.title = `Seret untuk memindahkan ${title}`;
    handle.setAttribute('aria-label', `Seret untuk memindahkan ${title}`);
    handle.draggable = true;
    const size = document.createElement('button');
    size.type = 'button';
    size.className = 'ds-layout-size-toggle';
    size.addEventListener('click', () => {
      setWidgetSpan(widget, widget.classList.contains('is-half') ? 2 : 1);
      saveLayout();
    });
    controls.append(handle, size);
    widget.prepend(controls);
    setWidgetSpan(widget, widget.dataset.layoutDefaultSpan || 2);
  });

  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) || 'null');
    if (saved && Array.isArray(saved.order)) {
      const byId = new Map(widgets().map(widget => [widget.id, widget]));
      saved.order.forEach(id => { if (byId.has(id)) grid.append(byId.get(id)); });
      widgets().forEach(widget => {
        if (Object.hasOwn(saved.spans || {}, widget.id)) setWidgetSpan(widget, saved.spans[widget.id]);
      });
    }
  } catch { /* Tata letak awal digunakan bila data browser tidak dapat dibaca. */ }

  editButton.addEventListener('click', () => {
    const editing = !grid.classList.contains('is-editing');
    grid.classList.toggle('is-editing', editing);
    editButton.setAttribute('aria-pressed', String(editing));
    editButton.textContent = editing ? 'Selesai mengatur' : 'Atur tata letak';
    resetButton.hidden = !editing;
    if (!editing) saveLayout();
  });

  resetButton.addEventListener('click', () => {
    const byId = new Map(widgets().map(widget => [widget.id, widget]));
    initialOrder.forEach(id => { if (byId.has(id)) grid.append(byId.get(id)); });
    widgets().forEach(widget => setWidgetSpan(widget, widget.dataset.layoutDefaultSpan || 2));
    saveLayout();
  });

  grid.addEventListener('dragstart', event => {
    const handle = event.target.closest('.ds-layout-handle');
    if (!grid.classList.contains('is-editing') || !handle) {
      event.preventDefault();
      return;
    }
    draggedWidget = handle.closest('[data-dashboard-widget]');
    if (!draggedWidget) return;
    draggedWidget.classList.add('is-dragging');
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', draggedWidget.id);
  });

  grid.addEventListener('dragover', event => {
    if (!draggedWidget || !grid.classList.contains('is-editing')) return;
    const target = event.target.closest('[data-dashboard-widget]');
    if (!target || target === draggedWidget) return;
    event.preventDefault();
    const rect = target.getBoundingClientRect();
    const after = target.classList.contains('is-half') && event.clientX > rect.left + rect.width / 2
      || event.clientY > rect.top + rect.height / 2;
    grid.insertBefore(draggedWidget, after ? target.nextElementSibling : target);
  });

  grid.addEventListener('drop', event => {
    if (!draggedWidget) return;
    event.preventDefault();
    saveLayout();
  });

  grid.addEventListener('dragend', () => {
    if (draggedWidget) draggedWidget.classList.remove('is-dragging');
    draggedWidget = null;
    saveLayout();
  });
})();
