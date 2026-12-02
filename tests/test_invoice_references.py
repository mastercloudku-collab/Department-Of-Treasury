"""Multiline reference numbers stay textual through storage and Excel."""
import io
import json
import sqlite3
import unittest
from contextlib import closing

from openpyxl import load_workbook

from tests.test_po_pricing import POPricingTests, invoice_row


class InvoiceReferenceTests(unittest.TestCase):
    def setUp(self):
        self.fixture = POPricingTests()
        self.fixture.setUp()
        self.fixture.po()
        self.references = '\n'.join(f'{number:020d}' for number in range(1, 201))

    def tearDown(self):
        self.fixture.tearDown()

    def export(self):
        response = self.fixture.client.get('/invoices/download.xlsx')
        self.assertEqual(response.status_code, 200)
        return load_workbook(io.BytesIO(response.data))

    def upload(self, workbook):
        output = io.BytesIO()
        workbook.save(output)
        workbook.close()
        output.seek(0)
        return self.fixture.client.post('/invoices/import', data={
            'csrf': self.fixture.csrf, 'revision': str(self.fixture.state()['revision']),
            'po_revision': str(self.fixture.state('po-direct-selling')['revision']),
            'excel_file': (output, 'referensi.xlsx')})

    def test_long_reference_list_saves_and_roundtrips_excel_as_text(self):
        state = self.fixture.invoices([invoice_row(no_referensi=self.references)])
        self.assertEqual(state['rows'][0]['values']['no_referensi'], self.references)
        workbook = self.export()
        headers = [cell.value for cell in workbook.active[1]]
        index = headers.index('No Referensi')
        self.assertEqual(headers[index - 1], 'Nomor SPB')
        cell = workbook.active.cell(2, index + 1)
        self.assertEqual(cell.value, self.references)
        self.assertEqual(cell.data_type, 's')
        self.assertEqual(cell.number_format, '@')
        self.assertTrue(cell.alignment.wrap_text)
        response = self.upload(workbook)
        self.assertEqual(response.status_code, 200, response.data[:300])
        self.assertEqual(self.fixture.state()['rows'][1]['values']['no_referensi'], self.references)

    def test_old_workbook_and_stored_rows_without_reference_are_supported(self):
        self.fixture.invoices([invoice_row()])
        with closing(sqlite3.connect(self.fixture.config['DATABASE'])) as db, db:
            identifier, raw = db.execute('SELECT id,values_json FROM invoice_rows').fetchone()
            values = json.loads(raw)
            values.pop('no_referensi', None)
            db.execute('UPDATE invoice_rows SET values_json=? WHERE id=?', (json.dumps(values), identifier))
        self.assertEqual(self.fixture.state()['rows'][0]['values']['no_referensi'], '')
        workbook = self.export()
        headers = [cell.value for cell in workbook.active[1]]
        workbook.active.delete_cols(headers.index('No Referensi') + 1)
        response = self.upload(workbook)
        self.assertEqual(response.status_code, 200, response.data[:300])
        self.assertEqual(self.fixture.state()['rows'][1]['values']['no_referensi'], '')

    def test_reference_normalization_and_limit(self):
        state = self.fixture.invoices([invoice_row(no_referensi=' 00001\t00002\r\n\r\n00003 ')])
        self.assertEqual(state['rows'][0]['values']['no_referensi'], '00001\n00002\n00003')
        response = self.fixture.save('invoices', [invoice_row(no_referensi='1' * 20001)])
        self.assertEqual(response.status_code, 400)
        self.assertIn('20000', response.json['error'])
        self.assertEqual(len(self.fixture.state()['rows']), 1)


if __name__ == '__main__':
    unittest.main()
