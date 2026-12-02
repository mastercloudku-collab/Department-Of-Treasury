"""Optional WebAuthn second factor and single-use recovery for SIG accounts."""
import hashlib
import json
import secrets
import sqlite3
import time
from urllib.parse import urlsplit

from flask import abort, g, redirect, render_template, request, session, url_for
from webauthn import (generate_authentication_options, generate_registration_options, options_to_json,
                      verify_authentication_response, verify_registration_response)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (AuthenticatorAttachment, AuthenticatorSelectionCriteria,
                                      AuthenticatorTransport, PublicKeyCredentialDescriptor,
                                      UserVerificationRequirement)
from werkzeug.security import check_password_hash


def init_device_auth(db):
    db.execute('''CREATE TABLE IF NOT EXISTS device_credentials (
        account VARCHAR(80) PRIMARY KEY, origin VARCHAR(255) NOT NULL,
        credential_id TEXT NOT NULL, public_key TEXT NOT NULL,
        sign_count INTEGER NOT NULL, recovery_digest VARCHAR(64) NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS device_challenges (
        token VARCHAR(64) PRIMARY KEY, expires INTEGER NOT NULL)''')
    db.execute('CREATE INDEX IF NOT EXISTS device_challenges_expiration ON device_challenges(expires)')


def account_version(user):
    return hashlib.sha256(user['password_hash'].encode()).hexdigest()


def account_key(source, user_id):
    return f'{source}:{user_id}'


def credential_for(db, source, user_id):
    return db.execute('SELECT * FROM device_credentials WHERE account=?',
                      (account_key(source, user_id),)).fetchone()


def issue_challenge(db):
    token = secrets.token_hex(32)
    now = int(time.time())
    with db:
        db.execute('DELETE FROM device_challenges WHERE expires <= ?', (now,))
        db.execute('INSERT INTO device_challenges (token, expires) VALUES (?, ?)', (token, now + 300))
    return token


def consume_challenge(db, token):
    with db:
        return db.execute('DELETE FROM device_challenges WHERE token=? AND expires>?',
                          (token, int(time.time()))).rowcount == 1


def current_origin():
    origin = request.host_url.rstrip('/')
    if request.is_secure or urlsplit(origin).hostname == 'localhost':
        return origin
    return None


def begin_device_login(db, user, source):
    session.clear()
    session['csrf'] = secrets.token_hex(32)
    session['device_login'] = {'source': source, 'id': user['id'], 'version': account_version(user),
                               'token': issue_challenge(db)}
    return redirect(url_for('device_login'), code=303)


