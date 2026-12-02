"""Chart comparisons must not compare a partial year with twelve prior months."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from werkzeug.datastructures import MultiDict

from app import create_app
from database_items import ALL_ITEM_COLUMNS
from ds_customer_dashboard import make_customer_dashboard


class CustomerChartTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = str(Path(temporary.name) / 'customer-chart.sqlite3')
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False,
                               'DATABASE': self.database, 'SECRET_KEY': 'customer-chart-tests'})
        with closing(sqlite3.connect(self.database)) as db, db:
            for customer, group in [('1', 'Group A'), ('2', 'Group B')]:
                db.execute('INSERT INTO data_items(dataset,values_json) VALUES (?,?)',
                           ('soldto_customer', json.dumps([customer, '', '', 'Customer ' + customer, group, 'Aktif'])))
            for period, release, payment in [('2025-01', 100, 50), ('2025-02', 0, 0),
                                              ('2025-12', 900, 900), ('2026-01', 120, 50),
                                              ('2026-02', 30, 100), ('2026-03', 15, 0)]:
                self.source(db, period, release, payment)
            self.source(db, '2026-01', 1000, 200, customer='2')

    @staticmethod
    def source(db, period, release, payment, customer='1'):
        for kind, amount in [('RV', release), ('DZ', -payment)]:
            values = {'Customer': customer, 'Tanggal Penarikan SAP': period + '-15',
                      'Document Type': kind, 'Amount in local currency': amount}
            db.execute('INSERT INTO data_items(dataset,values_json) VALUES (?,?)',
                       ('fbl5n_all_item', json.dumps([values.get(column, '') for column in ALL_ITEM_COLUMNS])))

    def report(self, **parameters):
        with closing(sqlite3.connect(self.database)) as db:
            return make_customer_dashboard(db, MultiDict({'customer_year': '2026', 'group': 'Group A', **parameters}))

    def test_comparison_uses_matching_months_and_keeps_full_filtered_totals(self):
        chart = self.report()['chart']
        self.assertEqual(chart['observed'], 3)
        self.assertEqual(chart['comparable'], 2)
        self.assertEqual(chart['totals']['release']['label'], '165')
        # Jan + Feb = 150 against 100. Prior December and current March are
        # excluded from YoY because neither has a matching observation.
        self.assertEqual(chart['totals']['release']['change'], '+50,00%')
        self.assertEqual(chart['totals']['payment']['change'], '+200,00%')
        self.assertEqual(chart['totals']['net']['label'], '15')

    def test_missing_months_zero_and_negative_net_remain_distinct(self):
        chart = self.report()['chart']
        self.assertEqual(chart['rows'][0]['net'], '70')
        self.assertEqual(chart['rows'][1]['net'], '-70')
        self.assertEqual(chart['rows'][1]['previous_release'], '0')
        self.assertIsNone(chart['rows'][3]['release'])
        self.assertIsNone(chart['rows'][3]['net'])
        self.assertEqual(chart['payment_ahead'], 1)
        self.assertEqual(chart['peak_payment'], {'month': 'Feb', 'label': '100'})

    def test_group_customer_and_month_filters_apply_to_chart(self):
        chart = self.report(group='Group B', customer='2', customer_month='1')['chart']
        self.assertEqual(chart['months'], 1)
        self.assertEqual(chart['rows'][0]['release'], '1000')
        self.assertEqual(chart['totals']['net']['label'], '800')
        self.assertEqual(chart['comparable'], 0)
        chart = self.report(customer_month='2')['chart']
        self.assertEqual(chart['rows'][0]['month'], 'Feb')
        self.assertEqual(chart['totals']['net']['direction'], 'down')
        self.assertIsNone(chart['totals']['release']['change'])  # Baseline is zero.

    def test_no_current_data_is_not_reported_as_zero(self):
        chart = self.report(customer_year='2027')['chart']
        self.assertEqual(chart['observed'], 0)
        self.assertEqual(chart['totals']['release']['label'], '—')
        self.assertIsNone(chart['totals']['payment']['change'])
        self.assertEqual(chart['totals']['net']['label'], '—')
        self.assertIsNone(chart['peak_payment'])
        self.assertEqual(chart['rows'][0]['previous_release'], '120')


if __name__ == '__main__':
    unittest.main()
