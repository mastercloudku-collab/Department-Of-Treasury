"""Independent billing-document drafts and a source-backed cover-letter PDF."""
import io
import json
import re
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, localcontext
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from flask import request, send_file
from pypdf import PdfReader, PdfWriter, Transformation
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle
from reportlab.platypus.doctemplate import LayoutError

from database_items import parse_date
from invoice_items import MONEY_FIELDS, calculated_from_sale, make_state as invoice_state, money, parse_revision
from po_balances import normalize_po, read_snapshot, sheet_values
from document_directory import (association_key, directory_catalog,
                                resolve_document_directory)
from document_branding import (COMPANY_INVOICE_ADDRESS, draw_letterhead_footer,
                               draw_letterhead_logo, logo_drawing)
from document_picklists import init_document_picklists, register_document_picklists
from document_periods import MONTH_ALIASES, format_document_period


KINDS = {
    'surat_pengantar': 'Surat Pengantar (Wijaya Karya Beton)',
    'e_invoice_1': 'E - Invoice ( WIJAYA KARYA BETON )',
    'e_invoice_2': 'E -  Invoice ( ADHI PERSADA BETON )',
    'e_invoice_3': 'E - INVOICE (KARYA LOGISTIK NUSANTARA)',
    'bap': 'BAP (KARYA LOGISTIK NUSANTARA)',
    'baop': 'BAOP (KARYA LOGISTIK NUSANTARA)',
    'bastb': 'BASTB',
    'lampiran_bastb': 'Lampiran BASTB',
}
PRESENTATION_KINDS = {
    'dokumen_presentasi_skbdn': 'Dokumen Presentasi SKBDN',
    'dokumen_presentasi_bank': 'Dokumen Presentasi Bank',
}
WIKA_DOCUMENT_KINDS = {
    'wika_surat_pengantar': 'surat_pengantar',
    'wika_e_invoice': 'e_invoice_1',
    'wika_bap': 'bap',
    'wika_baop': 'baop',
    'wika_bastb': 'bastb',
    'wika_lampiran_bastb': 'lampiran_bastb',
}


def document_workspace(value):
    if value not in ('default', 'wika'):
        raise ValueError('Ruang kerja dokumen tidak valid.')
    return value
FIELD_LIMITS = {
    'pembulatan_nominal': 8,
    'selected_invoice_id': 20, 'selected_invoice_ids': 2200,
    'nomor_surat': 200, 'tanggal_surat': 10,
    'selected_company_id': 20, 'selected_sender_employee_id': 20,
    'selected_tax_company_id': 20,
    'selected_tax_address': 30,
    'selected_bank_id': 20,
    'selected_bank_ids': 2200,
    'selected_recipient_employee_id': 20,
    'selected_recipient_employee_ids': 2200,
    'selected_confirmation_employee_id': 20, 'selected_recipient_contact_employee_id': 20,
    'confirmation_contact_mode': 20, 'recipient_contact_mode': 20,
    'periode': 200, 'perihal': 300, 'penerima': 1000, 'alamat': 1500,
    'kontak_penerima': 1600, 'pengirim': 500, 'jabatan_pengirim': 500,
    'kontak_konfirmasi': 2600, 'catatan': 2000,
    'nama_konfirmasi': 500, 'jabatan_konfirmasi': 500, 'perusahaan_konfirmasi': 500,
    'telepon_konfirmasi': 500, 'email_konfirmasi': 500,
    'tanggal_jatuh_tempo': 10, 'termin_pembayaran_hari': 6,
    'termin_pembayaran_hari_manual': 4,
    'nomor_kontrak': 200, 'lokasi_serah_terima': 500,
    'tanggal_serah_terima': 10, 'nama_penerima': 500, 'jabatan_penerima': 500,
    'judul_bap': 200, 'uraian_bap': 2000,
    'nama_proyek': 500, 'alamat_proyek': 500, 'rekening_pembayaran': 20000,
    'alamat_perusahaan': 1000, 'tempat_surat': 200,
    'nama_bank': 500, 'alamat_bank': 1500, 'nomor_skbdn': 500,
    'nomor_bap': 500, 'nomor_baop': 500,
    'bap_akhir_po': 10, 'bap_tanggal_baop': 10, 'bap_periode_baop': 200,
    'bap_sebelumnya': 19, 'bap_uang_muka': 19,
    'bap_retensi_kumulatif': 19, 'bap_retensi_lalu': 19,
    'bap_pengembalian_kumulatif': 19, 'bap_pengembalian_lalu': 19,
    'bap_pph': 19, 'bap_potongan_lain': 19,
    'baop_pemeriksa_1': 200, 'baop_jabatan_1': 200,
    'baop_pemeriksa_2': 200, 'baop_jabatan_2': 200,
    'lampiran_tambahan': 1004,
    'ketentuan_surat': 8000,
}
MULTILINE = {'penerima', 'alamat', 'kontak_konfirmasi', 'catatan', 'uraian_bap',
             'rekening_pembayaran', 'alamat_perusahaan', 'alamat_bank',
             'nama_proyek', 'alamat_proyek', 'lokasi_serah_terima', 'pengirim',
             'jabatan_pengirim', 'nama_penerima', 'jabatan_penerima', 'kontak_penerima',
             'nama_konfirmasi', 'jabatan_konfirmasi', 'perusahaan_konfirmasi',
             'telepon_konfirmasi', 'email_konfirmasi', 'lampiran_tambahan',
             'ketentuan_surat'}
DEFAULT_COVER_TERMS = [
    {'judul': 'Transformasi Digital', 'isi': 'Dokumen tagihan dikirimkan secara elektronik melalui email dalam format digital (E-Invoice), mengurangi dokumen cetak dan mendukung proses administrasi yang efisien.'},
    {'judul': 'Keabsahan Verifikasi & E-Sign', 'isi': 'Dokumen dapat diverifikasi secara elektronik pada dokumen penerimaan dan Berita Acara Serah Terima Barang yang terlampir.'},
    {'judul': 'Bukti Potong PPh', 'isi': 'Mohon mengirimkan bukti potong PPh atas pembayaran tersebut kepada kami sesuai ketentuan yang berlaku.'},
    {'judul': 'Validasi Dokumen', 'isi': 'Gunakan dokumen digital asli untuk memeriksa tanda tangan elektronik dan kelengkapan lampiran.'},
]
DEFAULTS = {**dict.fromkeys(FIELD_LIMITS, ''),
            'perihal': 'Penyampaian Tagihan Digital (E-Invoice)', 'judul_bap': 'BAP',
            'confirmation_contact_mode': 'sender', 'recipient_contact_mode': 'recipient',
            'ketentuan_surat': json.dumps(DEFAULT_COVER_TERMS, ensure_ascii=False,
                                           separators=(',', ':'))}
MONTHS = ('Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
          'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember')
MAX_MANUAL_ATTACHMENT_ROWS = 5
MAX_MANUAL_ATTACHMENT_LENGTH = 200
MAX_COVER_TERM_ROWS = 10
MAX_COVER_TERM_TITLE_LENGTH = 120
MAX_COVER_TERM_TEXT_LENGTH = 600
DUE_DATE_TERMS = {'45', '60', '90', '120', '180'}
E_INVOICE3_ACCOUNT = ('BANK : Mandiri\nA/C : 140-006-661-4000\n'
                      'A/N : PT. SEMEN INDONESIA (Persero) Tbk')


