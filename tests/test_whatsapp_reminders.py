"""WhatsApp reminders must not retry messages with an unknown send result."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app import create_app


class WhatsAppReminderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = str(Path(temporary.name) / 'whatsapp.sqlite3')
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False,
                               'SECRET_KEY': 'whatsapp-reminder-tests', 'DATABASE': self.database})
        self.client = self.app.test_client()
        self.app.config.update(WHATSAPP_ACCESS_TOKEN='token', WHATSAPP_PHONE_NUMBER_ID='phone-id')
        with self.client.session_transaction() as session:
            session['csrf'] = 'whatsapp-csrf'
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('''INSERT INTO whatsapp_reminders
                (phone, scheduled_at, message, created_at, status, status_updated_at,
                 last_error)
                VALUES ('6281234567890', '2026-11-29T10:00+07:00', 'Pesan',
                        '2026-11-29T09:00+07:00', 'uncertain', '2026-11-29T10:10+07:00',
                        'Periksa status di Meta.')''')

    def test_unknown_send_result_cannot_be_retried(self):
        with patch('reminders.send_text') as send_text:
            response = self.client.post('/reminders/whatsapp/1/send', data={'csrf': 'whatsapp-csrf'})

        self.assertEqual(response.status_code, 303)
        send_text.assert_not_called()
        with closing(sqlite3.connect(self.database)) as db:
            status, error = db.execute(
                'SELECT status, last_error FROM whatsapp_reminders WHERE id=1').fetchone()
        self.assertEqual(status, 'uncertain')
        self.assertEqual(error, 'Periksa status di Meta.')


if __name__ == '__main__':
    unittest.main()
