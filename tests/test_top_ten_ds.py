"""Top ten rankings preserve source arithmetic, customer mapping and filters."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from werkzeug.datastructures import MultiDict

from app import create_app
from database_items import ALL_ITEM_COLUMNS
from top_ten_ds import TOP_TEN_PAGES, make_top_ten


class TopTenTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = str(Path(self.temp.name) / 'top-ten.sqlite3')
        self.config = {'TESTING': True, 'DATABASE': self.database,
                       'SECRET_KEY': 'top-ten-test', 'AUTH_REQUIRED': False}
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.open_columns = ['Customer', 'Name 1', 'Amount in local currency',
                             'Days in Arrears', 'Clearing Document']
        days = (0, 1, 45, 46, 135, 136, 365, 366, -1, 0, 46, 400)
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?',
                           (json.dumps(self.open_columns), 'fbl5n_open_item'))
                for index in range(1, 13):
                    self.insert(db, 'soldto_customer', [str(index), '', 'Project', f'Customer {index:02}', 'Group A', 'Aktif'])
                    self.receipt(db, str(index), -1000 * index)
                    self.receipt(db, str(index), 2000 * index, kind='RV')
                    self.insert(db, 'fbl5n_open_item', [str(index), 'Raw name', 500 * index, days[index - 1], '2026-01-31'])
                self.insert(db, 'soldto_customer', ['13', '', 'Other project', 'Customer 12', 'Group B', 'Aktif'])
                self.insert(db, 'soldto_customer', ['14', '', '', 'Net credit', 'Group B', 'Aktif'])
                self.insert(db, 'soldto_customer', ['15', '', '', 'Zero customer', 'Group B', 'Aktif'])
                self.receipt(db, '12', 100, kind='AB')
                self.receipt(db, '00013', -50)
                self.receipt(db, '14', 100, kind='AB')
                self.receipt(db, '15', -1000)
                self.receipt(db, '15', 1000, kind='AB')
                self.receipt(db, '1', -50000, extraction='2026-02-28')
                self.receipt(db, '1', -999999, extraction='2025-01-31')
                self.receipt(db, '1', -99999999, extraction='')
                self.receipt(db, '1', -99999999, kind='DR')
                self.receipt(db, '12', -150, kind='RV')
                self.receipt(db, '00013', 75, kind=' rv ')
                self.receipt(db, '14', -300, kind='RV')
                self.receipt(db, '15', 0, kind='RV')
                self.receipt(db, '1', 100000, extraction='2026-02-28', kind='RV')
                self.receipt(db, '1', 999999, extraction='2025-01-31', kind='RV')
                self.receipt(db, '1', 99999999, extraction='', kind='RV')
                self.receipt(db, '1', 'invalid', kind='RV')
                for row in [['00013', 'Wrong name', -200, 46, '2026-01-31'],
                            ['14', '', -1000, 400, '2026-01-31'],
                            ['15', '', 0, 0, '2026-01-31'],
                            ['1', '', 'invalid', 0, '2026-01-31'],
                            ['1', '', 999, 'invalid', '2026-01-31'],
                            ['1', '', 700, 400, '2025-01-31']]:
                    self.insert(db, 'fbl5n_open_item', row)

    def insert(self, db, dataset, values):
        db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)', (dataset, json.dumps(values)))

    def receipt(self, db, customer, amount, extraction='2026-01-31', kind='DZ'):
        values = {'Customer': customer, 'Name 1': 'Raw name', 'Document Type': kind,
                  'Tanggal Penarikan SAP': extraction, 'Posting Date': '2026-03-15',
                  'Amount in local currency': amount}
        self.insert(db, 'fbl5n_all_item', [values.get(column, '') for column in ALL_ITEM_COLUMNS])

    def report(self, page='top_ten_penerimaan', **filters):
        with closing(sqlite3.connect(self.database)) as db:
            return make_top_ten(db, page, MultiDict(filters))

    def test_receipts_top_ten_uses_extraction_period_net_amounts_and_customer_mapping(self):
        view = self.report(year='2026', month='1')
        self.assertEqual(len(view['rows']), 10)
        self.assertEqual(view['eligible_count'], 12)
        self.assertEqual((view['rows'][0]['customer'], view['rows'][0]['amount']), ('Customer 12', 11950))
        self.assertEqual(view['rows'][0]['width'], '100.0000')
        self.assertEqual(view['rows'][-1]['customer'], 'Customer 03')
        self.assertEqual(view['net_total'], 77850)
        self.assertEqual(view['top_total'], 74950)
        self.assertEqual(view['source_name'], 'FBL5N ALL ITEM')
        self.assertEqual(view['basis'], 'Tanggal Penarikan SAP')
        self.assertEqual(self.report(year='2026', month='2')['rows'][0]['amount'], 50000)
        self.assertEqual(self.report(year='2026')['rows'][0]['amount'], 51000)
        self.assertEqual(self.report(year='2026', month='3')['rows'], [])
        self.assertEqual(self.report(year='2025')['rows'][0]['amount'], 999999)

    def test_aging_combines_name2_across_groups_without_subtotal_duplication(self):
        view = self.report('top_ten_aging_customer', year='2026', month='1')
        self.assertEqual(view['source_name'], 'FBL5N OPEN ITEM')
        self.assertEqual(view['net_total'], 37800)
        self.assertEqual(view['top_total'], 37300)
        self.assertEqual(view['eligible_count'], 12)
        self.assertEqual(len(view['rows']), 10)
        self.assertEqual((view['rows'][0]['customer'], view['rows'][0]['amount']), ('Customer 12', 5800))
        self.assertEqual(view['rows'][0]['aging'][2], '- 200')
        self.assertEqual(view['skipped'], 2)
        self.assertEqual(self.report('top_ten_aging_customer')['net_total'], 38500)
        self.assertEqual(self.report('top_ten_aging_customer', year='2025')['net_total'], 700)

    def test_new_invoice_ranks_only_rv_with_source_sign_and_extraction_period(self):
        view = self.report('top_ten_new_invoice', year='2026', month='1')
        self.assertEqual(view['source_name'], 'FBL5N ALL ITEM')
        self.assertEqual(view['basis'], 'Tanggal Penarikan SAP')
        self.assertFalse(view['aging'])
        self.assertTrue(view['new_invoice'])
        self.assertEqual(view['eligible_count'], 12)
        self.assertEqual(len(view['rows']), 10)
        self.assertEqual(view['rows'][0]['customer'], 'Customer 12')
        self.assertEqual(view['rows'][0]['amount'], 23925)
        self.assertEqual(view['rows'][-1]['customer'], 'Customer 03')
        self.assertEqual(view['net_total'], 155625)
        self.assertEqual(view['top_total'], 149925)
        self.assertEqual(view['skipped'], 2)
        self.assertIn('Document Type RV', view['calculation'])
        self.assertEqual(self.report('top_ten_new_invoice', year='2026', month='2')['rows'][0]['amount'], 100000)
        self.assertEqual(self.report('top_ten_new_invoice', year='2026')['rows'][0]['amount'], 102000)
        self.assertEqual(self.report('top_ten_new_invoice', year='2026', month='3')['rows'], [])
        self.assertEqual(self.report('top_ten_new_invoice', year='2025')['rows'][0]['amount'], 999999)

    def test_new_invoice_stays_empty_when_source_has_no_rv(self):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                records = db.execute("SELECT id,values_json FROM data_items WHERE dataset='fbl5n_all_item'").fetchall()
                kind_index = ALL_ITEM_COLUMNS.index('Document Type')
                for record_id, raw in records:
                    if str(json.loads(raw)[kind_index]).strip().upper() == 'RV':
                        db.execute('DELETE FROM data_items WHERE id=?', (record_id,))
        self.assertEqual(self.report('top_ten_new_invoice', year='2026')['rows'], [])
        self.assertTrue(self.report(year='2026')['rows'])

    def test_aging_metric_recalculates_rank_and_keeps_credit_adjustments(self):
        view = self.report('top_ten_aging_customer', year='2026', metric='current')
        self.assertEqual([row['customer'] for row in view['rows']], ['Customer 10', 'Customer 09', 'Customer 01'])
        self.assertEqual(view['net_total'], 10000)
        overdue = self.report('top_ten_aging_customer', year='2026', metric='overdue')
        self.assertEqual(overdue['rows'][0]['amount'], 5800)
        self.assertEqual(overdue['net_total'] + view['net_total'], 37800)

    def test_ties_use_customer_name_for_stable_ranking(self):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                self.receipt(db, '11', -950)
        rows = self.report(year='2026', month='1')['rows']
        self.assertEqual([row['customer'] for row in rows[:2]], ['Customer 11', 'Customer 12'])

    def test_source_changes_update_rank_without_altering_source_records(self):
        with closing(sqlite3.connect(self.database)) as db:
            before = db.execute('SELECT * FROM data_items ORDER BY id').fetchall()
        self.report(year='2026')
        self.report('top_ten_aging_customer')
        self.report('top_ten_new_invoice', year='2026')
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT * FROM data_items ORDER BY id').fetchall(), before)
            with db:
                self.receipt(db, '2', -100000)
        self.assertEqual(self.report(year='2026')['rows'][0]['customer'], 'Customer 02')

    def test_routes_navigation_empty_states_auth_and_parameter_validation(self):
        for page in TOP_TEN_PAGES:
            html = self.client.get('/', query_string={'page': page}).get_data(as_text=True)
            self.assertIn('TOP TEN DS', html)
            self.assertIn('id="topten-chart"', html)
            self.assertIn('aria-current="page"', html)
            for values in ({'year': 'bad'}, {'month': '13'}, {'year': '0000'}):
                self.assertEqual(self.client.get('/', query_string={'page': page, **values}).status_code, 400)
            client = create_app(dict(self.config, AUTH_REQUIRED=True)).test_client()
            self.assertEqual(client.get('/', query_string={'page': page}).status_code, 303)
        self.assertEqual(self.client.get('/?page=top_ten_aging_customer&metric=invalid').status_code, 400)
        self.assertEqual(self.client.get('/?page=top_ten_penerimaan&year=').status_code, 400)
        self.assertEqual(self.client.get('/?page=top_ten_new_invoice&year=').status_code, 400)
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute('DELETE FROM data_items')
        for page in TOP_TEN_PAGES:
            html = self.client.get('/', query_string={'page': page}).get_data(as_text=True)
            self.assertIn('Belum ada customer untuk diperingkat', html)
            self.assertNotIn('class="topten-chart-row"', html)


if __name__ == '__main__':
    unittest.main()
