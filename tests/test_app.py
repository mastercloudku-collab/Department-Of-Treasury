import csv
import io
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from app import create_app


class AccountingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = str(Path(self.temp.name) / 'test.sqlite3')
        self.config = {'TESTING': True, 'DATABASE': self.database, 'SECRET_KEY': 'test-key', 'AUTH_REQUIRED': False}
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def tearDown(self):
        self.temp.cleanup()

    def add(self, **overrides):
        data = {'csrf': self.csrf, 'description': 'Penjualan uji', 'type': 'income',
                'category': 'Penjualan', 'date': '2026-10-15', 'amount': '1000000'}
        data.update(overrides)
        return self.client.post('/transactions', data=data)

    def records(self):
        with closing(sqlite3.connect(self.database)) as db:
            return db.execute('SELECT * FROM transactions').fetchall()

    def export(self, page='transactions', period='2026-10', q=''):
        response = self.client.get('/export.csv', query_string={'page': page, 'period': period, 'q': q})
        self.assertEqual(response.status_code, 200)
        return list(csv.reader(io.StringIO(response.data.decode('utf-8-sig'))))

    def test_pages_and_assets_render_with_empty_database(self):
        for page in ('dashboard', 'transactions', 'journal', 'reports'):
            for period in ('2026-10', '', '0001-01'):
                self.assertEqual(self.client.get('/', query_string={'page': page, 'period': period}).status_code, 200)
        self.assertIn(b'name="description"', self.client.get('/?add=1').data)
        for path in ('/static/styles.css', '/static/app.js'):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            response.close()

    def test_sidebar_renders_a_new_menu_without_metadata(self):
        entries = self.app.jinja_env.get_template('sidebar_entries.html').module
        self.assertIn('Menu baru', entries.sidebar_entry('menu_baru', 'Menu baru'))

    def test_cash_profit_and_persistence(self):
        self.assertEqual(self.add().status_code, 303)
        self.add(type='expense', category='Operasional', description='Sewa', amount='250000')
        client = create_app(self.config).test_client()
        report = client.get('/?page=reports&period=2026-10').get_data(as_text=True)
        self.assertIn('Rp 1.000.000', report)
        self.assertIn('Rp 250.000', report)
        self.assertIn('Rp 750.000', report)
        self.assertEqual(len(self.records()), 2)

    def test_global_search_category_filters_and_preserves_selection(self):
        self.add(description='Transaksi kategori uji')
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?',
                       ('["Catatan"]', 'soldto_customer'))
            db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                       ('soldto_customer', '["Transaksi database uji"]'))
        for category in ('all', 'menus', 'database', 'transactions', 'invalid'):
            with self.subTest(category=category):
                response = self.client.get('/', query_string={
                    'global_q': 'Transaksi', 'global_category': category})
                self.assertEqual(response.status_code, 200)
                html = response.get_data(as_text=True)
                selected = 'all' if category == 'invalid' else category
                self.assertIn(f'value="{selected}" selected', html)
                results = html.split('<section class="global-search-results"', 1)[1]
                self.assertEqual('id="search-pages-title"' in results,
                                 selected in ('all', 'menus'))
                self.assertEqual('Transaksi kategori uji' in results,
                                 selected in ('all', 'transactions'))
                self.assertEqual('Transaksi database uji' in results,
                                 selected in ('all', 'database'))

    def test_journal_is_balanced_and_uses_correct_accounts(self):
        self.add()
        self.add(type='expense', category='Operasional', amount='250000')
        rows = self.export('journal')[1:]
        self.assertEqual(sum(int(r[3]) for r in rows), 1250000)
        self.assertEqual(sum(int(r[4]) for r in rows), 1250000)
        self.assertEqual([r[2] for r in rows], ['Operasional', 'Kas', 'Kas', 'Penjualan'])

    def test_filter_search_and_csv_formula_escaping(self):
        self.add(description='=SUM(1,2)')
        self.add(description='Bulan sebelumnya', date='2026-09-01')
        rows = self.export(q='SUM')
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][1], "'=SUM(1,2)")
        self.assertEqual(len(self.export(period='')), 3)
        self.assertEqual(len(self.export(period='2026-08')), 1)

    def test_invalid_records_never_reach_database(self):
        for changes in ({'amount': '0'}, {'amount': '-1'}, {'amount': '1.5'},
                        {'amount': '1000000000001'}, {'date': '2026-02-30'},
                        {'description': ' '}, {'description': 'x' * 121},
                        {'type': 'other'}, {'type': 'expense', 'category': 'Penjualan'}):
            self.assertEqual(self.add(**changes).status_code, 303)
        self.assertEqual(self.records(), [])

    def test_csrf_delete_and_unknown_record(self):
        self.assertEqual(self.add(csrf='invalid').status_code, 400)
        self.add()
        record_id = self.records()[0][0]
        path = f'/transactions/{record_id}/delete'
        self.assertEqual(self.client.post(path).status_code, 400)
        self.assertEqual(len(self.records()), 1)
        self.assertEqual(self.client.post(path, data={'csrf': self.csrf}).status_code, 303)
        self.assertEqual(self.records(), [])
        self.assertEqual(self.client.post(path, data={'csrf': self.csrf}).status_code, 404)

    def test_html_is_escaped_and_period_is_validated(self):
        self.add(description='<script>alert(1)</script>')
        html = self.client.get('/?page=transactions&period=2026-10').get_data(as_text=True)
        self.assertIn('&lt;script&gt;', html)
        self.assertNotIn('<script>alert(1)</script>', html)
        for period in ('2026-13', '0000-01', "2026' OR 1=1"):
            self.assertEqual(self.client.get('/', query_string={'period': period}).status_code, 400)


if __name__ == '__main__':
    unittest.main()
