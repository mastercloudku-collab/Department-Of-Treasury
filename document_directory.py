"""Resolve document recipients and signers from the live company worksheets."""
import json
import re
import unicodedata

from company_directory import directory_state
from po_balances import read_snapshot


COMPANY_FIELDS = {
    'penerima': 'nama_customer',
    'alamat': 'alamat',
    'nama_proyek': 'nama_project',
    'alamat_proyek': 'alamat_project',
    'lokasi_serah_terima': 'alamat_project',
}
SENDER_FIELDS = {
    'pengirim': 'nama',
    'jabatan_pengirim': 'jabatan',
    'alamat_perusahaan': 'alamat',
}
RECIPIENT_FIELDS = {
    'nama_penerima': 'nama',
    'jabatan_penerima': 'jabatan',
}
CONFIRMATION_FIELDS = {
    'nama_konfirmasi': 'nama',
    'jabatan_konfirmasi': 'jabatan',
    'perusahaan_konfirmasi': 'nama_customer',
    'telepon_konfirmasi': 'no_tlf',
    'email_konfirmasi': 'email',
}


def directory_catalog(db):
    """Expose both sheets and revisions from the same database snapshot."""
    with read_snapshot(db):
        companies = directory_state(db, 'perusahaan')
        employees = directory_state(db, 'karyawan')
        banks = directory_state(db, 'bank')
        taxes = directory_state(db, 'perpajakan')
        return {
            'companies': companies['rows'],
            'employees': employees['rows'],
            'banks': banks['rows'],
            'taxes': taxes['rows'],
            'revisions': {'perusahaan': companies['revision'],
                          'karyawan': employees['revision'], 'bank': banks['revision'],
                          'perpajakan': taxes['revision']},
        }


def association_key(value):
    """Compare names consistently without changing their displayed spelling."""
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', value)).strip().casefold()


def recipient_employee_contact(values, company=''):
    """Show only the recipient's name and telephone number from the live master."""
    parts = [values.get(key, '').strip() for key in ('nama', 'no_tlf')]
    return ' - '.join(value for value in parts if value)


def confirmation_employee_contact(values):
    """Build page-two contact lines from trimmed cells, omitting empty parts.

    Structured fields retain their original master text. Display contact lines
    trim the edges of each cell and omit empty contact lines.
    """
    job, company, name, phone = (
        values.get(key, '').strip()
        for key in ('jabatan', 'nama_customer', 'nama', 'no_tlf'))
    heading = ' – '.join(value for value in (job, company) if value)
    person = ' '.join(value for value in (
        'u.p. ' + name if name else '', '(HP: ' + phone + ')' if phone else '') if value)
    return '\n'.join(value for value in (heading, person) if value)


def resolve_document_directory(db, fields):
    """Return live rows and authoritative bound fields, including broken links."""
    directory = directory_catalog(db)
    selections, errors, resolved, role_errors = {}, [], {}, {}

    def error_for(role, message):
        errors.append(message)
        role_errors.setdefault(role, []).append(message)

    def selected_row(role, field, sheet, label):
        selected_id = fields.get(field, '')
        selected = next((row for row in directory[sheet]
                         if str(row['id']) == selected_id), None) if selected_id else None
        selections[role] = selected
        if selected_id and selected is None:
            error_for(role, f'Data {label} yang dipilih sudah tidak tersedia. '
                            'Pilih kembali dari Data Base.')
        return selected

    links = (
        ('company', 'selected_company_id', 'companies', COMPANY_FIELDS, 'perusahaan'),
        ('sender_employee', 'selected_sender_employee_id', 'employees', SENDER_FIELDS,
         'karyawan penandatangan'),
    )
    for name, field, sheet, mapping, label in links:
        selected_id = fields.get(field, '')
        selected = selected_row(name, field, sheet, label)
        if not selected_id:
            continue
        values = selected['values'] if selected else {}
        for target, source in mapping.items():
            resolved[target] = values.get(source, '')
    company = selections['company']
    raw_recipient_ids = fields.get('selected_recipient_employee_ids', '')
    if raw_recipient_ids:
        try:
            recipient_ids = json.loads(raw_recipient_ids)
        except (ValueError, TypeError):
            recipient_ids = []
    else:
        recipient_ids = [fields.get('selected_recipient_employee_id', '')] if fields.get('selected_recipient_employee_id') else []
    recipient_employees = [next((row for row in directory['employees'] if str(row['id']) == employee_id), None)
                           for employee_id in recipient_ids]
    selections['recipient_employee'] = recipient_employees[0] if recipient_employees else None
    if any(employee is None for employee in recipient_employees):
        error_for('recipient_employee', 'Data karyawan penerima yang dipilih sudah tidak tersedia. Pilih kembali dari Data Base.')
    # Recipient signers may belong to a different company or group from the
    # document recipient. The selected employee rows remain authoritative.
    valid_recipients = [employee for employee in recipient_employees if employee]
    if recipient_ids:
        resolved['nama_penerima'] = '\n'.join(employee['values'].get('nama', '') for employee in valid_recipients)
        resolved['jabatan_penerima'] = '\n'.join(employee['values'].get('jabatan', '') for employee in valid_recipients)
    confirmation = selected_row('confirmation_employee', 'selected_confirmation_employee_id',
                                'employees', 'karyawan kontak konfirmasi')
    recipient_contact = selected_row('recipient_contact_employee',
                                     'selected_recipient_contact_employee_id',
                                     'employees', 'karyawan kontak penerima')
    confirmation_mode = fields.get('confirmation_contact_mode', 'sender')
    recipient_mode = fields.get('recipient_contact_mode', 'recipient')
    if confirmation_mode in ('sender', 'employee'):
        source_field = ('selected_sender_employee_id' if confirmation_mode == 'sender'
                        else 'selected_confirmation_employee_id')
        source_row = selections['sender_employee'] if confirmation_mode == 'sender' else confirmation
        if fields.get(source_field):
            values = source_row['values'] if source_row else {}
            resolved.update({target: values.get(source, '')
                             for target, source in CONFIRMATION_FIELDS.items()})
            resolved['kontak_konfirmasi'] = confirmation_employee_contact(values)
    if recipient_mode == 'recipient' and recipient_ids:
        company_name = company['values'].get('nama_customer', '') if company else ''
        resolved['kontak_penerima'] = '\n'.join(recipient_employee_contact(item['values'], company_name)
                                                 for item in valid_recipients)
    elif recipient_mode == 'employee' and fields.get('selected_recipient_contact_employee_id'):
        values = recipient_contact['values'] if recipient_contact else {}
        company_name = company['values'].get('nama_customer', '') if company else ''
        resolved['kontak_penerima'] = recipient_employee_contact(values, company_name) if values else ''
    directory.update(selection=selections, errors=errors, role_errors=role_errors,
                     bound_fields=list(resolved))
    return directory, resolved
