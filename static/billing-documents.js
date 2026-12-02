const workspace = document.getElementById('billing-document-workspace');
const form = document.getElementById('billing-document-form');
const status = document.getElementById('billing-document-status');
const sourceSummary = document.getElementById('billing-document-source');
const saveButton = document.getElementById('billing-document-save');
const reloadButton = document.getElementById('billing-document-reload');
const detailsButton = document.getElementById('billing-document-details');
detailsButton?.addEventListener('click', () => {
  const expanded = workspace.classList.toggle('billing-show-details');
  detailsButton.setAttribute('aria-expanded', String(expanded));
  detailsButton.textContent = expanded ? 'Sembunyikan isian tambahan' : 'Isian tambahan';
});
const viewButton = document.getElementById('billing-document-view');
const printButton = document.getElementById('billing-document-print');
const pdfButton = document.getElementById('billing-document-pdf');
const manualAttachmentButton = document.getElementById('billing-add-attachment');
const manualAttachmentBody = document.getElementById('billing-cover-attachments');
const manualAttachmentField = form.elements.namedItem('lampiran_tambahan');
const additionalTermButton = document.getElementById('billing-add-term');
const additionalTermList = document.getElementById('billing-letter-terms');
const additionalTermField = form.elements.namedItem('ketentuan_surat');
const dueDateField = form.elements.namedItem('tanggal_jatuh_tempo');
const documentDateField = form.elements.namedItem('tanggal_surat');
const directoryRefreshButton = document.getElementById('billing-document-directory-refresh');
const directoryStatus = document.getElementById('billing-document-directory-status');
const directorySummary = document.getElementById('billing-document-directory-summary');
const invoiceSelect = form.elements.namedItem('selected_invoice_id');
const ndoOptions = document.getElementById('billing-ndo-options');
const ndoSelectionSummary = document.getElementById('billing-ndo-selection-summary');
const companySelect = form.elements.namedItem('selected_company_id');
const taxCompanySelect = form.elements.namedItem('selected_tax_address');
const bankSelect = form.elements.namedItem('selected_bank_ids');
const bankOptions = document.getElementById('billing-bank-options');
const senderSelect = form.elements.namedItem('selected_sender_employee_id');
const recipientSelect = form.elements.namedItem('selected_recipient_employee_id');
const recipientIdsField = form.elements.namedItem('selected_recipient_employee_ids');
const recipientSignerOptions = document.getElementById('billing-recipient-signer-options');
const recipientManualButton = document.getElementById('billing-recipient-manual');
const placeDialog = document.getElementById('billing-place-picker');
const placePickerButton = document.getElementById('billing-open-place-picker');
const placeSearch = document.getElementById('billing-place-search');
const placeOptions = document.getElementById('billing-place-options');
const placeStatus = document.getElementById('billing-place-status');
const placeCustom = document.getElementById('billing-place-custom');
const placeSaveButton = document.getElementById('billing-place-save');
const contactDialog = document.getElementById('billing-contact-picker');
const contactSearch = document.getElementById('billing-contact-search');
const contactOptions = document.getElementById('billing-contact-options');
const contactStatus = document.getElementById('billing-contact-status');
const confirmationSourceOptions = document.getElementById('billing-confirmation-source-options');
const confirmationSourceStatus = document.getElementById('billing-confirmation-source-status');
const contactFollowButton = document.getElementById('billing-contact-follow');
const contactManualButton = document.getElementById('billing-contact-manual');
const contactApplyButton = document.getElementById('billing-contact-apply');
const recipientMultiHint = document.getElementById('billing-recipient-multi-hint');
const contactRoles = {
  confirmation: {mode: 'confirmation_contact_mode', selected: 'selected_confirmation_employee_id',
    field: 'kontak_konfirmasi', follow: 'sender', button: document.getElementById('billing-open-confirmation-picker'),
    summary: document.getElementById('billing-confirmation-contact-summary')},
  recipient: {mode: 'recipient_contact_mode', selected: 'selected_recipient_contact_employee_id',
    field: 'kontak_penerima', follow: 'recipient', button: document.getElementById('billing-open-recipient-contact-picker'),
    summary: document.getElementById('billing-recipient-contact-summary')}
};
const confirmationFields = {nama_konfirmasi: 'nama', jabatan_konfirmasi: 'jabatan',
  perusahaan_konfirmasi: 'nama_customer', telepon_konfirmasi: 'no_tlf', email_konfirmasi: 'email'};
const documentName = workspace.dataset.name;
const sourcedIdentity = ['surat_pengantar', 'e_invoice_1', 'e_invoice_2', 'e_invoice_3'].includes(workspace.dataset.kind);
const presentationDocument = ['dokumen_presentasi_skbdn', 'dokumen_presentasi_bank'].includes(workspace.dataset.kind);
const moneyFields = new Set(['harga_jual', 'dpp', 'ppn', 'pph', 'nilai_piutang', 'tagihan_wapu', 'tagihan_wapu_ppn', 'tagihan_wapu_dpp_ppn', 'harga_per_ton']);

const usesNdoSource = invoiceSelect.id === 'billing-ndo-select';
document.getElementById('billing-ndo-show')?.addEventListener('click', () => {
  updatePreview();
  sourceSummary.scrollIntoView({block: 'nearest', behavior: 'smooth'});
});

let revision = null, invoices = [], dirty = false, busy = false;
let resolvedSelectedInvoice = null, resolvedSelectionKey = '';
let directory = {companies: [], employees: [], banks: [], taxes: [], revisions: {}}, directoryBusy = false;
let directoryErrors = [], directoryFailure = '', directoryLoaded = false;
let places = [], placeLoading = false, placeSaving = false, placeRequest = 0, placeFailure = '';
let activeContactRole = null;
let selectedRecipientContacts = new Set();
const MAX_MANUAL_ATTACHMENTS = 5;
const MAX_ADDITIONAL_TERMS = 10;
const DEFAULT_COVER_TERMS = [
  {judul: 'Transformasi Digital', isi: 'Dokumen tagihan dikirimkan secara elektronik melalui email dalam format digital (E-Invoice), mengurangi dokumen cetak dan mendukung proses administrasi yang efisien.'},
  {judul: 'Keabsahan Verifikasi & E-Sign', isi: 'Dokumen dapat diverifikasi secara elektronik pada dokumen penerimaan dan Berita Acara Serah Terima Barang yang terlampir.'},
  {judul: 'Bukti Potong PPh', isi: 'Mohon mengirimkan bukti potong PPh atas pembayaran tersebut kepada kami sesuai ketentuan yang berlaku.'},
  {judul: 'Validasi Dokumen', isi: 'Gunakan dokumen digital asli untuk memeriksa tanda tangan elektronik dan kelengkapan lampiran.'}
];
const companyFields = {penerima: 'nama_customer', alamat: 'alamat', nama_proyek: 'nama_project',
  alamat_proyek: 'alamat_project', lokasi_serah_terima: 'alamat_project'};
const senderFields = {pengirim: 'nama', jabatan_pengirim: 'jabatan'};
const invoiceDocument = ['e_invoice_1', 'e_invoice_2', 'e_invoice_3'].includes(workspace.dataset.kind);
if (invoiceDocument) delete companyFields.alamat;
const invoiceIssuerName = 'PT Semen Indonesia (Persero) Tbk.';
if (!invoiceDocument) senderFields.alamat_perusahaan = 'alamat';
const recipientFields = {nama_penerima: 'nama', jabatan_penerima: 'jabatan'};
const permanentReadonly = new Set([...form.elements].filter(input => input.name && input.readOnly).map(input => input.name));

function message(value, error = false) {
  status.textContent = value;
  status.classList.toggle('is-error', error);
}

function setBusy(value) {
  busy = value;
  if (value) {
    if (placeDialog.open) placeDialog.close();
    if (contactDialog.open) contactDialog.close();
  }
  workspace.setAttribute('aria-busy', String(value));
  for (const input of form.elements) input.disabled = value || revision === null;
  updateDirectoryControls();
}

function updateDirectoryControls() {
  directoryRefreshButton.disabled = busy || directoryBusy || revision === null;
  saveButton.disabled = busy || placeSaving || revision === null;
  if (viewButton) viewButton.disabled = busy || revision === null;
  if (printButton) printButton.disabled = busy || revision === null;
  reloadButton.disabled = busy || placeSaving;
  if (pdfButton) pdfButton.disabled = busy || placeSaving || revision === null || directoryBusy || directoryErrors.length > 0 || Boolean(directoryFailure);
  if (manualAttachmentButton) manualAttachmentButton.disabled = busy || revision === null
    || manualAttachmentBody.querySelectorAll('[data-manual-attachment]').length >= MAX_MANUAL_ATTACHMENTS;
  if (additionalTermButton) additionalTermButton.disabled = busy || revision === null
    || additionalTermList.querySelectorAll('[data-additional-term]').length >= MAX_ADDITIONAL_TERMS;
  for (const input of manualAttachmentBody?.querySelectorAll('[data-manual-attachment] input') || []) {
    input.disabled = busy || revision === null;
  }
  for (const button of manualAttachmentBody?.querySelectorAll('[data-manual-attachment] .billing-attachment-delete') || []) {
    button.disabled = busy || revision === null;
  }
  if (recipientManualButton) recipientManualButton.disabled = busy || directoryBusy || revision === null;
  for (const input of recipientSignerOptions?.querySelectorAll('input[type="checkbox"]') || []) {
    input.disabled = busy || directoryBusy || revision === null;
  }
  for (const input of ndoOptions?.querySelectorAll('input[type="checkbox"]') || []) {
    input.disabled = busy || revision === null;
  }
  for (const control of additionalTermList?.querySelectorAll('[data-additional-term] input, [data-additional-term] textarea, [data-additional-term] button') || []) {
    control.disabled = busy || revision === null;
  }
  if (placePickerButton) placePickerButton.disabled = busy || placeSaving || revision === null;
  for (const role of Object.values(contactRoles)) role.button.disabled = busy || placeSaving || directoryBusy || revision === null;
  for (const control of placeDialog.querySelectorAll('button, input')) control.disabled = busy || placeSaving;
  placeSaveButton.disabled = busy || placeSaving || placeLoading;
  // Closing a dialog remains available while its initial list loads.
  for (const control of placeDialog.querySelectorAll('[data-close-picker]')) control.disabled = busy || placeSaving;
  for (const control of contactDialog.querySelectorAll('button, input')) control.disabled = busy || directoryBusy;
  for (const button of confirmationSourceOptions?.querySelectorAll('[data-confirmation-employee]') || []) {
    button.disabled = busy || revision === null;
  }
}

function recordById(records, id) {
  return records.find(record => String(record.id) === String(id)) || null;
}

function normalized(value) {
  return String(value || '').normalize('NFKC').trim().replace(/\s+/gu, ' ').toLocaleLowerCase('id-ID').replace(/ß/g, 'ss').replace(/ς/g, 'σ');
}

