import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from openpyxl import load_workbook

from app import create_app
from database_items import (KPI_PENERIMAAN_BULANAN_COLUMNS, KPI_PENERIMAAN_COLUMNS,
                            filter_column)
from kpi_monthly import TRIGGER_INDEX, source_month_rows


class MonthlyKPITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False,
                               'SECRET_KEY': 'kpi-test', 'DATABASE': str(Path(self.temp.name) / 'test.db')})
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def state(self):
        return self.client.get('/database/kpi-monthly/data').json

    def save(self, state, rows):
        return self.client.post('/database/kpi-monthly/save', data={
            'csrf': self.csrf, 'revision': state['revision'], 'rows': json.dumps(rows)})

    def add_source_months(self):
        columns = KPI_PENERIMAAN_COLUMNS
        date_index = filter_column(columns, ('Tanggal Penarikan SAP', 'Tanggal Penarikan'))
        reference_index = filter_column(columns, ('Invoice reference', 'Invoice Reference'))
        document_date_index = filter_column(columns, ('Document Date',))
        amount_index = filter_column(columns, ('Amount in local currency', 'Amount in Local Currency'))
        trigger = 'INV-KPI-0012025-11-15'
        months = [(2025, 12), *((2026, month) for month in range(1, 13))]
        with sqlite3.connect(self.app.config['DATABASE']) as db:
            with db:
                for offset, (year, month) in enumerate(months):
                    values = [''] * len(columns)
                    values[date_index] = f'{year:04d}-{month:02d}-15'
                    values[reference_index] = 'INV-KPI-001'
                    values[document_date_index] = '2025-11-15'
                    values[amount_index] = str(1300 - offset * 100)
                    db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                               ('database_kpi_penerimaan', json.dumps(values)))
        return trigger

    def test_save_reload_export_and_delete(self):
        trigger = self.add_source_months()
        state = self.state()
        fields = {label: str(index) for index, label in enumerate(KPI_PENERIMAAN_BULANAN_COLUMNS)}
        saved = self.save(state, [{'id': None, 'values': {
            str(TRIGGER_INDEX): trigger,
            fields['DES 25']: '999999',
            fields['DES - JAN']: '999999',
        }}])
        self.assertEqual(saved.status_code, 200)
        row = self.state()['rows'][0]['values']
        self.assertEqual(row[fields['DES 25']], '1300')
        self.assertEqual(row[fields['JAN 26']], '1200')
        self.assertEqual(row[fields['DES - JAN']], '100')
        self.assertEqual(row[fields['JAN - FEB']], '100')
        self.assertEqual(row[fields['NOV - DES']], '100')
        response = self.client.get('/database/database_kpi_penerimaan_bulanan/download.xlsx')
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.data))
        self.addCleanup(workbook.close)
        self.assertEqual(workbook.active.max_column, len(KPI_PENERIMAAN_BULANAN_COLUMNS))
        self.assertEqual(workbook.active.cell(2, int(fields['DES 25']) + 1).value, 1300)
        self.assertEqual(workbook.active.cell(2, int(fields['DES - JAN']) + 1).value, 100)
        self.assertEqual(self.save(saved.json, []).status_code, 200)
        self.assertEqual(self.state()['rows'], [])

    def test_stale_save_and_invalid_values_preserve_data(self):
        state = self.state()
        self.assertEqual(self.save(state, [{'id': None, 'values': {
            str(TRIGGER_INDEX): 'TRIGGER-STALE-CHECK'}}]).status_code, 200)
        self.assertEqual(self.save(state, []).status_code, 409)
        current = self.state()
        self.assertEqual(self.save(current, [{'id': None, 'values': {'999': 'invalid'}}]).status_code, 400)
        self.assertEqual(self.state(), current)
        self.assertEqual(self.save(current, [{'id': 99999, 'values': {
            str(TRIGGER_INDEX): 'OTHER'}}]).status_code, 400)
        self.assertEqual(self.state(), current)

    def test_grid_and_nested_menu_render(self):
        html = self.client.get('/?page=database_kpi_penerimaan_bulanan').get_data(as_text=True)
        self.assertIn('class="nav-subgroup kpi-nav"', html)
        self.assertIn('id="directory-grid"', html)
        self.assertIn('DES 25', html)
        self.assertIn('NOV - DES', html)
        self.assertNotIn('Tambah data</a>', html)

    def test_kpi_database_filter_page_renders(self):
        response = self.client.get('/?page=database_kpi_penerimaan')
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('id="kpi-filter-month"', html)
        self.assertIn('name="kpi_filter_field"', html)
        self.assertIn('data-print-pdf', html)

    def test_source_cache_isolated_between_database_files(self):
        columns = KPI_PENERIMAAN_COLUMNS
        date_index = filter_column(columns, ('Tanggal Penarikan SAP', 'Tanggal Penarikan'))
        reference_index = filter_column(columns, ('Invoice reference', 'Invoice Reference'))
        document_date_index = filter_column(columns, ('Document Date',))
        amount_index = filter_column(columns, ('Amount in local currency', 'Amount in Local Currency'))
        trigger = 'INV-CACHE-0012025-11-15'

        def seed(path, amount):
            values = [''] * len(columns)
            values[date_index] = '2025-12-15'
            values[reference_index] = 'INV-CACHE-001'
            values[document_date_index] = '2025-11-15'
            values[amount_index] = str(amount)
            with closing(sqlite3.connect(path)) as db:
                with db:
                    db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                               ('database_kpi_penerimaan', json.dumps(values)))
                    db.execute("UPDATE data_items SET updated_at='same' WHERE dataset=?",
                               ('database_kpi_penerimaan',))
                return source_month_rows(db, (2025, 12))

        first = seed(self.app.config['DATABASE'], 900)
        with tempfile.TemporaryDirectory() as other_directory:
            other_app = create_app({'TESTING': True, 'AUTH_REQUIRED': False,
                                    'SECRET_KEY': 'kpi-cache-test',
                                    'DATABASE': str(Path(other_directory) / 'other.db')})
            second = seed(other_app.config['DATABASE'], 500)

        field = str(KPI_PENERIMAAN_BULANAN_COLUMNS.index('DES 25'))
        self.assertEqual(first['rows'][0]['values'][field], '900')
        self.assertEqual(second['rows'][0]['values'][field], '500')

    def test_csrf_is_required(self):
        self.assertEqual(self.client.post('/database/kpi-monthly/save', data={
            'revision': self.state()['revision'], 'rows': '[]'}).status_code, 400)
