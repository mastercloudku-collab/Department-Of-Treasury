(() => {
  const root = document.getElementById('release-payment-dashboard');
  if (!root) return;
  const records = JSON.parse(root.querySelector('#release-dashboard-data').textContent);
  const monthlyGroupList = root.querySelector('#release-dashboard-monthly-group');
  const monthlyCustomerList = root.querySelector('#release-dashboard-monthly-customer');
  const empty = root.querySelector('#release-dashboard-empty');
  const years = [...new Set(records.map(item => String(item.year)))].sort((a, b) => Number(b) - Number(a));
  const groupValues = [...new Set(records.map(item => item.group).filter(Boolean))];
  const customerValues = [...new Set(records.map(item => item.customer).filter(Boolean))];
  const makeFilterState = () => ({groups: new Set(), customers: new Set(), years: new Set(years.slice(0, 1))});
  const groupState = makeFilterState();
  const customerState = makeFilterState();
  let unit = document.documentElement.dataset.moneyUnit || 'billion';

  const number = value => Number(value || 0);
  const amountFormat = new Intl.NumberFormat('id-ID', {maximumFractionDigits: 3});
  const percentFormat = new Intl.NumberFormat('id-ID', {maximumFractionDigits: 2});
  const fmt = value => amountFormat.format(value);
  const amount = value => fmt(number(value) * (unit === 'raw' ? 1_000_000_000 : 1));
  const pct = value => value === null || !Number.isFinite(value) ? '—' : `${percentFormat.format(value)}%`;
  const balanceChange = row => number(row.closing) - number(row.opening);
  const balancePercent = row => number(row.opening) === 0 ? null : balanceChange(row) / number(row.opening) * 100;
  const direction = value => value > 0 ? '▲' : value < 0 ? '▼' : '•';
  const esc = value => String(value || '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const monthNames = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'];

  function setupFilter(filter, values, selected, allLabel, onChange = render) {
    const options = filter.querySelector('[data-filter-options]');
    options.replaceChildren();
    [...new Set(values)].sort((a, b) => a.localeCompare(b, 'id-ID', {numeric: true})).forEach((value, index) => {
      const label = document.createElement('label');
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.value = value;
      checkbox.checked = selected.has(value);
      checkbox.id = `${filter.id}-option-${index}`;
      checkbox.addEventListener('change', () => {
        checkbox.checked ? selected.add(value) : selected.delete(value);
        updateFilterLabel(filter, selected, allLabel);
        onChange();
      });
      const text = document.createElement('span');
      text.textContent = value;
      label.append(checkbox, text);
      options.append(label);
    });
    filter.querySelector('[data-clear-filter]').addEventListener('click', () => {
      selected.clear();
      updateFilterLabel(filter, selected, allLabel);
      onChange();
    });
    updateFilterLabel(filter, selected, allLabel);
  }

  function updateFilterLabel(filter, selected, allLabel) {
    const label = filter.querySelector('[data-filter-count]');
    label.textContent = selected.size ? `${selected.size} dipilih` : allLabel;
  }

  function aggregate(level, filterState) {
    const current = records.filter(item => (!filterState.years.size || filterState.years.has(String(item.year))) &&
      (!filterState.groups.size || filterState.groups.has(item.group)) &&
      (!filterState.customers.size || filterState.customers.has(item.customer)));
    const normalizeMonths = item => (item.months || []).map(month => {
      const release = number(month.release);
      const payment = number(month.payment);
      return {release, payment, percent: month.percent === '' ? (release ? (payment - release) / release * 100 : null) : number(month.percent), weightedPercent: 0, percentWeight: 0, percentSum: 0, percentCount: 0};
    });
    if (level === 'customer') return current.map(item => ({...item, months: normalizeMonths(item)}));
    const grouped = new Map();
    current.forEach(item => {
      const key = `${item.year}|${item.group || '(Tanpa Group)'}`;
      if (!grouped.has(key)) grouped.set(key, {year: Number(item.year), group: item.group || '(Tanpa Group)', customer: 'Semua Customer', opening: 0, release: 0, payment: 0, closing: 0, weightedPercent: 0, percentWeight: 0, percentSum: 0, percentCount: 0, months: Array.from({length: 12}, () => ({release: 0, payment: 0, weightedPercent: 0, percentWeight: 0, percentSum: 0, percentCount: 0}))});
      const row = grouped.get(key);
      const release = number(item.release);
      row.opening += number(item.opening);
      row.release += release;
      row.payment += number(item.payment);
      row.closing += number(item.closing);
      if (item.percent !== '') {
        const percentage = number(item.percent);
        row.percentSum += percentage;
        row.percentCount += 1;
        row.weightedPercent += percentage * release;
        row.percentWeight += release;
      }
      normalizeMonths(item).forEach((month, index) => {
        const target = row.months[index];
        target.release += month.release;
        target.payment += month.payment;
        if (month.percent !== null) {
          target.percentSum += month.percent;
          target.percentCount += 1;
          target.weightedPercent += month.percent * month.release;
          target.percentWeight += month.release;
        }
      });
    });
    return [...grouped.values()].map(row => ({...row, percent: row.percentCount
      ? (row.percentWeight ? row.weightedPercent / row.percentWeight : row.percentSum / row.percentCount) : null,
      months: row.months.map(month => ({...month, percent: month.percentCount
        ? (month.percentWeight ? month.weightedPercent / month.percentWeight : month.percentSum / month.percentCount) : (month.release ? (month.payment - month.release) / month.release * 100 : null)}))}));
  }

  function renderMonthlyCards(target, data) {
    target.replaceChildren();
    if (!data.length) return;
    const fragment = document.createDocumentFragment();
    data.forEach(row => {
      const year = Number(row.year);
      const totalRelease = row.months.reduce((sum, month) => sum + month.release, 0);
      const totalPayment = row.months.reduce((sum, month) => sum + month.payment, 0);
      const closing = number(row.opening) + totalRelease - totalPayment;
      const balanceDelta = closing - number(row.opening);
      const balanceDirection = balanceDelta > 0 ? 'naik' : balanceDelta < 0 ? 'turun' : 'tetap';
      const balanceIcon = balanceDelta > 0 ? '▲' : balanceDelta < 0 ? '▼' : '●';
      const balanceClass = balanceDelta > 0 ? 'is-up' : balanceDelta < 0 ? 'is-down' : 'is-flat';
      const totalPercent = row.percent === null || row.percent === '' ? (totalRelease ? (totalPayment - totalRelease) / totalRelease * 100 : null) : number(row.percent);
      const maxMonth = Math.max(1, ...row.months.map(month => month.release + month.payment));
      const card = document.createElement('article');
      card.className = 'release-dashboard-customer-card';
      const monthRows = row.months.map((month, index) => {
        const label = `${monthNames[index]} - ${year}`;
        const releaseWidth = Math.max(0, month.release / maxMonth * 100);
        const paymentWidth = Math.max(0, month.payment / maxMonth * 100);
        return `<tr><th scope="row">${label}</th><td><div class="release-month-track" role="img" aria-label="Release ${amount(month.release)}; Payment ${amount(month.payment)}"><i class="release-month-bar release-month-release" style="width:${releaseWidth}%"></i><i class="release-month-bar release-month-payment" style="width:${paymentWidth}%"></i><span class="release-month-labels"><b>${amount(month.release)}</b><b>${amount(month.payment)}</b></span></div></td><td>${pct(month.percent)}</td></tr>`;
      }).join('');
      card.innerHTML = `<div class="release-dashboard-customer-meta"><div><span>Group</span><strong>${esc(row.group)}</strong></div><div><span>Customer</span><strong>${esc(row.customer)}</strong></div><div><span>Saldo ${year - 1}</span><strong>${amount(row.opening)} <small>${unit === 'raw' ? 'IDR' : 'IDR Miliar'}</small></strong></div></div><div class="release-dashboard-monthly-scroll"><table class="release-dashboard-monthly-table"><thead><tr><th>Bulan / Tahun</th><th><span class="release-payment-column-labels"><span>Release</span><span>Payment</span></span></th><th>Persen</th></tr></thead><tbody>${monthRows}<tr class="release-month-total"><th scope="row">TOTAL</th><td><span class="release-month-total-pair"><span><small>Total Release</small><b>${amount(totalRelease)}</b></span><span><small>Total Payment</small><b>${amount(totalPayment)}</b></span></span></td><td>${pct(totalPercent)}</td></tr></tbody></table></div><div class="release-dashboard-balance-change ${balanceClass}"><strong>${balanceIcon} Saldo ${balanceDirection}</strong><span>Selisih ${amount(Math.abs(balanceDelta))} ${unit === 'raw' ? 'IDR' : 'IDR Miliar'}</span></div><div class="release-dashboard-ending-balance"><strong>Saldo ${year}</strong><b>${amount(closing)} <small>${unit === 'raw' ? 'IDR' : 'IDR Miliar'}</small></b></div>`;
      fragment.append(card);
    });
    target.append(fragment);
  }

  function render() {
    const groups = aggregate('group', groupState).sort((a, b) => Number(b.year) - Number(a.year) || (number(b.release) + number(b.payment)) - (number(a.release) + number(a.payment)));
    const customers = aggregate('customer', customerState).sort((a, b) => Number(b.year) - Number(a.year) || (a.group || '').localeCompare(b.group || '') || (a.customer || '').localeCompare(b.customer || ''));
    empty.hidden = groups.length + customers.length > 0;
    renderMonthlyCards(monthlyGroupList, groups);
    renderMonthlyCards(monthlyCustomerList, customers);
  }

  setupFilter(root.querySelector('#release-group-filter'), groupValues, groupState.groups, 'Semua');
  setupFilter(root.querySelector('#release-group-name-filter'), customerValues, groupState.customers, 'Semua');
  setupFilter(root.querySelector('#release-group-year-filter'), years, groupState.years, 'Semua tahun');
  setupFilter(root.querySelector('#release-customer-group-filter'), groupValues, customerState.groups, 'Semua');
  setupFilter(root.querySelector('#release-customer-name-filter'), customerValues, customerState.customers, 'Semua');
  setupFilter(root.querySelector('#release-customer-year-filter'), years, customerState.years, 'Semua tahun');
  window.addEventListener('money-unit-change', event => { unit = event.detail?.unit === 'raw' ? 'raw' : 'billion'; render(); });
  render();
})();