function companyLabel(record) {
  return [record.values.nama_customer || `Perusahaan #${record.id}`, record.values.nama_project,
    record.values.group].filter(Boolean).join(' · ');
}

function employeeLabel(record) {
  return [record.values.nama || `Karyawan #${record.id}`, record.values.jabatan,
    record.values.nama_customer || record.values.group].filter(Boolean).join(' · ');
}

function acceptDirectoryCatalog(catalog) {
  const revisions = catalog.revisions || {};
  if (directoryLoaded && ['perusahaan', 'karyawan', 'bank', 'perpajakan'].some(key =>
      Number(revisions[key] || 0) < Number(directory.revisions[key] || 0))) return false;
  directory = {companies: catalog.companies || [], employees: catalog.employees || [], banks: catalog.banks || [], taxes: catalog.taxes || [], revisions};
  directoryLoaded = true;
  directoryFailure = '';
  return true;
}

function fillDirectoryOptions(select, records, label, selected, missing) {
  select.replaceChildren(new Option('Isi manual', ''));
  for (const record of records) select.add(new Option(label(record), String(record.id)));
  if (selected && !records.some(record => String(record.id) === selected)) {
    select.add(new Option(missing, selected));
  }
  select.value = selected;
}

function currentBankIds() {
  if (!bankSelect) return [];
  if (bankSelect.value) {
    try { return JSON.parse(bankSelect.value); } catch { return []; }
  }
  const legacy = form.elements.namedItem('selected_bank_id')?.value;
  return legacy ? [legacy] : [];
}

function currentRecipientIds() {
  if (invoiceDocument) return [];
  try {
    const ids = JSON.parse(recipientIdsField?.value || '[]');
    if (Array.isArray(ids) && ids.length) return ids.map(String);
  } catch {}
  return recipientSelect.value ? [recipientSelect.value] : [];
}

function renderRecipientSignerOptions(ids = currentRecipientIds()) {
  if (!recipientSignerOptions) return;
  recipientSignerOptions.replaceChildren();
  const employees = directory.employees;
  for (const employee of employees) {
    const label = document.createElement('label');
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.value = String(employee.id);
    input.checked = ids.includes(String(employee.id));
    input.disabled = busy || revision === null;
    const caption = document.createElement('span');
    caption.textContent = employeeLabel(employee);
    label.append(input, caption);
    recipientSignerOptions.append(label);
  }
  if (!employees.length) recipientSignerOptions.textContent = 'Belum ada data karyawan. Tambahkan melalui Data Karyawan.';
}

function renderConfirmationSourceOptions() {
  if (!confirmationSourceOptions) return;
  const focusedId = confirmationSourceOptions.contains(document.activeElement)
    ? document.activeElement.dataset.confirmationEmployee : '';
  confirmationSourceOptions.replaceChildren();
  const selected = form.elements.namedItem('confirmation_contact_mode').value === 'employee'
    ? form.elements.namedItem('selected_confirmation_employee_id').value : '';
  for (const employee of directory.employees) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'billing-confirmation-source-option';
    button.dataset.confirmationEmployee = String(employee.id);
    button.setAttribute('aria-pressed', String(String(employee.id) === selected));
    button.disabled = busy || revision === null;
    const {nama, jabatan, nama_customer, group, no_tlf, email} = employee.values;
    const name = document.createElement('span');
    name.className = 'billing-confirmation-source-name';
    name.textContent = nama || `Karyawan #${employee.id}`;
    button.append(name);
    for (const details of [[jabatan, nama_customer || group], [no_tlf, email]]) {
      const text = details.filter(Boolean).join(' · ');
      if (!text) continue;
      const line = document.createElement('span');
      line.className = 'billing-confirmation-source-detail';
      line.textContent = text;
      button.append(line);
    }
    confirmationSourceOptions.append(button);
    if (button.dataset.confirmationEmployee === focusedId) button.focus({preventScroll: true});
  }
  if (confirmationSourceStatus) confirmationSourceStatus.textContent = directoryFailure
    ? `Data Karyawan belum dapat dimuat: ${directoryFailure}`
    : directoryBusy ? 'Menyinkronkan Data Karyawan…'
      : directory.employees.length ? `${directory.employees.length} karyawan dari Data Karyawan.`
        : 'Belum ada data karyawan. Tambahkan karyawan melalui menu Data Karyawan.';
}

confirmationSourceOptions?.addEventListener('click', event => {
  const button = event.target.closest('[data-confirmation-employee]');
  if (!button || busy || revision === null) return;
  form.elements.namedItem('confirmation_contact_mode').value = 'employee';
  form.elements.namedItem('selected_confirmation_employee_id').value = button.dataset.confirmationEmployee;
  syncDirectoryFields();
  draftChanged();
});

recipientSignerOptions?.addEventListener('change', event => {
  if (busy || !event.target.matches('input[type="checkbox"]')) return;
  const ids = [...recipientSignerOptions.querySelectorAll('input:checked')].map(input => input.value);
  if (ids.length > 20) { event.target.checked = false; message('Pilih maksimal 20 penandatangan penerima.', true); return; }
  recipientIdsField.value = JSON.stringify(ids);
  recipientSelect.value = ids[0] || '';
  syncDirectoryFields();
  draftChanged();
});

recipientManualButton?.addEventListener('click', () => {
  if (busy || revision === null) return;
  recipientIdsField.value = '[]';
  recipientSelect.value = '';
  renderRecipientSignerOptions([]);
  syncDirectoryFields();
  for (const field of ['nama_penerima', 'jabatan_penerima']) form.elements.namedItem(field).readOnly = false;
  form.elements.namedItem('nama_penerima')?.focus();
  draftChanged();
});

function renderBankOptions(ids) {
  if (!bankOptions) return;
  bankOptions.replaceChildren();
  const rows = [...directory.banks];
  for (const id of ids) if (!recordById(rows, id)) rows.push({id, values: {nama_bank: 'Rekening tidak tersedia - hapus centang / pilih ulang'}});
  for (const bank of rows) {
    const label = document.createElement('label');
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.value = String(bank.id);
    input.checked = ids.includes(String(bank.id));
    input.disabled = busy;
    const text = document.createElement('span');
    text.textContent = [bank.values.nama_bank, bank.values.no_rekening, bank.values.nama_perusahaan].filter(Boolean).join(' / ');
    label.append(input, text);
    bankOptions.append(label);
  }
  if (!rows.length) bankOptions.textContent = 'Belum ada rekening. Tambahkan melalui Data Bank.';
}

function updateBankSelection(ids) {
  if (!ids.length && currentBankIds().length) {
    form.elements.namedItem('rekening_pembayaran').value = '';
  }
  bankSelect.value = JSON.stringify(ids);
  form.elements.namedItem('selected_bank_id').value = '';
  draftChanged();
}

bankOptions?.addEventListener('change', event => {
  if (busy || !event.target.matches('input[type="checkbox"]')) return;
  const ids = [...bankOptions.querySelectorAll('input:checked')].map(input => input.value);
  if (ids.length > 50) { event.target.checked = false; message('Pilih maksimal 50 rekening.', true); return; }
  updateBankSelection(ids);
});

document.getElementById('billing-bank-select-all')?.addEventListener('click', () => {
  if (busy || revision === null) return;
  const ids = directory.banks.map(bank => String(bank.id));
  if (ids.length > 50) { message('Pilih maksimal 50 rekening.', true); return; }
  if (!ids.length) return;
  renderBankOptions(ids);
  updateBankSelection(ids);
});

document.getElementById('billing-bank-clear-all')?.addEventListener('click', () => {
  if (busy || revision === null || !currentBankIds().length) return;
  renderBankOptions([]);
  updateBankSelection([]);
});

function taxAddressOptions() {
  return directory.taxes.flatMap(row => [
    {id: `${row.id}:npwp`, taxLabel: 'Alamat NPWP', values: {...row.values, alamat_pajak: row.values.alamat_npwp || ''}},
    {id: `${row.id}:nitku`, taxLabel: 'Alamat NITKU / IDTKU', values: {...row.values, alamat_pajak: row.values.alamat_nitku_idtku || ''}}
  ]);
}

function updateDirectoryOptions(selection = null) {
  if (taxCompanySelect) {
    const id = String(selection?.taxCompany ?? taxCompanySelect.value);
    fillDirectoryOptions(taxCompanySelect, taxAddressOptions().filter(row =>
      row.values.alamat_pajak?.trim() || String(row.id) === id),
      row => [row.values.nama_perusahaan, row.taxLabel, row.values.alamat_pajak].filter(Boolean).join(' / '),
      id, 'Alamat pajak tidak tersedia - pilih ulang');
    taxCompanySelect.options[0].textContent = 'Pilih alamat pajak';
  }
  if (bankSelect) {
    const ids = selection?.banks ?? currentBankIds();
    bankSelect.value = JSON.stringify(ids);
    renderBankOptions(ids);
  }
  const values = selection || {company: companySelect.value, sender: senderSelect.value, recipient: recipientSelect.value};
  const selected = Object.fromEntries(Object.entries(values).map(([key, value]) => [key, String(value || '')]));
  const company = recordById(directory.companies, selected.company);
  fillDirectoryOptions(companySelect, directory.companies, companyLabel, selected.company, 'Perusahaan tidak tersedia — pilih ulang / Isi manual');
  fillDirectoryOptions(senderSelect, directory.employees, employeeLabel, selected.sender, 'Karyawan pengirim tidak tersedia — pilih ulang / Isi manual');
  fillDirectoryOptions(recipientSelect, directory.employees, employeeLabel,
    selected.recipient, 'Karyawan penerima tidak tersedia — pilih ulang / Isi manual');
  const recipientIds = selection?.recipients?.map(String) || currentRecipientIds();
  if (recipientIdsField) recipientIdsField.value = JSON.stringify(recipientIds);
  recipientSelect.value = recipientIds[0] || '';
  renderRecipientSignerOptions(recipientIds);
}

function recipientEmployeeContact(record, company) {
  if (!record) return '';
  const name = (record.values.nama || '').trim();
  const phone = (record.values.no_tlf || '').trim();
  return [name, phone].filter(Boolean).join(' - ');
}

function confirmationEmployeeContact(record) {
  if (!record) return '';
  const [job, company, name, phone] = ['jabatan', 'nama_customer', 'nama', 'no_tlf']
    .map(key => (record.values[key] || '').trim());
  const heading = [job, company].filter(Boolean).join(' – ');
  const person = [name ? `u.p. ${name}` : '', phone ? `(HP: ${phone})` : ''].filter(Boolean).join(' ');
  return [heading, person].filter(Boolean).join('\n');
}

function appendSummary(target, label, value) {
  const item = document.createElement('div');
  const heading = document.createElement('span');
  const text = document.createElement('strong');
  heading.textContent = label;
  text.textContent = value || '—';
  item.append(heading, text);
  target.append(item);
}

