// Rendering and accounting run in Python; these are optional UI conveniences.
const unsavedDialog = document.querySelector('[data-unsaved-confirm]');
const unsavedState = new Set();
let resolveUnsavedDialog = null;
window.sigSetUnsavedChanges = (key, dirty) => {
  if (dirty) unsavedState.add(key);
  else unsavedState.delete(key);
};
window.sigConfirmUnsaved = message => {
  if (!unsavedDialog) return Promise.resolve(window.confirm(message || 'Ada perubahan yang belum disimpan. Lanjutkan?'));
  const description = unsavedDialog.querySelector('#unsaved-confirm-message');
  description.textContent = message || 'Perubahan yang Anda buat mungkin belum tersimpan.';
  unsavedDialog.showModal();
  return new Promise(resolve => { resolveUnsavedDialog = resolve; });
};
if (unsavedDialog) {
  const finishUnsavedDialog = answer => {
    if (!unsavedDialog.open) return;
    unsavedDialog.close();
    const resolve = resolveUnsavedDialog;
    resolveUnsavedDialog = null;
    resolve?.(answer);
  };
  unsavedDialog.querySelector('[data-unsaved-stay]').addEventListener('click', () => finishUnsavedDialog(false));
  unsavedDialog.querySelector('[data-unsaved-leave]').addEventListener('click', () => finishUnsavedDialog(true));
  unsavedDialog.addEventListener('click', event => {
    if (event.target === unsavedDialog) finishUnsavedDialog(false);
  });
  unsavedDialog.addEventListener('cancel', event => { event.preventDefault(); finishUnsavedDialog(false); });
  document.addEventListener('click', async event => {
    const link = event.target.closest('a[href]');
    if (!link || !unsavedState.size || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || link.target === '_blank' || link.hasAttribute('download')) return;
    const href = link.getAttribute('href');
    if (!href || href.startsWith('#') || link.hasAttribute('data-allow-unsaved-navigation')) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    const message = link.id === 'directory-download'
      ? 'File Excel hanya memuat data yang sudah disimpan. Tetap lanjutkan unduhan?'
      : 'Perubahan yang Anda buat mungkin belum tersimpan. Jika meninggalkan halaman, perubahan tersebut akan hilang.';
    if (await window.sigConfirmUnsaved(message)) {
      window.sigNavigationApproved = true;
      if (window.SIGTransfers?.isDownload(link) && new URL(link.href).origin === location.origin) {
        window.SIGTransfers.download(link.href, link.download || 'File');
      } else window.location.assign(link.href);
    }
  }, true);
  document.addEventListener('submit', async event => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !unsavedState.size || (form.method || 'get').toLowerCase() !== 'get') return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (await window.sigConfirmUnsaved('Perubahan yang Anda buat mungkin belum tersimpan. Jika melanjutkan pencarian atau filter, perubahan tersebut akan hilang.')) {
      window.sigNavigationApproved = true;
      form.submit();
    }
  }, true);
}
const logoutDialog = document.querySelector('[data-logout-dialog]');
if (logoutDialog) {
  let pendingLogout = null;
  const cancelLogout = () => logoutDialog.close();
  document.querySelectorAll('form[data-logout-form]').forEach(form => {
    form.addEventListener('submit', event => {
      event.preventDefault();
      if (logoutDialog.open) return;
      pendingLogout = form;
      logoutDialog.querySelector('[data-logout-unsaved]').hidden = !unsavedState.size;
      logoutDialog.showModal();
      logoutDialog.querySelector('[data-logout-cancel]').focus();
    });
  });
  logoutDialog.querySelector('[data-logout-cancel]').addEventListener('click', cancelLogout);
  logoutDialog.addEventListener('click', event => {
    const bounds = logoutDialog.getBoundingClientRect();
    if (event.target === logoutDialog && (event.clientX < bounds.left || event.clientX > bounds.right
        || event.clientY < bounds.top || event.clientY > bounds.bottom)) cancelLogout();
  });
  logoutDialog.addEventListener('close', () => { pendingLogout = null; });
  logoutDialog.querySelector('[data-logout-confirm]').addEventListener('click', event => {
    if (!pendingLogout || event.currentTarget.disabled) return;
    event.currentTarget.disabled = true;
    window.sigNavigationApproved = true;
    pendingLogout.submit();
  });
}
const sidebar = document.getElementById('app-sidebar');
const sidebarToggle = document.getElementById('sidebar-toggle');
if (sidebar) {
  const nav = sidebar.querySelector(':scope > nav');
  const toggle = sidebar.querySelector('[data-nav-order-toggle]');
  const reset = sidebar.querySelector('[data-nav-order-reset]');
  const status = sidebar.querySelector('[data-nav-order-status]');
  const toolbar = sidebar.querySelector('[data-nav-order-toolbar]');
  if (nav && toolbar && toggle && reset) {
    const storageKey = 'sig-sidebar-menu-order-v2';
    const lists = new Map();
    const slugFor = element => [...element.classList].find(name => name.endsWith('-nav') && name !== 'nav-group' && name !== 'nav-subgroup');
    const ownerPath = details => {
      const parts = [];
      for (let node = details; node && node !== nav; node = node.parentElement?.closest('details')) {
        const slug = slugFor(node);
        if (slug) parts.unshift(slug);
      }
      return parts.join('/');
    };
    const rowKey = child => {
      if (child.matches('details')) return `group:${ownerPath(child)}`;
      const href = child.getAttribute('href') || '';
      try {
        const url = new URL(href, window.location.href);
        const page = url.searchParams.get('page');
        if (page) return `page:${page}`;
        return `url:${url.origin}${url.pathname}${url.search}`;
      } catch { return `label:${child.textContent.trim()}`; }
    };
    const itemName = child => {
      const item = child.matches('details') ? child.querySelector(':scope > summary') : child;
      const label = item?.getAttribute('aria-label') || item?.querySelector('a[aria-label]')?.getAttribute('aria-label');
      return (label || item?.textContent)?.trim().replace(/\s+/g, ' ') || 'Menu';
    };
    const containers = [nav, ...nav.querySelectorAll('.nav-submenu')];
    for (const container of containers) {
      const root = container === nav;
      const id = root ? 'root' : `submenu:${ownerPath(container.parentElement.closest('details'))}`;
      const selector = root ? ':scope > a.nav-item, :scope > details.nav-group' : ':scope > a.nav-subitem, :scope > details.nav-subgroup';
      const rows = [];
      for (const child of [...container.querySelectorAll(selector)]) {
        const key = rowKey(child);
        const row = document.createElement('div');
        row.className = 'nav-sort-item';
        row.dataset.navSortItem = key;
        const controls = document.createElement('div');
        controls.className = 'nav-sort-controls';
        for (const [direction, label, glyph] of [['up', 'naik', '↑'], ['down', 'turun', '↓']]) {
          const button = document.createElement('button');
          button.type = 'button';
          button.dataset[`navSort${direction[0].toUpperCase()}${direction.slice(1)}`] = '';
          button.setAttribute('aria-label', `Pindahkan ${itemName(child)} ${label}`);
          button.textContent = glyph;
          controls.append(button);
        }
        child.before(row);
        row.append(child, controls);
        rows.push(row);
      }
      if (!rows.length) continue;
      const defaults = rows.map(row => row.dataset.navSortItem);
      const applyOrder = order => {
        const byKey = new Map(rows.map(row => [row.dataset.navSortItem, row]));
        const ordered = [...new Set([...order.filter(key => byKey.has(key)), ...defaults])];
        for (const key of ordered) container.append(byKey.get(key));
      };
      lists.set(id, { container, rows, defaults, applyOrder });
    }
    const readSaved = () => {
      try {
        const saved = JSON.parse(localStorage.getItem(storageKey) || '{}');
        return saved && typeof saved === 'object' && !Array.isArray(saved) ? saved : {};
      } catch { return {}; }
    };
    const persist = () => {
      const saved = {};
      for (const [id, list] of lists) saved[id] = [...list.container.children].filter(row => row.matches('.nav-sort-item')).map(row => row.dataset.navSortItem);
      try { localStorage.setItem(storageKey, JSON.stringify(saved)); } catch {}
    };
    const saved = readSaved();
    if (!Object.keys(saved).length) {
      try {
        const oldOrder = JSON.parse(localStorage.getItem('sig-dashboard-menu-order-v1') || '[]');
        if (Array.isArray(oldOrder)) saved['submenu:dashboard-nav'] = oldOrder.map(key => `page:${key}`);
      } catch {}
    }
    const financeGroup = 'direct-selling-finance-nav';
    const movedGroups = ['documents-nav', 'monitoring-nav', 'dashboard-nav'];
    if (Array.isArray(saved.root) && !saved.root.includes(`group:${financeGroup}`)) {
      const previousGroup = movedGroups.find(group => saved.root.includes(`group:${group}`));
      if (previousGroup) {
        saved.root = saved.root.map(key => key === `group:${previousGroup}` ? `group:${financeGroup}` : key);
      }
    }
    for (const path of [...movedGroups, 'documents-nav/invoice-nav', 'dashboard-nav/top-ten-nav']) {
      const previous = saved[`submenu:${path}`];
      const next = `submenu:${financeGroup}/${path}`;
      if (!Array.isArray(saved[next]) && Array.isArray(previous)) {
        saved[next] = previous.map(key => typeof key === 'string' && key.startsWith(`group:${path}/`)
          ? `group:${financeGroup}/${key.slice('group:'.length)}` : key);
      }
    }
    for (const [id, list] of lists) if (Array.isArray(saved[id])) list.applyOrder(saved[id]);
    toolbar.hidden = false;

    const visibilityButton = toolbar.querySelector('[data-nav-visibility-open]');
    const rootList = lists.get('root');
    if (visibilityButton && rootList) {
      const visibilityKey = 'sig-sidebar-hidden-menus-v1';
      const dialog = document.createElement('dialog');
      dialog.className = 'sidebar-menu-dialog';
      dialog.setAttribute('aria-labelledby', 'sidebar-menu-dialog-title');
      dialog.innerHTML = '<div class="sidebar-menu-dialog-head"><div><span class="sidebar-menu-dialog-kicker">PENGATURAN SIDEBAR</span><h2 id="sidebar-menu-dialog-title">Tampilan menu</h2><p>Pilih menu yang ingin ditampilkan.</p></div><button type="button" data-sidebar-menu-close aria-label="Tutup">×</button></div><div class="sidebar-menu-options"></div><div class="sidebar-menu-dialog-actions"><button type="button" data-sidebar-menu-show-all>Tampilkan semua</button><button type="button" data-sidebar-menu-done>Selesai</button></div>';
      document.body.append(dialog);
      const options = dialog.querySelector('.sidebar-menu-options');
      const readHidden = () => {
        try {
          const value = JSON.parse(localStorage.getItem(visibilityKey) || '[]');
          return new Set(Array.isArray(value) ? value.filter(key => typeof key === 'string') : []);
        } catch { return new Set(); }
      };
      let hiddenMenus = readHidden();
      const persistVisibility = () => {
        try { localStorage.setItem(visibilityKey, JSON.stringify([...hiddenMenus])); } catch {}
      };
      const rows = rootList.rows.map(row => {
        const item = row.firstElementChild;
        const key = row.dataset.navSortItem;
        const active = item.matches('.active, [aria-current="page"]') || Boolean(item.querySelector('.active, [aria-current="page"]'));
        if (active) hiddenMenus.delete(key);
        row.hidden = hiddenMenus.has(key);
        const label = document.createElement('label');
        label.className = 'sidebar-menu-option';
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.checked = !hiddenMenus.has(key);
        checkbox.disabled = active;
        checkbox.addEventListener('change', () => {
          if (checkbox.checked) hiddenMenus.delete(key);
          else hiddenMenus.add(key);
          row.hidden = !checkbox.checked;
          persistVisibility();
        });
        const text = document.createElement('span');
        text.textContent = itemName(item);
        label.append(checkbox, text);
        options.append(label);
        return { checkbox, key, row };
      });
      persistVisibility();
      visibilityButton.addEventListener('click', () => dialog.showModal());
      dialog.querySelector('[data-sidebar-menu-close]').addEventListener('click', () => dialog.close());
      dialog.querySelector('[data-sidebar-menu-done]').addEventListener('click', () => dialog.close());
      dialog.querySelector('[data-sidebar-menu-show-all]').addEventListener('click', () => {
        hiddenMenus.clear();
        for (const { checkbox, row } of rows) {
          checkbox.checked = true;
          row.hidden = false;
        }
        persistVisibility();
      });
      dialog.addEventListener('click', event => {
        if (event.target === dialog) dialog.close();
      });
    }

    const setReorderMode = enabled => {
      sidebar.classList.toggle('is-reordering-menus', enabled);
      toggle.setAttribute('aria-pressed', String(enabled));
      toggle.textContent = enabled ? 'Selesai' : 'Atur menu';
      reset.hidden = !enabled;
      for (const { rows } of lists.values()) rows.forEach(row => { row.draggable = enabled; });
      if (status) status.textContent = enabled ? 'Mode urut aktif. Seret menu atau gunakan tombol panah.' : 'Urutan menu tersimpan.';
    };
    toggle.addEventListener('click', () => setReorderMode(toggle.getAttribute('aria-pressed') !== 'true'));
    reset.addEventListener('click', () => {
      for (const list of lists.values()) list.applyOrder(list.defaults);
      persist();
      if (status) status.textContent = 'Urutan semua menu dikembalikan seperti semula.';
    });
    for (const [id, list] of lists) {
      list.container.addEventListener('click', event => {
        const button = event.target.closest('[data-nav-sort-up], [data-nav-sort-down]');
        if (!button) return;
        event.preventDefault();
        event.stopPropagation();
        const item = button.closest('.nav-sort-item');
        if (!item || item.parentElement !== list.container) return;
        const direction = button.hasAttribute('data-nav-sort-up') ? -1 : 1;
        const sibling = direction < 0 ? item.previousElementSibling : item.nextElementSibling;
        if (!sibling?.matches('.nav-sort-item')) return;
        list.container.insertBefore(item, direction < 0 ? sibling : sibling.nextElementSibling);
        persist();
        item.querySelector(direction < 0 ? '[data-nav-sort-up]' : '[data-nav-sort-down]')?.focus();
        if (status) status.textContent = `${itemName(item.firstElementChild)} dipindahkan ${direction < 0 ? 'naik' : 'turun'}.`;
      });
      list.container.addEventListener('dragstart', event => {
        const item = event.target.closest('.nav-sort-item');
        if (!item || item.parentElement !== list.container || !sidebar.classList.contains('is-reordering-menus')) return;
        item.classList.add('is-dragging');
        event.dataTransfer.effectAllowed = 'move';
        event.dataTransfer.setData('text/plain', item.dataset.navSortItem);
      });
      list.container.addEventListener('dragover', event => {
        const target = event.target.closest('.nav-sort-item');
        const dragging = list.container.querySelector(':scope > .nav-sort-item.is-dragging');
        if (!target || target.parentElement !== list.container || !dragging || target === dragging) return;
        event.preventDefault();
        const midpoint = target.getBoundingClientRect().top + target.offsetHeight / 2;
        list.container.insertBefore(dragging, event.clientY < midpoint ? target : target.nextElementSibling);
      });
      list.container.addEventListener('dragend', event => {
        event.target.closest('.nav-sort-item')?.classList.remove('is-dragging');
        persist();
      });
    }
  }
}
if (sidebar && sidebarToggle) {
  const closeButton = sidebar.querySelector('.sidebar-close');
  const densityButton = document.getElementById('sidebar-density');
  const densityLabel = densityButton.querySelector('span');
  const backdrop = document.querySelector('.sidebar-backdrop');
  const main = document.getElementById('main-content');
  const mobile = window.matchMedia('(max-width: 800px)');
  const hoverPointer = window.matchMedia('(hover: hover) and (pointer: fine)');
  const groupTriggers = [...sidebar.querySelectorAll('.nav-group > .nav-group-summary')];
  let desktopMode = 'hidden';
  let desktopLayout = 'full';
  let mobileLayout = 'full';
  let sidebarMode = 'hidden';
  let hideSidebarTimer = null;
  let flyout = null;
  let flyoutTimer = null;
  const flyoutResize = new ResizeObserver(positionFlyout);
  try {
    const savedMode = localStorage.getItem('sig-sidebar-mode');
    if (['hidden', 'full', 'icons'].includes(savedMode)) desktopMode = savedMode;
    else if (localStorage.getItem('sig-sidebar-open') === 'true') desktopMode = 'full';
    desktopLayout = desktopMode === 'hidden'
      ? (localStorage.getItem('sig-sidebar-layout') === 'icons' ? 'icons' : 'full')
      : desktopMode;
    if (localStorage.getItem('sig-sidebar-mobile-layout') === 'icons') mobileLayout = 'icons';
  } catch {}

  function closeFlyout(restoreFocus = false) {
    window.clearTimeout(flyoutTimer);
    if (!flyout) return;
    const { trigger, group, panel, title, wasOpen } = flyout;
    flyout = null;
    flyoutResize.disconnect();
    panel.hidePopover();
    panel.removeAttribute('popover');
    title.remove();
    group.open = wasOpen;
    trigger.setAttribute('aria-expanded', 'false');
    if (restoreFocus) trigger.focus();
  }

  function positionFlyout() {
    if (!flyout) return;
    const { trigger, panel } = flyout;
    const anchor = trigger.getBoundingClientRect();
    const rail = sidebar.querySelector(':scope > nav').getBoundingClientRect();
    if (anchor.bottom <= rail.top || anchor.top >= rail.bottom) {
      closeFlyout();
      return;
    }
    panel.style.setProperty('--sig-flyout-left', `${Math.ceil(sidebar.getBoundingClientRect().right + 6)}px`);
    const top = Math.max(10, Math.min(anchor.top, window.innerHeight - panel.offsetHeight - 10));
    panel.style.setProperty('--sig-flyout-top', `${Math.round(top)}px`);
  }

  function openFlyout(trigger, pinned = false) {
    window.clearTimeout(flyoutTimer);
    if (flyout?.trigger === trigger) {
      flyout.pinned ||= pinned;
      return true;
    }
    const group = trigger.parentElement;
    const panel = group.querySelector(':scope > .nav-submenu');
    if (typeof panel?.showPopover !== 'function') return false;
    closeFlyout();
    const title = document.createElement('strong');
    title.className = 'sidebar-flyout-title';
    const icon = trigger.querySelector('.nav-icon')?.cloneNode(true);
    if (icon) title.append(icon);
    title.append(trigger.textContent.trim());
    flyout = { trigger, group, panel, title, wasOpen: group.open, pinned };
    panel.prepend(title);
    panel.setAttribute('popover', 'manual');
    group.open = true;
    trigger.setAttribute('aria-expanded', 'true');
    panel.showPopover();
    positionFlyout();
    if (flyout) {
      flyoutResize.observe(panel);
      flyoutResize.observe(sidebar);
    }
    return true;
  }

  function isFlyoutTarget(target) {
    return Boolean(flyout && target && (flyout.trigger.contains(target) || flyout.panel.contains(target)));
  }

  function scheduleFlyoutClose(event) {
    if (!flyout || flyout.pinned || event.pointerType === 'touch' || isFlyoutTarget(event.relatedTarget)) return;
    window.clearTimeout(flyoutTimer);
    flyoutTimer = window.setTimeout(() => closeFlyout(), 180);
  }

  for (const [index, trigger] of groupTriggers.entries()) {
    const panel = trigger.parentElement.querySelector(':scope > .nav-submenu');
    if (!panel) continue;
    panel.id ||= `sig-sidebar-submenu-${index + 1}`;
    trigger.setAttribute('aria-controls', panel.id);
    trigger.addEventListener('pointerenter', event => {
      if (sidebarMode === 'icons' && hoverPointer.matches && event.pointerType === 'mouse') openFlyout(trigger);
    });
    trigger.addEventListener('pointerleave', scheduleFlyoutClose);
    panel.addEventListener('pointerenter', () => window.clearTimeout(flyoutTimer));
    panel.addEventListener('pointerleave', scheduleFlyoutClose);
  }
  sidebar.querySelector(':scope > nav').addEventListener('scroll', positionFlyout, { passive: true });
  window.addEventListener('resize', positionFlyout);
  document.addEventListener('pointerdown', event => {
    if (flyout && !isFlyoutTarget(event.target) && event.target !== backdrop &&
        !event.target.closest('.nav-group > .nav-group-summary')) closeFlyout();
  });

  function finishClosingSidebar() {
    if (sidebarMode !== 'hidden') return;
    window.clearTimeout(hideSidebarTimer);
    sidebar.hidden = true;
    backdrop.hidden = true;
  }

  sidebar.addEventListener('transitionend', event => {
    if (event.target === sidebar && event.propertyName === 'transform') finishClosingSidebar();
  });

  function setSidebar(mode, remember = false, animate = true) {
    const open = mode !== 'hidden';
    const icons = mode === 'icons';
    const wasHidden = sidebarMode === 'hidden';
    if (mode !== sidebarMode) {
      closeFlyout();
      for (const trigger of groupTriggers) {
        if (icons) trigger.setAttribute('aria-expanded', 'false');
        else trigger.removeAttribute('aria-expanded');
      }
    }
    window.clearTimeout(hideSidebarTimer);
    const hadFocus = sidebar.contains(document.activeElement);
    if (open) {
      if (icons) sidebar.querySelector('[data-nav-order-toggle][aria-pressed="true"]')?.click();
      document.body.classList.toggle('sidebar-icons', icons);
      sidebar.hidden = false;
      backdrop.hidden = !mobile.matches;
      // Establish the off-screen position before removing the collapsed class.
      if (wasHidden) void sidebar.offsetWidth;
      const label = icons ? 'Tampilkan menu lengkap' : 'Ikon saja';
      densityLabel.textContent = label;
      densityButton.title = label;
      densityButton.setAttribute('aria-label', label);
    }
    sidebarMode = mode;
    document.body.classList.toggle('sidebar-collapsed', !open);
    document.body.classList.toggle('sidebar-mobile-open', open && mobile.matches);
    sidebarToggle.setAttribute('aria-expanded', String(open));
    sidebarToggle.setAttribute('aria-label', open ? 'Sembunyikan sidebar' : 'Tampilkan sidebar');
    sidebarToggle.title = open ? 'Sembunyikan sidebar' : 'Tampilkan sidebar';
    closeButton.hidden = !mobile.matches;
    main.inert = open && mobile.matches;
    if (!open && hadFocus) sidebarToggle.focus();
    sidebar.inert = !open;
    sidebar.setAttribute('aria-hidden', String(!open));
    if (!open) {
      const duration = parseFloat(getComputedStyle(sidebar).getPropertyValue('--sig-sidebar-duration')) || 0;
      if (!animate || !duration) finishClosingSidebar();
      else hideSidebarTimer = window.setTimeout(finishClosingSidebar, duration + 50);
    }
    if (remember) {
      if (mobile.matches) {
        if (open) {
          mobileLayout = mode;
          try { localStorage.setItem('sig-sidebar-mobile-layout', mode); } catch {}
        }
      } else {
        desktopMode = mode;
        if (open) desktopLayout = mode;
        try {
          localStorage.setItem('sig-sidebar-mode', desktopMode);
          localStorage.setItem('sig-sidebar-layout', desktopLayout);
        } catch {}
      }
    }
    if (open && wasHidden && mobile.matches) closeButton.focus();
  }

  sidebarToggle.hidden = false;
  densityButton.hidden = false;
  setSidebar(mobile.matches ? 'hidden' : desktopMode, false, false);
  window.requestAnimationFrame(() => document.body.classList.add('sidebar-motion-ready'));
  sidebarToggle.addEventListener('click', () => {
    const layout = mobile.matches ? mobileLayout : desktopLayout;
    setSidebar(sidebarMode === 'hidden' ? layout : 'hidden', true);
  });
  densityButton.addEventListener('click', () => setSidebar(sidebarMode === 'icons' ? 'full' : 'icons', true));
  closeButton.addEventListener('click', () => setSidebar('hidden'));
  backdrop.addEventListener('click', () => {
    if (flyout) {
      closeFlyout(true);
      return;
    }
    setSidebar('hidden');
    sidebarToggle.focus();
  });
  sidebar.addEventListener('click', event => {
    const group = event.target.closest('summary.nav-group-summary');
    if (sidebarMode === 'icons' && group) {
      event.preventDefault();
      if (flyout?.trigger === group && flyout.pinned) closeFlyout(true);
      else if (openFlyout(group, true)) {
        if (event.detail === 0) flyout?.panel.querySelector('a[href], summary')?.focus();
      } else {
        setSidebar('full');
        group.parentElement.open = true;
      }
    } else if (mobile.matches && event.target.closest('a[href]')) {
      setSidebar('hidden');
    }
  });
  document.addEventListener('keydown', event => {
    if (sidebarMode === 'hidden' || document.querySelector('dialog[open]')) return;
    if (event.key === 'Escape' && flyout) {
      event.preventDefault();
      closeFlyout(isFlyoutTarget(document.activeElement));
      return;
    }
    if (event.key === 'Escape' && (mobile.matches || sidebar.contains(document.activeElement))) {
      event.preventDefault();
      setSidebar('hidden', true);
      sidebarToggle.focus();
    }
    if (event.key === 'Tab' && mobile.matches) {
      const focusable = [...sidebar.querySelectorAll('a[href], button, summary')]
        .filter(element => element.getClientRects().length && !element.disabled);
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
  });
  mobile.addEventListener('change', () => setSidebar(mobile.matches ? 'hidden' : desktopMode));
}

const typeSelect = document.getElementById('transaction-type');
const categorySelect = document.getElementById('transaction-category');
if (typeSelect && categorySelect) {
  function syncCategories() {
    for (const group of categorySelect.querySelectorAll('optgroup')) {
      group.disabled = group.dataset.kind !== typeSelect.value;
      group.hidden = group.disabled;
    }
    categorySelect.value = categorySelect.querySelector('optgroup:not([disabled]) option').value;
  }
  typeSelect.addEventListener('change', syncCategories);
  syncCategories();
}
for (const form of document.querySelectorAll('.delete-form')) {
  form.addEventListener('submit', event => {
    if (!window.confirm(form.dataset.confirm || 'Hapus transaksi ini? Catatan jurnal terkait juga akan dihapus.')) event.preventDefault();
  });
}
document.getElementById('print-report')?.addEventListener('click', () => window.print());

// Search automatically after the user pauses typing; Enter and the button
// remain available for keyboard and accessibility use.
for (const form of document.querySelectorAll('.global-search-form, .filter-form')) {
  const input = form.querySelector('input[type="search"], input[name="q"], input[name="global_q"]');
  if (!input) continue;
  let timer;
  form.querySelector('select[name="global_category"]')?.addEventListener('change', () => {
    window.clearTimeout(timer);
    if (input.value.trim()) form.requestSubmit();
  });
  input.addEventListener('input', () => {
    window.clearTimeout(timer);
    timer = window.setTimeout(() => {
      if (input.value.trim() || input.dataset.hadValue === 'true') form.requestSubmit();
    }, 450);
    input.dataset.hadValue = input.value.trim() ? 'true' : 'false';
  });
}

// Interactive cursor spotlight sheen for cards on desktop hover devices.
if (window.matchMedia('(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)').matches) {
  const cardSelector = '.stat, .ds-metric, .document-menu-card, .document-template-card, .ds-group-donut-card';
  let activeCard = null;
  let rafId = 0;
  let lastEvent = null;
  const paintSpotlight = () => {
    rafId = 0;
    if (!activeCard || !lastEvent) return;
    const rect = activeCard.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    activeCard.style.setProperty('--sig-mx', `${Math.round(lastEvent.clientX - rect.left)}px`);
    activeCard.style.setProperty('--sig-my', `${Math.round(lastEvent.clientY - rect.top)}px`);
  };
  document.addEventListener('pointermove', event => {
    const card = event.target instanceof Element ? event.target.closest(cardSelector) : null;
    if (card !== activeCard) {
      activeCard?.classList.remove('is-spotlight-hot');
      activeCard = card;
      if (activeCard) {
        activeCard.classList.add('sig-spotlight-card', 'is-spotlight-hot');
      }
    }
    if (!activeCard) return;
    lastEvent = event;
    if (!rafId) rafId = window.requestAnimationFrame(paintSpotlight);
  }, { passive: true });
  document.addEventListener('pointerleave', () => {
    activeCard?.classList.remove('is-spotlight-hot');
    activeCard = null;
  }, true);
}
