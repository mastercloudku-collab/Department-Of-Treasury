"""Buku: local cash accounting with Flask and SQLite."""
import base64
import csv
import io
import hashlib
import hmac
import logging
from logging.handlers import RotatingFileHandler
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
import webbrowser
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit
from flask import Flask, Response, abort, flash, g, redirect, render_template, request, send_file, session, url_for
from PIL import Image, ImageDraw, ImageFont
from device_auth import (account_version, begin_device_login, credential_for, init_device_auth,
                         register_device_auth)
from database_backend import connect as connect_database, is_mariadb, is_postgres, is_server_database
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.exceptions import SecurityError
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash
from database_items import DatabaseItems, init_tables, MAX_FILE_BYTES, MAX_UPLOAD_FILES
from database_payment_ds import (init_payment_database_tables, make_payment_database_rows,
                                 make_payment_database_options,
                                 make_payment_database_summary,
                                 register_payment_database)
from database_manual_ds import init_manual_ds_tables, make_manual_ds_reports, register_manual_ds
from database_manual_receipts_ds import (init_manual_receipts_ds_tables,
                                         make_manual_receipts_ds_reports,
                                         register_manual_receipts_ds)
from database_release_payment import (init_release_payment_tables, make_release_payment_records,
                                      make_release_payment_dashboard,
                                      register_release_payment)
from kpi_monthly import (COLUMN_LETTERS as KPI_MONTHLY_LETTERS,
                         COLUMNS as KPI_MONTHLY_COLUMNS, register_kpi_monthly)
from database_kpi_report import init_kpi_report_tables, register_kpi_report
from specimens import init_specimens, register_specimens
from pdf_editor import register_pdf_editor
from invoice_items import InvoiceItems, init_invoice_tables
from ics_invoice_pdf import create_ics_invoice_pdf
from po_direct_selling import PODirectSelling, init_po_tables
from billing_documents import (PRESENTATION_KINDS, WIKA_DOCUMENT_KINDS,
                               init_billing_document_tables, register_billing_documents)
from bap_payment import PAYMENT_ROWS
from company_directory import DIRECTORY_COLUMNS, init_directory_tables, register_company_directory
from aging_all_group import (aging_source_version, create_aging_excel, create_aging_pdf,
                            make_aging_all_group, make_aging_customer_project)
from outstanding_136 import create_outstanding_136_pdf, make_outstanding_136
from analysis_action_plan import make_analysis_action_plan
from meetings import (MAX_MEETING_FILE_BYTES, init_meeting_tables, make_meeting_file_view,
                      make_meeting_view, register_meetings)
from ds_receipts import init_receipt_tables, make_receipts, receipt_parameters, register_receipts
from top_ten_ds import TOP_TEN_PAGES, make_top_ten
from ds_trend_report import make_trend_report, register_trend_report
from ds_customer_dashboard import make_customer_dashboard, register_customer_dashboard
from customer_profile_dashboard import make_customer_profile_dashboard
from ds_ar_direct_selling import make_ar_direct_selling, register_ar_direct_selling
from ds_dashboard import init_ds_dashboard_tables, register_ds_dashboard
from chatbot import init_chatbot_tables, make_chatbot_view, register_chatbot
from reminders import (WHATSAPP_SENDER_PHONE, api_enabled, init_reminder_tables, make_employee_phones,
                       make_whatsapp_reminders, register_reminders)
from access_authorization import (init_access_authorization_tables, make_authorization_view,
                                  register_access_authorization)
from access_policy import allowed_pages, enforce_access
from log_cache import LogCache
from connection_status import register_connection_status
from storage_monitor import StorageMonitor
from email_reminders import init_email_tables, make_email_view, register_email_reminders
from security_scanner import (init_security_scan_tables, make_security_scan_view,
                              register_security_scanner, write_worker_config)

CATEGORIES = {
    'income': ['Penjualan', 'Jasa', 'Pendapatan lainnya'],
    'expense': ['Operasional', 'Gaji & karyawan', 'Pemasaran', 'Perlengkapan', 'Beban lainnya'],
}
APP_VERSION = '1.0.1'
APP_RELEASE_DATE = '1 December 2026'
PAGES = {'dashboard': 'Dashboard', 'transactions': 'Transaksi', 'journal': 'Jurnal umum', 'reports': 'Laporan',
         'chatbot': 'Tanya Assistant SIG'}
NAV_PAGES = {key: name for key, name in PAGES.items() if key not in {'transactions', 'journal', 'reports'}}
DASHBOARD_PAGES = {'dashboard_kpi_ds': 'Target & Realisasi Pencapaian DS', 'dashboard_customer': 'Dashboard Customer',
                   'dashboard_profile_customer': 'Dashboard Profile Customer',
                   'dashboard_release_payment': 'Dashboard Release Vs Payment',
                   'mutasi_ar_direct_selling': 'Mutasi AR DIRECT SELLING',
                   'dashboard_laporan_ds': 'Dashboard Laporan DS',
                   'analisis_action_plan': 'Analisis & Action Plan',
                   'outstanding_136': 'OUTSTANDING > 136',
                   'aging_all_group': 'AGING ALL GROUP',
                   'aging_customer_project': 'AGING CUSTOMER & PROJECT',
                   'penerimaan_transaksi_ds': 'Penerimaan Transaksi DS', **TOP_TEN_PAGES}
DATABASE_PAGES = {
    'fbl5n_open_item': 'FBL5N OPEN ITEM',
    'fbl5n_all_item': 'FBL5N ALL ITEM',
    'database_payment_ds': 'Data Base Payment DS',
    'database_release_payment': 'Release Vs Payment',
    'database_manual_ds': 'Pengisian Manual Laporan DS',
    'database_manual_penerimaan_ds': 'Pengisian Manual Penerimaan DS',
    'database_kpi_direct_selling': 'Data Base KPI',
    'database_kpi_penerimaan': 'Data base KPI Penerimaan',
    'database_kpi_penerimaan_bulanan': 'Monitoring KPI Penerimaan',
    'fb5ln_clearing': 'FB5LN CLEARING',
    'soldto_customer': 'Data Soldto Customer',
    'action_prognose': 'Action & Prognose',
    'database_nomor_surat': 'Data Base Nomor Surat',
    'routing_tanda_tangan': 'Routing Tanda tangan',
}
ICS_DATABASE_PAGES = {
    'ics_alamat': 'Data Base ICS - ALAMAT',
    'ics_register': 'Data Base ICS - Register',
}
ICS_DOCUMENT_PAGES = {'ics_e_invoice': 'E - INVOICE', 'ics_template_alamat': 'Template Alamat'}
ICS_MENU_PAGES = {**ICS_DATABASE_PAGES, **ICS_DOCUMENT_PAGES}
DATA_ITEM_PAGES = {key: name for key, name in DATABASE_PAGES.items()
                   if key not in ('database_payment_ds', 'database_release_payment',
                                  'database_manual_ds', 'database_manual_penerimaan_ds')}
DATA_ITEM_PAGES.update(ICS_DATABASE_PAGES)
BANK_PRESENTATION_PAGES = {
    'bank_mandiri_presentasi': 'BANK MANDIRI',
    'salin_text_dokumen_bank': 'Salin Text Dokumen Bank',
}
DATA_ITEM_PAGES.update(BANK_PRESENTATION_PAGES)
DIRECTORY_PAGES = {'database_perusahaan': 'Data Perusahaan', 'database_karyawan': 'Data Karyawan',
                   'database_bank': 'Data Bank', 'database_perpajakan': 'Data Perpajakan'}