function syncDirectoryFields() {
  if (invoiceDocument) recipientSelect.value = '';
  const company = recordById(directory.companies, companySelect.value);
  const invoiceIssuer = invoiceDocument
    ? directory.companies.find(record => normalized(record.values.nama_customer) === normalized(invoiceIssuerName))
    : null;
  const sender = recordById(directory.employees, senderSelect.value);
  const recipientIds = currentRecipientIds();
  const candidates = recipientIds.map(id => recordById(directory.employees, id));
  const recipients = candidates.filter(Boolean);
  const candidate = candidates[0] || null;
  const recipient = recipients[0] || null;
  directoryErrors = [];
  if (companySelect.value && !company) directoryErrors.push('Perusahaan yang dipilih sudah tidak tersedia. Pilih ulang atau pilih Isi manual.');
  if (senderSelect.value && !sender) directoryErrors.push('Karyawan pengirim sudah tidak tersedia. Pilih ulang atau pilih Isi manual.');
  if (candidates.some(item => !item)) directoryErrors.push('Karyawan penerima sudah tidak tersedia. Pilih ulang atau pilih Isi manual.');
  const bound = new Set();
  const bankIds = currentBankIds();
  if (bankIds.length) {
    const banks = bankIds.map(id => recordById(directory.banks, id));
    if (banks.some(bank => !bank)) directoryErrors.push('Rekening bank sudah tidak tersedia. Pilih kembali dari Data Bank.');
    const groups = new Map();
    for (const bank of banks.filter(Boolean)) {
      const values = bank.values;
      const owner = (values.nama_perusahaan || '').trim();
      if (!groups.has(owner)) groups.set(owner, []);
      const bankName = (values.nama_bank || '').trim().split(/\s+(?:kantor\s+cabang|cabang|kcp|kc)\b/i)[0];
      groups.get(owner).push([bankName, values.no_rekening?.trim()].filter(Boolean).join(' : '));
    }
    form.elements.namedItem('rekening_pembayaran').value = [...groups].flatMap(([owner, accounts]) =>
      [owner ? `Rekening a/n. ${owner}` : 'Rekening pembayaran:', ...accounts.map(account => `- ${account}`)]).join('\n');
    bound.add('rekening_pembayaran');
  }
  function bind(selected, record, mapping) {
    if (!selected) return;
    for (const [field, source] of Object.entries(mapping)) {
      const input = form.elements.namedItem(field);
      if (input) { input.value = record?.values[source] || ''; bound.add(field); }
    }
  }
  bind(companySelect.value, company, companyFields);
  const taxCompany = taxCompanySelect ? recordById(taxAddressOptions(), taxCompanySelect.value) : null;
  if (taxCompanySelect) {
    if (taxCompanySelect.value && (!taxCompany || !taxCompany.values.alamat_pajak.trim())) directoryErrors.push('Alamat pajak yang dipilih sudah tidak tersedia. Pilih ulang dari Data Perpajakan.');
    form.elements.namedItem('alamat').value = taxCompany?.values.alamat_pajak || '';
    bound.add('alamat');
  }
  bind(senderSelect.value, sender, senderFields);
  if (recipientIds.length) {
    for (const [field, source] of Object.entries(recipientFields)) {
      form.elements.namedItem(field).value = recipients.map(item => item.values[source] || '').join('\n');
      bound.add(field);
    }
  }
  const invoiceIssuerAddress = invoiceIssuer?.values.alamat?.trim();
  if (invoiceIssuerAddress) {
    const addressField = form.elements.namedItem('alamat_perusahaan');
    if (addressField) {
      addressField.value = invoiceIssuerAddress;
      bound.add('alamat_perusahaan');
    }
  }
  for (const [name, role] of Object.entries(contactRoles)) {
    const mode = form.elements.namedItem(role.mode).value || role.follow;
    const independent = mode === 'employee';
    const selected = independent ? form.elements.namedItem(role.selected).value
      : mode === role.follow ? (name === 'confirmation' ? senderSelect.value : recipientIds[0] || '') : '';
    let employee = independent ? recordById(directory.employees, selected)
      : name === 'confirmation' ? sender : recipient;
    let contactError = '';
    if (independent && !employee) {
      contactError = `Karyawan kontak ${name === 'confirmation' ? 'konfirmasi' : 'penerima'} yang dipilih sudah tidak tersedia. Pilih ulang, Ikuti penandatangan, atau Isi manual.`;
    }
    if (contactError) directoryErrors.push(contactError);
    if (selected || independent) {
      if (name === 'confirmation') bind(true, employee, confirmationFields);
      form.elements.namedItem(role.field).value = name === 'confirmation'
        ? confirmationEmployeeContact(employee)
        : (independent ? recipientEmployeeContact(employee, company)
          : recipients.map(item => recipientEmployeeContact(item, company)).join('\n'));
      bound.add(role.field);
    }
    role.summary.replaceChildren();
    const source = mode === 'manual' ? 'Isi manual' : independent ? 'Karyawan tersendiri' : 'Ikuti penandatangan';
    appendSummary(role.summary, 'Sumber kontak', source);
    if (selected || independent) appendSummary(role.summary, 'Karyawan', employee ? employeeLabel(employee) : 'Tidak tersedia / tidak sesuai');
    else if (mode !== 'manual') appendSummary(role.summary, 'Karyawan', 'Belum dipilih; kontak dapat diisi manual.');
    role.summary.classList.toggle('is-error', Boolean(contactError));
  }
  for (const input of form.elements) if (input.name && 'readOnly' in input) {
    input.readOnly = bound.has(input.name) || permanentReadonly.has(input.name);
  }
  directorySummary.replaceChildren();
  if (companySelect.value) {
    appendSummary(directorySummary, 'Perusahaan penerima', company ? companyLabel(company) : 'Tidak tersedia');
    if (!invoiceDocument) appendSummary(directorySummary, 'Alamat perusahaan', company?.values.alamat);
    appendSummary(directorySummary, 'Proyek / alamat proyek', company ? [company.values.nama_project, company.values.alamat_project].filter(Boolean).join(' · ') : '');
  }
  if (invoiceDocument) {
    appendSummary(directorySummary, 'Alamat pajak terpilih', taxCompany?.values.alamat_pajak);
    appendSummary(directorySummary, 'Alamat pengirim invoice', invoiceIssuerAddress
      ? `${invoiceIssuerName} — diambil dari Data Perusahaan`
      : 'Data perusahaan PT Semen Indonesia belum ditemukan; alamat dapat diisi manual.');
  }
  for (const [label, selected, employee] of [['Pengirim', senderSelect.value, sender], ['Penerima', recipientIds[0] || '', recipient]]) {
    if (!selected) continue;
    appendSummary(directorySummary, `Karyawan ${label.toLowerCase()}`, employee ? employeeLabel(employee) : 'Tidak tersedia');
    appendSummary(directorySummary, `${label} — status bekerja / E-sign`, employee ? [employee.values.status_bekerja, employee.values.status_esign].filter(Boolean).join(' / ') : '');
    appendSummary(directorySummary, `${label} — referensi spesimen`, employee?.values.spesimen);
  }
  if (!companySelect.value && !senderSelect.value && !recipientSelect.value) {
    const note = document.createElement('p');
    note.textContent = 'Pilih data perusahaan dan karyawan untuk mengisi dokumen secara otomatis. Isian manual tetap dapat digunakan.';
    directorySummary.append(note);
  }
  const errors = [...directoryErrors, ...(directoryFailure ? [directoryFailure] : [])];
  directoryStatus.textContent = errors.length ? errors.join(' ') : directoryBusy ? 'Menyinkronkan database…'
    : directoryLoaded ? `Database tersinkron. ${directory.companies.length} perusahaan · ${directory.employees.length} karyawan. Perubahan isian lain tetap tersimpan di layar.` : 'Memuat database…';
  directoryStatus.classList.toggle('is-error', errors.length > 0);
  if (contactDialog.open) renderContactOptions();
  renderConfirmationSourceOptions();
  updateDirectoryControls();
}

function draftChanged() {
  dirty = true;
  window.sigSetUnsavedChanges?.('billing-document', true);
  message('Ada perubahan belum disimpan. Klik Simpan draf.');
  updatePreview();
}

function pickerOption(value, heading, detail, selected, choose) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'billing-picker-option';
  button.setAttribute('aria-pressed', String(selected));
  const title = document.createElement('strong');
  title.textContent = heading;
  button.append(title);
  if (detail) {
    const description = document.createElement('span');
    description.textContent = detail;
    button.append(description);
  }
  button.addEventListener('click', () => choose(value));
  return button;
}

function renderPlaceOptions() {
  const query = normalized(placeSearch.value);
  const matches = places.filter(place => normalized(place).includes(query));
  const selected = normalized(form.elements.namedItem('tempat_surat')?.value);
  placeOptions.replaceChildren();
  for (const place of matches) {
    const button = pickerOption(place, place, '', normalized(place) === selected, choosePlace);
    button.dataset.place = place;
    placeOptions.append(button);
  }
  placeStatus.textContent = placeFailure || (placeSaving ? 'Menyimpan kota…' : placeLoading ? 'Memuat daftar kota…'
    : matches.length ? `${matches.length} kota tersedia.` : 'Kota tidak ditemukan. Tambahkan kota baru di bawah.');
  placeStatus.classList.toggle('is-error', Boolean(placeFailure));
  updateDirectoryControls();
}

function choosePlace(place) {
  const input = form.elements.namedItem('tempat_surat');
  if (!input || busy || placeSaving || revision === null) return;
  input.value = place;
  draftChanged();
  placeDialog.close();
}

async function openPlacePicker() {
  if (!placePickerButton || busy || placeSaving || revision === null || placeDialog.open) return;
  const request = ++placeRequest;
  placeSearch.value = '';
  placeCustom.value = '';
  placeFailure = '';
  placeLoading = true;
  renderPlaceOptions();
  placeDialog.showModal();
  placeSearch.focus();
  try {
    const result = await readResponse(await fetch(workspace.dataset.placesUrl, {cache: 'no-store'}));
    if (request === placeRequest) places = result.places;
  } catch (error) {
    if (request === placeRequest) placeFailure = `Daftar kota belum dapat dimuat: ${error.message}`;
  } finally {
    if (request === placeRequest) {
      placeLoading = false;
      renderPlaceOptions();
    }
  }
}

async function savePlace() {
  if (busy || placeSaving || placeLoading || revision === null || !placeDialog.open) return;
  const name = placeCustom.value.trim();
  if (!name) {
    placeFailure = 'Isi nama kota baru terlebih dahulu.';
    renderPlaceOptions();
    placeCustom.focus();
    return;
  }
  // A late list response must never replace the list returned by this write.
  ++placeRequest;
  placeSaving = true;
  placeFailure = '';
  renderPlaceOptions();
  const data = new FormData();
  data.set('csrf', workspace.dataset.csrf);
  data.set('name', name);
  let savedPlace = null;
  try {
    const result = await readResponse(await fetch(workspace.dataset.placeSaveUrl, {method: 'POST', body: data}));
    places = result.places;
    savedPlace = places.find(place => normalized(place) === normalized(name)) || name;
  } catch (error) {
    placeFailure = error.message;
  } finally {
    placeSaving = false;
    renderPlaceOptions();
  }
  if (savedPlace !== null) choosePlace(savedPlace);
}

