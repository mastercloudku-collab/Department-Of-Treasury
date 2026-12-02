"""Small standard-library client for the Meta WhatsApp Cloud API."""
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class WhatsAppAPIError(Exception):
    pass


def api_enabled(config):
    return bool(config.get('WHATSAPP_ACCESS_TOKEN') and config.get('WHATSAPP_PHONE_NUMBER_ID'))


def send_text(config, recipient, message):
    """Submit one text message and return the Meta message id."""
    version = config.get('WHATSAPP_GRAPH_API_VERSION', 'v26.0')
    if not re.fullmatch(r'v[0-9]+\.[0-9]+', version):
        raise WhatsAppAPIError('Versi Graph API tidak valid.')
    token = config.get('WHATSAPP_ACCESS_TOKEN', '')
    phone_number_id = config.get('WHATSAPP_PHONE_NUMBER_ID', '')
    if not token or not phone_number_id:
        raise WhatsAppAPIError('WhatsApp Cloud API belum dikonfigurasi.')
    url = f'https://graph.facebook.com/{version}/{phone_number_id}/messages'
    payload = json.dumps({
        'messaging_product': 'whatsapp',
        'recipient_type': 'individual',
        'to': recipient,
        'type': 'text',
        'text': {'preview_url': False, 'body': message},
    }).encode('utf-8')
    req = Request(url, data=payload, headers={
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json',
        'Accept': 'application/json',
    }, method='POST')
    try:
        with urlopen(req, timeout=20) as response:
            result = json.loads(response.read().decode('utf-8'))
    except HTTPError as error:
        try:
            result = json.loads(error.read().decode('utf-8'))
            details = result.get('error', {})
            message_text = str(details.get('message', 'Permintaan ditolak Meta'))[:350]
            code = details.get('code')
            code_text = f' (kode {code})' if code is not None else ''
            raise WhatsAppAPIError(f'{message_text}{code_text}') from None
        except (ValueError, UnicodeDecodeError):
            raise WhatsAppAPIError(f'Meta API menolak permintaan (HTTP {error.code}).') from None
    except (URLError, TimeoutError, OSError) as error:
        raise WhatsAppAPIError(f'Tidak dapat menghubungi WhatsApp Cloud API: {error.reason if isinstance(error, URLError) else "koneksi terputus atau waktu habis"}.') from None
    messages = result.get('messages') or []
    if not messages or not messages[0].get('id'):
        raise WhatsAppAPIError('Meta menerima respons tanpa ID pesan.')
    return messages[0]['id']