ACCESS_PAGES = {'otorisasi_akses': 'Otorisasi Akses', 'log_cache': 'Log & Cache'}
MEETING_PAGES = {'meetings': 'Meeting'}
MONITORING_PAGES = {'direct_selling': 'Direct Selling', 'po_direct_selling': 'PO Direct Selling'}
SECURITY_PAGES = {'keamanan_aplikasi': 'Pusat Keamanan', 'notifikasi_keamanan': 'Notifikasi Ancaman'}
REMINDER_PAGES = {'reminder_email': 'E-Email', 'reminder_whatsapp': 'WhatsApp'}
SPECIMEN_KINDS = {'signature': 'Tanda Tangan', 'stamp': 'Stempel', 'logo': 'Logo'}
SPECIMEN_PAGES = {**SPECIMEN_KINDS, 'edit_pdf': 'Edit PDF'}
DOCUMENT_PAGES = {
    'buat_nomor_surat': 'Membuat Nomor Surat',
    'dokumen_tagihan': 'Dokumen Tagihan',
    'dokumen_presentasi_wika': 'Dokumen & Presentasi (PT WIJAYA KARYA)',
    'dokumen_presentasi_skbdn': 'Dokumen Presentasi SKBDN',
    'dokumen_presentasi_bank': 'Dokumen Presentasi Bank',
}
CHATBOT_PAGES = {'chatbot': 'Tanya Assistant SIG'}
INVOICE_PAGES = {'input_data_tagihan': 'Input Data Tagihan',
                 'input_data_tagihan_wika': 'Input Data Tagihan (PT Wijaya Karya)'}
BILLING_DOCUMENT_PAGES = {
    'surat_pengantar': 'Surat Pengantar (Wijaya Karya Beton)',
    'e_invoice_1': 'E - Invoice ( WIJAYA KARYA BETON )',
    'e_invoice_2': 'E -  Invoice ( ADHI PERSADA BETON )',
    'e_invoice_3': 'E - INVOICE (KARYA LOGISTIK NUSANTARA)',
    'bap': 'BAP (KARYA LOGISTIK NUSANTARA)',
    'baop': 'BAOP (KARYA LOGISTIK NUSANTARA)',
    'bastb': 'BASTB',
    'lampiran_bastb': 'Lampiran BASTB',
}
WIKA_BILLING_DOCUMENT_PAGES = {
    'wika_surat_pengantar': 'Surat Pengantar (PT Wijaya Karya)',
    'wika_e_invoice': 'E-Invoice (PT Wijaya Karya)',
    'wika_bap': 'BAP (PT Wijaya Karya)',
    'wika_baop': 'BAOP (PT Wijaya Karya)',
    'wika_bastb': 'BASTB (PT Wijaya Karya)',
    'wika_lampiran_bastb': 'Lampiran BASTB (PT Wijaya Karya)',
}
MODULE_PAGES = {'membuat_dokumen': 'Membuat Dokumen', **DASHBOARD_PAGES, **DATABASE_PAGES, **ICS_MENU_PAGES, **DIRECTORY_PAGES, **ACCESS_PAGES, **MEETING_PAGES, **MONITORING_PAGES, **SECURITY_PAGES, **REMINDER_PAGES, **SPECIMEN_PAGES, **DOCUMENT_PAGES, **INVOICE_PAGES, **BILLING_DOCUMENT_PAGES, **WIKA_BILLING_DOCUMENT_PAGES, **CHATBOT_PAGES}
MODULE_PAGES.update(BANK_PRESENTATION_PAGES)
ALL_PAGES = {**PAGES, **MODULE_PAGES}
MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des']
MAX_AMOUNT = 1_000_000_000_000


def today():
    return datetime.now(timezone(timedelta(hours=7))).date()


def money(value):
    return ('− ' if value < 0 else '') + 'Rp ' + f'{abs(value):,}'.replace(',', '.')


def get_db():
    if 'db' not in g:
        g.db = connect_database(g.app_database, timeout=10)
        if not is_server_database(g.app_database):
            g.db.row_factory = sqlite3.Row
            g.db.execute('PRAGMA busy_timeout=10000')
    return g.db


CAPTCHA_LENGTH = 6


def new_captcha_code():
    alphabet = '23456789ACDEFGHJKMNPQRTUVWXY'
    return ''.join(secrets.choice(alphabet) for _ in range(CAPTCHA_LENGTH))


def render_captcha(answer):
    random = secrets.SystemRandom()
    image = Image.new('RGB', (216, 56), '#edf4f7')
    draw = ImageDraw.Draw(image)
    for _ in range(120):
        draw.point((random.randrange(image.width), random.randrange(image.height)), fill='#7996a6')
    font = ImageFont.load_default(size=32)
    for index, character in enumerate(answer):
        glyph = Image.new('RGBA', (34, 42))
        ImageDraw.Draw(glyph).text((17, 21), character, font=font, anchor='mm', fill='#102735')
        glyph = glyph.rotate(random.randint(-24, 24), Image.Resampling.BICUBIC)
        image.paste(glyph, (6 + index * 34, random.randint(2, 11)), glyph)
    for _ in range(3):
        draw.line((0, random.randrange(image.height), image.width, random.randrange(image.height)),
                  fill='#537789')
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    return base64.b64encode(buffer.getvalue()).decode('ascii')