function renderContactOptions() {
  const role = contactRoles[activeContactRole];
  if (!role) return;
  const company = recordById(directory.companies, companySelect.value);
  const query = normalized(contactSearch.value);
  const matches = directory.employees.filter(employee =>
    normalized(Object.values(employee.values).join(' ')).includes(query));
  const independent = form.elements.namedItem(role.mode).value === 'employee';
  const selected = form.elements.namedItem(role.selected).value;
  contactOptions.replaceChildren();
  for (const employee of matches) {
    const id = String(employee.id);
    const lines = activeContactRole === 'confirmation'
      ? confirmationEmployeeContact(employee).split('\n')
      : [recipientEmployeeContact(employee, company)];
    const multiRecipient = activeContactRole === 'recipient';
    const button = pickerOption(id, lines[0] || `Karyawan #${id}`, lines.slice(1).join('\n'),
      multiRecipient ? selectedRecipientContacts.has(id) : independent && selected === id,
      multiRecipient ? toggleRecipientContact : chooseEmployeeContact);
    button.dataset.employeeId = id;
    contactOptions.append(button);
  }
  contactFollowButton.setAttribute('aria-pressed', String(form.elements.namedItem(role.mode).value === role.follow));
  contactManualButton.setAttribute('aria-pressed', String(form.elements.namedItem(role.mode).value === 'manual'));
  const multiRecipient = activeContactRole === 'recipient';
  recipientMultiHint.hidden = !multiRecipient;
  contactApplyButton.hidden = !multiRecipient;
  if (multiRecipient) contactApplyButton.textContent = `Terapkan pilihan (${selectedRecipientContacts.size})`;
  contactStatus.textContent = directoryFailure || (directoryBusy ? 'Menyinkronkan database…'
    : matches.length ? `${matches.length} karyawan tersedia.`
      : query ? 'Karyawan tidak ditemukan. Ubah pencarian atau pilih sumber kontak lain.'
        : 'Belum ada karyawan yang sesuai. Tambahkan data melalui Data Karyawan atau pilih Isi manual.');
  contactStatus.classList.toggle('is-error', Boolean(directoryFailure));
  updateDirectoryControls();
}

function openContactPicker(name) {
  if (busy || placeSaving || directoryBusy || revision === null || contactDialog.open) return;
  activeContactRole = name;
  selectedRecipientContacts = new Set();
  const confirmation = name === 'confirmation';
  document.getElementById('billing-contact-picker-title').textContent = confirmation
    ? 'Pilih kontak konfirmasi dari Data Karyawan' : 'Pilih kontak penerima dari Data Karyawan';
  document.getElementById('billing-contact-picker-description').textContent = confirmation
    ? 'Pilih petugas untuk mengisi unit / jabatan, perusahaan, nama, dan nomor HP secara otomatis. Petugas dapat berbeda dari penandatangan.'
    : 'Pilih dari Data Karyawan untuk mengisi nama dan nomor telepon penerima secara otomatis. Gunakan pencarian untuk menemukan karyawan.';
  contactSearch.value = '';
  renderContactOptions();
  contactDialog.showModal();
  contactSearch.focus();
}

function toggleRecipientContact(id) {
  if (activeContactRole !== 'recipient' || busy || directoryBusy) return;
  const key = String(id);
  if (selectedRecipientContacts.has(key)) selectedRecipientContacts.delete(key);
  else selectedRecipientContacts.add(key);
  renderContactOptions();
}

function applyRecipientContacts() {
  if (activeContactRole !== 'recipient' || busy || directoryBusy || revision === null) return;
  const company = recordById(directory.companies, companySelect.value);
  const contacts = [...selectedRecipientContacts]
    .map(id => recordById(directory.employees, id))
    .filter(Boolean).map(employee => recipientEmployeeContact(employee, company)).filter(Boolean);
  if (!contacts.length) return;
  form.elements.namedItem('recipient_contact_mode').value = 'manual';
  form.elements.namedItem('selected_recipient_contact_employee_id').value = '';
  form.elements.namedItem('kontak_penerima').value = contacts.join('\n');
  draftChanged();
  contactDialog.close();
}

function chooseEmployeeContact(id) {
  const role = contactRoles[activeContactRole];
  if (!role || busy || placeSaving || directoryBusy || revision === null) return;
  const employee = recordById(directory.employees, id);
  if (!employee) {
    renderContactOptions();
    return;
  }
  form.elements.namedItem(role.mode).value = 'employee';
  form.elements.namedItem(role.selected).value = id;
  draftChanged();
  contactDialog.close();
}

function chooseContactMode(mode) {
  const role = contactRoles[activeContactRole];
  if (!role || busy || placeSaving || directoryBusy || revision === null) return;
  form.elements.namedItem(role.mode).value = mode === 'manual' ? 'manual' : role.follow;
  form.elements.namedItem(role.selected).value = '';
  if (mode === 'manual' && activeContactRole === 'confirmation') {
    for (const field of Object.keys(confirmationFields)) form.elements.namedItem(field).value = '';
  }
  draftChanged();
  contactDialog.close();
}

async function refreshDirectory(manual = false) {
  if (busy || directoryBusy || revision === null || (!manual && document.hidden)) return;
  directoryBusy = true;
  syncDirectoryFields();
  try {
    const result = await readResponse(await fetch(workspace.dataset.directoryUrl, {cache: 'no-store'}));
    acceptDirectoryCatalog(result);
    directoryFailure = '';
    updateDirectoryOptions();
    updatePreview();
  } catch (error) {
    directoryFailure = `Database belum dapat disinkronkan: ${error.message} Klik Sinkronkan database untuk mencoba lagi.`;
  } finally {
    directoryBusy = false;
    syncDirectoryFields();
  }
}

function fields() {
  const values = Object.fromEntries([...form.elements].filter(input => input.name)
    .map(input => [input.name, input.value]));
  if (usesNdoSource) {
    const ids = [...invoiceSelect.selectedOptions].map(option => option.value).filter(Boolean);
    values.selected_invoice_id = ids[0] || '';
    values.selected_invoice_ids = JSON.stringify(ids);
  }
  return values;
}

function wrapAddress(value, maximum = 40) {
  const rawLines = String(value || '').split(/\r?\n/);
  if (rawLines.length === 1) {
    const line = rawLines[0].trim().replace(/\s+/g, ' ');
    const firstComma = line.indexOf(',');
    const industrialArea = line.toLowerCase().indexOf('kawasan industri');
    if (firstComma >= 0 && industrialArea > firstComma) {
      const first = line.slice(0, firstComma).trim() + ',';
      const middle = line.slice(firstComma + 1, industrialArea).replace(/[ ,]+$/, '').trim();
      const last = line.slice(industrialArea).trim();
      if (middle && last) return [first, middle, last].join('\n');
    }
  }
  const lines = [];
  for (const sourceLine of rawLines) {
    const words = sourceLine.trim().split(/\s+/).filter(Boolean);
    let line = '';
    for (const word of words) {
      if (line && line.length + 1 + word.length > maximum) {
        lines.push(line);
        line = word;
      } else line = line ? `${line} ${word}` : word;
    }
    if (line) lines.push(line);
  }
  return lines.join('\n');
}

function addManualAttachmentRow(value = '') {
  if (!manualAttachmentBody || manualAttachmentBody.querySelectorAll('[data-manual-attachment]').length >= MAX_MANUAL_ATTACHMENTS) return;
  const rowNumber = 7 + manualAttachmentBody.querySelectorAll('[data-manual-attachment]').length;
  const row = document.createElement('tr');
  row.dataset.manualAttachment = '';
  const number = document.createElement('td');
  number.textContent = String(rowNumber);
  const description = document.createElement('td');
  const input = document.createElement('input');
  input.type = 'text';
  input.maxLength = 200;
  input.value = value;
  input.setAttribute('aria-label', `Nama lampiran tambahan ${rowNumber}`);
  input.placeholder = 'Isi nama dokumen';
  input.addEventListener('input', () => {
    syncManualAttachmentField();
    draftChanged();
    updateDirectoryControls();
  });
  const editor = document.createElement('div');
  editor.className = 'billing-attachment-editor';
  const remove = document.createElement('button');
  remove.type = 'button';
  remove.className = 'outline billing-attachment-delete';
  remove.textContent = 'Hapus';
  remove.setAttribute('aria-label', `Hapus baris lampiran tambahan ${rowNumber}`);
  remove.addEventListener('click', () => {
    if (busy || revision === null) return;
    const rows = [...manualAttachmentBody.querySelectorAll('[data-manual-attachment]')];
    const index = rows.indexOf(row);
    row.remove();
    renumberManualAttachments();
    syncManualAttachmentField();
    draftChanged();
    updateDirectoryControls();
    const remainingRows = [...manualAttachmentBody.querySelectorAll('[data-manual-attachment]')];
    (remainingRows[Math.min(index, remainingRows.length - 1)]?.querySelector('input') || manualAttachmentButton)?.focus();
  });
  editor.append(input, remove);
  description.append(editor);
  const original = document.createElement('td');
  original.textContent = '1';
  const copy = document.createElement('td');
  copy.textContent = '—';
  row.append(number, description, original, copy);
  manualAttachmentBody.append(row);
  renumberManualAttachments();
}

function renumberManualAttachments() {
  manualAttachmentBody?.querySelectorAll('[data-manual-attachment]').forEach((row, index) => {
    const rowNumber = 7 + index;
    row.cells[0].textContent = String(rowNumber);
    row.querySelector('input')?.setAttribute('aria-label', `Nama lampiran tambahan ${rowNumber}`);
    row.querySelector('.billing-attachment-delete')?.setAttribute('aria-label', `Hapus baris lampiran tambahan ${rowNumber}`);
  });
}

function syncManualAttachmentField() {
  if (!manualAttachmentField || !manualAttachmentBody) return;
  manualAttachmentField.value = [...manualAttachmentBody.querySelectorAll('[data-manual-attachment] input')]
    .map(item => item.value.trim()).filter(Boolean).join('\n');
}

function renderManualAttachments() {
  if (!manualAttachmentBody || !manualAttachmentField) return;
  manualAttachmentBody.querySelectorAll('[data-manual-attachment]').forEach(row => row.remove());
  for (const value of manualAttachmentField.value.split('\n').map(item => item.trim()).filter(Boolean)) {
    addManualAttachmentRow(value);
  }
}

function additionalTerms() {
  return [...additionalTermList.querySelectorAll('[data-additional-term]')].map(row => ({
    judul: row.querySelector('.billing-term-title').value.trim(),
    isi: row.querySelector('.billing-term-body').value.trim()
  })).filter(term => term.judul || term.isi);
}

