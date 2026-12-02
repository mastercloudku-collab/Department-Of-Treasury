"""Financial bridge identities, requested comparison directions and Excel formulas."""
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

from app import create_app
from database_items import ALL_ITEM_COLUMNS
from ds_trend_report import make_trend_report


class DSTrendTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = str(Path(self.temp.name) / 'trend.sqlite3')
        self.config = {'DATABASE': self.database, 'SECRET_KEY': 'ds-trend-test',
                       'AUTH_REQUIRED': False, 'TESTING': True}
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.open_columns = ['Clearing Document', 'Amount in local currency']
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute("UPDATE data_sets SET columns_json=? WHERE dataset='fbl5n_open_item'",
                           (json.dumps(self.open_columns),))
                for values in [['2024-12-15', 900000], ['2024-12-31', 1000000],
                               ['2024-12-31', -100], ['2025-01-31', 999999999]]:
                    self.insert(db, 'fbl5n_open_item', values)
                for month in range(1, 13):
                    self.month(db, f'2025-{month:02}', 100 * month, 150 * month)
                for month in range(1, 4):
                    self.month(db, f'2026-{month:02}', 1000 * month, 1500 * month)

    def insert(self, db, dataset, values):
        db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)', (dataset, json.dumps(values)))

    def month(self, db, period, payment, invoice):
        for kind, amount in [('AB', -payment - 10), ('DZ', 5), ('DA', 5),
                             ('RV', invoice + 100), (' rv ', -100), ('DR', 999999999)]:
            values = {'Tanggal Penarikan SAP': period + '-15', 'Document Type': kind,
                      'Amount in local currency': amount, 'Posting Date': '2026-12-15'}
            self.insert(db, 'fbl5n_all_item', [values.get(column, '') for column in ALL_ITEM_COLUMNS])

    def report(self, **options):
        with closing(sqlite3.connect(self.database)) as db:
            return make_trend_report(db, {'report_period': '2026-03', 'unit': 'billion', **options})

    def remove_month(self, period):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                for record_id, raw in db.execute("SELECT id,values_json FROM data_items WHERE dataset='fbl5n_all_item'").fetchall():
                    values = json.loads(raw)
                    if str(values[0]).startswith(period):
                        db.execute('DELETE FROM data_items WHERE id=?', (record_id,))

    def test_opening_snapshot_and_all_five_monthly_rows(self):
        report = self.report()
        self.assertEqual(report['anchor']['date'], '2024-12-31')
        self.assertEqual(report['anchor']['amount'], 999900)
        self.assertEqual(report['anchor']['count'], 2)
        self.assertEqual(report['periods'], ['2025-03', '2026-02', '2026-03'])
        self.assertEqual([row['values'][2] for row in report['rows']],
                         [1005300, 3000, 1002300, 4500, 1006800])
        self.assertEqual(report['ledger']['2026-02']['ending'], report['rows'][0]['values'][2])
        for key, value in report['ledger'].items():
            if value['beginning'] is not None and value['payment'] is not None and value['invoice'] is not None:
                self.assertEqual(value['after'], value['beginning'] - value['payment'], key)
                self.assertEqual(value['ending'], value['after'] + value['invoice'], key)

    def test_exact_mom_yoy_and_current_over_previous_ytd_formulas(self):
        report = self.report()
        payment = report['rows'][1]
        invoice = report['rows'][3]
        self.assertEqual(payment['ytd'], [600, 6000])
        self.assertEqual(invoice['ytd'], [900, 9000])
        self.assertEqual(payment['comparisons'][0]['percent'], Decimal('.5'))
        self.assertEqual(payment['comparisons'][1]['percent'], 9)
        self.assertEqual(payment['comparisons'][2]['percent'], 9)
        self.assertEqual(payment['comparisons'][2]['delta'], 5400)
        self.assertEqual([item['delta'] for item in invoice['comparisons']], [1500, 4050, 8100])
        self.assertEqual([item['percent'] for item in invoice['comparisons']], [Decimal('.5'), 9, 9])

    def test_january_crosses_year_boundary_with_twelve_month_yoy(self):
        report = self.report(report_period='2026-01')
        self.assertEqual(report['periods'], ['2025-01', '2025-12', '2026-01'])
        self.assertEqual(report['rows'][0]['values'][2], 1003800)
        self.assertEqual(report['rows'][1]['values'][0], 100)
        self.assertEqual(report['rows'][1]['comparisons'][1]['percent'], 9)
        self.assertEqual(report['rows'][1]['ytd'], [100, 1000])

    def test_missing_month_breaks_balance_chain_and_marks_partial_ytd(self):
        self.remove_month('2026-02')
        report = self.report()
        self.assertEqual(report['gaps'], ['2026-02'])
        self.assertIsNone(report['rows'][0]['values'][2])
        self.assertIsNone(report['rows'][2]['values'][2])
        self.assertIsNone(report['rows'][4]['values'][2])
        self.assertEqual(report['rows'][1]['values'][2], 3000)
        self.assertEqual(report['rows'][1]['ytd'][1], 4000)
        self.assertEqual(report['ytd'][1]['covered'], 2)
        self.assertFalse(report['ytd'][1]['complete'])
        self.assertIsNone(report['rows'][1]['comparisons'][2]['percent'])
        self.assertIsNone(report['rows'][3]['comparisons'][2]['delta'])

    def test_zero_is_distinct_from_missing_and_division_by_zero_is_unavailable(self):
        self.remove_month('2026-02')
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                self.month(db, '2026-02', 0, 0)
        report = self.report()
        payment = report['rows'][1]
        self.assertEqual(payment['values'][1], 0)
        self.assertEqual(payment['comparisons'][0]['delta'], 3000)
        self.assertTrue(payment['comparisons'][0]['zero_base'])
        self.assertIsNone(payment['comparisons'][0]['percent'])
        self.assertEqual(report['rows'][3]['comparisons'][0]['delta'], 4500)
        self.assertTrue(report['ytd'][1]['complete'])

    def test_snapshot_can_reconstruct_earlier_months_without_losing_precision(self):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute("DELETE FROM data_items WHERE dataset='fbl5n_open_item'")
                self.insert(db, 'fbl5n_open_item', ['2026-03-31', '1006800,25'])
        report = self.report()
        # A month-end snapshot anchors that month's ending balance; the opening
        # balance is reconstructed by reversing that month's movements.
        self.assertEqual(report['rows'][0]['values'][2], Decimal('1005300.25'))
        self.assertEqual(report['rows'][4]['values'][2], Decimal('1006800.25'))
        self.assertEqual(report['rows'][4]['values'][0], Decimal('1000200.25'))
        self.assertEqual(report['rows'][4]['labels'][2], '0,00')

    def test_source_revisions_recalculate_and_reads_preserve_database(self):
        with closing(sqlite3.connect(self.database)) as db:
            before = db.execute('SELECT * FROM data_items ORDER BY id').fetchall()
        first = self.report()
        self.report()
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT * FROM data_items ORDER BY id').fetchall(), before)
            with db:
                values = {'Tanggal Penarikan SAP': '2026-03-31', 'Document Type': 'RV', 'Amount in local currency': -250}
                self.insert(db, 'fbl5n_all_item', [values.get(column, '') for column in ALL_ITEM_COLUMNS])
        self.assertEqual(self.report()['rows'][4]['values'][2], first['rows'][4]['values'][2] - 250)

    def test_missing_anchor_or_required_source_column_never_invents_balances(self):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute("DELETE FROM data_items WHERE dataset='fbl5n_open_item'")
        report = self.report()
        self.assertIsNone(report['anchor'])
        self.assertIsNone(report['rows'][0]['values'][2])
        self.assertIsNone(report['rows'][4]['values'][2])
        self.assertEqual(report['rows'][1]['values'][2], 3000)
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                columns = [name if name != 'Document Type' else 'Unknown Type' for name in ALL_ITEM_COLUMNS]
                db.execute("UPDATE data_sets SET columns_json=? WHERE dataset='fbl5n_all_item'", (json.dumps(columns),))
        report = self.report()
        self.assertFalse(report['source']['ready'])
        self.assertIsNone(report['rows'][1]['values'][2])

    def test_html_authentication_units_and_invalid_parameters(self):
        html = self.client.get('/?page=dashboard_laporan_ds&report_period=2026-03&unit=billion').get_data(as_text=True)
        self.assertIn('TREND AR DIRECT SELLING', html)
        self.assertIn('IDR Miliar', html)
        self.assertIn('Mar-25', html)
        self.assertIn('data-comparison="ytd-billion"', html)
        self.assertEqual(self.report(unit='billion')['rows'][4]['labels'][2], '0,00')
        for values in ({'report_period': 'invalid'}, {'report_period': '2026-13'},
                       {'report_period': '0001-01'}, {'unit': 'invalid'}):
            for path in ('/?page=dashboard_laporan_ds&', '/ds-trend/download.xlsx?'):
                from urllib.parse import urlencode
                self.assertEqual(self.client.get(path + urlencode(values)).status_code, 400)
        client = create_app(dict(self.config, AUTH_REQUIRED=True)).test_client()
        self.assertEqual(client.get('/?page=dashboard_laporan_ds').status_code, 303)
        self.assertEqual(client.get('/ds-trend/download.xlsx').status_code, 303)

    def test_excel_preserves_source_numbers_bridge_and_comparison_formulas(self):
        response = self.client.get('/ds-trend/download.xlsx?report_period=2026-03&unit=billion')
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.data))
        self.addCleanup(workbook.close)
        self.assertEqual(workbook.sheetnames, ['Dashboard Laporan DS', 'Sumber Bulanan', 'Saldo Acuan'])
        sheet = workbook.active
        self.assertEqual(sheet['N2'].value, 1000000000)
        self.assertEqual(sheet['N5'].value, True)
        self.assertEqual(sheet['N6'].value, True)
        self.assertEqual(sheet['H9'].value, '=IF(COUNT(D9,C9)=2,(D9-C9)*$N$2/1000000000,"")')
        self.assertEqual(sheet['I7'].value, '=IF(AND(COUNT(D7,B7)=2,B7<>0),D7/B7-1,"")')
        self.assertEqual(sheet['K7'].value, '=IF(AND(AND($N$5,$N$6,COUNT(F7,E7)=2),E7<>0),F7/E7-1,"")')
        self.assertIn('(F9-E9)*$N$2/1000000000', sheet['L9'].value)
        self.assertEqual(sheet['G9'].value, '=IF(AND(COUNT(D9,C9)=2,C9<>0),D9/C9-1,"")')
        self.assertEqual(workbook['Saldo Acuan']['B3'].value, 999900)
        ledger = workbook['Sumber Bulanan']
        row_map = {ledger.cell(row, 1).value: row for row in range(2, ledger.max_row + 1)}
        march = row_map['2026-03']
        february = row_map['2026-02']
        self.assertEqual(ledger.cell(march, 3).value, 3000)
        self.assertEqual(ledger.cell(march, 4).value, 4500)
        self.assertEqual(ledger.cell(march, 5).value, f'=G{february}')
        self.assertEqual(ledger.cell(march, 6).value, f'=E{march}-C{march}')
        self.assertEqual(ledger.cell(march, 7).value, f'=F{march}+D{march}')
        self.assertTrue(workbook.calculation.fullCalcOnLoad)


if __name__ == '__main__':
    unittest.main()
