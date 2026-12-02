"""Direct Selling monitoring and targets preserve source and currency boundaries."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from app import ALL_PAGES, create_app


class DSDashboardTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = str(Path(temporary.name) / 'dashboard.sqlite3')
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False,
                               'DATABASE': self.database, 'SECRET_KEY': 'dashboard-tests'})
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def seed(self):
        columns = ['Customer', 'Customer Name', 'Document Number', 'Amount in Local Currency',
                   'Local Currency', 'Net Due Date', 'Clearing Date', 'Status',
                   'Tanggal Penarikan SAP', 'Document Type']
        with closing(sqlite3.connect(self.database)) as db, db:
            for dataset in ('fbl5n_open_item', 'fbl5n_all_item'):
                db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?', (json.dumps(columns), dataset))
            for index in range(27):
                values = ['001', '<script>customer</script>', f'OPEN-{index:02}', 10, 'IDR', '2026-10-01', '', 'open']
                db.execute('INSERT INTO data_items(dataset,values_json) VALUES (?,?)', ('fbl5n_open_item', json.dumps(values)))
            for dataset, values in (
                ('fbl5n_open_item', ['001', 'Credit', 'CREDIT', -20, 'IDR', '', '', 'open']),
                ('fbl5n_open_item', ['002', 'Other currency', 'USD-1', 1000, 'USD', '', '', 'open']),
                ('fbl5n_all_item', ['001', 'Customer', 'PAID', -50, 'IDR', '', '2026-11-02', 'cleared',
                                  '2026-11-02', 'DZ']),
            ):
                db.execute('INSERT INTO data_items(dataset,values_json) VALUES (?,?)', (dataset, json.dumps(values)))

    def data(self, **parameters):
        return self.client.get('/ds-dashboard/data', query_string={
            'period': '2026-11', 'as_of': '2026-11-04', 'currency': 'IDR', **parameters})

    def test_all_pages_render_with_empty_database_including_ar_mutation(self):
        for page in ALL_PAGES:
            with self.subTest(page=page):
                self.assertEqual(self.client.get('/', query_string={'page': page}).status_code, 200)
        html = self.client.get('/?page=direct_selling&period=2026-10').get_data(as_text=True)
        self.assertIn('id="ds-report-rows"', html)
        self.assertIn('data-period="2026-10"', html)
        self.assertNotIn('class="module-empty"', html)

    def test_report_pagination_search_and_currency_do_not_change_summary(self):
        self.seed()
        data = self.data(page_size='25').json
        self.assertEqual(data['metrics']['open_net'], '250.00')
        self.assertEqual(data['metrics']['open_debit'], '270.00')
        self.assertEqual(data['metrics']['realization'], '50.00')
        self.assertEqual(data['other_currency_rows'], 1)
        self.assertEqual(data['report']['total'], 29)
        self.assertEqual(len(data['report']['rows']), 25)
        second = self.data(page_size='25', page='2').json
        self.assertEqual(len(second['report']['rows']), 4)
        self.assertEqual(second['metrics'], data['metrics'])
        filtered = self.data(q='paid', source='fbl5n_all_item').json
        self.assertEqual(filtered['report']['total'], 1)
        self.assertEqual(filtered['report']['rows'][0]['document_number'], 'PAID')
        self.assertEqual(filtered['metrics'], data['metrics'])
        self.assertEqual(self.data(currency='USD').json['metrics']['open_net'], '1000.00')
        for parameters in ({'page': '0'}, {'page_size': '3'}, {'source': 'unknown'}, {'period': '2026-13'}):
            self.assertEqual(self.data(**parameters).status_code, 400)

    def test_targets_reject_stale_versions_and_keep_periods_separate(self):
        self.seed()
        body = {'csrf': self.csrf, 'period': '2026-11', 'currency': 'IDR', 'target': '100', 'revision': '0'}
        saved = self.client.post('/ds-dashboard/target', data=body)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json['target']['amount'], '100.00')
        self.assertEqual(saved.json['metrics']['target_percent'], '50.00')
        self.assertEqual(self.client.post('/ds-dashboard/target', data=body).status_code, 409)
        self.assertIsNone(self.data(period='2026-10').json['target']['amount'])
        self.assertIsNone(self.data(currency='USD').json['target']['amount'])
        self.assertEqual(self.client.post('/ds-dashboard/target', data={**body, 'csrf': ''}).status_code, 400)


if __name__ == '__main__':
    unittest.main()