function syncAdditionalTermField() {
  if (additionalTermField && additionalTermList) additionalTermField.value = JSON.stringify(additionalTerms());
}

function addAdditionalTermRow(term = {judul: '', isi: ''}, editing = false) {
  if (!additionalTermList || additionalTermList.querySelectorAll('[data-additional-term]').length >= MAX_ADDITIONAL_TERMS) return;
  const row = document.createElement('li');
  row.className = 'billing-manual-term';
  row.dataset.additionalTerm = '';
  const editor = document.createElement('div');
  editor.className = 'billing-term-editor';
  const title = document.createElement('textarea');
  title.rows = 1;
  title.className = 'billing-term-title';
  title.maxLength = 120;
  title.placeholder = 'Judul ketentuan';
  title.value = term.judul || '';
  title.readOnly = !editing;
  const body = document.createElement('textarea');
  body.className = 'billing-term-body';
  body.maxLength = 600;
  body.rows = 2;
  body.placeholder = 'Isi ketentuan tambahan';
  body.value = term.isi || '';
  body.readOnly = !editing;
  const edit = document.createElement('button');
  edit.type = 'button';
  edit.className = 'outline billing-term-edit';
  edit.textContent = editing ? 'Selesai' : 'Edit';
  const remove = document.createElement('button');
  remove.type = 'button';
  remove.className = 'outline billing-term-delete';
  remove.textContent = 'Hapus';
  edit.addEventListener('click', () => {
    if (busy || revision === null) return;
    const willEdit = title.readOnly;
    title.readOnly = !willEdit;
    body.readOnly = !willEdit;
    edit.textContent = willEdit ? 'Selesai' : 'Edit';
    if (willEdit) title.focus();
    else {
      syncAdditionalTermField();
      draftChanged();
    }
  });
  for (const input of [title, body]) input.addEventListener('input', () => {
    if (input === title) fitTermTitle(title);
    syncAdditionalTermField();
    draftChanged();
  });
  remove.addEventListener('click', () => {
    if (busy || revision === null) return;
    row.remove();
    syncAdditionalTermField();
    draftChanged();
    updateDirectoryControls();
    additionalTermButton?.focus();
  });
  const actions = document.createElement('div');
  actions.className = 'billing-term-actions';
  actions.append(edit, remove);
  editor.append(title, body, actions);
  row.append(editor);
  additionalTermList.append(row);
  fitTermTitle(title);
  syncAdditionalTermField();
}

function fitTermTitle(title) {
  title.style.height = 'auto';
  title.style.height = `${title.scrollHeight}px`;
}

function renderAdditionalTerms() {
  if (!additionalTermField || !additionalTermList) return;
  additionalTermList.querySelectorAll('[data-additional-term]').forEach(row => row.remove());
  let terms = [];
  try { terms = JSON.parse(additionalTermField.value || '[]'); } catch { terms = []; }
  if (!Array.isArray(terms) || !terms.length) terms = DEFAULT_COVER_TERMS;
  for (const term of terms) addAdditionalTermRow(term, false);
  syncAdditionalTermField();
}

function selectedInvoiceIds() {
  return usesNdoSource ? [...invoiceSelect.selectedOptions].map(option => option.value).filter(Boolean)
    : invoiceSelect.value ? [invoiceSelect.value] : [];
}

function combineSelectedInvoices(items) {
  if (!items.length) return null;
  if (items.length === 1) return items[0];
  const combined = {...items[0]};
  const uniqueText = ['invoice', 'spb', 'soldto', 'nomor_surat_npo',
    'nomor_bap', 'nomor_baop', 'nomor_bastb', 'tpp_fp', 'jenis_material', 'spesifikasi'];
  for (const key of uniqueText) {
    const values = [...new Set(items.flatMap(item => String(item[key] || '').split(/\r?\n/)
      .map(value => value.trim()).filter(Boolean)))];
    combined[key] = values.join('\n');
  }
  const references = [];
  const seenNdos = new Set();
  for (const item of items) {
    const ndo = String(item.nomor_surat_npo || item.id || '');
    if (seenNdos.has(ndo)) continue;
    seenNdos.add(ndo);
    for (const reference of String(item.no_referensi || '').split(/\r?\n/)) {
      const value = reference.trim();
      if (value) references.push(value);
    }
  }
  combined.no_referensi = references.join('\n');
  combined.faktur_pajak = items.find(item => item.faktur_pajak)?.faktur_pajak || '';
  combined.tanggal_faktur_pajak = items.find(item => item.tanggal_faktur_pajak)?.tanggal_faktur_pajak || '';
  combined.bulan_release = items.find(item => item.bulan_release)?.bulan_release || '';
  combined.periode_display = items.find(item => item.periode_display)?.periode_display
    || combined.bulan_release || '';
  const poReferences = new Map();
  for (const reference of items.flatMap(item => item.po_references || [])) {
    const number = String(reference.number || '').trim();
    if (!number) continue;
    const existing = poReferences.get(number);
    const billedQuantity = reference.billed_quantity;
    const receivable = reference.nilai_piutang ?? '';
    const combinedBilledQuantity = !existing
      ? billedQuantity ?? ''
      : existing.billed_quantity !== '' && existing.billed_quantity != null
        && billedQuantity !== '' && billedQuantity != null
        ? (Number(existing.billed_quantity) + Number(billedQuantity)).toFixed(6).replace(/\.?0+$/, '')
        : '';
    poReferences.set(number, {
      number,
      date: reference.date || existing?.date || '',
      harga_per_ton: reference.harga_per_ton ?? '',
      nilai_piutang: !existing ? receivable
        : existing.nilai_piutang !== '' && receivable !== ''
          ? (Number(existing.nilai_piutang) + Number(receivable)).toFixed(2)
          : '',
      billed_quantity: combinedBilledQuantity,
        remaining_quantity: reference.remaining_quantity !== '' && reference.remaining_quantity != null
          ? reference.remaining_quantity : existing?.remaining_quantity ?? ''
    });
  }
  combined.po_references = [...poReferences.values()];
  for (const key of ['quantity', 'sisa_quantity', 'harga_jual', 'dpp', 'ppn', 'nilai_piutang']) {
    combined[key] = items.reduce((sum, item) => sum + (Number(item[key]) || 0), 0).toFixed(6).replace(/\.?0+$/, '');
  }
  const quantity = Number(combined.quantity) || 0;
  combined.harga_per_ton = quantity
    ? (items.reduce((sum, item) => sum + (Number(item.harga_jual) || 0), 0) / quantity).toFixed(6).replace(/\.?0+$/, '')
    : '0';
  combined.pricing_status = items.every(item => item.pricing_status === 'ready') ? 'ready' : 'missing';
  combined.terbilang = terbilangRupiah(combined.nilai_piutang);
  combined.amount_options = {};
  for (const mode of ['', 'original', 'down', 'up']) {
    const optionRows = items.map(item => item.amount_options?.[mode] || item.amount_options?.original || {});
    const option = {};
    for (const key of ['harga_jual', 'dpp', 'ppn', 'nilai_piutang']) {
      option[key] = optionRows.reduce((sum, item) => sum + (Number(item[key]) || 0), 0).toFixed(2);
    }
    option.terbilang = terbilangRupiah(option.nilai_piutang);
    combined.amount_options[mode] = option;
  }
  return combined;
}

function selectedInvoice() {
  const ids = selectedInvoiceIds();
  const key = ids.join(',');
  if (usesNdoSource && key && key === resolvedSelectionKey && resolvedSelectedInvoice) return resolvedSelectedInvoice;
  return combineSelectedInvoices(ids.map(id => invoices.find(invoice => String(invoice.id) === id)).filter(Boolean));
}

function renderNdoOptions(selectedIds = selectedInvoiceIds()) {
  if (!ndoOptions) return;
  const selected = new Set(selectedIds.map(String));
  ndoOptions.replaceChildren();
  for (const option of [...invoiceSelect.options].filter(item => item.value)) {
    const label = document.createElement('label');
    label.className = 'billing-ndo-option';
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    checkbox.checked = selected.has(option.value);
    checkbox.disabled = busy || revision === null;
    const text = document.createElement('span');
    text.textContent = option.textContent;
    label.append(checkbox, text);
    checkbox.addEventListener('change', () => {
      option.selected = checkbox.checked;
      resolvedSelectedInvoice = null;
      resolvedSelectionKey = '';
      invoiceSelect.dispatchEvent(new Event('change', {bubbles: true}));
      renderNdoOptions();
    });
    ndoOptions.append(label);
  }
  if (ndoSelectionSummary) {
    ndoSelectionSummary.textContent = selected.size
      ? `${selected.size} Nomor NDO dipilih. Nilai teks yang sama akan ditampilkan satu kali.`
      : 'Pilih satu atau beberapa Nomor NDO.';
  }
}

function numberText(value, money = false, maximumPlaces = 2) {
  if (value === '' || value === undefined || value === null) return '—';
  const [whole, fraction = ''] = String(value).split('.');
  const decimal = fraction.slice(0, maximumPlaces).replace(/0+$/, '').padEnd(money ? 2 : 0, '0');
  return `${money ? 'Rp ' : ''}${whole.replace(/\B(?=(\d{3})+(?!\d))/g, '.')}${decimal ? `,${decimal}` : ''}`;
}

function terbilangInteger(value) {
  const number = BigInt(value);
  const units = ['', 'satu', 'dua', 'tiga', 'empat', 'lima', 'enam', 'tujuh', 'delapan', 'sembilan', 'sepuluh', 'sebelas'];
  if (number === 0n) return '';
  if (number < 12n) return units[Number(number)];
  if (number < 20n) return `${terbilangInteger(number - 10n)} belas`;
  if (number < 100n) return `${terbilangInteger(number / 10n)} puluh ${terbilangInteger(number % 10n)}`.trim();
  if (number < 200n) return `seratus ${terbilangInteger(number - 100n)}`.trim();
  if (number < 1000n) return `${terbilangInteger(number / 100n)} ratus ${terbilangInteger(number % 100n)}`.trim();
  if (number < 2000n) return `seribu ${terbilangInteger(number - 1000n)}`.trim();
  for (const [scale, name] of [[1000000000000000n, 'kuadriliun'], [1000000000000n, 'triliun'],
    [1000000000n, 'miliar'], [1000000n, 'juta'], [1000n, 'ribu']]) {
    if (number >= scale) return `${terbilangInteger(number / scale)} ${name} ${terbilangInteger(number % scale)}`.trim();
  }
  return '';
}

function terbilangRupiah(value) {
  const [wholeText = '0', fractionText = ''] = String(value || '0').split('.');
  const whole = BigInt(wholeText || '0');
  const fraction = `${fractionText}00`;
  let cents = BigInt(fraction.slice(0, 2) || '0');
  if (Number(fraction[2] || '0') >= 5) cents += 1n;
  const roundedWhole = whole + cents / 100n;
  cents %= 100n;
  const titleCase = text => text.split(' ').filter(Boolean)
    .map(word => word[0].toLocaleUpperCase() + word.slice(1)).join(' ');
  const rupiah = `${titleCase(terbilangInteger(roundedWhole) || 'nol')} Rupiah`;
  return cents ? `${rupiah} ${titleCase(terbilangInteger(cents))} Sen` : rupiah;
}

