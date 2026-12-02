"""Server-side enforcement of the access levels in the authorization register."""
import json

from flask import abort, request


# These POST requests produce downloads or inspect an uploaded file without
# changing saved business data. Read-only users can also manage their own device.
READ_ONLY_POSTS = {
    'logout', 'data_selection_excel', 'data_selection_pdf', 'kpi_monthly_pdf',
    'billing_document_pdf', 'specimen_pdf', 'pdf_editor_process', 'pdf_editor_form_fields',
    'meeting_files_download', 'device_settings',
}
COMMON_ENDPOINTS = {'logout', 'connection_ping', 'connection_download', 'storage_status', 'chatbot_ask',
                    'device_settings'}
DEFAULT_DOCUMENT_EDITORS = {
    'surat_pengantar', 'e_invoice_1', 'e_invoice_2', 'e_invoice_3', 'bap', 'baop', 'bastb', 'lampiran_bastb',
    'dokumen_presentasi_skbdn', 'dokumen_presentasi_bank',
}
WIKA_DOCUMENT_PAGES = {
    'surat_pengantar': 'wika_surat_pengantar', 'e_invoice_1': 'wika_e_invoice',
    'bap': 'wika_bap', 'baop': 'wika_baop', 'bastb': 'wika_bastb',
    'lampiran_bastb': 'wika_lampiran_bastb',
}
WIKA_DOCUMENT_EDITORS = set(WIKA_DOCUMENT_PAGES.values())
DOCUMENT_EDITORS = DEFAULT_DOCUMENT_EDITORS | WIKA_DOCUMENT_EDITORS


def allowed_pages(user, all_pages):
    if user['akses'] in ('All Menu', 'HANYA MELIHAT'):
        return set(all_pages)
    if user['akses'] != 'TERTENTU (Centang Menu)':
        return set()
    try:
        menus = json.loads(user['menus_json'])
    except (ValueError, TypeError):
        return set()
    return {menu for menu in menus if isinstance(menu, str) and menu in all_pages} if isinstance(menus, list) else set()


def endpoint_pages(endpoint):
    """Resolve the resource from the route, never from a caller's page field."""
    arguments = request.view_args or {}
    if endpoint == 'data_sap_date_delete':
        return {'fbl5n_all_item'}
    if endpoint.startswith('data_'):
        return {arguments.get('dataset', 'fbl5n_open_item')}
    if endpoint.startswith('action_prognose_evidence_'):
        return {'action_prognose'}
    if endpoint.startswith('directory_'):
        return {'database_' + arguments.get('kind', '')}
    if endpoint.startswith('kpi_monthly_'):
        return {'database_kpi_penerimaan_bulanan'}
    if endpoint.startswith('database_kpi_report_'):
        return {'database_kpi_direct_selling'}
    if endpoint.startswith('manual_ds_'):
        return {'database_manual_ds'}
    if endpoint.startswith('manual_receipts_ds_'):
        return {'database_manual_penerimaan_ds'}
    if endpoint.startswith('billing_document_'):
        if endpoint in {'billing_document_data', 'billing_document_save', 'billing_document_pdf'}:
            values = request.args if endpoint == 'billing_document_data' else request.form
            kind, workspace = values.get('kind', ''), values.get('workspace', 'default')
            if workspace == 'wika':
                return {WIKA_DOCUMENT_PAGES[kind]} if kind in WIKA_DOCUMENT_PAGES else set()
            return {kind} if workspace == 'default' else set()
        return DOCUMENT_EDITORS
    if endpoint.startswith('invoice_'):
        # The document editors use invoice_data to choose source invoice rows.
        values = request.args if endpoint in {'invoice_data', 'invoice_excel', 'invoice_template'} else request.form
        workspace = values.get('workspace', 'default')
        if workspace == 'wika':
            return {'input_data_tagihan_wika'} | (WIKA_DOCUMENT_EDITORS if endpoint == 'invoice_data' else set())
        if workspace != 'default':
            return set()
        return {'input_data_tagihan'} | (DEFAULT_DOCUMENT_EDITORS if endpoint == 'invoice_data' else set())
    if endpoint.startswith('po_'):
        values = request.args if endpoint == 'po_data' else request.form
        if endpoint == 'po_data' and values.get('workspace') == 'wika':
            return {'po_direct_selling', 'input_data_tagihan_wika'}
        return {'po_direct_selling'} | ({'input_data_tagihan'} if endpoint == 'po_data' else set())
    if endpoint in {'specimen_logos', 'specimen_logo_image'}:
        return {'signature', 'stamp', 'logo'}
    if endpoint in {'save_specimen_logo', 'delete_specimen_logo'}:
        return {'logo'}
    if endpoint == 'specimen_pdf':
        return {request.form.get('kind', '')}
    if endpoint.startswith('pdf_editor_'):
        return {'edit_pdf'}
    if endpoint.startswith('ds_dashboard_'):
        return {'dashboard', 'dashboard_kpi_ds', 'direct_selling'}
    if endpoint.startswith('ds_receipts_'):
        return {'penerimaan_transaksi_ds'}
    if endpoint.startswith('ds_trend_'):
        return {'dashboard_laporan_ds'}
    if endpoint.startswith('customer_dashboard_'):
        return {'dashboard_customer'}
    if endpoint.startswith('ar_direct_selling_'):
        return {'mutasi_ar_direct_selling'}
    if endpoint.startswith('aging_customer_project_'):
        return {'aging_customer_project'}
    if endpoint == 'aging_all_group_source_version':
        return {'aging_all_group', 'aging_customer_project'}
    if endpoint.startswith('aging_all_group_'):
        return {'aging_all_group'}
    if endpoint.startswith('outstanding_136_'):
        return {'outstanding_136'}
    if endpoint == 'ics_e_invoice_pdf':
        return {'ics_e_invoice'}
    if endpoint.startswith('chatbot_'):
        return {'chatbot'}
    if endpoint.startswith('meeting_'):
        return {'meetings'}
    if endpoint.startswith('security_scan_'):
        return {'keamanan_aplikasi', 'notifikasi_keamanan'}
    if endpoint.startswith('whatsapp_reminder_'):
        return {'reminder_whatsapp'}
    if endpoint.startswith('email_'):
        return {'reminder_email'}
    if endpoint == 'export_csv':
        page = request.args.get('page', 'transactions')
        return {page if page in {'transactions', 'journal', 'reports'} else 'transactions'}
    if endpoint == 'add_transaction':
        return {'transactions'}
    if endpoint == 'delete_transaction':
        return {'transactions'}
    # Unclassified endpoints are denied to restricted users.
    return set()


def enforce_access(user, pages):
    if user['akses'] == 'HANYA MELIHAT' and request.method not in {'GET', 'HEAD', 'OPTIONS'}:
        if request.endpoint not in READ_ONLY_POSTS:
            abort(403, description='Akun ini hanya dapat melihat dan mengunduh data.')
    if request.endpoint in COMMON_ENDPOINTS or request.endpoint == 'index':
        return
    if not pages.intersection(endpoint_pages(request.endpoint or '')):
        abort(403, description='Akun ini tidak memiliki akses ke menu tersebut.')