def create_app(test_config=None):
    app = Flask(__name__)

    @app.context_processor
    def inject_release_info():
        return {'app_version': APP_VERSION, 'app_release_date': APP_RELEASE_DATE}
    production = os.environ.get('BUKU_ENV', 'local') == 'production'
    app.config.update(SECRET_KEY=os.environ.get('BUKU_SECRET_KEY'),
                      DATABASE=os.environ.get('BUKU_DATABASE', str(Path(app.instance_path) / 'buku.sqlite3')),
                      MAX_CONTENT_LENGTH=12 * 1024 * 1024, MAX_FORM_MEMORY_SIZE=5 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=production,
                      PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
                      PRODUCTION=production, AUTH_REQUIRED=True,
                      TEMPLATES_AUTO_RELOAD=not production,
                      LIVE_RELOAD=False, DEV_REVISION='',
                      SETUP_TOKEN=os.environ.get('BUKU_SETUP_TOKEN', ''),
                      EMAIL_WORKER_ENABLED=os.environ.get('BUKU_EMAIL_WORKER', '1') == '1',
                      WHATSAPP_ACCESS_TOKEN=os.environ.get('WHATSAPP_ACCESS_TOKEN', ''),
                      WHATSAPP_PHONE_NUMBER_ID=os.environ.get('WHATSAPP_PHONE_NUMBER_ID', ''),
                      WHATSAPP_GRAPH_API_VERSION=os.environ.get('WHATSAPP_GRAPH_API_VERSION', 'v26.0'),
                      WHATSAPP_WEBHOOK_VERIFY_TOKEN=os.environ.get('WHATSAPP_WEBHOOK_VERIFY_TOKEN', ''),
                      WHATSAPP_APP_SECRET=os.environ.get('WHATSAPP_APP_SECRET', ''),
                      WHATSAPP_SENDER_PHONE=os.environ.get('WHATSAPP_SENDER_PHONE', WHATSAPP_SENDER_PHONE))
    if test_config:
        app.config.update(test_config)
    error_dir = Path(os.environ.get('BUKU_ERROR_DIR', str(Path(app.instance_path) / 'errors')))
    error_dir.mkdir(parents=True, exist_ok=True)
    error_path = (error_dir / 'application.log').resolve()
    if not any(getattr(handler, 'baseFilename', None) == str(error_path)
               for handler in app.logger.handlers):
        file_handler = RotatingFileHandler(error_path, maxBytes=5 * 1024 * 1024,
                                           backupCount=5, encoding='utf-8')
        file_handler.setLevel(logging.ERROR)
        file_handler.setFormatter(logging.Formatter(
            '%(asctime)s %(levelname)s %(name)s %(message)s', '%Y-%m-%dT%H:%M:%S%z'))
        app.logger.addHandler(file_handler)
    app.logger.setLevel(logging.INFO)
    app.jinja_env.globals['database_engine'] = (
        'MariaDB' if is_mariadb(app.config['DATABASE']) else
        'PostgreSQL' if is_postgres(app.config['DATABASE']) else 'SQLite')
    if not app.config['SECRET_KEY']:
        if app.config['PRODUCTION']:
            raise RuntimeError('BUKU_SECRET_KEY wajib diatur untuk produksi (minimal 32 karakter).')
        Path(app.instance_path).mkdir(parents=True, exist_ok=True)
        secret_file = Path(app.instance_path) / '.session-secret'
        try:
            with secret_file.open('x', encoding='utf-8') as handle:
                handle.write(secrets.token_hex(32))
        except FileExistsError:
            pass
        app.config['SECRET_KEY'] = secret_file.read_text(encoding='utf-8').strip()
    if app.config['PRODUCTION'] and (len(app.config['SECRET_KEY']) < 32 or not app.config['AUTH_REQUIRED']):
        raise RuntimeError('Produksi memerlukan secret minimal 32 karakter dan login aktif.')
    app.config['LIVE_RELOAD'] = not app.config['PRODUCTION'] and os.environ.get('BUKU_LIVE_RELOAD') == '1'
    if app.config['LIVE_RELOAD']:
        app.config['DEV_REVISION'] = os.environ.get('BUKU_DEV_REVISION') or secrets.token_hex(8)

        @app.get('/__dev/revision')
        def dev_revision():
            return {'revision': app.config['DEV_REVISION']}
    proxy_hops = int(os.environ.get('BUKU_PROXY_HOPS', '0'))
    if not 0 <= proxy_hops <= 5:
        raise RuntimeError('BUKU_PROXY_HOPS harus di antara 0 dan 5.')
    if proxy_hops:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxy_hops, x_proto=proxy_hops)
    hosts = os.environ.get('BUKU_TRUSTED_HOSTS', '')
    if hosts:
        app.config['TRUSTED_HOSTS'] = [host.strip() for host in hosts.split(',') if host.strip()]
    if not is_server_database(app.config['DATABASE']):
        Path(app.config['DATABASE']).parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_database(app.config['DATABASE'])) as db:
        if not is_server_database(app.config['DATABASE']):
            db.execute('PRAGMA journal_mode=WAL')
        db.execute('''CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            description TEXT NOT NULL CHECK(length(description) BETWEEN 1 AND 120),
            type TEXT NOT NULL CHECK(type IN ('income', 'expense')),
            category TEXT NOT NULL,
            amount INTEGER NOT NULL CHECK(amount > 0 AND amount <= 1000000000000))''')
        db.execute('''CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY CHECK(id = 1),
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS login_attempts (
            id INTEGER PRIMARY KEY, ip TEXT NOT NULL, occurred INTEGER NOT NULL)''')
        db.execute('CREATE INDEX IF NOT EXISTS login_attempts_time ON login_attempts(occurred)')
        db.execute('''CREATE TABLE IF NOT EXISTS login_account_security (
            source VARCHAR(20) NOT NULL,
            account_id INTEGER NOT NULL,
            failed_attempts INTEGER NOT NULL DEFAULT 0,
            locked_until INTEGER NOT NULL DEFAULT 0,
            blocked INTEGER NOT NULL DEFAULT 0,
            updated INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (source, account_id))''')
        db.execute('''CREATE TABLE IF NOT EXISTS login_captchas (
            challenge VARCHAR(64) PRIMARY KEY, expires INTEGER NOT NULL)''')
        db.execute('CREATE INDEX IF NOT EXISTS login_captchas_expiration ON login_captchas(expires)')
        init_device_auth(db)
        init_tables(db, {**DATA_ITEM_PAGES, 'buat_nomor_surat': 'Membuat Nomor Surat'})
        init_payment_database_tables(db)
        init_manual_ds_tables(db)
        init_manual_receipts_ds_tables(db)
        init_release_payment_tables(db)
        init_specimens(db)
        init_invoice_tables(db)
        init_po_tables(db)
        init_billing_document_tables(db)
        init_directory_tables(db)
        init_kpi_report_tables(db)
        init_access_authorization_tables(db)
        init_receipt_tables(db)
        init_ds_dashboard_tables(db)
        init_chatbot_tables(db)
        init_reminder_tables(db)
        init_email_tables(db)
        init_security_scan_tables(db)
        init_meeting_tables(db)
        db.commit()

    project_root = Path(__file__).resolve().parent
    if not app.config['TESTING']:
        write_worker_config(app.config['DATABASE'], project_root)

    data_manager = DatabaseItems(app, get_db, {**DATA_ITEM_PAGES, 'buat_nomor_surat': 'Membuat Nomor Surat'})
    register_payment_database(app, get_db)
    register_manual_ds(app, get_db)
    register_manual_receipts_ds(app, get_db)
    register_release_payment(app, get_db)
    register_kpi_monthly(app, get_db)
    register_kpi_report(app, get_db)
    register_specimens(app, SPECIMEN_KINDS, get_db)
    register_pdf_editor(app)
    InvoiceItems(app, get_db)
    PODirectSelling(app, get_db)
    register_billing_documents(app, get_db)
    register_company_directory(app, get_db)
    register_access_authorization(app, get_db, ALL_PAGES.items())
    register_receipts(app, get_db)
    register_trend_report(app, get_db)
    register_customer_dashboard(app, get_db)
    register_ar_direct_selling(app, get_db)
    register_ds_dashboard(app, get_db)
    register_chatbot(app, get_db)
    register_reminders(app, get_db)
    register_email_reminders(app, get_db)
    register_connection_status(app)
    storage_monitor = StorageMonitor(app)
    register_security_scanner(app, get_db, project_root)
    register_meetings(app, get_db)

    log_cache = LogCache(app, ALL_PAGES)
    app.extensions['log_cache'] = log_cache

    @app.before_request
    def prepare():
        g.app_database = app.config['DATABASE']
        g.access_admin = not app.config['AUTH_REQUIRED']
        g.allowed_pages = set(ALL_PAGES)
        g.read_only = False
        if request.routing_exception is not None:
            return None
        if request.endpoint == 'data_upload':
            request.max_content_length = MAX_UPLOAD_FILES * MAX_FILE_BYTES + 2 * 1024 * 1024
        elif request.endpoint == 'data_bank_text_scan':
            request.max_content_length = MAX_FILE_BYTES + 1024 * 1024
        elif request.endpoint == 'meeting_file_save':
            request.max_content_length = MAX_MEETING_FILE_BYTES + 1024 * 1024
        if 'csrf' not in session:
            session['csrf'] = secrets.token_hex(32)
        csrf_token = request.form.get('csrf') or request.headers.get('X-CSRF-Token', '')
        if (request.method == 'POST' and request.endpoint != 'whatsapp_webhook'
                and not secrets.compare_digest(csrf_token.encode(), session['csrf'].encode())):
            abort(400, description='Formulir kedaluwarsa. Muat ulang halaman lalu coba lagi.')
        if app.config['AUTH_REQUIRED'] and request.endpoint not in ('login', 'device_login', 'setup', 'reset_password', 'health', 'static', 'login_visual', 'login_custom_slide', 'dev_revision', 'whatsapp_webhook'):
            user_id = session.get('user_id')
            authorization_user = session.get('auth_source') == 'authorization'
            if user_id and authorization_user:
                g.user = get_db().execute('''SELECT id, user_name AS username, password_hash, status, otorisasi, akses, menus_json
                    FROM access_authorizations WHERE id=?''', (user_id,)).fetchone()
                if g.user is not None and g.user['status'] != 'Aktif':
                    g.user = None
            else:
                g.user = get_db().execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone() if user_id else None
            version = hashlib.sha256(g.user['password_hash'].encode()).hexdigest() if g.user else ''
            if g.user is None or not secrets.compare_digest(session.get('auth_version', ''), version):
                g.user = None
                session.pop('user_id', None)
                session.pop('auth_source', None)
                return redirect(url_for('login'), code=303)
            g.access_admin = not authorization_user or g.user['otorisasi'].strip().upper() == 'SUPER ADMIN'
            if ((request.endpoint == 'index' and request.values.get('page') in ACCESS_PAGES)
                    or request.endpoint in ('access_authorization_save', 'access_authorization_delete',
                                            'access_authorization_password', 'maintenance_cache_clear',
                                            'maintenance_logs_clear', 'maintenance_storage_compact',
                                            'login_account_unlock')) and not g.access_admin:
                abort(403)
            if authorization_user and not g.access_admin:
                g.allowed_pages = allowed_pages(g.user, ALL_PAGES) - set(ACCESS_PAGES)
                g.read_only = g.user['akses'] == 'HANYA MELIHAT'
                enforce_access(g.user, g.allowed_pages)
                if request.endpoint == 'index':
                    requested_page = request.args.get('page', 'dashboard')
                    if requested_page not in g.allowed_pages:
                        if 'page' not in request.args and g.allowed_pages:
                            first_page = next(key for key in ALL_PAGES if key in g.allowed_pages)
                            parameters = request.args.to_dict(flat=False)
                            parameters['page'] = first_page
                            return redirect(url_for('index', **parameters), code=303)
                        abort(403, description='Akun ini tidak memiliki akses ke menu tersebut.')

    @app.after_request
    def security_headers(response):
        if (request.headers.get('X-SIG-Transfer') == 'upload'
                and request.method == 'POST' and response.status_code in (302, 303)):
            messages = session.get('_flashes', [])
            failed = any(category in ('error', 'danger') for category, _ in messages)
            response = app.json.response({'redirect': response.headers['Location'],
                                          'ok': not failed,
                                          'message': str(messages[-1][1]) if messages else ''})
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self'; connect-src 'self' https://api.bigdatacloud.net; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        if request.endpoint == 'static':
            # JavaScript and CSS changes must reach every user immediately;
            # do not let a browser reuse an older static asset.
            response.headers['Cache-Control'] = 'no-store, max-age=0, must-revalidate'
        else:
            response.headers['Cache-Control'] = 'no-store, private' + (
                ', no-transform' if request.endpoint == 'connection_download' else '')
        if app.config['PRODUCTION'] and request.is_secure:
            response.headers['Strict-Transport-Security'] = 'max-age=31536000'
        return response

    @app.teardown_appcontext
    def close_db(exception=None):
        db = g.pop('db', None)
        if db is not None:
            db.close()

    app.jinja_env.filters['money'] = money

    def local_setup_allowed():
        """First-run setup without a token is limited to this computer only."""
        if app.config['PRODUCTION'] or app.config['SETUP_TOKEN'] or proxy_hops:
            return False
        if urlsplit(request.host_url).hostname not in ('localhost', '127.0.0.1', '::1'):
            return False
        try:
            return ip_address(request.remote_addr or '').is_loopback
        except ValueError:
            return False

    def throttle_login():
        db, now = get_db(), int(time.time())
        ip = request.remote_addr or 'unknown'
        with db:
            db.execute('DELETE FROM login_attempts WHERE occurred < ?', (now - 900,))
            attempts = db.execute('SELECT COUNT(*) FROM login_attempts WHERE ip = ?', (ip,)).fetchone()[0]
            if attempts >= 10:
                abort(429, description='Terlalu banyak percobaan. Coba lagi dalam 15 menit.')
            db.execute('INSERT INTO login_attempts (ip, occurred) VALUES (?, ?)', (ip, now))

    def is_superadmin_session():
        user = getattr(g, 'user', None)
        return (session.get('auth_source') == 'authorization' and user is not None and
                user['otorisasi'].strip().upper() == 'SUPER ADMIN')

    def account_login_state(db, source, account_id):
        return db.execute('''SELECT failed_attempts, locked_until, blocked
            FROM login_account_security WHERE source=? AND account_id=?''',
                          (source, account_id)).fetchone()

    def record_account_login_failure(db, source, account_id, now):
        with db:
            db.execute('''INSERT OR IGNORE INTO login_account_security
                (source, account_id, failed_attempts, locked_until, blocked, updated)
                VALUES (?, ?, 0, 0, 0, ?)''', (source, account_id, now))
            db.execute('''UPDATE login_account_security
                SET failed_attempts=failed_attempts+1, updated=?
                WHERE source=? AND account_id=? AND blocked=0''', (now, source, account_id))
            state = account_login_state(db, source, account_id)
            attempts = int(state['failed_attempts'])
            if attempts >= 10:
                db.execute('''UPDATE login_account_security SET blocked=1, locked_until=0, updated=?
                    WHERE source=? AND account_id=?''', (now, source, account_id))
                state = account_login_state(db, source, account_id)
            elif attempts == 5:
                db.execute('''UPDATE login_account_security SET locked_until=?, updated=?
                    WHERE source=? AND account_id=?''', (now + 3 * 60 * 60, now, source, account_id))
                state = account_login_state(db, source, account_id)
        return state

    def make_login_account_lock_view(db):
        now = int(time.time())
        locks = db.execute('''SELECT source, account_id, failed_attempts, locked_until, blocked
            FROM login_account_security WHERE failed_attempts > 0
            ORDER BY blocked DESC, failed_attempts DESC, updated DESC''').fetchall()
        result = []
        for stored in locks:
            item = dict(stored)
            if item['source'] == 'owner':
                account = db.execute('SELECT username FROM users WHERE id=?', (item['account_id'],)).fetchone()
                item['account_type'] = 'Pemilik'
                item['username'] = account['username'] if account else f"Akun pemilik #{item['account_id']}"
            else:
                account = db.execute('SELECT user_name FROM access_authorizations WHERE id=?',
                                     (item['account_id'],)).fetchone()
                item['account_type'] = 'Otorisasi'
                item['username'] = account['user_name'] if account else f"Akun otorisasi #{item['account_id']}"
            if item['blocked']:
                item['status_label'] = 'Diblokir permanen'
            elif item['locked_until'] > now:
                unlock_time = datetime.fromtimestamp(item['locked_until'], timezone(timedelta(hours=7)))
                item['status_label'] = 'Jeda hingga ' + unlock_time.strftime('%d-%m-%Y %H:%M WIB')
            else:
                item['status_label'] = 'Tidak sedang dijeda'
            result.append(item)
        return result

    @app.post('/admin/login-accounts/<source>/<int:account_id>/unlock')
    def login_account_unlock(source, account_id):
        if not is_superadmin_session():
            abort(403)
        if source not in ('owner', 'authorization'):
            abort(404)
        with get_db() as db:
            state = account_login_state(db, source, account_id)
            if state is None or not state['blocked']:
                flash('Akun tidak ditemukan atau tidak sedang diblokir permanen.', 'error')
                return redirect(url_for('index', page='otorisasi_akses'), code=303)
            db.execute('''UPDATE login_account_security
                SET failed_attempts=0, locked_until=0, blocked=0, updated=?
                WHERE source=? AND account_id=?''', (int(time.time()), source, account_id))
        g.activity_actor = (f"authorization:{g.user['id']}", g.user['username'])
        g.activity_event = 'login_account_unlocked'
        flash('Blokir akun berhasil dibuka oleh Super Admin.', 'success')
        return redirect(url_for('index', page='otorisasi_akses'), code=303)

    login_visuals = {
        'control-room': ('login-control-room.png', 'Maskot SIG di ruang kendali digital'),
        'factory': ('login-factory.png', 'Ilustrasi pabrik semen SIG dengan teknologi digital'),
        'night': ('login-night.png', 'Maskot SIG di area pabrik malam'),
        'port': ('maskot bangun pelabuhan.png', 'Maskot SIG membangun pelabuhan'),
        'finance': ('maskot analisi keuangan.png', 'Maskot SIG menganalisis keuangan'),
        'team': ('maskot dengan perempuan.png', 'Maskot SIG bersama seorang perempuan'),
        'bridge': ('maskot bangun jembatan.png', 'Maskot SIG membangun jembatan'),
    }

    @app.get('/login/visual/<name>')
    def login_visual(name):
        # A separate application URL also works when the host intercepts /static.
        visual = login_visuals.get(name)
        if visual is None:
            abort(404)
        filename, _ = visual
        path = Path(app.static_folder) / filename
        if not path.is_file():
            abort(404)
        return send_file(path, mimetype='image/png')

    @app.get('/login/slides/<path:filename>')
    def login_custom_slide(filename):
        # User managed login backgrounds live in static/login-slides/.
        safe_name = Path(filename).name
        if safe_name != filename or Path(safe_name).suffix.lower() not in {'.png', '.jpg', '.jpeg', '.webp'}:
            abort(404)
        path = Path(app.static_folder) / 'login-slides' / safe_name
        if not path.is_file():
            abort(404)
        return send_file(path)

    def available_login_slides():
        default_slides = [{'url': url_for('static', filename=filename),
                           'fallback': url_for('login_visual', name=key), 'alt': alt}
                          for key, (filename, alt) in login_visuals.items()
                          if (Path(app.static_folder) / filename).is_file()]
        folder = Path(app.static_folder) / 'login-slides'
        custom_slides = []
        if folder.is_dir():
            allowed = {'.png', '.jpg', '.jpeg', '.webp'}
            for path in sorted(folder.iterdir(), key=lambda item: item.name.casefold()):
                if path.is_file() and path.suffix.lower() in allowed:
                    custom_slides.append({'url': url_for('login_custom_slide', filename=path.name),
                                          'fallback': '', 'alt': f'Gambar latar login: {path.stem}'})
        return custom_slides + default_slides

    def captcha_digest(challenge, answer):
        secret = app.secret_key
        if isinstance(secret, str):
            secret = secret.encode()
        message = f"login-captcha:{session['csrf']}:{challenge}:{answer}"
        return hmac.new(secret, message.encode(), 'sha256').hexdigest()

    def issue_login_captcha(db):
        challenge = secrets.token_hex(16)
        answer = new_captcha_code()
        image = render_captcha(answer)
        now = int(time.time())
        previous = session.get('login_captcha')
        with db:
            db.execute('DELETE FROM login_captchas WHERE expires <= ?', (now,))
            if previous:
                db.execute('DELETE FROM login_captchas WHERE challenge = ?', (previous['id'],))
            db.execute('INSERT INTO login_captchas (challenge, expires) VALUES (?, ?)',
                       (challenge, now + 300))
        session['login_captcha'] = {'id': challenge, 'digest': captcha_digest(challenge, answer)}
        return image

    def consume_login_captcha(db):
        pending = session.get('login_captcha')
        if not pending or request.form.get('captcha_id') != pending['id']:
            return False
        with db:
            consumed = db.execute('DELETE FROM login_captchas WHERE challenge = ? AND expires > ?',
                                  (pending['id'], int(time.time()))).rowcount
        answer = request.form.get('captcha_answer', '').strip().upper()
        return (consumed == 1 and len(answer) == CAPTCHA_LENGTH and
                secrets.compare_digest(pending['digest'], captcha_digest(pending['id'], answer)))

    def render_login(db, configured):
        return render_template('auth.html', mode='login', configured=configured,
                               setup_available=bool(app.config['SETUP_TOKEN']),
                               login_slides=available_login_slides(),
                               captcha_image=issue_login_captcha(db) if configured else None)

    def complete_login(user, source):
        g.activity_actor = (f"{source}:{user['id']}", user['username'])
        if not getattr(g, 'activity_event', '').startswith('device_'):
            g.activity_event = 'login'
        session.clear()
        session['user_id'] = user['id']
        session['auth_source'] = source
        session['auth_version'] = account_version(user)
        session['_login_transition'] = True
        session['csrf'] = secrets.token_hex(32)
        session.permanent = True
        db = get_db()
        with db:
            db.execute('DELETE FROM login_attempts WHERE ip = ?', (request.remote_addr or 'unknown',))

    register_device_auth(app, get_db, complete_login, throttle_login)

    def finish_password_step(user, source, password):
        db = get_db()
        if credential_for(db, source, user['id']):
            g.activity_actor = (f"{source}:{user['id']}", user['username'])
            g.activity_event = 'device_pending'
            return begin_device_login(db, user, source)
        complete_login(user, source)
        return redirect(url_for('index'), code=303)

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        db = get_db()
        configured = (db.execute('SELECT 1 FROM users').fetchone() is not None or
                      db.execute("SELECT 1 FROM access_authorizations WHERE status='Aktif' AND password_hash<>'' LIMIT 1").fetchone() is not None)
        if not configured and local_setup_allowed() and request.method == 'GET':
            return redirect(url_for('setup'), code=303)
        if request.method == 'POST':
            g.activity_event = 'login_failed'
            throttle_login()
            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')
            access_user = db.execute('''SELECT id, user_name AS username, password_hash
                FROM access_authorizations WHERE lower(user_name)=lower(?) AND status='Aktif'
                    AND password_hash<>'' ''', (username,)).fetchone()
            user = db.execute('SELECT * FROM users WHERE lower(username)=lower(?)', (username,)).fetchone()
            attempted = access_user or user
            source = 'authorization' if access_user else 'owner'
            if attempted:
                g.activity_actor = (f"{source}:{attempted['id']}", attempted['username'])
            if not consume_login_captcha(db):
                flash('Kode CAPTCHA salah atau kedaluwarsa. Masukkan kode yang baru.', 'error')
                return render_login(db, configured), 400
            if not attempted:
                flash('Masukkan user yang sudah terdaftar.', 'error')
                return render_login(db, configured)
            attempted = access_user or user
            account_id = attempted['id']
            state = account_login_state(db, source, account_id)
            now = int(time.time())
            if state and state['blocked']:
                flash('Akun diblokir setelah 10 kali gagal masuk. Hubungi Super Admin untuk membuka blokir.', 'error')
                return render_login(db, configured)
            if state and state['locked_until'] > now:
                remaining = state['locked_until'] - now
                hours, minutes = divmod(remaining // 60, 60)
                flash(f'Akun dijeda setelah 5 kali gagal masuk. Coba lagi dalam {hours} jam {minutes} menit.', 'error')
                return render_login(db, configured)
            if access_user and len(password) <= 1024 and check_password_hash(access_user['password_hash'], password):
                with db:
                    db.execute('DELETE FROM login_account_security WHERE source=? AND account_id=?',
                               (source, account_id))
                return finish_password_step(access_user, 'authorization', password)
            if user and len(password) <= 1024 and check_password_hash(user['password_hash'], password):
                with db:
                    db.execute('DELETE FROM login_account_security WHERE source=? AND account_id=?',
                               (source, account_id))
                return finish_password_step(user, 'owner', password)
            state = record_account_login_failure(db, source, account_id, now)
            if state['blocked']:
                flash('Akun diblokir setelah 10 kali gagal masuk. Hanya Super Admin yang dapat membuka blokir.', 'error')
            elif state['locked_until'] > now:
                flash('Akun dijeda selama 3 jam setelah 5 kali gagal masuk.', 'error')
            else:
                flash('Nama pengguna atau kata sandi tidak sesuai.', 'error')
        return render_login(db, configured)

    @app.route('/setup', methods=['GET', 'POST'])
    def setup():
        local_setup = local_setup_allowed()
        if (not app.config['SETUP_TOKEN'] and not local_setup) or get_db().execute('SELECT 1 FROM users').fetchone():
            abort(404)
        if request.method == 'POST':
            throttle_login()
            token = request.form.get('setup_token', '')
            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')
            if not local_setup and not secrets.compare_digest(token.encode(), app.config['SETUP_TOKEN'].encode()):
                flash('Token penyiapan tidak sesuai.', 'error')
            elif not re.fullmatch(r'[A-Za-z0-9_.-]{3,50}', username) or not 12 <= len(password) <= 128:
                flash('Nama pengguna: 3–50 huruf/angka/titik/garis. Kata sandi: 12–128 karakter.', 'error')
            elif password != request.form.get('confirm_password'):
                flash('Konfirmasi kata sandi tidak sama.', 'error')
            else:
                db = get_db()
                try:
                    with db:
                        db.execute('INSERT INTO users (id, username, password_hash) VALUES (1, ?, ?)',
                                   (username, generate_password_hash(password)))
                except sqlite3.IntegrityError:
                    abort(409, description='Akun sudah disiapkan. Silakan masuk.')
                session.clear()
                flash('Akun berhasil dibuat. Silakan masuk.', 'success')
                return redirect(url_for('login'), code=303)
        return render_template('auth.html', mode='setup', configured=False, setup_available=True,
                               requires_setup_token=not local_setup)

    @app.route('/reset-password', methods=['GET', 'POST'])
    def reset_password():
        if not local_setup_allowed():
            abort(404)
        if request.method == 'POST':
            throttle_login()
            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')
            if not re.fullmatch(r'[A-Za-z0-9_.-]{3,50}', username) or not 12 <= len(password) <= 128:
                flash('Nama pengguna tidak valid atau kata sandi harus 12–128 karakter.', 'error')
            elif password != request.form.get('confirm_password'):
                flash('Konfirmasi kata sandi tidak sama.', 'error')
            else:
                db = get_db()
                with db:
                    cursor = db.execute('UPDATE users SET password_hash=? WHERE id=1 AND lower(username)=lower(?)',
                                        (generate_password_hash(password), username))
                if cursor.rowcount:
                    flash('Kata sandi berhasil diatur ulang. Silakan masuk.', 'success')
                    return redirect(url_for('login'), code=303)
                flash('Nama pengguna tidak sesuai.', 'error')
        return render_template('auth.html', mode='reset', configured=True)

    @app.post('/logout')
    def logout():
        g.activity_event = 'logout'
        user = getattr(g, 'user', None)
        if user is not None:
            g.activity_actor = (f"{session.get('auth_source', 'owner')}:{user['id']}", user['username'])
        session.clear()
        return redirect(url_for('login'), code=303)

    @app.get('/healthz')
    def health():
        try:
            get_db().execute('SELECT 1 FROM transactions LIMIT 1').fetchone()
        except sqlite3.Error:
            return {'status': 'unavailable'}, 503
        return {'status': 'ok'}, 200

    @app.get('/aging-all-group/source-version')
    def aging_all_group_source_version():
        return {'version': aging_source_version(get_db())}

    @app.get('/aging-all-group/download.xlsx')
    def aging_all_group_download_excel():
        report = make_aging_all_group(get_db(), request.args)
        return send_file(create_aging_excel(report),
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                         as_attachment=True, download_name='AGING_ALL_GROUP.xlsx')

    @app.get('/aging-all-group/download.pdf')
    def aging_all_group_download_pdf():
        report = make_aging_all_group(get_db(), request.args)
        return send_file(create_aging_pdf(report), mimetype='application/pdf', as_attachment=True,
                         download_name='AGING_ALL_GROUP_A4.pdf')

    @app.get('/aging-customer-project/download.xlsx')
    def aging_customer_project_download_excel():
        report = make_aging_customer_project(get_db(), request.args)
        return send_file(create_aging_excel(report),
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                         as_attachment=True, download_name='AGING_CUSTOMER_PROJECT.xlsx')

    @app.get('/aging-customer-project/download.pdf')
    def aging_customer_project_download_pdf():
        report = make_aging_customer_project(get_db(), request.args)
        return send_file(create_aging_pdf(report), mimetype='application/pdf', as_attachment=True,
                         download_name='AGING_CUSTOMER_PROJECT_A4.pdf')

    @app.get('/outstanding-136/view.pdf')
    def outstanding_136_view_pdf():
        report = make_outstanding_136(get_db(), request.args)
        return send_file(create_outstanding_136_pdf(report), mimetype='application/pdf',
                         as_attachment=False, download_name='OUTSTANDING_136_A4.pdf')

    @app.get('/outstanding-136/download.pdf')
    def outstanding_136_download_pdf():
        report = make_outstanding_136(get_db(), request.args)
        return send_file(create_outstanding_136_pdf(report), mimetype='application/pdf',
                         as_attachment=True, download_name='OUTSTANDING_136_A4.pdf')

    @app.get('/ics/e-invoice/<int:record_id>.pdf')
    def ics_e_invoice_pdf(record_id):
        if not {'ics_e_invoice', 'ics_register'} <= g.allowed_pages:
            abort(403)
        record = data_manager.ics_register_source_view(record_id)['selected']
        if record is None:
            abort(404, description='Data Register ICS tidak ditemukan.')
        return Response(create_ics_invoice_pdf(record['fields']), mimetype='application/pdf',
                        headers={'Content-Disposition': 'inline; filename="E-Invoice-ICS.pdf"'})

    @app.errorhandler(sqlite3.OperationalError)
    def database_error(error):
        report_id = uuid.uuid4().hex[:12]
        app.logger.exception('Database operation failed report_id=%s', report_id)
        return render_template('error.html', code=503, report_id=report_id,
                               message='Penyimpanan sedang sibuk atau tidak tersedia. Coba lagi sebentar.'), 503

    @app.errorhandler(Exception)
    def unexpected_error(error):
        if isinstance(error, HTTPException):
            return http_error(error)
        report_id = uuid.uuid4().hex[:12]
        app.logger.exception('Unhandled application error report_id=%s', report_id)
        return render_template('error.html', code=500, report_id=report_id,
                               message='Terjadi kesalahan server. Silakan coba lagi. ID laporan tercatat di log.'), 500

    def http_error(error):
        report_id = ''
        if error.code >= 500:
            report_id = uuid.uuid4().hex[:12]
            app.logger.error('HTTP server error status=%s report_id=%s path=%s',
                             error.code, report_id, request.path)
        if isinstance(error, SecurityError):
            return Response('Alamat host tidak diizinkan.', status=400, content_type='text/plain; charset=utf-8')
        messages = {400: 'Formulir atau parameter tidak valid. Muat ulang halaman lalu coba lagi.',
                    403: 'Akun ini tidak memiliki izin untuk halaman atau tindakan tersebut.',
                    404: 'Halaman atau transaksi tidak ditemukan.',
                    409: 'Data telah berubah. Muat ulang halaman.',
                    413: 'Data yang dikirim terlalu besar.',
                    429: 'Terlalu banyak percobaan. Coba lagi dalam 15 menit.',
                    502: 'Server SIG sedang tidak dapat dijangkau. Coba lagi beberapa saat.',
                    503: 'Layanan SIG sedang tidak tersedia. Coba lagi beberapa saat.',
                    504: 'Server SIG tidak merespons tepat waktu. Coba lagi beberapa saat.',
                    500: 'Terjadi kesalahan server. Silakan coba lagi.'}
        response = app.make_response((render_template('error.html', code=error.code, report_id=report_id,
                                                       message=messages.get(error.code, 'Permintaan tidak dapat diproses.')), error.code))
        if error.code == 429:
            response.headers['Retry-After'] = '900'
        return response

    for code in (400, 403, 404, 409, 413, 429, 500, 502, 503, 504):
        app.register_error_handler(code, http_error)

    def selection():
        page = request.values.get('page', 'dashboard')
        if page not in ALL_PAGES:
            page = 'dashboard'
        period = request.values.get('period', today().strftime('%Y-%m'))
        if period and (not re.fullmatch(r'[0-9]{4}-(0[1-9]|1[0-2])', period) or int(period[:4]) < 1):
            abort(400, description='Periode tidak valid.')
        return page, period, request.values.get('q', '').strip()[:120]

    def selected_rows(period, query=''):
        rows = get_db().execute('SELECT * FROM transactions ORDER BY date DESC, id DESC').fetchall()
        return [r for r in rows if (not period or r['date'].startswith(period)) and
                (not query or query.casefold() in (r['description'] + ' ' + r['category']).casefold())]

    @app.get('/')
    def index():
        page, period, query = selection()
        directory_kind = page.removeprefix('database_') if page in DIRECTORY_PAGES else None
        rows, scoped, all_rows = ([], [], []) if page == 'log_cache' else (
            selected_rows(period, query), selected_rows(period), selected_rows(''))
        income = sum(r['amount'] for r in scoped if r['type'] == 'income')
        expense = sum(r['amount'] for r in scoped if r['type'] == 'expense')
        balance = sum(r['amount'] * (1 if r['type'] == 'income' else -1) for r in all_rows)
        totals = {c: sum(r['amount'] for r in scoped if r['category'] == c)
                  for names in CATEGORIES.values() for c in names}
        base = date.fromisoformat((period or today().strftime('%Y-%m')) + '-01')
        month_index, chart = base.year * 12 + base.month - 1, []
        for index in range(month_index - 5, month_index + 1):
            year, month = divmod(index, 12)
            key = f'{year:04}-{month + 1:02}'
            month_rows = [r for r in all_rows if r['date'].startswith(key)]
            chart.append({'label': MONTHS[month],
                          'income': sum(r['amount'] for r in month_rows if r['type'] == 'income'),
                          'expense': sum(r['amount'] for r in month_rows if r['type'] == 'expense')})
        maximum = max(1_000_000, *(v[k] for v in chart for k in ('income', 'expense')))
        groups, stops, offset = [], [], 0
        for category, color in zip(CATEGORIES['expense'], ['#28634b', '#87aa76', '#c4d6ad', '#dce6cf', '#a1bfa2']):
            if totals[category]:
                percent = totals[category] / expense * 100
                stops.append(f'{color} {offset:.3f}% {offset + percent:.3f}%')
                groups.append({'name': category, 'color': color, 'percent': round(percent)})
                offset += percent
        global_query = request.args.get('global_q', '').strip()[:120]
        global_search_categories = {'all': 'Semua', 'menus': 'Menu', 'database': 'Database',
                                    'transactions': 'Transaksi'}
        global_category = request.args.get('global_category', 'all')
        if global_category not in global_search_categories:
            global_category = 'all'
        global_search_view = None
        if global_query:
            search_data = (data_manager.search_all(global_query, allowed_datasets=g.allowed_pages)
                           if global_category in ('all', 'database')
                           else {'rows': [], 'total': 0, 'truncated': False})
            page_matches = [{'page': key, 'title': name} for key, name in ALL_PAGES.items()
                            if global_query.casefold() in (key + ' ' + name).casefold()
                            and key in g.allowed_pages and (g.access_admin or key not in ACCESS_PAGES)
                            and global_category in ('all', 'menus')]
            tx_pattern = '%' + global_query.replace('!', '!!').replace('%', '!%').replace('_', '!_') + '%'
            tx_matches = get_db().execute('''SELECT id,date,description,category FROM transactions
                WHERE description COLLATE NOCASE LIKE ? ESCAPE '!'
                   OR category COLLATE NOCASE LIKE ? ESCAPE '!'
                ORDER BY date DESC,id DESC LIMIT 100''', (tx_pattern, tx_pattern)).fetchall() if 'transactions' in g.allowed_pages and global_category in ('all', 'transactions') else []
            global_search_view = {'query': global_query, 'pages': page_matches,
                                  'rows': search_data['rows'], 'total': search_data['total'],
                                  'truncated': search_data['truncated'], 'transactions': tx_matches}
        def visible(options):
            return {key: label for key, label in options.items() if key in g.allowed_pages}

        document_menu_pages = visible(DOCUMENT_PAGES)
        if 'input_data_tagihan' in g.allowed_pages or visible(BILLING_DOCUMENT_PAGES):
            document_menu_pages = {'dokumen_tagihan': DOCUMENT_PAGES['dokumen_tagihan'], **document_menu_pages}

        return render_template('index.html', page=page, pages=ALL_PAGES, nav_pages=visible(NAV_PAGES),
                               login_transition=session.pop('_login_transition', False),
                               dashboard_pages=visible(DASHBOARD_PAGES), dashboard_active=page in DASHBOARD_PAGES,
                               top_ten_pages=visible(TOP_TEN_PAGES), top_ten_active=page in TOP_TEN_PAGES,
                               top_ten_view=make_top_ten(get_db(), page, request.args) if page in TOP_TEN_PAGES else None,
                               database_pages=visible(DATABASE_PAGES), database_active=page in DATABASE_PAGES,
                               bank_presentation_active=page in BANK_PRESENTATION_PAGES,
                               ics_database_pages=visible(ICS_MENU_PAGES),
                               ics_database_active=page in ICS_DATABASE_PAGES,
                               ics_menu_active=page in ICS_MENU_PAGES,
                               ics_e_invoice_view=data_manager.ics_register_source_view(
                                   request.args.get('record', type=int))
                                   if page == 'ics_e_invoice' and 'ics_register' in g.allowed_pages else None,
                               ics_template_alamat_view=data_manager.ics_register_source_view(
                                   request.args.getlist('record'))
                                   if page == 'ics_template_alamat' and 'ics_register' in g.allowed_pages else None,
                               directory_pages=visible(DIRECTORY_PAGES), directory_active=page in DIRECTORY_PAGES,
                               directory_kind=directory_kind,
                               directory_columns=DIRECTORY_COLUMNS.get(directory_kind, ()),
                               log_cache_view=log_cache.view(request.args.get('log_filter', 'all'),
                                                            request.args.get('log_account', ''),
                                                            request.args.get('log_page', 1, type=int)) if page == 'log_cache' else None,
                               meetings_view=make_meeting_view(get_db()) if page == 'meetings' else [],
                               meeting_files_view=make_meeting_file_view(get_db()) if page == 'meetings' else [],
                               storage_view=storage_monitor.view() if page == 'log_cache' else None,
                               access_authorization_active=page == 'otorisasi_akses',
                               access_authorization_view=make_authorization_view(
                                   get_db(), request.args.get('edit', type=int)) if page == 'otorisasi_akses' else None,
                               can_unlock_login_accounts=is_superadmin_session(),
                               login_account_locks=make_login_account_lock_view(get_db())
                               if page == 'otorisasi_akses' and is_superadmin_session() else [],
                               access_menu_options=list(ALL_PAGES.items()),
                               monitoring_pages=visible(MONITORING_PAGES), monitoring_active=page in MONITORING_PAGES,
                               security_pages=visible(SECURITY_PAGES), security_active=page in SECURITY_PAGES,
                               security_scan_view=make_security_scan_view(get_db(), project_root)
                               if page in SECURITY_PAGES else None,
                               reminder_pages=visible(REMINDER_PAGES), reminder_active=page in REMINDER_PAGES,
                               specimen_pages=visible(SPECIMEN_PAGES), specimen_active=page in SPECIMEN_PAGES,
                               document_pages=document_menu_pages, document_active=page == 'membuat_dokumen' or page in DOCUMENT_PAGES or page in INVOICE_PAGES or page in BILLING_DOCUMENT_PAGES or page in WIKA_BILLING_DOCUMENT_PAGES or page in BANK_PRESENTATION_PAGES,
                               invoice_active=page in INVOICE_PAGES,
                               invoice_workspace='wika' if page == 'input_data_tagihan_wika' else 'default',
                               billing_document_pages=visible(BILLING_DOCUMENT_PAGES),
                               billing_document_active=page in BILLING_DOCUMENT_PAGES or page in WIKA_BILLING_DOCUMENT_PAGES,
                               wika_document_pages=visible(WIKA_BILLING_DOCUMENT_PAGES),
                               wika_document_active=page == 'dokumen_presentasi_wika' or page == 'input_data_tagihan_wika' or page in WIKA_BILLING_DOCUMENT_PAGES or page in BANK_PRESENTATION_PAGES,
                               bap_payment_rows=PAYMENT_ROWS,
                               document_editor_active=page in BILLING_DOCUMENT_PAGES or page in PRESENTATION_KINDS or page in WIKA_BILLING_DOCUMENT_PAGES,
                               billing_document_kind=(WIKA_DOCUMENT_KINDS.get(page, page)
                                                      if page in BILLING_DOCUMENT_PAGES or page in WIKA_BILLING_DOCUMENT_PAGES or page in PRESENTATION_KINDS else None),
                               billing_document_workspace='wika' if page in WIKA_BILLING_DOCUMENT_PAGES else 'default',
                               document_directory_counts=dict(get_db().execute(
                                   'SELECT kind,COUNT(*) FROM company_directory_rows GROUP BY kind').fetchall())
                                   if page == 'dokumen_tagihan' else {},
                               po_active=page == 'po_direct_selling',
                               module_active=page in MODULE_PAGES,
                               page_group='Meeting' if page in MEETING_PAGES else ('Tanya Assistant SIG' if page == 'chatbot' else ('Auto Reminder' if page in REMINDER_PAGES else ('Data Base Perusahaan & Karyawan' if directory_kind else ('Dokumen & Presentasi (PT WIJAYA KARYA)' if page == 'dokumen_presentasi_wika' or page == 'input_data_tagihan_wika' or page in WIKA_BILLING_DOCUMENT_PAGES or page in BANK_PRESENTATION_PAGES else ('Membuat Dokumen / Dokumen Tagihan' if page in INVOICE_PAGES or page in BILLING_DOCUMENT_PAGES else ('Membuat Dokumen' if page == 'membuat_dokumen' or page in DOCUMENT_PAGES else ('Laporan Kinerja DS' if page in DASHBOARD_PAGES else ('Bubuhkan Spesimen' if page in SPECIMEN_PAGES else ('Monitoring DS' if page in MONITORING_PAGES else ('DATA BASE' if page in DATABASE_PAGES else ('Intercompany Sales - ICS' if page in ICS_MENU_PAGES else 'Workspace'))))))))))),
                               data_view=data_manager.context(page, query)
                               if page in DATA_ITEM_PAGES or page == 'buat_nomor_surat' else None,
                               letter_number_sources=data_manager.letter_number_sources()
                               if page == 'buat_nomor_surat' and 'database_nomor_surat' in g.allowed_pages else [],
                               letter_number_options=data_manager.letter_number_options()
                               if page == 'buat_nomor_surat' and 'database_nomor_surat' in g.allowed_pages else {},
                               payment_database_rows=(make_payment_database_rows(get_db())
                                                      if page == 'database_payment_ds' else []),
                               payment_database_options=(make_payment_database_options(get_db())
                                                         if page == 'database_payment_ds' else {}),
                               payment_database_summary=(make_payment_database_summary(get_db(), request.args)
                                                         if page == 'database_payment_ds' else {}),
                               manual_ds_reports=(make_manual_ds_reports(get_db())
                                                  if page == 'database_manual_ds' else []),
                               manual_receipts_ds_reports=(make_manual_receipts_ds_reports(get_db())
                                                           if page == 'database_manual_penerimaan_ds' else []),
                               release_payment_view=(make_release_payment_records(get_db())
                                                     if page == 'database_release_payment' else {}),
                               release_payment_dashboard=(make_release_payment_dashboard(get_db())
                                                          if page == 'dashboard_release_payment' else {}),
                               kpi_monthly_columns=KPI_MONTHLY_COLUMNS,
                               kpi_monthly_letters=KPI_MONTHLY_LETTERS,
                               action_prognose_evidence={row['item_id']: row for row in get_db().execute(
                                   'SELECT item_id,filename FROM action_prognose_evidence').fetchall()}
                                   if page == 'action_prognose' else {},
                               aging_view=(make_aging_all_group(get_db(), request.args) if page == 'aging_all_group' else
                                           make_aging_customer_project(get_db(), request.args) if page == 'aging_customer_project' else None),
                               receipts_view=make_receipts(get_db(), receipt_parameters(request.args)) if page == 'penerimaan_transaksi_ds' else None,
                               ds_trend_view=make_trend_report(get_db(), request.args) if page == 'dashboard_laporan_ds' else None,
                               customer_dashboard=make_customer_dashboard(get_db(), request.args) if page == 'dashboard_customer' else None,
                               customer_profile_dashboard=(make_customer_profile_dashboard(get_db())
                                                           if page == 'dashboard_profile_customer' else None),
                               ar_direct_selling=make_ar_direct_selling(get_db(), request.args)
                                   if page == 'mutasi_ar_direct_selling' else None,
                               outstanding_136=make_outstanding_136(get_db(), request.args)
                                   if page == 'outstanding_136' else None,
                               analysis_action_plan=(make_analysis_action_plan(get_db(), request.args)
                                   if page == 'analisis_action_plan' else None),
                               chatbot_view=make_chatbot_view(get_db(), request.args.get('edit', type=int)) if page == 'chatbot' else None,
                               whatsapp_reminders=make_whatsapp_reminders(get_db(), api_enabled(app.config)) if page == 'reminder_whatsapp' else [],
                               email_view=make_email_view(get_db(), request.args) if page == 'reminder_email' else None,
                               employee_phones=make_employee_phones(get_db()) if page == 'reminder_whatsapp' else [],
                               whatsapp_sender_phone=app.config['WHATSAPP_SENDER_PHONE'],
                               whatsapp_api_enabled=api_enabled(app.config),
                               whatsapp_webhook_enabled=bool(app.config['WHATSAPP_WEBHOOK_VERIFY_TOKEN'] and app.config['WHATSAPP_APP_SECRET']),
                               period=period, query=query,
                               rows=rows, income=income, expense=expense, balance=balance,
                               categories=CATEGORIES, category_totals=totals, chart=chart,
                               maximum=maximum, groups=groups, gradient=', '.join(stops),
                               global_search_view=global_search_view,
                               global_search_categories=global_search_categories, global_category=global_category,
                               today=today().isoformat(), year=today().year)

    @app.post('/transactions')
    def add_transaction():
        page, period, query = selection()
        description = request.form.get('description', '').strip()
        kind, category = request.form.get('type', ''), request.form.get('category', '')
        date_text, amount_text = request.form.get('date', ''), request.form.get('amount', '')
        try:
            if date.fromisoformat(date_text).isoformat() != date_text:
                raise ValueError()
            if not re.fullmatch(r'[0-9]{1,13}', amount_text):
                raise ValueError()
            amount = int(amount_text)
            if not (1 <= len(description) <= 120 and 0 < amount <= MAX_AMOUNT and category in CATEGORIES.get(kind, [])):
                raise ValueError()
        except ValueError:
            flash('Transaksi belum disimpan. Periksa deskripsi, tanggal, kategori, dan nominal rupiah bulat.', 'error')
            return redirect(url_for('index', page=page, period=period, q=query, add=1), code=303)
        db = get_db()
        with db:
            db.execute('INSERT INTO transactions (date, description, type, category, amount) VALUES (?, ?, ?, ?, ?)',
                       (date_text, description, kind, category, amount))
        flash('Transaksi berhasil disimpan.', 'success')
        return redirect(url_for('index', page=page, period=date_text[:7]), code=303)

    @app.post('/transactions/<int:transaction_id>/delete')
    def delete_transaction(transaction_id):
        page, period, query = selection()
        db = get_db()
        with db:
            result = db.execute('DELETE FROM transactions WHERE id = ?', (transaction_id,))
            if result.rowcount == 0:
                abort(404)
        flash('Transaksi berhasil dihapus.', 'success')
        return redirect(url_for('index', page=page, period=period, q=query), code=303)

    @app.get('/export.csv')
    def export_csv():
        page, period, query = selection()
        if page in MODULE_PAGES:
            abort(404)
        rows = selected_rows(period, query)
        output = io.StringIO(newline='')
        writer = csv.writer(output)
        if page == 'journal':
            writer.writerow(['Tanggal', 'Referensi', 'Akun', 'Debit', 'Kredit'])
            for r in rows:
                debit = 'Kas' if r['type'] == 'income' else r['category']
                credit = r['category'] if r['type'] == 'income' else 'Kas'
                writer.writerow([r['date'], r['id'], debit, r['amount'], 0])
                writer.writerow([r['date'], r['id'], credit, 0, r['amount']])
        else:
            writer.writerow(['Tanggal', 'Deskripsi', 'Kategori', 'Jenis', 'Nominal'])
            for r in rows:
                text = r['description']
                if text.lstrip().startswith(('=', '+', '-', '@')) or text.startswith(('\t', '\r', '\n')):
                    text = "'" + text
                writer.writerow([r['date'], text, r['category'],
                                 'Pemasukan' if r['type'] == 'income' else 'Pengeluaran', r['amount']])
        return Response('\ufeff' + output.getvalue(), content_type='text/csv; charset=utf-8',
                        headers={'Content-Disposition': f'attachment; filename="sig-{period or "semua"}.csv"'})

    return app


if __name__ == '__main__':
    host = os.environ.get('HOST', '0.0.0.0')
    port = int(os.environ.get('PORT', '5000'))
    app = create_app()
    use_waitress = (os.environ.get('BUKU_ENV') == 'production' or
                    os.environ.get('BUKU_USE_WAITRESS') == '1' or
                    os.environ.get('BUKU_LIVE_RELOAD') == '1')
    if use_waitress:
        from waitress import serve
        # ProxyFix handles only the explicitly configured proxy chain. Waitress must
        # preserve those headers when the backend is private behind that proxy.
        serve(app, host=host, port=port, threads=8,
              clear_untrusted_proxy_headers=int(os.environ.get('BUKU_PROXY_HOPS', '0')) == 0)
    else:
        # Watch application modules and front-end files for local `python app.py`.
        project_root = Path(__file__).resolve().parent
        reload_files = [str(path) for path in project_root.glob('*.py')]
        for folder in ('templates', 'static'):
            reload_files.extend(str(path) for path in (project_root / folder).rglob('*')
                                if path.is_file() and path.suffix.lower() in {'.html', '.css', '.js'})
        if os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
            firefox_paths = [
                Path(os.environ.get('PROGRAMFILES', r'C:\Program Files')) / 'Mozilla Firefox' / 'firefox.exe',
                Path(os.environ.get('PROGRAMFILES(X86)', r'C:\Program Files (x86)')) / 'Mozilla Firefox' / 'firefox.exe',
            ]
            firefox_path = next((path for path in firefox_paths if path.is_file()), None)
            if firefox_path:
                firefox = webbrowser.BackgroundBrowser(str(firefox_path))
                login_url = f'http://127.0.0.1:{port}/login'
                threading.Timer(1.5, firefox.open, args=(login_url,)).start()
        app.run(host=host, port=port, debug=False, use_reloader=True,
                extra_files=reload_files, threaded=True)