function rupiah(value, maximumPlaces = 2) {
  return numberText(value, true, maximumPlaces);
}

function formattedDate(value) {
  const date = value ? new Date(`${value}T00:00:00`) : null;
  return date && Number.isFinite(date.getTime())
    ? date.toLocaleDateString('id-ID', {day: 'numeric', month: 'long', year: 'numeric'}) : '—';
}

function invoiceThreePoLines(value) {
  const values = [];
  String(value || '').split(/[,;\r\n]+/).forEach((part) => {
    const po = part.trim();
    if (po && !values.includes(po)) values.push(po);
  });
  return values.join('\n');
}

function invoiceThreeReferenceLines(value) {
  const references = [];
  String(value || '').split(/[,;\r\n]+/).forEach((part) => {
    const reference = part.trim();
    if (reference) references.push(reference);
  });
  return references.join('\n');
}

function invoiceThreeSpecification(value) {
  return String(value || '').split(/\r?\n/)
    .filter(line => line.trim().replace(/\s+/g, ' ').toLocaleUpperCase() !== 'TYPE 1')
    .join('\n').trim();
}

function invoiceThreePoReferenceLines(invoice) {
  const references = invoice?.po_references || [];
  if (!references.length) return invoiceThreePoLines(invoice?.spb);
  return references.map((reference) => {
    const number = String(reference.number || '').trim();
    const date = reference.date ? ` tgl ${formattedDate(reference.date)}` : '';
    return `${number}${date}`;
  }).filter(Boolean).join('\n');
}

function syncSourceFields(invoice) {
  if (!sourcedIdentity) return;
  const number = form.elements.namedItem('nomor_surat');
  const period = form.elements.namedItem('periode');
  number.value = (workspace.dataset.kind === 'surat_pengantar' ? invoice?.nomor_surat_npo : invoice?.invoice) || '';
  period.value = invoice?.periode_display || invoice?.bulan_release || '';
  number.readOnly = true;
  period.readOnly = true;
  if (['e_invoice_2', 'e_invoice_3'].includes(workspace.dataset.kind)) {
    documentDateField.value = invoice?.tanggal_faktur_pajak || '';
  }
  if (dueDateField) dueDateField.value = invoice?.tanggal_jatuh_tempo || '';
}

function updateBapPreview(invoice, values) {
  const paper = workspace.querySelector('.billing-bap-paper');
  if (!paper) return;
  const dash = '—';
  const date = value => value ? formattedDate(value) : '';
  const set = (key, value) => { paper.querySelector(`[data-bap="${key}"]`).textContent = value || dash; };
  const title = values.judul_bap;
  set('title', title && title !== 'BAP' ? title : 'BERITA ACARA PEMBAYARAN');
  set('number', values.nomor_surat || invoice?.nomor_bap);
  set('baop', [values.nomor_baop || invoice?.nomor_baop, date(values.bap_tanggal_baop)].filter(Boolean).join(' — '));
  set('period', values.bap_periode_baop || invoice?.periode_display);
  set('description', values.uraian_bap || 'Sesuai Purchase Order dan Berita Acara Opname Pekerjaan tersebut, PIHAK KEDUA berhak menerima pembayaran dari PIHAK KESATU sebagai berikut:');
  set('signature-date', [values.tempat_surat, date(values.tanggal_surat)].filter(Boolean).join(', '));
  const po = paper.querySelector('[data-bap-po]');
  po.replaceChildren();
  for (const reference of invoice?.po_references || []) {
    const startDate = date(reference.date);
    const endDate = date(values.bap_akhir_po);
    for (const [label, value] of [
      ['No PO', reference.number], ['Tgl PO', startDate],
      ['Nilai PO', reference.nilai_total_po ? rupiah(reference.nilai_total_po) : ''],
      ['Periode PO', endDate ? `${startDate || dash} s.d. ${endDate}` : ''],
    ]) {
      const term = document.createElement('dt');
      const detail = document.createElement('dd');
      term.textContent = label;
      detail.textContent = value || dash;
      po.append(term, detail);
    }
  }
  const cents = value => {
    const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(String(value || ''));
    return match ? BigInt(match[1]) * 100n + BigInt((match[2] || '').padEnd(2, '0')) : 0n;
  };
  const decimal = amount => {
    const absolute = amount < 0n ? -amount : amount;
    return `${amount < 0n ? '-' : ''}${absolute / 100n}.${String(absolute % 100n).padStart(2, '0')}`;
  };
  const rate = (amount, numerator, denominator) => {
    const absolute = amount < 0n ? -amount : amount;
    const rounded = (absolute * numerator + denominator / 2n) / denominator;
    return amount < 0n ? -rounded : rounded;
  };
  const sale = cents(invoice?.harga_jual);
  const advance = cents(values.bap_uang_muka);
  const previous = cents(values.bap_sebelumnya);
  const retentionToDate = cents(values.bap_retensi_kumulatif);
  const previousRetention = cents(values.bap_retensi_lalu);
  const recoveryToDate = cents(values.bap_pengembalian_kumulatif);
  const previousRecovery = cents(values.bap_pengembalian_lalu);
  const retention = retentionToDate - previousRetention;
  const recovery = recoveryToDate - previousRecovery;
  const deductions = retention + recovery;
  const work = advance + sale;
  const net = work - deductions;
  const vat = rate(net, 11n, 100n);
  const gross = net + vat;
  const withholding = cents(values.bap_pph || invoice?.pph);
  const other = cents(values.bap_potongan_lain);
  const total = gross - withholding - other;
  const amounts = {
    advance, cumulative: previous + sale, previous, work,
    retention_to_date: retentionToDate, previous_retention: previousRetention, retention,
    recovery_to_date: recoveryToDate, previous_recovery: previousRecovery, recovery,
    deductions, net, dpp: rate(net, 11n, 12n), vat, gross, withholding, other, total,
  };
  for (const cell of paper.querySelectorAll('[data-bap-amount]')) {
    const amount = amounts[cell.dataset.bapAmount];
    cell.textContent = invoice && amount ? rupiah(decimal(amount)) : dash;
  }
  set('words', invoice ? (total < 0n ? 'Minus ' : '') + terbilangRupiah(decimal(total < 0n ? -total : total)) : '');
}

function updateBaopPreview(invoice, values) {
  const paper = workspace.querySelector('.billing-baop-paper');
  if (!paper) return;
  paper.querySelector('[data-baop-number]').textContent = values.nomor_surat || invoice?.nomor_baop || '—';
  paper.querySelector('[data-baop-po]').textContent =
    (invoice?.po_references || []).map(reference => reference.number).join('\n') || '—';
  const body = paper.querySelector('[data-baop-rows]');
  const footer = paper.querySelector('[data-baop-total]');
  body.replaceChildren();
  footer.replaceChildren();
  const rows = invoice?.baop_rows || [];
  if (!rows.length) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = 13;
    cell.textContent = invoice ? 'Rincian PO belum tersedia.' : 'Pilih data tagihan.';
    return;
  }
  for (const row of rows) {
    const line = body.insertRow();
    for (const value of row) line.insertCell().textContent = value;
  }
  if (invoice.baop_total) {
    const line = footer.insertRow();
    for (const value of invoice.baop_total) line.insertCell().textContent = value;
  }
}