def register_device_auth(app, get_db, complete_login, throttle_login):
    @app.route('/account/device', methods=['GET', 'POST'])
    def device_settings():
        user = getattr(g, 'user', None)
        if not user:
            abort(403)
        db = get_db()
        source = session['auth_source']
        account = account_key(source, user['id'])
        saved = credential_for(db, source, user['id'])
        origin = current_origin()
        if request.method == 'GET':
            return render_template('device_auth.html', saved=saved, can_register=bool(origin))
        request.max_content_length = 64 * 1024
        payload = request.get_json()
        if not isinstance(payload, dict):
            abort(400)
        action = payload.get('action')
        if action == 'begin':
            if saved or not origin:
                return {'error': 'Pendaftaran perangkat tidak tersedia.'}, 409
            throttle_login()
            password = payload.get('password')
            if not isinstance(password, str) or len(password) > 1024 or not check_password_hash(
                    user['password_hash'], password):
                return {'error': 'Kata sandi tidak sesuai.'}, 400
            token = issue_challenge(db)
            session['device_registration'] = {'token': token, 'account': account, 'origin': origin,
                                              'version': account_version(user)}
            options = generate_registration_options(
                rp_id=urlsplit(origin).hostname, rp_name='SIG', user_name=user['username'],
                user_id=hashlib.sha256(account.encode()).digest(), challenge=bytes.fromhex(token),
                authenticator_selection=AuthenticatorSelectionCriteria(
                    authenticator_attachment=AuthenticatorAttachment.PLATFORM,
                    user_verification=UserVerificationRequirement.REQUIRED),
                timeout=60000)
            return {'options': json.loads(options_to_json(options))}
        pending = session.pop('device_registration', None)
        credential = payload.get('credential')
        if (action != 'finish' or not isinstance(credential, dict) or not pending
                or not origin or saved or pending['account'] != account
                or pending['origin'] != origin or pending['version'] != account_version(user)
                or not consume_challenge(db, pending['token'])):
            return {'error': 'Pendaftaran kedaluwarsa. Mulai ulang pendaftaran.'}, 400
        try:
            verified = verify_registration_response(
                credential=credential, expected_challenge=bytes.fromhex(pending['token']),
                expected_origin=origin, expected_rp_id=urlsplit(origin).hostname,
                require_user_verification=True)
        except (WebAuthnException, TypeError, ValueError):
            return {'error': 'Verifikasi perangkat gagal. Coba lagi.'}, 400
        recovery = secrets.token_hex(16)
        try:
            with db:
                db.execute('''INSERT INTO device_credentials
                    (account, origin, credential_id, public_key, sign_count, recovery_digest)
                    VALUES (?, ?, ?, ?, ?, ?)''',
                           (account, origin, bytes_to_base64url(verified.credential_id),
                            bytes_to_base64url(verified.credential_public_key), verified.sign_count,
                            hashlib.sha256(recovery.encode()).hexdigest()))
        except sqlite3.IntegrityError:
            return {'error': 'Akun sudah memiliki perangkat terdaftar.'}, 409
        g.activity_event = 'device_registered'
        return {'recovery': recovery}

    @app.route('/login/device', methods=['GET', 'POST'])
    def device_login():
        db = get_db()
        pending = session.get('device_login')
        if not pending:
            return redirect(url_for('login'), code=303)
        source, user_id = pending['source'], pending['id']
        if source == 'authorization':
            user = db.execute("SELECT id, user_name AS username, password_hash "
                              "FROM access_authorizations WHERE id=? AND status='Aktif'",
                              (user_id,)).fetchone()
        else:
            user = db.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
        saved = credential_for(db, source, user_id)
        if request.method == 'POST':
            g.activity_event = 'device_failed'
        active = db.execute('SELECT 1 FROM device_challenges WHERE token=? AND expires>?',
                            (pending['token'], int(time.time()))).fetchone()
        if not saved or not user or pending['version'] != account_version(user) or not active:
            session.pop('device_login', None)
            return redirect(url_for('login'), code=303)
        g.activity_actor = (saved['account'], user['username'])
        origin = saved['origin']
        on_registered_origin = origin == current_origin()
        challenge = bytes.fromhex(pending['token'])
        options = None
        if request.method == 'GET':
            if on_registered_origin:
                options = generate_authentication_options(
                    rp_id=urlsplit(origin).hostname, challenge=challenge, timeout=60000,
                    user_verification=UserVerificationRequirement.REQUIRED,
                    allow_credentials=[PublicKeyCredentialDescriptor(
                        id=base64url_to_bytes(saved['credential_id']),
                        transports=[AuthenticatorTransport.INTERNAL])])
            return render_template('device_auth.html', verifying=True, saved=saved,
                                   options=json.loads(options_to_json(options)) if options else None)
        request.max_content_length = 64 * 1024
        payload = request.get_json()
        if not isinstance(payload, dict):
            abort(400)
        session.pop('device_login', None)
        error = {'error': 'Verifikasi gagal. Kembali ke halaman masuk untuk mencoba lagi.'}
        if not consume_challenge(db, pending['token']):
            return error, 400
        if payload.get('action') == 'recover':
            recovery = payload.get('recovery')
            if not isinstance(recovery, str) or len(recovery.strip()) != 32:
                return error, 400
            digest = hashlib.sha256(recovery.strip().lower().encode()).hexdigest()
            if not secrets.compare_digest(saved['recovery_digest'], digest):
                return error, 400
            with db:
                changed = db.execute('DELETE FROM device_credentials WHERE account=? AND recovery_digest=?',
                                     (saved['account'], digest)).rowcount
            if changed != 1:
                return error, 400
            g.activity_event = 'device_recovery'
        elif (payload.get('action') == 'verify' and on_registered_origin
              and isinstance(payload.get('credential'), dict)):
            try:
                verified = verify_authentication_response(
                    credential=payload.get('credential'), expected_challenge=challenge,
                    expected_origin=origin, expected_rp_id=urlsplit(origin).hostname,
                    credential_public_key=base64url_to_bytes(saved['public_key']),
                    credential_current_sign_count=saved['sign_count'], require_user_verification=True)
            except (WebAuthnException, TypeError, ValueError):
                return error, 400
            if bytes_to_base64url(verified.credential_id) != saved['credential_id']:
                return error, 400
            if verified.new_sign_count != saved['sign_count']:
                with db:
                    changed = db.execute('''UPDATE device_credentials SET sign_count=?
                        WHERE account=? AND credential_id=? AND sign_count=?''',
                        (verified.new_sign_count, saved['account'], saved['credential_id'],
                         saved['sign_count'])).rowcount
                if changed != 1:
                    return error, 400
            g.activity_event = 'device_login'
        else:
            return error, 400
        complete_login(user, source)
        return {'redirect': url_for('index')}
