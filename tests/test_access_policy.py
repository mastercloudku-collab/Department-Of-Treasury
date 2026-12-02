"""Authorization must apply to pages, API resources, writes and search results."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing

from werkzeug.security import generate_password_hash

from app import create_app


class AccessPolicyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = str(Path(temporary.name) / 'access.sqlite3')
        self.app = create_app({'TESTING': True, 'DATABASE': self.database,
                               'SECRET_KEY': 'access-policy-tests', 'AUTH_REQUIRED': True})
        self.client = self.app.test_client()
        self.password_hash = generate_password_hash('test-password-123')
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('''INSERT INTO access_authorizations
                (otorisasi,akses,user_name,password_hash,menus_json)
                VALUES ('STAFF','All Menu','staff',?,'[]')''', (self.password_hash,))
        with self.client.session_transaction() as session:
            session.update(user_id=1, auth_source='authorization', csrf='access-csrf',
                           auth_version=hashlib.sha256(self.password_hash.encode()).hexdigest())

    def policy(self, level, menus=(), role='STAFF'):
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('UPDATE access_authorizations SET akses=?,menus_json=?,otorisasi=? WHERE id=1',
                       (level, json.dumps(menus), role))

    def test_read_only_blocks_saved_changes_but_allows_reads_and_downloads(self):
        self.policy('HANYA MELIHAT')
        for path in ('/transactions', '/invoices/save', '/po-direct-selling/save',
                     '/ds-dashboard/target', '/company-directory/perusahaan/save',
                     '/billing-documents/save', '/reminders/email', '/reminders/whatsapp',
                     '/database/fbl5n_open_item/add', '/specimens/logos'):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path, data={'csrf': 'access-csrf'}).status_code, 403)
        self.assertEqual(self.client.get('/invoices/data').status_code, 200)
        response = self.client.get('/invoices/download.xlsx')
        self.assertEqual(response.status_code, 200)
        response.close()
        # Missing fields cause normal validation, not a permission rejection.
        self.assertEqual(self.client.post('/billing-documents/pdf', data={
            'csrf': 'access-csrf', 'kind': 'surat_pengantar'}).status_code, 400)
        self.assertIn('Akses hanya melihat', self.client.get('/').get_data(as_text=True))
        self.assertEqual(self.client.post('/logout', data={'csrf': 'access-csrf'}).status_code, 303)

    def test_selected_menus_check_route_resources_and_ignore_spoofed_page(self):
        self.policy('TERTENTU (Centang Menu)', ['soldto_customer'])
        response = self.client.get('/?global_q=sample')
        self.assertEqual(response.status_code, 303)
        self.assertIn('global_q=sample', response.location)
        self.assertIn('page=soldto_customer', response.location)
        self.assertEqual(self.client.get(response.location).status_code, 200)
        for path in ('/?page=dashboard', '/invoices/data?page=soldto_customer',
                     '/database/fbl5n_all_item/download.xlsx?page=soldto_customer',
                     '/company-directory/perusahaan/data', '/ds-dashboard/data',
                     '/?page=log_cache'):
            self.assertEqual(self.client.get(path).status_code, 403, path)
        self.assertEqual(self.client.post('/transactions', data={
            'csrf': 'access-csrf', 'page': 'soldto_customer'}).status_code, 403)
        response = self.client.get('/database/soldto_customer/download.xlsx')
        self.assertEqual(response.status_code, 200)
        response.close()

    def test_global_search_does_not_disclose_unselected_datasets_or_transactions(self):
        self.policy('TERTENTU (Centang Menu)', ['soldto_customer'])
        with closing(sqlite3.connect(self.database)) as db, db:
            for dataset, text in [('soldto_customer', 'needle-allowed'), ('fbl5n_all_item', 'needle-secret')]:
                db.execute('INSERT INTO data_items(dataset,values_json) VALUES (?,?)', (dataset, json.dumps([text])))
            db.execute('''INSERT INTO transactions(date,description,type,category,amount)
                VALUES ('2026-11-01','needle-private','income','Penjualan',1)''')
        html = self.client.get('/?page=soldto_customer&global_q=needle').get_data(as_text=True)
        self.assertIn('needle-allowed', html)
        self.assertNotIn('needle-secret', html)
        self.assertNotIn('needle-private', html)

    def test_document_kind_and_directory_kind_are_checked_individually(self):
        self.policy('TERTENTU (Centang Menu)', ['e_invoice_1', 'database_bank'])
        self.assertEqual(self.client.get('/billing-documents/data?kind=e_invoice_1').status_code, 200)
        self.assertEqual(self.client.get('/billing-documents/data?kind=e_invoice_2').status_code, 403)
        self.assertEqual(self.client.post('/billing-documents/save?kind=e_invoice_1', data={
            'csrf': 'access-csrf', 'kind': 'e_invoice_2'}).status_code, 403)
        self.assertEqual(self.client.get('/company-directory/bank/data').status_code, 200)
        self.assertEqual(self.client.get('/company-directory/perpajakan/data').status_code, 403)
        # Source invoice selection is required by the permitted document editor.
        self.assertEqual(self.client.get('/invoices/data').status_code, 200)
        self.assertEqual(self.client.post('/invoices/save', data={'csrf': 'access-csrf'}).status_code, 403)
        html = self.client.get('/?page=e_invoice_1').get_data(as_text=True)
        self.assertIn('page=e_invoice_1', html)
        self.assertNotIn('page=e_invoice_2', html)

    def test_grants_and_account_status_take_effect_on_existing_sessions(self):
        self.assertEqual(self.client.get('/invoices/data').status_code, 200)
        self.policy('TERTENTU (Centang Menu)', [])
        self.assertEqual(self.client.get('/invoices/data').status_code, 403)
        self.assertEqual(self.client.get('/').status_code, 403)
        self.policy('TERTENTU (Centang Menu)', ['input_data_tagihan'])
        self.assertEqual(self.client.get('/invoices/data').status_code, 200)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE access_authorizations SET status='Nonaktif'")
        self.assertEqual(self.client.get('/invoices/data').status_code, 303)

    def test_super_admin_retains_management_access(self):
        self.policy('TERTENTU (Centang Menu)', [], role='SUPER ADMIN')
        self.assertEqual(self.client.get('/?page=otorisasi_akses').status_code, 200)
        self.assertEqual(self.client.get('/invoices/data').status_code, 200)

    def test_dashboard_grant_does_not_expose_cash_exports(self):
        self.policy('TERTENTU (Centang Menu)', ['dashboard'])
        self.assertEqual(self.client.get('/ds-dashboard/data').status_code, 200)
        self.assertEqual(self.client.get('/export.csv?page=dashboard').status_code, 403)


if __name__ == '__main__':
    unittest.main()