function updatePreview() {
  const invoice = selectedInvoice();
  syncSourceFields(invoice);
  syncDirectoryFields();
  const values = fields();
  updateBapPreview(invoice, values);
  updateBaopPreview(invoice, values);
  for (const target of workspace.querySelectorAll('[data-doc]')) {
    const key = target.dataset.doc;
    target.textContent = values[key] || (key === 'periode' && !sourcedIdentity ? invoice?.periode_display || invoice?.bulan_release : '')
      || (key === 'judul_bap' ? 'BAP' : '')
      || (target.classList.contains('billing-letter-extra') ? '' : '—');
  }
  for (const target of workspace.querySelectorAll('[data-cover-address]')) {
    target.textContent = wrapAddress(values.alamat);
  }
  for (const target of workspace.querySelectorAll('.billing-invoice-one-recipient [data-doc="alamat"]')) {
    target.textContent = wrapAddress(values.alamat, 38) || '—';
  }
  for (const target of workspace.querySelectorAll('.invoice-three-recipient-grid [data-doc="alamat"]')) {
    target.textContent = wrapAddress(values.alamat, 58) || '—';
  }
  for (const target of workspace.querySelectorAll('[data-source]')) {
    const key = target.dataset.source;
    target.textContent = moneyFields.has(key)
      ? (key === 'harga_per_ton' && workspace.dataset.kind === 'e_invoice_3'
        ? rupiah(invoice?.[key], 6).replace(/^Rp\s*/, '')
        : rupiah(invoice?.[key], key === 'harga_per_ton' ? 6 : 2))
      : ['quantity', 'sisa_quantity'].includes(key) ? numberText(invoice?.[key], false, 6)
        : key === 'no_referensi' && workspace.dataset.kind === 'e_invoice_3'
          ? invoiceThreeReferenceLines(invoice?.[key] || invoice?.invoice) || '—'
        : key === 'spesifikasi' && workspace.dataset.kind === 'e_invoice_3'
          ? invoiceThreeSpecification(invoice?.[key])
        : invoice?.[key] || (key === 'no_referensi' ? invoice?.invoice : '') || '—';
  }
  for (const target of workspace.querySelectorAll('[data-po-references]')) {
    target.textContent = invoiceThreePoReferenceLines(invoice) || '—';
  }
  const rounding = form.elements.namedItem('pembulatan_nominal');
  const amounts = invoice?.amount_options?.[rounding?.value];
  for (const target of workspace.querySelectorAll('[data-invoice-amount]')) {
    target.textContent = rupiah(amounts?.[target.dataset.invoiceAmount]).replace(/^Rp /, '');
  }
  const invoiceWords = workspace.querySelector('[data-invoice-words]');
  if (invoiceWords) invoiceWords.textContent = amounts?.terbilang || '—';
  const introProject = String(values.nama_proyek || '').trim();
  const introSoldto = String(invoice?.soldto || '').trim();
  const introProjectField = workspace.querySelector('[data-cover-intro-project]');
  const introSoldtoField = workspace.querySelector('[data-cover-intro-soldto]');
  const introProjectWrap = workspace.querySelector('[data-cover-intro-project-wrap]');
  const introSoldtoWrap = workspace.querySelector('[data-cover-intro-soldto-wrap]');
  if (introProjectField) introProjectField.textContent = introProject;
  if (introSoldtoField) introSoldtoField.textContent = introSoldto;
  if (introProjectWrap) introProjectWrap.hidden = !introProject;
  if (introSoldtoWrap) introSoldtoWrap.hidden = !introSoldto;
  for (const target of workspace.querySelectorAll('[data-cover-project]')) {
    const project = String(values.nama_proyek || '').trim().replace(/\s+/g, ' ');
    const period = String(values.periode || invoice?.periode_display || '').trim().replace(/\s+/g, ' ');
    const projectPeriod = [project, period ? `Periode ${period}` : ''].filter(Boolean).join(' - ');
    target.textContent = projectPeriod || '—';
  }
  for (const target of workspace.querySelectorAll('[data-cover-amount]')) {
    target.textContent = amounts?.display_total || '—';
  }
  for (const target of workspace.querySelectorAll('[data-cover-terbilang]')) {
    target.textContent = amounts?.terbilang || '—';
  }
  for (const dateTarget of workspace.querySelectorAll('[data-doc-date]')) {
    const key = dateTarget.dataset.docDate || 'tanggal_surat';
    const value = values[key] || (key === 'tanggal_serah_terima' ? values.tanggal_surat : '');
    dateTarget.textContent = formattedDate(value);
  }
  for (const target of workspace.querySelectorAll('[data-signature-location]')) {
    const city = String(values.tempat_surat || '').trim();
    const date = values.tanggal_surat ? formattedDate(values.tanggal_surat) : '';
    target.textContent = [city, date].filter(Boolean).join(', ');
  }
  sourceSummary.replaceChildren();
  if (!invoice) {
    const note = document.createElement('p');
    note.textContent = invoiceSelect.value ? 'Data tagihan ini sudah tidak tersedia. Pilih data tagihan lain.'
      : presentationDocument ? 'Data tagihan opsional. Isi dokumen presentasi menggunakan data perusahaan dan karyawan.'
      : invoices.length ? 'Pilih tagihan untuk mengisi invoice, PO, SOLDTO, dan nilai tagihan secara otomatis.'
        : 'Belum ada data tagihan. Isi dan simpan data melalui Input Data Tagihan terlebih dahulu.';
    sourceSummary.append(note);
    return;
  }
  const poReceivables = (invoice.po_references || []).map(reference => ({
    number: reference.number, amount: reference.nilai_piutang ?? '',
  }));
  const totalPoReceivables = poReceivables.length && poReceivables.every(({amount}) => amount !== '')
    ? rupiah(poReceivables.reduce((total, {amount}) => total + Number(amount), 0))
    : '—';
  for (const [label, value] of [['Nomor Surat / NPO', invoice.nomor_surat_npo || '—'],
                              ['No. Kwitansi / Invoice', invoice.invoice || '—'],
                              ...(workspace.dataset.kind === 'e_invoice_3'
                                ? [['No Referensi', invoice.no_referensi || invoice.invoice || '—']] : []),
                              ['Nomor SPB/PO', invoiceThreePoReferenceLines(invoice) || '\u2014'],
                              ['Nomor Faktur Pajak', invoice.faktur_pajak || '—'],
                              ...(usesNdoSource ? [
                                ['Tanggal Faktur Pajak', formattedDate(invoice.tanggal_faktur_pajak)],
                                ['TOP (hari)', invoice.top || '—'],
                              ] : []),
                              ['Bulan Release / Periode', invoice.periode_display || invoice.bulan_release || '—'],
                              ['Quantity tagihan (ton)', numberText(invoice.quantity, false, 6)],
                              ...(usesNdoSource ? [
                                ['Sisa Quantity (ton)', numberText(invoice.sisa_quantity, false, 6)],
                                ['Sisa Quantity Toleransi (ton)', numberText(invoice.sisa_qty_toleransi, false, 6)],
                              ] : []),
                              ...(workspace.dataset.kind === 'e_invoice_3' ? [[
                                'Quantity tagihan per PO',
                                (invoice.po_references || []).map(reference =>
                                  `${reference.number}: ${reference.billed_quantity === '' || reference.billed_quantity == null
                                    ? '—' : numberText(reference.billed_quantity, false, 6)} ton`).join('\n') || '—'
                              ]] : []),
                              ...(workspace.dataset.kind === 'e_invoice_3' ? [[
                                'Sisa Quantity per PO',
                                (invoice.po_references || []).map(reference =>
                                  `${reference.number}: ${reference.remaining_quantity === '' || reference.remaining_quantity == null
                                    ? '—' : numberText(reference.remaining_quantity, false, 6)} ton`).join('\n') || '—'
                              ]] : []),
                              ['Harga Satuan PO / ton', rupiah(invoice.harga_per_ton, 6)],
                              ['Harga Jual', rupiah(invoice.harga_jual)],
                              ...(workspace.dataset.kind === 'e_invoice_3' ? [
                                ['Harga Satuan per PO / ton', (invoice.po_references || []).map(reference => {
                                  const unitPrice = reference.harga_per_ton;
                                  return `${reference.number}: ${unitPrice ? rupiah(unitPrice, 6) : '—'}`;
                                }).join('\n') || '—'],
                                ['Harga Jual per PO', (invoice.po_references || []).map(reference => {
                                  const unitPrice = reference.harga_per_ton;
                                  const quantity = reference.billed_quantity ?? '';
                                  const sale = unitPrice && quantity !== '' ? rupiah(Number(unitPrice) * Number(quantity)) : '—';
                                  return `${reference.number}: ${sale}`;
                                }).join('\n') || '—'],
                              ] : []),
                              ...(workspace.dataset.kind === 'e_invoice_3' ? [
                                ['Nilai Tagihan (SAP) per PO', poReceivables.map(({number, amount}) =>
                                  `${number}: ${amount === '' ? '—' : rupiah(amount)}`).join('\n') || '—'],
                                ['Total Nilai Tagihan (SAP)', totalPoReceivables],
                              ] : [['Nilai Tagihan (SAP)', rupiah(invoice.nilai_piutang)]])]) {
    const item = document.createElement('div');
    const heading = document.createElement('span');
    const text = document.createElement('strong');
    heading.textContent = label;
    const poList = label === 'Nomor SPB/PO' && workspace.dataset.kind === 'e_invoice_3';
    const poBreakdown = ['Quantity tagihan per PO', 'Sisa Quantity per PO',
      'Harga Satuan per PO / ton', 'Harga Jual per PO', 'Nilai Tagihan (SAP) per PO'].includes(label);
    text.textContent = poList ? invoiceThreePoLines(value) || '—' : value;
    if (poList || poBreakdown) text.classList.add('billing-invoice-three-po-list');
    item.append(heading, text);
    sourceSummary.append(item);
  }
  if (invoice.pricing_status !== 'ready') {
    const note = document.createElement('p');
    note.className = 'billing-source-warning';
    note.textContent = 'Harga sumber belum lengkap. Periksa Nomor SPB/PO dan Harga Satuan di Monitoring PO sebelum membuat PDF.';
    sourceSummary.append(note);
  }
  if (sourcedIdentity && (!form.elements.namedItem('nomor_surat').value || !invoice.bulan_release)) {
    const note = document.createElement('p');
    note.className = 'billing-source-warning';
    note.textContent = `Isi ${workspace.dataset.kind === 'surat_pengantar' ? 'Nomor Surat / NPO' : 'No. Kwitansi / Invoice'} dan Bulan Release melalui Input Data Tagihan.`;
    sourceSummary.append(note);
  }
}

async function readResponse(response) {
  if (response.redirected) throw new Error('Sesi berakhir. Muat ulang halaman dan masuk kembali.');
  if (!response.headers.get('content-type')?.includes('application/json')) {
    const document = new DOMParser().parseFromString(await response.text(), 'text/html');
    throw new Error(document.querySelector('main p, p')?.textContent || 'Dokumen tidak dapat diproses. Coba lagi.');
  }
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Dokumen tidak dapat diproses.');
  return result;
}

function applyState(state) {
  revision = state.revision;
  invoices = state.invoices;
  const placeholder = usesNdoSource ? 'Pilih Nomor NDO'
    : presentationDocument ? 'Tanpa data tagihan' : 'Pilih data tagihan';
  invoiceSelect.replaceChildren(new Option(placeholder, ''));
  for (const invoice of invoices) {
    if (usesNdoSource) {
      const ndo = invoice.nomor_surat_npo || 'Tanpa Nomor NDO';
      const reference = invoice.invoice || `Tagihan #${invoice.id}`;
      invoiceSelect.add(new Option(`${ndo} · ${reference}`, String(invoice.id)));
      continue;
    }
    invoiceSelect.add(new Option(`${invoice.invoice || `Tagihan #${invoice.id}`} · ${invoice.spb || 'Tanpa PO'}`, String(invoice.id)));
  }
  let selectedIds = [];
  if (usesNdoSource && state.fields.selected_invoice_ids) {
    try {
      const parsed = JSON.parse(state.fields.selected_invoice_ids);
      if (Array.isArray(parsed)) selectedIds = parsed.map(String);
    } catch (_) { selectedIds = []; }
  }
  if (!selectedIds.length && state.fields.selected_invoice_id) selectedIds = [String(state.fields.selected_invoice_id)];
  const selected = state.fields.selected_invoice_id || selectedIds[0];
  if (selected && !invoices.some(invoice => String(invoice.id) === String(selected))) {
    invoiceSelect.add(new Option('Tagihan tersimpan sudah tidak tersedia', String(selected)));
  }
  const resolved = state.resolved_fields || state.fields;
  if (state.directory) acceptDirectoryCatalog(state.directory);
  updateDirectoryOptions({company: state.fields.selected_company_id,
    taxCompany: state.fields.selected_tax_address,
    banks: state.fields.selected_bank_ids ? JSON.parse(state.fields.selected_bank_ids) : (state.fields.selected_bank_id ? [state.fields.selected_bank_id] : []),
    sender: state.fields.selected_sender_employee_id, recipient: state.fields.selected_recipient_employee_id,
    recipients: state.fields.selected_recipient_employee_ids ? JSON.parse(state.fields.selected_recipient_employee_ids)
      : (state.fields.selected_recipient_employee_id ? [state.fields.selected_recipient_employee_id] : [])});
  for (const input of form.elements) if (input.name) input.value = resolved[input.name] ?? state.fields[input.name] ?? '';
  if (workspace.dataset.kind === 'baop') form.elements.namedItem('nomor_surat').value = state.fields.nomor_surat;
  for (const option of invoiceSelect.options) option.selected = selectedIds.includes(option.value);
  if (!usesNdoSource && selected) invoiceSelect.value = String(selected);
  resolvedSelectedInvoice = state.selected_invoice || null;
  resolvedSelectionKey = selectedIds.join(',');
  renderNdoOptions(selectedIds);
  if (bankSelect) { bankSelect.value = JSON.stringify(currentBankIds()); renderBankOptions(currentBankIds()); }
  renderManualAttachments();
  renderAdditionalTerms();
  syncDirectoryFields();
  dirty = false;
  window.sigSetUnsavedChanges?.('billing-document', false);
  updatePreview();
}

function formData() {
  const data = new FormData();
  data.set('csrf', workspace.dataset.csrf);
  data.set('kind', workspace.dataset.kind);
  data.set('workspace', workspace.dataset.workspace || 'default');
  data.set('revision', String(revision));
  data.set('fields', JSON.stringify(fields()));
  return data;
}

async function load() {
  if (busy || placeSaving || (dirty && !window.confirm('Muat ulang dan batalkan perubahan draf yang belum disimpan?'))) return;
  workspace.setAttribute('data-skeleton-loading', '');
  setBusy(true);
  try {
    applyState(await readResponse(await fetch(workspace.dataset.url)));
    message(`Draf ${documentName} siap diedit. Klik Simpan draf untuk menyimpan perubahan.`);
  } catch (error) { message(error.message, true); }
  finally {
    workspace.removeAttribute('data-skeleton-loading');
    setBusy(false);
  }
}

placePickerButton?.addEventListener('click', openPlacePicker);
manualAttachmentButton?.addEventListener('click', () => {
  if (busy || revision === null) return;
  addManualAttachmentRow();
  manualAttachmentBody.querySelector('[data-manual-attachment]:last-child input')?.focus();
  updateDirectoryControls();
});
additionalTermButton?.addEventListener('click', () => {
  if (busy || revision === null) return;
  addAdditionalTermRow(undefined, true);
  additionalTermList.querySelector('[data-additional-term]:last-child input')?.focus();
  updateDirectoryControls();
});
placeSearch.addEventListener('input', renderPlaceOptions);
placeSaveButton.addEventListener('click', savePlace);
placeCustom.addEventListener('keydown', event => {
  if (event.key === 'Enter') { event.preventDefault(); savePlace(); }
});
for (const dialog of [placeDialog, contactDialog]) {
  for (const button of dialog.querySelectorAll('[data-close-picker]')) {
    button.addEventListener('click', () => dialog.close());
  }
  dialog.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    // Search inputs consume Escape to clear their text in Edge. Close the picker
    // on the first key press, while keeping an in-flight city write protected.
    event.preventDefault();
    if (dialog !== placeDialog || !placeSaving) dialog.close();
  });
}
placeDialog.addEventListener('cancel', event => { if (placeSaving) event.preventDefault(); });
placeDialog.addEventListener('close', () => {
  if (!placeDialog.open && !busy && !placePickerButton?.disabled) placePickerButton?.focus();
});
for (const [name, role] of Object.entries(contactRoles)) {
  role.button.addEventListener('click', () => openContactPicker(name));
}
contactSearch.addEventListener('input', renderContactOptions);
contactFollowButton.addEventListener('click', () => chooseContactMode('follow'));
contactManualButton.addEventListener('click', () => chooseContactMode('manual'));
contactApplyButton.addEventListener('click', applyRecipientContacts);
contactDialog.addEventListener('close', () => {
  if (contactDialog.open) return;
  const role = contactRoles[activeContactRole];
  activeContactRole = null;
  if (role && !busy && !role.button.disabled) role.button.focus();
});

