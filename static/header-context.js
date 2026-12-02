(() => {
  const root = document.getElementById('header-context');
  if (!root) return;
  const calendar = document.getElementById('header-calendar');
  const clock = document.getElementById('header-clock');
  const dateFormat = new Intl.DateTimeFormat('id-ID', {
    timeZone: 'Asia/Jakarta', weekday: 'long', day: '2-digit', month: 'long', year: 'numeric',
  });
  const timeFormat = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Jakarta', hourCycle: 'h23', hour: '2-digit', minute: '2-digit', second: '2-digit',
  });
  const isoDateFormat = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Jakarta', year: 'numeric', month: '2-digit', day: '2-digit',
  });
  function updateClock() {
    const now = new Date();
    const label = dateFormat.format(now);
    if (calendar.textContent !== label) calendar.textContent = label;
    calendar.dateTime = isoDateFormat.format(now);
    clock.textContent = timeFormat.format(now);
    clock.dateTime = now.toISOString();
  }
  updateClock();
  window.setInterval(updateClock, 1000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) updateClock(); });

  const calendarButton = document.getElementById('header-calendar-button');
  const calendarDialog = document.getElementById('header-calendar-dialog');
  const monthLabel = document.getElementById('header-calendar-month');
  const monthGrid = document.getElementById('header-calendar-grid');
  const todayLabel = document.getElementById('header-calendar-today');
  const monthFormat = new Intl.DateTimeFormat('id-ID', {timeZone: 'UTC', month: 'long', year: 'numeric'});
  const weekdayFormat = new Intl.DateTimeFormat('id-ID', {timeZone: 'UTC', weekday: 'short'});
  let viewedMonth = null;
  const todayParts = () => {
    const parts = isoDateFormat.formatToParts(new Date());
    return Object.fromEntries(parts.filter(part => part.type !== 'literal').map(part => [part.type, Number(part.value)]));
  };
  const renderCalendar = () => {
    const today = todayParts();
    const year = viewedMonth.getUTCFullYear(), month = viewedMonth.getUTCMonth();
    monthLabel.textContent = monthFormat.format(viewedMonth);
    todayLabel.textContent = String(today.day).padStart(2, '0');
    monthGrid.replaceChildren();
    for (let weekday = 0; weekday < 7; weekday++) {
      const label = document.createElement('span');
      label.className = 'header-calendar-weekday';
      label.textContent = weekdayFormat.format(new Date(Date.UTC(2024, 0, 7 + weekday)));
      monthGrid.append(label);
    }
    const firstWeekday = new Date(Date.UTC(year, month, 1)).getUTCDay();
    for (let blank = 0; blank < firstWeekday; blank++) {
      const spacer = document.createElement('span'); spacer.setAttribute('aria-hidden', 'true'); monthGrid.append(spacer);
    }
    const days = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
    for (let day = 1; day <= days; day++) {
      const cell = document.createElement('span');
      cell.className = 'header-calendar-day'; cell.textContent = String(day);
      if (year === today.year && month + 1 === today.month && day === today.day) {
        cell.classList.add('is-today'); cell.setAttribute('aria-current', 'date');
      }
      monthGrid.append(cell);
    }
  };
  calendarButton.addEventListener('click', () => {
    const today = todayParts(); viewedMonth = new Date(Date.UTC(today.year, today.month - 1, 1));
    renderCalendar(); calendarDialog.showModal(); calendarButton.setAttribute('aria-expanded', 'true');
  });
  document.getElementById('header-calendar-prev').addEventListener('click', () => { viewedMonth.setUTCMonth(viewedMonth.getUTCMonth() - 1); renderCalendar(); });
  document.getElementById('header-calendar-next').addEventListener('click', () => { viewedMonth.setUTCMonth(viewedMonth.getUTCMonth() + 1); renderCalendar(); });
  document.getElementById('header-calendar-close').addEventListener('click', () => calendarDialog.close());
  calendarDialog.addEventListener('close', () => calendarButton.setAttribute('aria-expanded', 'false'));

  const button = document.getElementById('header-location-button');
  const name = document.getElementById('header-location-name');
  const panel = document.getElementById('header-location-panel');
  const input = document.getElementById('header-location-input');
  const detect = document.getElementById('header-detect-location');
  const status = document.getElementById('header-location-status');
  const key = 'sig-header-city-v1';
  let pending = null;
  let generation = 0;
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(key)); } catch { /* Storage may be unavailable. */ }
  const usableCity = value => typeof value === 'string' && value.trim().length > 0 && value.length <= 80;
  if (saved && usableCity(saved.city) && (saved.source === 'manual'
      || (saved.source === 'detected' && Number.isFinite(saved.updated)
        && Date.now() >= saved.updated && Date.now() - saved.updated < 300000))) {
    name.textContent = saved.city;
    input.value = saved.city;
    button.title = saved.source === 'manual' ? 'Kota yang diisi manual; klik untuk mengubah'
      : 'Kota dari lokasi perangkat; klik untuk memperbarui';
  }

  function setCity(city, source) {
    saved = {city: city.trim(), source, updated: Date.now()};
    name.textContent = saved.city;
    input.value = saved.city;
    button.title = source === 'manual' ? 'Kota yang diisi manual; klik untuk mengubah'
      : 'Kota dari lokasi perangkat; klik untuk memperbarui';
    try { localStorage.setItem(key, JSON.stringify(saved)); } catch { /* Keep the current display. */ }
  }
  function closePanel(focus = false) {
    panel.hidden = true;
    button.setAttribute('aria-expanded', 'false');
    if (focus) button.focus();
  }
  button.addEventListener('click', () => {
    const open = panel.hidden;
    panel.hidden = !open;
    button.setAttribute('aria-expanded', String(open));
    if (open) detect.focus();
  });
  document.getElementById('header-location-cancel').addEventListener('click', () => closePanel(true));
  document.addEventListener('pointerdown', event => {
    if (!event.target.closest('.header-location')) closePanel();
  });
  panel.addEventListener('keydown', event => {
    if (event.key === 'Escape') { event.preventDefault(); closePanel(true); }
  });
  document.getElementById('header-location-form').addEventListener('submit', event => {
    event.preventDefault();
    const city = input.value.trim();
    if (!usableCity(city)) { input.focus(); return; }
    ++generation;
    pending?.abort();
    detect.disabled = false;
    detect.textContent = 'Gunakan lokasi perangkat';
    setCity(city, 'manual');
    status.textContent = 'Nama kota disimpan pada browser ini.';
    closePanel(true);
  });

  detect.addEventListener('click', async () => {
    if (!navigator.geolocation || !window.isSecureContext) {
      status.textContent = 'Deteksi lokasi memerlukan localhost atau HTTPS. Anda bisa mengisi kota secara manual.';
      return;
    }
    const current = ++generation;
    detect.disabled = true;
    detect.textContent = 'Mendeteksi lokasi…';
    status.textContent = 'Izinkan akses lokasi pada browser untuk mendeteksi kota Anda.';
    try {
      const position = await new Promise((resolve, reject) => navigator.geolocation.getCurrentPosition(resolve, reject,
        {enableHighAccuracy: false, maximumAge: 0, timeout: 12000}));
      if (current !== generation) return;
      pending = new AbortController();
      const timeout = window.setTimeout(() => pending?.abort(), 10000);
      let response;
      try {
        const url = new URL('https://api.bigdatacloud.net/data/reverse-geocode-client');
        url.searchParams.set('latitude', position.coords.latitude);
        url.searchParams.set('longitude', position.coords.longitude);
        url.searchParams.set('localityLanguage', 'id');
        response = await fetch(url, {signal: pending.signal, credentials: 'omit', referrerPolicy: 'no-referrer'});
      } finally { window.clearTimeout(timeout); }
      if (!response.ok) throw new Error('service');
      const data = await response.json();
      if (current !== generation) return;
      const city = data.city || data.locality;
      if (!usableCity(city)) throw new Error('city');
      setCity(city, 'detected');
      status.textContent = `Kota terdeteksi: ${city}. Jam tetap menggunakan WIB.`;
    } catch (error) {
      if (current !== generation) return;
      status.textContent = error.code === 1 ? 'Izin lokasi ditolak. Anda bisa mengaktifkannya di browser atau mengisi kota manual.'
        : 'Kota belum dapat dideteksi. Periksa koneksi dan izin lokasi, atau isi kota secara manual.';
    } finally {
      if (current === generation) {
        detect.disabled = false;
        detect.textContent = 'Perbarui lokasi perangkat';
        pending = null;
      }
    }
  });

})();