def init_billing_document_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS billing_document_drafts (
        kind TEXT PRIMARY KEY, revision INTEGER NOT NULL,
        fields_json TEXT NOT NULL)''')
    init_document_picklists(db)


def document_kind(value):
    if value not in KINDS and value not in PRESENTATION_KINDS:
        raise ValueError('Jenis dokumen tagihan tidak tersedia.')
    return value


def normalize_fields(source):
    if not isinstance(source, dict) or set(source) - FIELD_LIMITS.keys():
        raise ValueError('Isi formulir dokumen tidak valid.')
    result = {}
    for field, maximum in FIELD_LIMITS.items():
        value = source.get(field, DEFAULTS[field])
        if field.startswith('selected_') and type(value) is int:
            value = str(value)
        if not isinstance(value, str):
            raise ValueError('Semua isian dokumen harus berupa teks.')
        value = value.replace('\r\n', '\n').strip()
        if (len(value) > maximum or
                re.search(r'[\x00-\x08\x0b-\x1f\x7f]', value) or
                (field not in MULTILINE and '\n' in value)):
            raise ValueError(f'Isian {field.replace("_", " ")} terlalu panjang atau mengandung karakter tidak valid.')
        result[field] = value
    if result['pembulatan_nominal'] not in ('', 'original', 'down', 'up'):
        raise ValueError('Pilihan pembulatan nominal tidak valid.')
    for field, label in (('selected_invoice_id', 'tagihan'),
                         ('selected_bank_id', 'rekening bank'),
                         ('selected_company_id', 'perusahaan'),
                         ('selected_tax_company_id', 'perusahaan alamat pajak'),
                         ('selected_sender_employee_id', 'karyawan penandatangan'),
                         ('selected_recipient_employee_id', 'karyawan penerima'),
                         ('selected_confirmation_employee_id', 'karyawan kontak konfirmasi'),
                         ('selected_recipient_contact_employee_id', 'karyawan kontak penerima')):
        selected = result[field]
        if selected and (not re.fullmatch(r'[1-9][0-9]{0,18}', selected)
                         or int(selected) > 2**63 - 1):
            raise ValueError(f'Pilihan {label} tidak valid. Pilih kembali data {label}.')
    tax_address = result['selected_tax_address']
    if tax_address:
        match = re.fullmatch(r'([1-9][0-9]{0,18}):(npwp|nitku)', tax_address)
        if match is None or int(match[1]) > 2**63 - 1:
            raise ValueError('Pilihan alamat pajak tidak valid. Pilih kembali dari Data Perpajakan.')
    selected_bank_ids(result)
    selected_recipient_employee_ids(result)
    for mode_field, inherited, selected_field, label in (
            ('confirmation_contact_mode', 'sender', 'selected_confirmation_employee_id',
             'kontak konfirmasi'),
            ('recipient_contact_mode', 'recipient', 'selected_recipient_contact_employee_id',
             'kontak penerima')):
        mode = result[mode_field]
        if mode not in (inherited, 'employee', 'manual'):
            raise ValueError(f'Sumber {label} tidak valid. Pilih kembali sumber kontak.')
        if (mode == 'employee') != bool(result[selected_field]):
            raise ValueError(f'Pilihan karyawan {label} tidak sesuai dengan sumber kontak.')
    term = result['termin_pembayaran_hari']
    manual_days = result['termin_pembayaran_hari_manual']
    if term == 'manual':
        if not re.fullmatch(r'[1-9][0-9]{0,3}', manual_days) or int(manual_days) > 3650:
            raise ValueError('Isi jumlah hari manual antara 1 dan 3650.')
        due_days = int(manual_days)
    elif term in DUE_DATE_TERMS:
        due_days = int(term)
        result['termin_pembayaran_hari_manual'] = ''
    elif term:
        raise ValueError('Pilih jangka waktu jatuh tempo yang tersedia atau Input manual.')
    else:
        due_days = None
        result['termin_pembayaran_hari_manual'] = ''
    for field in ('tanggal_surat', 'tanggal_serah_terima', 'tanggal_jatuh_tempo', 'bap_akhir_po', 'bap_tanggal_baop'):
        if not result[field]:
            continue
        try:
            parsed = date.fromisoformat(result[field])
        except ValueError as error:
            raise ValueError('Tanggal harus menggunakan format YYYY-MM-DD.') from error
        if parsed.isoformat() != result[field]:
            raise ValueError('Tanggal harus menggunakan format YYYY-MM-DD.')
    for field in ('bap_sebelumnya', 'bap_uang_muka', 'bap_retensi_kumulatif', 'bap_retensi_lalu',
                  'bap_pengembalian_kumulatif', 'bap_pengembalian_lalu', 'bap_pph', 'bap_potongan_lain'):
        if result[field] and not re.fullmatch(r'[0-9]{1,15}(?:\.[0-9]{1,2})?', result[field]):
            raise ValueError('Nominal BAP harus berupa angka tanpa pemisah ribuan dan maksimal dua desimal.')
    if due_days is not None and result['tanggal_surat']:
        try:
            result['tanggal_jatuh_tempo'] = (
                date.fromisoformat(result['tanggal_surat']) + timedelta(days=due_days)
            ).isoformat()
        except OverflowError as error:
            raise ValueError('Tanggal jatuh tempo berada di luar rentang tanggal yang didukung.') from error
    else:
        result['tanggal_jatuh_tempo'] = ''
    manual_attachments = [line.strip() for line in result['lampiran_tambahan'].splitlines() if line.strip()]
    if (len(manual_attachments) > MAX_MANUAL_ATTACHMENT_ROWS or
            any(len(line) > MAX_MANUAL_ATTACHMENT_LENGTH for line in manual_attachments)):
        raise ValueError('Lampiran tambahan maksimal 5 baris, dengan nama dokumen maksimal 200 karakter per baris.')
    result['lampiran_tambahan'] = '\n'.join(manual_attachments)
    try:
        cover_terms = json.loads(result['ketentuan_surat'] or '[]')
    except (ValueError, RecursionError) as error:
        raise ValueError('Baris ketentuan tambahan tidak valid. Muat ulang halaman lalu coba lagi.') from error
    if not isinstance(cover_terms, list) or len(cover_terms) > MAX_COVER_TERM_ROWS:
        raise ValueError('Ketentuan Surat Pengantar maksimal 10 baris.')
    normalized_terms = []
    for term in cover_terms:
        if not isinstance(term, dict) or set(term) != {'judul', 'isi'}:
            raise ValueError('Baris ketentuan tambahan tidak valid.')
        title, body = term['judul'], term['isi']
        if not isinstance(title, str) or not isinstance(body, str):
            raise ValueError('Judul dan isi ketentuan tambahan harus berupa teks.')
        title, body = ' '.join(title.split()), ' '.join(body.split())
        if (not title and not body) or len(title) > MAX_COVER_TERM_TITLE_LENGTH or len(body) > MAX_COVER_TERM_TEXT_LENGTH:
            raise ValueError('Judul ketentuan maksimal 120 karakter dan isinya maksimal 600 karakter.')
        normalized_terms.append({'judul': title, 'isi': body})
    result['ketentuan_surat'] = json.dumps(normalized_terms, ensure_ascii=False,
                                            separators=(',', ':'))
    return result


def form_fields():
    raw = request.form.get('fields', '')
    if len(raw) > 150_000:
        raise ValueError('Formulir dokumen terlalu besar.')
    try:
        decoded = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise ValueError('Formulir dokumen tidak valid. Muat ulang halaman lalu coba lagi.') from error
    return normalize_fields(decoded)


def parse_tax_invoice_date(value):
    parsed = parse_date(value)
    if parsed is not None or not isinstance(value, str):
        return parsed
    match = re.fullmatch(r'(\d{1,2})[\s./-]+([a-z]+|\d{1,2})[\s./-]+(\d{4}|\d{2})',
                         value.strip(), re.IGNORECASE)
    if not match:
        return None
    day, month_text, year = match.groups()
    month = int(month_text) if month_text.isdigit() else MONTH_ALIASES.get(month_text.casefold())
    if month is None:
        return None
    year = '20' + year if len(year) == 2 else year
    return parse_date(f'{year}-{month:02d}-{int(day):02d}')


def tax_invoice_due_date(tax_invoice_date, top):
    if tax_invoice_date is None or not re.fullmatch(r'[0-9]{1,9}', top):
        return ''
    try:
        return (tax_invoice_date + timedelta(days=int(top))).isoformat()
    except OverflowError:
        return ''


def source_invoices(db, workspace='default'):
    with read_snapshot(db):
        po_metadata = {}
        for values in sheet_values(db, 'po_ds_rows'):
            key = normalize_po(values.get('nomor_spb_po'))
            if key:
                group = po_metadata.setdefault(key, {'jenis_material': set(), 'spesifikasi': set(),
                                                     'top': set(), 'tanggal_spb_po': set()})
                for field in group:
                    value = str(values.get(field) or '').strip()
                    if field not in ('top', 'tanggal_spb_po') or value:
                        group[field].add(value)
        state = invoice_state(db, workspace)
        balances_by_po = {balance['key']: balance for balance in state['po_balances']}
        tax_details_by_ndo = {}
        for item in state['rows']:
            values = item['values']
            ndo = values.get('nomor_surat_npo') or values.get('nomor_surat') or ''
            ndo_key = re.sub(r'\s+', '', str(ndo)).casefold()
            if not ndo_key:
                continue
            details = tax_details_by_ndo.setdefault(
                ndo_key, {'faktur_pajak': '', 'tpp_fp': '', 'bulan_release': '',
                          'no_referensi': []})
            for field in ('faktur_pajak', 'tpp_fp', 'bulan_release'):
                value = str(values.get(field) or '').strip()
                if (value and not details[field]
                        and (field != 'tpp_fp' or parse_tax_invoice_date(value) is not None)):
                    details[field] = value
            for reference in re.split(r'[,;\r\n]+', str(values.get('no_referensi') or '')):
                reference = reference.strip()
                if reference:
                    details['no_referensi'].append(reference)
        invoices = []
        for row in state['rows']:
            values = row['values']
            ndo = values.get('nomor_surat_npo') or values.get('nomor_surat') or ''
            ndo_key = re.sub(r'\s+', '', str(ndo)).casefold()
            ndo_tax_details = tax_details_by_ndo.get(ndo_key, {})
            tax_invoice_number = (values.get('faktur_pajak') or
                                  ndo_tax_details.get('faktur_pajak', ''))
            tax_date_value = values.get('tpp_fp') or ''
            tax_invoice_date = parse_tax_invoice_date(tax_date_value)
            if tax_invoice_date is None:
                peer_tax_date = ndo_tax_details.get('tpp_fp', '')
                tax_invoice_date = parse_tax_invoice_date(peer_tax_date)
                if tax_invoice_date is not None:
                    tax_date_value = peer_tax_date
            release_month = values.get('bulan_release') or ndo_tax_details.get('bulan_release', '')
            references_for_ndo = ndo_tax_details.get('no_referensi', [])
            po_key = normalize_po(row['values'].get('spb'))
            group = po_metadata.get(po_key, {})
            invoice_number = row['values'].get('invoice') or ''
            bastb_number, substitutions = re.subn(r'/INV/', '/BASTB/', invoice_number,
                                                  count=1, flags=re.IGNORECASE)
            bap_number, bap_substitutions = re.subn(
                r'(?<![A-Z0-9])INV(?![A-Z0-9])', 'BAP', invoice_number,
                count=1, flags=re.IGNORECASE)
            baop_number, baop_substitutions = re.subn(
                r'(?<![A-Z0-9])INV(?![A-Z0-9])', 'BAOP', invoice_number,
                count=1, flags=re.IGNORECASE)
            metadata = {field: next(iter(group[field])) if len(group.get(field, ())) == 1 else ''
                        for field in ('jenis_material', 'spesifikasi', 'top', 'tanggal_spb_po')}
            allocations = row['values'].get('po_allocations')
            allocated_quantity = {}
            if isinstance(allocations, list) and allocations:
                allocated_quantity = {
                    normalize_po(item.get('number')): str(item.get('quantity') or '')
                    for item in allocations if isinstance(item, dict)
                }
            else:
                row_pos = [value.strip() for value in re.split(r'[,;\r\n]+', str(row['values'].get('spb') or ''))
                           if value.strip()]
                if len(row_pos) == 1:
                    allocated_quantity[normalize_po(row_pos[0])] = str(row['values'].get('quantity') or '')
            po_references = []
            for po_number in re.split(r'[,;\r\n]+', str(row['values'].get('spb') or '')):
                po_number = po_number.strip()
                if not po_number or any(item['number'] == po_number for item in po_references):
                    continue
                po_key = normalize_po(po_number)
                po_group = po_metadata.get(po_key, {})
                dates = po_group.get('tanggal_spb_po', set())
                po_balance = balances_by_po.get(po_key, {})
                quantity = allocated_quantity.get(po_key, '')
                unit_price = po_balance.get('harga_satuan', '') if po_balance.get('pricing_status') == 'ready' else ''
                receivable = ''
                po_total = ''
                if unit_price and po_balance.get('volume_po'):
                    with localcontext() as context:
                        context.prec = 60
                        po_total = money(Decimal(po_balance['volume_po']) * Decimal(unit_price) * Decimal('1.11'))
                if quantity != '' and unit_price:
                    with localcontext() as context:
                        context.prec = 60
                        sale = Decimal(quantity) * Decimal(unit_price)
                    receivable = money(calculated_from_sale(values, sale)['nilai_piutang'])
                po_references.append({'number': po_number,
                                      'date': next(iter(dates)) if len(dates) == 1 else '',
                                      'billed_quantity': quantity,
                                      'remaining_quantity': po_balance.get('sisa_po', ''),
                                      'harga_per_ton': unit_price,
                                      'volume_po': po_balance.get('volume_po', ''),
                                      **{name: next(iter(po_group[field])) if len(po_group.get(field, ())) == 1 else ''
                                         for name, field in (('material', 'jenis_material'), ('specification', 'spesifikasi'))},
                                      'nilai_total_po': po_total,
                                      'nilai_piutang': receivable})
            invoices.append({
                'id': row['id'],
                **{field: row['values'].get(field, '') for field in
                   ('invoice', 'no_referensi', 'spb', 'soldto', 'quantity', 'sisa_quantity', 'harga_per_ton')},
                'no_referensi': '\n'.join(references_for_ndo) or values.get('no_referensi', ''),
                'bulan_release': release_month,
                'faktur_pajak': tax_invoice_number,
                'tpp_fp': tax_date_value,
                'sisa_qty_toleransi': balances_by_po.get(po_key, {}).get('sisa_qty_toleransi', ''),
                'tanggal_faktur_pajak': tax_invoice_date.isoformat() if tax_invoice_date else '',
                'tanggal_jatuh_tempo': tax_invoice_due_date(tax_invoice_date, metadata['top']),
                'po_references': po_references,
                'nomor_bap': bap_number if bap_substitutions else '',
                'nomor_baop': baop_number if baop_substitutions else '',
                'nomor_bastb': bastb_number if substitutions else '',
                'nomor_surat_npo': (row['values'].get('nomor_surat_npo')
                                     or row['values'].get('nomor_surat', '')),
                'periode_display': format_document_period(row['values'].get('bulan_release', '')),
                **{field: row['computed'][field] for field in MONEY_FIELDS},
                **metadata, 'pricing_status': row['pricing_status'],
                'terbilang': terbilang_rupiah(row['computed']['nilai_piutang']),
                'invoice_terbilang': terbilang_rupiah(
                    whole_rupiah(row['computed']['nilai_piutang']), include_sen=False),
                'cover_terbilang': terbilang_rupiah(
                    whole_rupiah(row['computed']['nilai_piutang']), include_sen=False),
            })
        return invoices


def current_draft(db, kind, workspace='default'):
    draft_kind = f'wika:{kind}' if workspace == 'wika' else kind
    record = db.execute('SELECT revision,fields_json FROM billing_document_drafts WHERE kind=?',
                        (draft_kind,)).fetchone()
    if record is None:
        fields = dict(DEFAULTS)
        if kind in PRESENTATION_KINDS:
            fields['perihal'] = ('Presentasi dokumen SKBDN' if kind == 'dokumen_presentasi_skbdn'
                                else 'Presentasi dokumen bank')
        revision = 1
    else:
        revision = record['revision']
        saved_fields = json.loads(record['fields_json'])
        fields = {**DEFAULTS, **saved_fields}
    if kind == 'e_invoice_3':
        fields['rekening_pembayaran'] = E_INVOICE3_ACCOUNT
    # Drafts saved before the editable terms feature may contain an empty value.
    # Restore the four original rows instead of rendering a blank section.
    if not fields.get('ketentuan_surat') or fields['ketentuan_surat'] == '[]':
        fields['ketentuan_surat'] = DEFAULTS['ketentuan_surat']
    if (kind in ('e_invoice_1', 'e_invoice_2', 'e_invoice_3')
            and not fields['termin_pembayaran_hari']
            and fields['tanggal_surat'] and fields['tanggal_jatuh_tempo']):
        try:
            previous_days = (date.fromisoformat(fields['tanggal_jatuh_tempo'])
                             - date.fromisoformat(fields['tanggal_surat'])).days
        except (TypeError, ValueError):
            previous_days = 0
        if 1 <= previous_days <= 3650:
            fields['termin_pembayaran_hari'] = 'manual'
            fields['termin_pembayaran_hari_manual'] = str(previous_days)
    previous_invoice_address = ('Gedung South Quarter, Tower A Lantai 19-20, '
                                'Jl. R.A Kartini Kav. 8, Cilandak Barat, '
                                'Cilandak, Jakarta Selatan 12430')
    if (kind in ('e_invoice_1', 'e_invoice_2', 'e_invoice_3')
            and ' '.join(fields['alamat_perusahaan'].split()) in ('', previous_invoice_address)):
        fields['alamat_perusahaan'] = COMPANY_INVOICE_ADDRESS
    return revision, fields


def selected_bank_ids(fields):
    raw = fields.get('selected_bank_ids', '')
    if not raw:
        return [fields['selected_bank_id']] if fields.get('selected_bank_id') else []
    try:
        ids = json.loads(raw)
    except (ValueError, TypeError) as error:
        raise ValueError('Pilihan rekening bank tidak valid.') from error
    if (not isinstance(ids, list) or len(ids) > 50
            or any(not isinstance(value, str) or not re.fullmatch(r'[1-9][0-9]{0,18}', value)
                   or int(value) > 2**63 - 1 for value in ids)
            or len(ids) != len(set(ids))):
        raise ValueError('Pilih maksimal 50 rekening bank yang berbeda.')
    return ids


def selected_recipient_employee_ids(fields):
    """Return distinct recipient signer IDs, preserving legacy single selections."""
    raw = fields.get('selected_recipient_employee_ids', '')
    if not raw:
        return [fields['selected_recipient_employee_id']] if fields.get('selected_recipient_employee_id') else []
    try:
        ids = json.loads(raw)
    except (ValueError, TypeError) as error:
        raise ValueError('Pilihan karyawan penandatangan penerima tidak valid.') from error
    if (not isinstance(ids, list) or len(ids) > 20
            or any(not isinstance(value, str) or not re.fullmatch(r'[1-9][0-9]{0,18}', value)
                   or int(value) > 2**63 - 1 for value in ids)
            or len(ids) != len(set(ids))):
        raise ValueError('Pilih maksimal 20 karyawan penandatangan penerima yang berbeda.')
    return ids


def bank_payment_text(banks):
    groups = {}
    for bank in banks:
        values = bank['values']
        owner = values.get('nama_perusahaan', '').strip()
        groups.setdefault(owner, []).append(' : '.join(value for value in (
            re.split(r'\s+(?:kantor\s+cabang|cabang|kcp|kc)\b',
                     values.get('nama_bank', '').strip(), maxsplit=1, flags=re.IGNORECASE)[0],
            values.get('no_rekening', '').strip()) if value))
    return '\n'.join(line for owner, accounts in groups.items()
                     for line in [f'Rekening a/n. {owner}' if owner else 'Rekening pembayaran:',
                                  *['- ' + account for account in accounts]])


def invoice_amount_options(invoice):
    """Provide matching monetary values and total in words for preview and PDF."""
    amounts = {key: invoice[key] for key in ('harga_jual', 'dpp', 'ppn', 'nilai_piutang')}
    original = {**amounts, 'terbilang': invoice['terbilang']}
    options = {'': original, 'original': original}
    for mode, rounding in (('down', ROUND_FLOOR), ('up', ROUND_CEILING)):
        rounded = {key: str(Decimal(value).to_integral_value(rounding=rounding))
                   for key, value in amounts.items()}
        rounded['terbilang'] = terbilang_rupiah(rounded['nilai_piutang'], include_sen=False)
        options[mode] = rounded
    return options


def billing_source_filename(state):
    fields, invoice = state['fields'], state['selected_invoice']
    release = format_document_period(invoice.get('bulan_release', ''))
    month_name, _, year = release.partition(' ')
    month = MONTH_ALIASES.get(month_name.casefold())
    period = (f'{year}{month:02d}' if month and re.fullmatch(r'[0-9]{4}', year)
              else fields['tanggal_surat'][:7].replace('-', ''))

    def segment(value, fallback, limit):
        return re.sub(r'[^A-Z0-9]+', '_', value.upper()).strip('_')[:limit].rstrip('_') or fallback

    soldto = segment(invoice['soldto'], 'TANPA_SOLDTO', 24)
    po = segment(invoice['spb'], 'TANPA_NOMOR', 72)
    customer = segment(fields['penerima'], 'TANPA_CUSTOMER', 60)
    project = segment(fields.get('nama_proyek', ''), 'TANPA_PROYEK', 60)
    document = (f'PO_{po}_DOKUMEN_TAGIHAN' if state['kind'] == 'surat_pengantar'
                else f'DRAFT_INVOICE_PO_SPB_NO_{po}')
    return f'{period}_{soldto}_{document}_{customer}_{project}.pdf'


def selected_invoice_ids(fields):
    raw = fields.get('selected_invoice_ids', '')
    if raw:
        try:
            ids = json.loads(raw)
        except (TypeError, ValueError) as error:
            raise ValueError('Pilihan Nomor NDO tidak valid. Pilih kembali sumber tagihan.') from error
        if (not isinstance(ids, list) or len(ids) > 50
                or any(not isinstance(value, str) or not re.fullmatch(r'[1-9][0-9]{0,18}', value)
                       or int(value) > 2**63 - 1 for value in ids)
                or len(ids) != len(set(ids))):
            raise ValueError('Pilih maksimal 50 sumber tagihan yang berbeda untuk E - INVOICE (KARYA LOGISTIK NUSANTARA).')
        return ids
    return [fields['selected_invoice_id']] if fields.get('selected_invoice_id') else []


def combine_source_invoices(invoices):
    if len(invoices) < 2:
        return invoices[0] if invoices else None
    combined = dict(invoices[0])
    for field in ('invoice', 'no_referensi', 'spb', 'soldto', 'nomor_surat_npo', 'nomor_bap',
                  'nomor_baop', 'nomor_bastb', 'tpp_fp', 'jenis_material', 'spesifikasi'):
        values = []
        seen_ndos = set()
        for invoice in invoices:
            if field == 'no_referensi':
                ndo_key = str(invoice.get('nomor_surat_npo') or invoice.get('id') or '')
                if ndo_key in seen_ndos:
                    continue
                seen_ndos.add(ndo_key)
            for value in str(invoice.get(field) or '').splitlines():
                value = value.strip()
                if value and (field == 'no_referensi' or value not in values):
                    values.append(value)
        combined[field] = '\n'.join(values)
    for field in ('faktur_pajak', 'tanggal_faktur_pajak', 'tanggal_jatuh_tempo'):
        combined[field] = next((invoice.get(field) for invoice in invoices if invoice.get(field)), '')
    po_references = []
    for invoice in invoices:
        for reference in invoice.get('po_references', []):
            existing = next((item for item in po_references
                             if normalize_po(item['number']) == normalize_po(reference.get('number'))), None)
            if existing is None:
                po_references.append(dict(reference))
            else:
                if not existing.get('date') and reference.get('date'):
                    existing['date'] = reference['date']
                if existing.get('remaining_quantity') in (None, '') and reference.get('remaining_quantity') not in (None, ''):
                    existing['remaining_quantity'] = reference['remaining_quantity']
                current_quantity = existing.get('billed_quantity')
                next_quantity = reference.get('billed_quantity')
                if current_quantity not in (None, '') and next_quantity not in (None, ''):
                    existing['billed_quantity'] = format(
                        Decimal(str(current_quantity)) + Decimal(str(next_quantity)), 'f')
                else:
                    existing['billed_quantity'] = ''
                current_receivable = existing.get('nilai_piutang')
                next_receivable = reference.get('nilai_piutang')
                existing['nilai_piutang'] = (
                    format(Decimal(current_receivable) + Decimal(next_receivable), 'f')
                    if current_receivable and next_receivable else ''
                )
    combined['po_references'] = po_references
    combined['bulan_release'] = next((invoice.get('bulan_release') for invoice in invoices
                                      if invoice.get('bulan_release')), '')
    combined['periode_display'] = next((invoice.get('periode_display') for invoice in invoices
                                        if invoice.get('periode_display')),
                                       format_document_period(combined['bulan_release']))
    for field in ('quantity', 'sisa_quantity', 'harga_jual', 'dpp', 'ppn', 'nilai_piutang'):
        combined[field] = format(sum((Decimal(invoice.get(field) or '0') for invoice in invoices), Decimal(0)), 'f')
    quantity = Decimal(combined['quantity'] or '0')
    combined['harga_per_ton'] = (format(Decimal(combined['harga_jual']) / quantity, '.6f')
                                  if quantity else '0')
    combined['pricing_status'] = 'ready' if all(invoice['pricing_status'] == 'ready' for invoice in invoices) else 'missing'
    combined['terbilang'] = terbilang_rupiah(combined['nilai_piutang'], omit_zero_sen=True)
    combined['amount_options'] = invoice_amount_options(combined)
    for amounts in combined['amount_options'].values():
        amounts['terbilang'] = terbilang_rupiah(amounts['nilai_piutang'], omit_zero_sen=True)
    return combined


def document_state(db, kind, fields=None, workspace='default'):
    workspace = document_workspace(workspace)
    with read_snapshot(db):
        revision, stored = current_draft(db, kind, workspace)
        invoices = source_invoices(db, workspace)
        if kind == 'baop':
            from baop_document import add_opname_rows
            add_opname_rows(invoices, rupiah)
        if kind in ('surat_pengantar', 'e_invoice_1', 'e_invoice_2', 'e_invoice_3'):
            for invoice in invoices:
                options = invoice_amount_options(invoice)
                if kind == 'e_invoice_3':
                    for amounts in options.values():
                        amounts['terbilang'] = terbilang_rupiah(
                            amounts['nilai_piutang'], omit_zero_sen=True)
                if kind == 'surat_pengantar':
                    options[''] = {'nilai_piutang': str(whole_rupiah(invoice['nilai_piutang'])),
                                   'terbilang': invoice['cover_terbilang']}
                    for mode, amounts in options.items():
                        amounts['display_total'] = (rupiah(amounts['nilai_piutang']) if mode == 'original'
                                                    else cover_amount(amounts['nilai_piutang']))
                invoice['amount_options'] = options
        chosen = dict(stored if fields is None else fields)
        if kind in ('e_invoice_1', 'e_invoice_2', 'e_invoice_3') and not chosen.get('selected_invoice_id') and invoices:
            # An invoice document always has a source row. Select the first available row for a new draft.
            chosen['selected_invoice_id'] = str(invoices[0]['id'])
        if kind == 'e_invoice_3':
            ids = selected_invoice_ids(chosen)
            if not ids and invoices:
                ids = [str(invoices[0]['id'])]
            if ids:
                chosen['selected_invoice_id'] = ids[0]
            chosen['selected_invoice_ids'] = json.dumps(ids, separators=(',', ':'))
            invoice_map = {str(row['id']): row for row in invoices}
            selected_invoices = [invoice_map[value] for value in ids if value in invoice_map]
            selected = combine_source_invoices(selected_invoices)
        else:
            selected_invoices = [row for row in invoices if str(row['id']) == chosen['selected_invoice_id']]
            selected = selected_invoices[0] if selected_invoices else None
        resolved = dict(chosen)
        directory_input = ({**chosen, 'selected_recipient_employee_id': '',
                            'selected_recipient_employee_ids': ''}
                           if kind in ('e_invoice_1', 'e_invoice_2', 'e_invoice_3') else chosen)
        directory, directory_fields = resolve_document_directory(db, directory_input)
        bank_ids = selected_bank_ids(chosen) if kind == 'e_invoice_1' else []
        if bank_ids:
            bank_map = {str(row['id']): row for row in directory['banks']}
            banks = [bank_map[value] for value in bank_ids if value in bank_map]
            if len(banks) != len(bank_ids):
                directory['errors'].append('Rekening bank yang dipilih sudah tidak tersedia. Pilih kembali dari Data Bank.')
            directory_fields['rekening_pembayaran'] = bank_payment_text(banks)
            directory['bound_fields'].append('rekening_pembayaran')
        if kind in ('e_invoice_1', 'e_invoice_2', 'e_invoice_3'):
            tax_selection = chosen.get('selected_tax_address', '')
            tax_id, _, tax_type = tax_selection.partition(':')
            tax_record = next((row for row in directory['taxes'] if str(row['id']) == tax_id), None)
            tax_field = 'alamat_nitku_idtku' if tax_type == 'nitku' else 'alamat_npwp'
            directory_fields['alamat'] = (tax_record or {}).get('values', {}).get(tax_field, '')
            if 'alamat' not in directory['bound_fields']:
                directory['bound_fields'].append('alamat')
            if tax_selection and (not tax_record or not directory_fields['alamat'].strip()):
                directory['errors'].append('Alamat pajak yang dipilih sudah tidak tersedia. Pilih kembali dari Data Perpajakan.')
            directory_fields.pop('alamat_perusahaan', None)
            directory['bound_fields'] = [field for field in directory['bound_fields']
                                         if field != 'alamat_perusahaan']
            sender_company = next((row for row in directory['companies']
                                   if association_key(row['values'].get('nama_customer', ''))
                                   == association_key('PT Semen Indonesia (Persero) Tbk.')),
                                  None)
            sender_address = (sender_company or {}).get('values', {}).get('alamat', '').strip()
            if sender_address:
                resolved['alamat_perusahaan'] = sender_address
                directory['bound_fields'].append('alamat_perusahaan')
            else:
                resolved['alamat_perusahaan'] = (resolved['alamat_perusahaan']
                                                 or COMPANY_INVOICE_ADDRESS)
        resolved.update(directory_fields)
        if kind in ('bap', 'baop') and not resolved['nomor_surat']:
            resolved['nomor_surat'] = (selected or {}).get('nomor_' + kind, '')
        if kind in ('surat_pengantar', 'e_invoice_1', 'e_invoice_2', 'e_invoice_3'):
            resolved['nomor_surat'] = ((selected or {}).get('nomor_surat_npo', '')
                                       if kind == 'surat_pengantar' else
                                       (selected or {}).get('invoice', ''))
            resolved['periode'] = ((selected or {}).get('periode_display', '') if kind == 'e_invoice_3'
                                   else format_document_period((selected or {}).get('bulan_release', '')))
        if kind == 'e_invoice_1' and not resolved['tanggal_surat']:
            resolved['tanggal_surat'] = (selected or {}).get('tanggal_faktur_pajak', '')
        if kind in ('e_invoice_2', 'e_invoice_3'):
            resolved['tanggal_surat'] = (selected or {}).get('tanggal_faktur_pajak', '')
        if kind in ('e_invoice_1', 'e_invoice_2', 'e_invoice_3'):
            resolved['tanggal_jatuh_tempo'] = (selected or {}).get('tanggal_jatuh_tempo', '')
        return {'kind': kind, 'revision': revision, 'fields': chosen,
                'resolved_fields': resolved, 'invoices': invoices,
                'directory': directory,
                'selected_invoice': selected, 'selected_invoices': selected_invoices,
                'terbilang': selected['terbilang'] if selected else ''}


def validate_selection(state):
    if state['fields']['selected_invoice_id'] and state['selected_invoice'] is None:
        raise ValueError('Data tagihan yang dipilih sudah tidak tersedia. Pilih kembali data tagihan.')
    if state['kind'] == 'e_invoice_3' and len(state['selected_invoices']) != len(selected_invoice_ids(state['fields'])):
        raise ValueError('Satu atau beberapa sumber Nomor NDO sudah tidak tersedia. Pilih kembali sumber tagihan.')
    if state['directory']['errors']:
        raise ValueError(' '.join(state['directory']['errors']))


def validate_document(state):
    validate_selection(state)
    selected = state['selected_invoice']
    presentation = state['kind'] in PRESENTATION_KINDS
    if selected is None and not presentation:
        raise ValueError('Pilih data tagihan sebelum membuat PDF dokumen.')
    if (not presentation and (selected['pricing_status'] != 'ready' or Decimal(selected['quantity'] or '0') <= 0
            or not selected['invoice'])):
        raise ValueError('Lengkapi nomor invoice, quantity, dan sumber harga PO pada Input Data Tagihan sebelum membuat PDF.')
    if state['kind'] == 'surat_pengantar' and not selected['nomor_surat_npo']:
        raise ValueError('Lengkapi Nomor Surat/NPO pada Input Data Tagihan sebelum membuat PDF Surat Pengantar.')
    if state['kind'] in ('e_invoice_2', 'e_invoice_3') and not selected['tanggal_faktur_pajak']:
        raise ValueError('Isi tanggal faktur pajak yang valid di kolom TPP/FP pada Input Data Tagihan.')
    if state['kind'] == 'e_invoice_1' and not state['resolved_fields']['tanggal_surat']:
        raise ValueError('Isi tanggal faktur pajak yang valid di kolom TPP/FP pada Input Data Tagihan.')
    labels = {'tanggal_surat': 'Tanggal dokumen',
              'penerima': 'Penerima', 'pengirim': 'Nama penandatangan',
              'jabatan_pengirim': 'Jabatan penandatangan'}
    if state['kind'] not in ('surat_pengantar', 'e_invoice_1', 'e_invoice_2', 'e_invoice_3'):
        labels['nomor_surat'] = 'Nomor dokumen'
    missing = [label for field, label in labels.items() if not state['resolved_fields'][field].strip()]
    if missing:
        raise ValueError('Lengkapi isian: ' + ', '.join(missing) + '.')


def rupiah(value):
    number = Decimal(value)
    result = f'{number:,.2f}'.replace(',', '_').replace('.', ',').replace('_', '.')
    return 'Rp ' + result


def cover_amount(value):
    """Show the cover value rounded to a whole rupiah."""
    return 'Rp. ' + f'{whole_rupiah(value):,}'.replace(',', '.') + ',00'


def whole_rupiah(value):
    """Round a monetary value to the nearest whole rupiah, half up."""
    with localcontext() as context:
        context.prec = 60
        amount = Decimal(value)
        if not amount.is_finite() or amount < 0:
            raise ValueError('Nilai tagihan untuk pembulatan tidak valid.')
        return int(amount.quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def terbilang_rupiah(value, include_sen=True, omit_zero_sen=False):
    """Indonesian words from exact rounded cents; never convert through float."""
    with localcontext() as context:
        context.prec = 60
        number = Decimal(value)
        if not number.is_finite() or number < 0:
            raise ValueError('Nilai tagihan untuk terbilang tidak valid.')
        rounded = number.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        whole, cents = divmod(int(rounded * 100), 100)
    digits = ('', 'satu', 'dua', 'tiga', 'empat', 'lima', 'enam', 'tujuh',
              'delapan', 'sembilan', 'sepuluh', 'sebelas')

    def words(integer):
        if integer < 12:
            return digits[integer]
        if integer < 20:
            return words(integer - 10) + ' belas'
        if integer < 100:
            tens, units = divmod(integer, 10)
            return (words(tens) + ' puluh ' + words(units)).strip()
        if integer < 200:
            return ('seratus ' + words(integer - 100)).strip()
        if integer < 1000:
            hundreds, remainder = divmod(integer, 100)
            return (words(hundreds) + ' ratus ' + words(remainder)).strip()
        if integer < 2000:
            return ('seribu ' + words(integer - 1000)).strip()
        for scale, label in ((10**15, 'kuadriliun'), (10**12, 'triliun'),
                             (10**9, 'miliar'), (10**6, 'juta'), (1000, 'ribu')):
            if integer >= scale:
                amount, remainder = divmod(integer, scale)
                return (words(amount) + ' ' + label + ' ' + words(remainder)).strip()
        return ''

    result = (words(whole) if whole else 'nol') + ' rupiah'
    if include_sen and (cents or not omit_zero_sen):
        result += ' ' + (words(cents) if cents else 'nol') + ' sen'
    return result.title()


def date_label(value):
    selected = date.fromisoformat(value)
    return f'{selected.day} {MONTHS[selected.month - 1]} {selected.year}'


def pdf_fonts():
    fonts = Path(__file__).parent / 'static' / 'vendor' / 'pdfjs' / 'standard_fonts'
    if 'BillingSans' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('BillingSans', str(fonts / 'LiberationSans-Regular.ttf')))
        pdfmetrics.registerFont(TTFont('BillingSansBold', str(fonts / 'LiberationSans-Bold.ttf')))
        pdfmetrics.registerFont(TTFont('BillingSansItalic', str(fonts / 'LiberationSans-Italic.ttf')))
        pdfmetrics.registerFont(TTFont('BillingSansBoldItalic', str(fonts / 'LiberationSans-BoldItalic.ttf')))
        pdfmetrics.registerFontFamily('BillingSans', normal='BillingSans', bold='BillingSansBold',
                                      italic='BillingSansItalic', boldItalic='BillingSansBoldItalic')
    return 'BillingSans', 'BillingSansBold'


def text_html(value):
    return escape(str(value)).replace('\n', '<br/>')


def wrap_cover_address(value, maximum=40):
    """Break recipient address lines to keep the cover letter easy to scan."""
    raw_lines = str(value or '').splitlines()
    if len(raw_lines) == 1:
        line = ' '.join(raw_lines[0].split())
        first_comma = line.find(',')
        industrial_area = line.lower().find('kawasan industri')
        if first_comma >= 0 and industrial_area > first_comma:
            first = line[:first_comma].strip() + ','
            middle = line[first_comma + 1:industrial_area].strip(' ,')
            last = line[industrial_area:].strip()
            if middle and last:
                return '\n'.join((first, middle, last))
    wrapped = []
    for source_line in raw_lines:
        words = source_line.split()
        line = ''
        for word in words:
            if line and len(line) + 1 + len(word) > maximum:
                wrapped.append(line)
                line = word
            else:
                line = word if not line else line + ' ' + word
        if line:
            wrapped.append(line)
    return '\n'.join(wrapped)


@lru_cache(maxsize=1)
def sig_logo():
    """Keep document callers on the shared original SIG logo asset."""
    return logo_drawing()


def cover_pdf_layout(form, *, cover=True):
    """Read layout overrides without changing the saved document draft."""
    defaults = {'left': 30, 'right': 30, 'top': 72, 'bottom': 65, 'header': 18, 'footer': 0}
    limits = {'left': 40, 'right': 40, 'top': 55, 'bottom': 45, 'header': 25, 'footer': 20}
    layout = {}
    for key, default in defaults.items():
        value = form.get(f'pdf_margin_{key}', '')
        if not value:
            layout[key] = default if cover else 0
            continue
        if not re.fullmatch(r'[0-9]{1,2}(?:\.[0-9]{1,2})?', value) or float(value) > limits[key]:
            raise ValueError(f'Margin PDF tidak valid. Gunakan nilai 0–{limits[key]} mm.')
        layout[key] = float(value) * mm
    if cover and layout['top'] - layout['header'] < 18 * mm:
        raise ValueError('Margin atas harus minimal 18 mm lebih besar dari posisi header agar logo dan isi tidak bertumpuk.')
    layout['center_horizontal'] = form.get('pdf_center_horizontal') == '1'
    if cover and layout['center_horizontal']:
        layout['left'] = layout['right'] = (layout['left'] + layout['right']) / 2
    layout['center_vertical'] = form.get('pdf_center_vertical') == '1'
    return layout


def inset_billing_pdf(pdf, layout):
    """Fit each finished page inside extra insets while keeping its paper size."""
    left, right = layout['left'], layout['right']
    top = layout['top'] + layout['header']
    bottom = layout['bottom'] + layout['footer']
    if not any((left, right, top, bottom)):
        return pdf
    writer = PdfWriter(clone_from=PdfReader(pdf))
    for page in writer.pages:
        width, height = float(page.mediabox.width), float(page.mediabox.height)
        usable_width, usable_height = width - left - right, height - top - bottom
        if usable_width < width / 2 or usable_height < height / 2:
            raise ValueError('Margin terlalu besar untuk ukuran kertas dokumen ini. Kurangi margin agar isi tetap terbaca.')
        scale = min(usable_width / width, usable_height / height)
        x = left + ((usable_width - width * scale) / 2 if layout['center_horizontal'] else 0)
        free_y = usable_height - height * scale
        y = bottom + (free_y / 2 if layout['center_vertical'] else free_y)
        page.add_transformation(Transformation().scale(scale).translate(x, y))
    output = io.BytesIO()
    writer.write(output)
    output.seek(0)
    return output


def create_cover_letter(state, layout=None):
    """Render precisely two A4 pages; long drafts fail clearly instead of clipping."""
    fields, selected = state['fields'], state['selected_invoice']
    amounts = selected['amount_options'][fields.get('pembulatan_nominal', '')]
    normal, bold = pdf_fonts()
    buffer = io.BytesIO()
    document = canvas.Canvas(buffer, pagesize=A4)
    document.setTitle('Surat Pengantar - ' + fields['nomor_surat'])
    document.setAuthor('PT Semen Indonesia (Persero) Tbk')
    width, height = A4
    layout = layout or cover_pdf_layout({})
    margin = layout['left']
    content_width = width - margin - layout['right']
    body_floor = max(layout['bottom'], 65 + layout['footer'])

    def paragraph(value, x, top, available_width, font_size=8.1, alignment=TA_JUSTIFY,
                  maximum=None, html=False):
        style = ParagraphStyle('Billing', fontName=normal, fontSize=font_size,
                               leading=font_size * 1.32, alignment=alignment,
                               spaceAfter=0, allowWidows=0, allowOrphans=0)
        body = value if html else text_html(value)
        block = Paragraph(body, style)
        _, block_height = block.wrap(available_width, 1000)
        if maximum and block_height > maximum:
            raise ValueError('Teks formulir terlalu panjang untuk tata letak Surat Pengantar dua halaman. Ringkas alamat atau catatan lalu coba lagi.')
        block.drawOn(document, x, top - block_height)
        return top - block_height

    def header():
        draw_letterhead_logo(document, margin, height - layout['header'], width=72)
        document.setFillColor(colors.HexColor('#101010'))

    def footer(page):
        document.saveState()
        document.translate(0, layout['footer'])
        draw_letterhead_footer(document, f'{page} / 2', (normal, bold),
                               margin=margin, right_margin=layout['right'])
        document.restoreState()

    def start_body(page):
        if layout['center_vertical']:
            document.beginForm(f'cover_body_{page}', 0, 0, width, height)

    def finish_body(page, bottom):
        if bottom < body_floor:
            raise ValueError('Isi Surat Pengantar melebihi ruang yang tersedia. Kecilkan margin atau ringkas isi dokumen.')
        if layout['center_vertical']:
            document.endForm()
            document.saveState()
            document.translate(0, -(bottom - body_floor) / 2)
            document.doForm(f'cover_body_{page}')
            document.restoreState()

    header()
    start_body(1)
    top = height - layout['top']
    for label, value in (('No.', text_html(fields['nomor_surat'])),
                         ('Perihal', '<b>' + text_html(fields['perihal']) + '</b>')):
        paragraph(label, margin, top, 48, alignment=0)
        paragraph(':', margin + 50, top, 8, alignment=0)
        top = paragraph(value, margin + 60, top, content_width - 60,
                        alignment=0, maximum=34, html=True) - 2
    project = ' '.join(fields['nama_proyek'].split())
    period = format_document_period(fields['periode'] or selected['bulan_release'])
    project_period = ' - '.join(value for value in (project, 'Periode ' + period if period else '') if value)
    if project_period:
        top = paragraph('<b>' + text_html(project_period) + '</b>', margin + 60, top,
                        content_width - 60, alignment=0, maximum=34, html=True) - 2
    references = f"Soldto : {selected['soldto']} PO_SPB.No. : {selected['spb']}"
    top = paragraph('<i>' + text_html(references) + '</i>', margin + 60, top,
                    content_width - 60, alignment=0, maximum=34, html=True) - 2
    top -= 9
    recipient_lines = ['Kepada Yth.']
    if fields['penerima']:
        recipient_lines.append('<b>' + text_html(fields['penerima']) + '</b>')
    if fields['alamat']:
        recipient_lines.append(text_html(wrap_cover_address(fields['alamat'])))
    if fields['kontak_penerima']:
        recipient_lines.append('<b>' + text_html(fields['kontak_penerima']) + '</b>')
    recipient = '<br/>'.join(recipient_lines)
    top = paragraph(recipient, margin, top, content_width, maximum=84, html=True) - 12
    project = ' '.join(fields['nama_proyek'].split())
    soldto = ' '.join(selected['soldto'].split())
    intro = ('Dengan hormat,<br/>Sejalan dengan komitmen transformasi digital dan optimalisasi '
             'proses administrasi di PT Semen Indonesia (Persero) Tbk, bersama ini kami sampaikan '
             'dokumen tagihan Pengadaan Semen')
    if project:
        intro += ' <b>' + text_html(project) + '</b>'
    if soldto:
        intro += ' ( <b>Soldto: ' + text_html(soldto) + '</b>)'
    intro += ' dengan rincian sebagai berikut:'
    top = paragraph(intro, margin, top, content_width, maximum=54, html=True) - 10

    attachment_names = [
        'Invoice No. ' + selected['invoice'],
        'Berita Acara Serah Terima (BASTB)',
        'Rekap Penerimaan SPB',
        'SPB No. ' + selected['spb'],
        'Faktur Pajak No. ' + (selected['faktur_pajak'] or '-')
        + (' tgl ' + date_label(fields['tanggal_surat']) if fields['tanggal_surat'] else ''),
        'Rekap Faktur Barang, Lampiran Faktur Barang',
    ]
    attachment_names.extend(fields['lampiran_tambahan'].splitlines())
    cell_style = ParagraphStyle('Cell', fontName=normal, fontSize=7.6, leading=9.4)
    grid = [['No', 'Dokumen Tagihan', 'Asli', 'Copy']]
    grid.extend([[str(index), Paragraph(text_html(value), cell_style), '1', '-']
                 for index, value in enumerate(attachment_names, 1)])
    table = Table(grid, colWidths=[30, content_width - 100, 35, 35])
    table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), .55, colors.black),
        ('FONTNAME', (0, 0), (-1, 0), bold), ('FONTNAME', (0, 1), (-1, -1), normal),
        ('FONTSIZE', (0, 0), (-1, -1), 7.6),
        ('ALIGN', (0, 0), (-1, 0), 'CENTER'), ('ALIGN', (0, 1), (0, -1), 'CENTER'),
        ('ALIGN', (2, 1), (-1, -1), 'CENTER'), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    _, table_height = table.wrap(content_width, 1000)
    if table_height > 175:
        raise ValueError('Tabel lampiran Surat Pengantar terlalu tinggi. Ringkas nama dokumen atau kurangi baris tambahan.')
    table.drawOn(document, margin, top - table_height)
    top -= table_height + 12
    details_top = top
    details = (
        ('Periode', text_html(format_document_period(fields['periode'] or selected['bulan_release']) or '-')),
        ('Nilai Tagihan', text_html(amounts['display_total'])
         + ' ( ' + text_html(amounts['terbilang']) + ')'),
        ('Keterangan', 'Nilai sudah termasuk <b>PPN 12%.</b>'),
    )
    marker_x, list_label_x = margin + 24, margin + 36
    for label, value in details:
        paragraph('•', marker_x, top, 12, alignment=0)
        paragraph('<b>' + label + '</b>', list_label_x, top, 58,
                  alignment=0, html=True)
        paragraph(':', margin + 99, top, 8, alignment=0)
        displayed_value = '<b>' + value + '</b>' if label in ('Periode', 'Nilai Tagihan') else value
        top = paragraph(displayed_value, margin + 109, top, content_width - 109,
                        maximum=44, alignment=0, html=True) - 2
    if details_top - top > 88:
        raise ValueError('Teks formulir terlalu panjang untuk tata letak Surat Pengantar dua halaman. Ringkas periode lalu coba lagi.')
    top -= 9
    terms_top = top
    top = paragraph('<b>Ketentuan Administrasi, Digitalisasi dan Keabsahan Dokumen</b>',
                    margin, top, content_width, font_size=7.8, html=True) - 9
    title_width, separator_width = 91, 11
    title_x = list_label_x
    separator_x = title_x + title_width
    body_x = separator_x + separator_width
    for index, term in enumerate(json.loads(fields['ketentuan_surat'] or '[]'), 1):
        paragraph(f'{index}.', marker_x, top, title_x - marker_x, font_size=7.8, alignment=0)
        title_bottom = paragraph('<b>' + text_html(term['judul'] or 'Ketentuan') + '</b>',
                                 title_x, top, title_width - 4, font_size=7.8, alignment=0, html=True)
        paragraph(':', separator_x, top, separator_width, font_size=7.8, alignment=0)
        body_bottom = paragraph(term['isi'], body_x, top, margin + content_width - body_x,
                                font_size=7.8, alignment=0)
        top = min(title_bottom, body_bottom) - 8
    if terms_top - top > 219:
        raise ValueError('Ketentuan Surat Pengantar terlalu panjang. Ringkas judul atau isi ketentuan.')
    if fields['catatan']:
        top = paragraph('<b>Catatan</b><br/>' + text_html(fields['catatan']), margin, top,
                        content_width, font_size=7.8, maximum=65, html=True)
    finish_body(1, top)
    footer(1)
    document.showPage()

    header()
    start_body(2)
    top = height - layout['top'] - 8
    top = paragraph('<b>Batas Waktu Konfirmasi</b>', margin, top, content_width,
                    html=True) - 13
    top = paragraph('Sesuai dengan kebijakan perusahaan, batas waktu verifikasi dokumen tagihan '
                    'adalah <b>maksimal 15 (lima belas) hari kalender dari tanggal invoice</b>. '
                    'Apabila dalam jangka waktu tersebut tidak ada konfirmasi atau keberatan tertulis, '
                    'maka tagihan dianggap telah sesuai, bersifat final, dan akan diproses ke tahap pembayaran.',
                    margin, top, content_width, html=True) - 15
    if fields['kontak_konfirmasi']:
        top = paragraph('Untuk informasi dan koordinasi lebih lanjut, silakan menghubungi:<br/>'
                        + '<b>' + text_html(fields['kontak_konfirmasi']) + '</b>', margin, top, content_width,
                        maximum=85, html=True) - 15
    top = paragraph('Demikian kami sampaikan, atas kerja sama dan sinergi yang terjalin baik '
                    'selama ini, kami ucapkan terima kasih.', margin, top, content_width) - 18
    signature_width = 250
    x = width - layout['right'] - signature_width
    place = text_html(fields.get('tempat_surat', ''))
    top = paragraph((place + ', ' if place else '') + date_label(fields['tanggal_surat']) + '<br/>'
                    'PT Semen Indonesia (Persero) Tbk<br/>'
                    + '<b>' + text_html(fields['jabatan_pengirim']) + '</b>', x, top, signature_width,
                    alignment=TA_RIGHT, maximum=65, html=True) - 55
    bottom = paragraph('<b>' + text_html(fields['pengirim']) + '</b>', x, top, signature_width,
                       alignment=TA_RIGHT, maximum=45, html=True)
    finish_body(2, bottom)
    footer(2)
    document.save()
    buffer.seek(0)
    return buffer


def register_billing_documents(app, get_db):
    register_document_picklists(app, get_db)

    @app.get('/billing-documents/directory')
    def billing_document_directory():
        return directory_catalog(get_db())

    @app.get('/billing-documents/data')
    def billing_document_data():
        try:
            kind = document_kind(request.args.get('kind', ''))
            workspace = document_workspace(request.args.get('workspace', 'default'))
            return document_state(get_db(), kind, workspace=workspace)
        except ValueError as error:
            return {'error': str(error)}, 400

    @app.post('/billing-documents/save')
    def billing_document_save():
        db = get_db()
        try:
            kind = document_kind(request.form.get('kind', ''))
            workspace = document_workspace(request.form.get('workspace', 'default'))
            revision = parse_revision(request.form.get('revision'))
            fields = form_fields()
            db.execute('BEGIN IMMEDIATE')
            state = document_state(db, kind, fields, workspace)
            if state['revision'] != revision:
                db.rollback()
                return {'error': 'Dokumen telah berubah di tab lain. Muat ulang sebelum menyimpan.'}, 409
            validate_selection(state)
            # Persist authoritative master text along with the stable links.  A
            # client cannot plant hidden overrides that reappear after unlinking.
            for field in state['directory']['bound_fields']:
                fields[field] = state['resolved_fields'][field]
            state['fields'] = fields
            draft_kind = f'wika:{kind}' if workspace == 'wika' else kind
            db.execute('''INSERT INTO billing_document_drafts(kind,revision,fields_json)
                VALUES(?,?,?) ON CONFLICT(kind) DO UPDATE SET
                revision=excluded.revision,fields_json=excluded.fields_json''',
                       (draft_kind, revision + 1, json.dumps(fields, ensure_ascii=False)))
            state['revision'] = revision + 1
            db.commit()
            return state
        except ValueError as error:
            db.rollback()
            return {'error': str(error)}, 400
        except Exception:
            db.rollback()
            raise

    @app.post('/billing-documents/pdf')
    def billing_document_pdf():
        try:
            kind = document_kind(request.form.get('kind', ''))
            workspace = document_workspace(request.form.get('workspace', 'default'))
            revision = parse_revision(request.form.get('revision'))
            fields = form_fields()
            state = document_state(get_db(), kind, fields, workspace)
            if state['revision'] != revision:
                return {'error': 'Dokumen telah berubah di tab lain. Muat ulang sebelum membuat PDF.'}, 409
            validate_document(state)
            render_state = {**state, 'fields': state['resolved_fields']}
            layout = cover_pdf_layout(request.form, cover=kind == 'surat_pengantar') if kind in KINDS else None
            if kind == 'surat_pengantar':
                pdf = create_cover_letter(render_state, layout)
            elif kind == 'e_invoice_1':
                from invoice_one import create_invoice_one
                pdf = create_invoice_one(render_state, sig_logo(), pdf_fonts(), date_label, rupiah)
            elif kind == 'baop':
                from baop_document import create_baop_pdf
                pdf = create_baop_pdf(render_state, pdf_fonts(), date_label)
            elif kind in PRESENTATION_KINDS:
                from presentation_documents import create_presentation_pdf
                pdf = create_presentation_pdf(render_state, logo=sig_logo(), fonts=pdf_fonts(),
                                               date_formatter=date_label, money_formatter=rupiah)
            else:
                from billing_document_templates import create_billing_pdf
                pdf = create_billing_pdf(render_state, logo=sig_logo(), fonts=pdf_fonts(),
                                         date_formatter=date_label, money_formatter=rupiah)
            if layout is not None and kind != 'surat_pengantar':
                pdf = inset_billing_pdf(pdf, layout)
            download_name = (billing_source_filename(render_state) if kind in ('surat_pengantar', 'e_invoice_1')
                             else f"{kind.replace('_', '-')}-{render_state['fields']['tanggal_surat']}.pdf")
            return send_file(pdf, as_attachment=True, download_name=download_name, mimetype='application/pdf')
        except ValueError as error:
            return {'error': str(error)}, 400
        except LayoutError:
            return {'error': 'Isian dokumen terlalu panjang untuk area tanda tangan atau tabel PDF. Ringkas isian tersebut lalu coba lagi.'}, 400