form.addEventListener('submit', event => event.preventDefault());
function formChanged(event) {
  if (event.target.name === 'selected_invoice_id') {
    const invoice = selectedInvoice();
    if (workspace.dataset.kind === 'e_invoice_1') {
      documentDateField.value = invoice?.tanggal_faktur_pajak || '';
    }
    const period = form.elements.namedItem('periode');
    if (!sourcedIdentity && !period.value && invoice?.bulan_release) period.value = invoice.periode_display || invoice.bulan_release;
  }
  if ([companySelect, senderSelect, recipientSelect].includes(event.target)) updateDirectoryOptions();
  draftChanged();
}
form.addEventListener('input', formChanged);
form.addEventListener('change', event => { if (event.target.tagName === 'SELECT') formChanged(event); });

saveButton.addEventListener('click', async () => {
  if (busy || placeSaving || revision === null) return;
  const data = formData();
  setBusy(true);
  try {
    applyState(await readResponse(await fetch(workspace.dataset.saveUrl, {method: 'POST', body: data})));
    message(`Draf ${documentName} berhasil disimpan.`);
  } catch (error) { message(error.message, true); }
  finally { setBusy(false); }
});

const pdfLayout = document.getElementById('billing-pdf-layout');
const marginInputs = [...(pdfLayout?.querySelectorAll('input[type="number"]') || [])];
const centerHorizontal = pdfLayout?.querySelector('[name="pdf_center_horizontal"]');
const centerVertical = pdfLayout?.querySelector('[name="pdf_center_vertical"]');
const coverPages = workspace.querySelectorAll('.billing-cover-paper');
const pdfLayoutKey = `${workspace.dataset.workspace === 'wika' ? 'wika:' : ''}billing-pdf-layout:${workspace.dataset.kind}`;
const pdfLayoutStatus = pdfLayout?.querySelector('[data-pdf-layout-status]');

function updateCoverMargins() {
  if (!coverPages.length || !marginInputs.every(input => input.validity.valid)) return;
  const values = Object.fromEntries(marginInputs.map(input => [
    input.name.replace('pdf_margin_', ''), input.valueAsNumber,
  ]));
  if (centerHorizontal.checked) values.left = values.right = (values.left + values.right) / 2;
  values.bottom = Math.max(values.bottom, 22.93 + values.footer);
  for (const page of coverPages) {
    page.setAttribute('data-custom-layout', '');
    page.toggleAttribute('data-centered-vertical', centerVertical.checked);
    for (const [side, value] of Object.entries(values)) page.style.setProperty(`--cover-${side}`, `${value}mm`);
  }
}

pdfLayout?.addEventListener('input', updateCoverMargins);
if (pdfLayout) {
  try {
    const saved = JSON.parse(localStorage.getItem(pdfLayoutKey));
    if (saved) {
      for (const input of marginInputs) {
        input.value = typeof saved[input.name] === 'string' ? saved[input.name] : input.defaultValue;
        if (!input.validity.valid) input.value = input.defaultValue;
      }
      centerHorizontal.checked = saved.horizontal === true;
      centerVertical.checked = saved.vertical === true;
      updateCoverMargins();
    }
  } catch {
    // Keep the initial settings when browser storage is unavailable.
  }
}

pdfLayout?.querySelector('[data-save-pdf-layout]')?.addEventListener('click', () => {
  if (!marginInputs.every(input => input.reportValidity())) return;
  const values = Object.fromEntries(marginInputs.map(input => [input.name, input.value]));
  if (coverPages.length && Number(values.pdf_margin_top) - Number(values.pdf_margin_header) < 18) {
    pdfLayoutStatus.textContent = 'Margin atas harus minimal 18 mm lebih besar dari posisi header.';
    return;
  }
  try {
    localStorage.setItem(pdfLayoutKey, JSON.stringify({
      ...values, horizontal: centerHorizontal.checked, vertical: centerVertical.checked,
    }));
    pdfLayoutStatus.textContent = 'Pengaturan margin disimpan di browser ini.';
  } catch {
    pdfLayoutStatus.textContent = 'Browser tidak dapat menyimpan pengaturan margin.';
  }
});

pdfLayout?.querySelector('[data-reset-pdf-layout]')?.addEventListener('click', () => {
  for (const input of marginInputs) input.value = input.defaultValue;
  centerHorizontal.checked = centerVertical.checked = false;
  for (const page of coverPages) {
    page.removeAttribute('data-custom-layout');
    page.removeAttribute('data-centered-vertical');
  }
  try {
    localStorage.removeItem(pdfLayoutKey);
    pdfLayoutStatus.textContent = 'Margin dikembalikan ke pengaturan awal.';
  } catch {
    pdfLayoutStatus.textContent = 'Margin halaman ini sudah direset. Pengaturan tersimpan tidak dapat dihapus.';
  }
});

async function requestDocumentPdf(preview = false) {
  if (busy || placeSaving || revision === null || directoryBusy || directoryErrors.length || directoryFailure) return;
  const data = formData();
  for (const input of marginInputs) {
    if (!input.validity.valid) {
      pdfLayout.closest('details').open = true;
      input.focus();
      input.reportValidity();
      return;
    }
    if (input.value !== input.defaultValue) data.set(input.name, input.value);
  }
  for (const input of [centerHorizontal, centerVertical]) {
    if (input?.checked) data.set(input.name, input.value);
  }
  const previewTab = preview ? window.open('about:blank', '_blank') : null;
  if (preview && !previewTab) {
    message('Izinkan tab baru untuk membuka pratinjau PDF.', true);
    return;
  }
  if (previewTab) previewTab.opener = null;
  setBusy(true);
  let objectURL;
  try {
    const response = await fetch(workspace.dataset.pdfUrl, {method: 'POST', body: data});
    if (response.redirected) throw new Error('Sesi berakhir. Muat ulang halaman dan masuk kembali.');
    if (!response.ok || !response.headers.get('content-type')?.includes('application/pdf')) {
      await readResponse(response);
      throw new Error('PDF tidak dapat dibuat.');
    }
    objectURL = URL.createObjectURL(await response.blob());
    if (previewTab) {
      previewTab.location.replace(objectURL);
      return;
    }
    const link = document.createElement('a');
    link.href = objectURL;
    const fallback = `${workspace.dataset.kind}-${fields().tanggal_surat || new Date().toISOString().slice(0, 10)}.pdf`;
    const disposition = response.headers.get('content-disposition') || '';
    const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i);
    const plain = disposition.match(/filename="?([^";]+)"?/i);
    let filename = fallback;
    try { filename = encoded ? decodeURIComponent(encoded[1]) : plain?.[1] || fallback; } catch { filename = fallback; }
    link.download = filename.replace(/[\\/:*?"<>|\u0000-\u001f]/g, '-');
    document.body.append(link);
    link.click();
    link.remove();
    message(`PDF ${documentName} selesai diunduh.` + (dirty ? ' Draf belum disimpan.' : ''));
  } catch (error) {
    previewTab?.close();
    message(error.message, true);
  }
  finally {
    if (objectURL) setTimeout(() => URL.revokeObjectURL(objectURL), preview ? 60000 : 1000);
    setBusy(false);
  }
}

pdfButton?.addEventListener('click', () => requestDocumentPdf());
pdfLayout?.querySelector('[data-preview-pdf-layout]')?.addEventListener('click', () => requestDocumentPdf(true));

reloadButton.addEventListener('click', load);
viewButton?.addEventListener('click', () => {
  document.querySelector('.billing-document-preview-panel')?.scrollIntoView({behavior: 'smooth', block: 'start'});
});
printButton?.addEventListener('click', () => {
  if (busy || revision === null) return;
  window.print();
});
directoryRefreshButton.addEventListener('click', () => refreshDirectory(true));
window.addEventListener('focus', () => refreshDirectory());
document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshDirectory(); });
setInterval(() => refreshDirectory(), 15000);
window.addEventListener('beforeunload', event => {
  if (dirty && !window.sigNavigationApproved) { event.preventDefault(); event.returnValue = ''; }
});
load();
