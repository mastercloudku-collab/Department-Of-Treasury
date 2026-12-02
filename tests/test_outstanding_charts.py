"""Charts preserve snapshot selection, signed values, and missing months."""
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from pypdf import PdfReader
from werkzeug.datastructures import MultiDict

from app import create_app
from outstanding_136 import make_outstanding_136


class OutstandingChartTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = str(Path(temporary.name) / 'outstanding.sqlite3')
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False,
                               'DATABASE': self.database, 'SECRET_KEY': 'outstanding-chart-tests'})
        self.client = self.app.test_client()
        columns = ['Customer', 'Name 2', 'Amount in local currency', 'Local Currency',
                   'Arrears after net due date', 'Tanggal Penarikan SAP']
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE data_sets SET columns_json=? WHERE dataset='fbl5n_open_item'", (json.dumps(columns),))
            rows = [('A', 100, 136, '2025-09-30'), ('B', 20, 366, '2025-09-30'),
                    ('A', 150, 136, '2026-08-31'), ('B', 40, 366, '2026-08-31'),
                    ('A', 999, 136, '2026-09-29'), ('A', 100, 136, '2026-09-30'),
                    ('A', 60, 366, '2026-09-30'), ('A', 10, 0, '2026-09-30'),
                    ('B', 40, 136, '2026-09-30'), ('B', -5, 366, '2026-09-30'),
                    ('CREDIT', -10, 366, '2026-09-30'), ('ZERO', 0, 366, '2026-09-30')]
            rows += [(f'Other {index}', 1, 0, '2026-09-30') for index in range(10)]
            for name, billions, days, snapshot in rows:
                db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                           ('fbl5n_open_item', json.dumps([name, name, billions * 10**9, 'IDR', days, snapshot])))
            db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                       ('fbl5n_open_item', json.dumps(['USD', 'USD', 999 * 10**9, 'USD', 366, '2026-09-30'])))

    def report(self, period='2026-09'):
        with closing(sqlite3.connect(self.database)) as db:
            return make_outstanding_136(db, MultiDict({'outstanding_period': period}))

    def test_chart_totals_match_tables_and_signed_buckets(self):
        report = self.report()
        chart = report['charts']
        self.assertEqual(chart['outstanding'], '185000000000')
        self.assertEqual(chart['total'], '205000000000')
        self.assertEqual(chart['mom'], '-5000000000')
        self.assertEqual(chart['yoy'], '65000000000')
        groups = {row['name']: row for row in chart['groups']}
        self.assertEqual(groups['B']['amounts']['over_365'], '-5000000000')
        self.assertEqual(groups['CREDIT']['outstanding'], '-10000000000')
        self.assertEqual(groups['ZERO']['outstanding'], '0')
        self.assertNotIn('USD', groups)
        self.assertEqual(sum(int(row['outstanding']) for row in chart['groups']), int(chart['outstanding']))
        self.assertEqual(sum(int(row['value']) for row in chart['aging']), int(chart['total']))
        self.assertEqual(report['totals']['profile'][2], '185,000')

    def test_trend_keeps_missing_months_and_uses_latest_monthly_snapshot(self):
        trend = self.report()['charts']['trend']
        self.assertEqual(len(trend), 13)
        self.assertEqual(trend[0]['period'], '2025-09')
        self.assertEqual(trend[0]['value'], '120000000000')
        self.assertIsNone(trend[1]['value'])
        self.assertEqual(trend[-2]['value'], '190000000000')
        self.assertEqual(trend[-1]['value'], '185000000000')
        prior = self.report('2026-08')['charts']
        self.assertEqual(prior['outstanding'], '190000000000')
        self.assertIsNone(prior['mom'])
        self.assertEqual(prior['trend'][-1]['period'], '2026-08')

    def test_pdf_includes_vector_charts_and_preserves_a4(self):
        response = self.client.get('/outstanding-136/download.pdf?outstanding_period=2026-09')
        self.assertEqual(response.status_code, 200)
        book = PdfReader(io.BytesIO(response.data))
        text = '\n'.join(page.extract_text() for page in book.pages)
        self.assertIn('GRAFIK OUTSTANDING', text)
        self.assertIn('10 Group terbesar', text)
        self.assertIn('Saldo per kelompok umur', text)
        self.assertIn('185,000', text)
        self.assertEqual(len(book.pages), 3)
        for page in book.pages:
            self.assertAlmostEqual(float(page.mediabox.width), 841.8898, places=2)
            self.assertAlmostEqual(float(page.mediabox.height), 595.2756, places=2)

    def test_empty_report_and_unsafe_group_names(self):
        with closing(sqlite3.connect(self.database)) as db, db:
            name = '</script><img src=x onerror=alert(1)>'
            db.execute("INSERT INTO data_items(dataset,values_json) VALUES('fbl5n_open_item',?)",
                       (json.dumps(['X', name, 1, 'IDR', 366, '2026-09-30']),))
        html = self.client.get('/?page=outstanding_136&outstanding_period=2026-09').get_data(as_text=True)
        self.assertIn('outstanding-chart-data', html)
        self.assertNotIn(name, html)
        self.assertIn('\\u003c/script\\u003e', html)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("DELETE FROM data_items WHERE dataset='fbl5n_open_item'")
        response = self.client.get('/?page=outstanding_136')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('id="outstanding-chart-data"', response.get_data(as_text=True))


if __name__ == '__main__':
    unittest.main()
