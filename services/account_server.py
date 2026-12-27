#!/usr/bin/env python3
"""Same-origin account and personal book backup API. Python 3.12; the AI configuration endpoint uses cryptography."""
from contextlib import contextmanager
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import ssl
from email.message import EmailMessage
from datetime import datetime
from pathlib import Path
from threading import BoundedSemaphore, Thread
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit, parse_qs
from ecdict_data import lookup_word, lookup_words, search_words
from word_details import get_word_details
from translation import translate_many, UpstreamRateLimited, rate_limit_remaining
from book_translations import hydrate_books
from book_translation_jobs import init_schema as init_translation_jobs, enqueue_changed, enqueue_job, find_book, job_view, BookTranslationWorker
from speech_service import get_speech, SpeechError
from book_covers import init_schema as init_covers, sync_covers, cover_views, generated_cover, CoverWorker, decode_cover, put_image, signature
import sqlite3
import time
import urllib.request
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typemusic_auth import handle_music_token
from quiettranslate_ai_config import handle_ai_config, init_schema as init_ai_config

DB = os.environ.get('TYPEWORDS_DB', '/var/lib/typewords/accounts.sqlite3')
ORIGIN = os.environ.get('TYPEWORDS_ORIGIN', 'https://type.liqiba.com')
COOKIE = '__Host-typewords_session'
MAX_BODY = 32 * 1024 * 1024
TTL = 30 * 86400
# Native app tokens are kept in the device keychain and remain revocable
# through logout and the existing account-security endpoints.
DEVICE_SESSION_EXPIRY = 253402300799
DESKTOP_CODE_TTL = 120
ITERATIONS = 600000
OTP_SECRET = os.environ.get('TYPEWORDS_OTP_SECRET', '')
CODE_TTL = 600
RESET_MAIL_SLOTS = BoundedSemaphore(4)
SEARCH_HISTORY_LIMIT = 30
DEFAULT_PAGES = {'/articles', '/words', '/memorize', '/word-search', '/?view=home'}

@contextmanager
def connect():
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()

def init_db():
    os.makedirs(os.path.dirname(os.path.abspath(DB)), mode=0o700, exist_ok=True)
    with connect() as db:
        db.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS translations (user_id INTEGER NOT NULL, hash TEXT NOT NULL,
          translated TEXT NOT NULL, created INTEGER NOT NULL, PRIMARY KEY(user_id,hash));
        CREATE TABLE IF NOT EXISTS collected_words (user_id INTEGER NOT NULL, word TEXT NOT NULL,
          data TEXT NOT NULL, created INTEGER NOT NULL, PRIMARY KEY(user_id,word));
        CREATE TABLE IF NOT EXISTS reading_progress (user_id INTEGER NOT NULL, book_id TEXT NOT NULL,
          article_id TEXT NOT NULL, chapter_index INTEGER NOT NULL, updated INTEGER NOT NULL,
          PRIMARY KEY(user_id,book_id));
        CREATE TABLE IF NOT EXISTS memory_states (user_id INTEGER PRIMARY KEY, data TEXT NOT NULL, revision INTEGER NOT NULL);

        CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
          salt TEXT NOT NULL, password TEXT NOT NULL, created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS quiettranslate_codes (digest TEXT PRIMARY KEY, challenge TEXT NOT NULL,
          web_session TEXT NOT NULL, user_id INTEGER NOT NULL, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS backups (user_id INTEGER PRIMARY KEY, data TEXT NOT NULL, updated INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS search_history (user_id INTEGER NOT NULL, word TEXT NOT NULL, updated INTEGER NOT NULL, PRIMARY KEY(user_id,word));
        CREATE TABLE IF NOT EXISTS user_preferences (user_id INTEGER PRIMARY KEY, default_page TEXT NOT NULL, updated INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS attempts (bucket TEXT PRIMARY KEY, count INTEGER NOT NULL, reset INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS account_email_changes (user_id INTEGER PRIMARY KEY, email TEXT NOT NULL,
          digest TEXT NOT NULL, expires INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, sent INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS email_codes (email TEXT NOT NULL, purpose TEXT NOT NULL,
          digest TEXT NOT NULL, expires INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
          sent INTEGER NOT NULL, PRIMARY KEY(email,purpose));
        CREATE TABLE IF NOT EXISTS password_reset_codes (email TEXT PRIMARY KEY, user_id INTEGER,
          digest TEXT NOT NULL, expires INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
          sent INTEGER NOT NULL);
        ''')
        init_ai_config(db)
        init_translation_jobs(db)
        init_covers(db)
        columns = {r['name'] for r in db.execute('PRAGMA table_info(users)')}
        if 'email' not in columns: db.execute('ALTER TABLE users ADD COLUMN email TEXT')
        if 'email_verified' not in columns: db.execute('ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0')
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS users_email ON users(email)')
    os.chmod(DB, 0o600)

def digest(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), ITERATIONS).hex()

def normalize_email(value):
    if not isinstance(value, str): raise APIError(400, '请输入有效邮箱')
    value = value.strip().lower()
    if len(value) > 254 or not re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+", value):
        raise APIError(400, '请输入有效邮箱')
    return value

def code_digest(email, purpose, code):
    if not OTP_SECRET: raise APIError(503, '验证码服务尚未配置')
    return hmac.new(OTP_SECRET.encode(), (email + ':' + purpose + ':' + code).encode(), hashlib.sha256).hexdigest()

def send_code_mail(email, code, purpose_label="验证邮箱（注册与旧账号绑定通用）"):
    message = EmailMessage()
    message['From'] = os.environ.get('SMTP_FROM', os.environ.get('SMTP_USER', ''))
    message['To'] = email
    sent_at = datetime.now(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d %H:%M:%S')
    message['Subject'] = 'TypeWords 邮箱验证码 · ' + sent_at
    message.set_content(f'你的 TypeWords 邮箱验证码是：{code}\n\n用途：{purpose_label}\n发送时间：{sent_at}（北京时间）\n请使用最新一封邮件中的验证码。\n\n验证码 10 分钟内有效，仅可使用一次。请勿将验证码提供给他人。\n如果不是你本人操作，请忽略此邮件。\n\nhttps://type.liqiba.com')
    try:
        with smtplib.SMTP(os.environ.get('SMTP_HOST', ''), int(os.environ.get('SMTP_PORT', '587')), timeout=20) as smtp:
            smtp.ehlo()
            smtp.starttls(context=ssl.create_default_context())
            smtp.ehlo()
            smtp.login(os.environ.get('SMTP_USER', ''), os.environ.get('SMTP_PASSWORD', ''))
            smtp.send_message(message)
    except Exception:
        raise APIError(503, '验证码邮件暂时发送失败，请稍后重试')

class APIError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message

def deliver_password_reset(email, code, hashed, user_id):
    try:
        if user_id is not None:
            send_code_mail(email, code, '重置密码')
    except APIError:
        # Keep the same public response for registered and unregistered email.
        with connect() as db:
            db.execute('UPDATE password_reset_codes SET expires=0 WHERE email=? AND digest=?', (email, hashed))
    finally:
        RESET_MAIL_SLOTS.release()

class Handler(BaseHTTPRequestHandler):
    server_version = 'TypeWords'
    def setup(self):
        super().setup()
        self.connection.settimeout(30)
    def log_message(self, fmt, *args):
        if self.path.startswith('/api/speech'): return
        # Request bodies, usernames, passwords and cookies are never logged.
        super().log_message(fmt, *args)
    def reply(self, status, data, cookie=None):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        if cookie is not None:
            self.send_header('Set-Cookie', f'{COOKIE}={cookie}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age={TTL if cookie else 0}')
        self.end_headers()
        self.wfile.write(body)
    def body(self, limit=MAX_BODY):
        if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
            raise APIError(415, '需要 JSON 请求')
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            raise APIError(400, '请求长度无效')
        if not 0 < length <= limit:
            raise APIError(413, '数据过大（最大 32 MB）' if limit == MAX_BODY else '请求数据过大')
        try:
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict): raise ValueError()
            return body
        except (ValueError, UnicodeDecodeError):
            raise APIError(400, '请求数据格式错误')
    def token(self):
        try:
            cookies = SimpleCookie(self.headers.get('Cookie', ''))
            value = cookies[COOKIE].value
            return hashlib.sha256(value.encode()).hexdigest()
        except (KeyError, ValueError):
            return ''
    def user(self, verified=True):
        with connect() as db:
            row = db.execute('SELECT users.id, username, email, email_verified, coalesce(p.default_page,?) AS default_page FROM users JOIN sessions ON users.id=sessions.user_id LEFT JOIN user_preferences p ON p.user_id=users.id WHERE token=? AND expires>?', ('/articles', self.token(), int(time.time()))).fetchone()
        if not row: raise APIError(401, '请先登录')
        user = dict(row)
        expected = self.headers.get('X-TypeWords-User')
        if expected and expected != str(user['id']): raise APIError(409, '登录账号已改变，请刷新页面')
        if verified and not user['email_verified']: raise APIError(403, '请先验证邮箱')
        return user
    def rate(self, scope, limit, window=900, *, shared=False):
        # nginx overwrites X-Real-IP; the service only binds loopback.
        ip = self.headers.get('X-Real-IP', self.client_address[0])
        bucket = scope if shared or scope.startswith(('email-code:', 'account-security:')) else scope + ':' + ip
        now = int(time.time())
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM attempts WHERE reset < ?', (now,))
            db.execute('INSERT INTO attempts VALUES (?,1,?) ON CONFLICT(bucket) DO UPDATE SET count=count+1', (bucket, now + window))
            count = db.execute('SELECT count FROM attempts WHERE bucket=?', (bucket,)).fetchone()[0]
        if count > limit: raise APIError(429, '操作太频繁，请稍后再试')
    def session(self, uid, *, remember_device=False, password_hash=None):
        token = secrets.token_urlsafe(32)
        expires = DEVICE_SESSION_EXPIRY if remember_device else int(time.time()) + TTL
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if password_hash is not None and not db.execute(
                'SELECT 1 FROM users WHERE id=? AND password=?', (uid, password_hash)
            ).fetchone():
                raise APIError(401, '邮箱或密码错误')
            db.execute('DELETE FROM sessions WHERE expires < ? OR token=?', (int(time.time()), self.token()))
            db.execute('INSERT INTO sessions VALUES (?,?,?)', (hashlib.sha256(token.encode()).hexdigest(), uid, expires))
        return token

    def quiettranslate_authorize(self):
        user = self.user()
        self.rate('quiettranslate-authorize', 12, 60)
        challenge = self.body().get('challenge')
        if not isinstance(challenge, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', challenge):
            raise APIError(400, '简译登录请求无效')
        code = secrets.token_urlsafe(32)
        now = int(time.time())
        with connect() as db:
            db.execute('DELETE FROM quiettranslate_codes WHERE expires<=?', (now,))
            db.execute('INSERT INTO quiettranslate_codes VALUES (?,?,?,?,?)',
                       (hashlib.sha256(code.encode()).hexdigest(), challenge, self.token(), user['id'], now + DESKTOP_CODE_TTL))
        return self.reply(200, {'code': code, 'expiresIn': DESKTOP_CODE_TTL})

    def quiettranslate_exchange(self):
        self.rate('quiettranslate-exchange', 30, 60)
        body = self.body()
        code, verifier = body.get('code'), body.get('verifier')
        if not all(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]{43}', value) for value in (code, verifier)):
            raise APIError(400, '简译登录请求无效')
        digest = hashlib.sha256(code.encode()).hexdigest()
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        now = int(time.time())
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('''
                SELECT c.challenge, u.id, u.email_verified FROM quiettranslate_codes c
                JOIN sessions s ON s.token=c.web_session AND s.user_id=c.user_id AND s.expires>?
                JOIN users u ON u.id=c.user_id AND u.email_verified=1
                WHERE c.digest=? AND c.expires>?
            ''', (now, digest, now)).fetchone()
            if not row or not hmac.compare_digest(row['challenge'], challenge):
                raise APIError(401, '简译登录链接已失效，请在网页重新打开简译')
            db.execute('DELETE FROM quiettranslate_codes WHERE digest=?', (digest,))
            token = secrets.token_urlsafe(32)
            db.execute('INSERT INTO sessions VALUES (?,?,?)',
                       (hashlib.sha256(token.encode()).hexdigest(), row['id'], DEVICE_SESSION_EXPIRY))
        return self.reply(200, {'user': {'id': row['id'], 'email_verified': row['email_verified']}}, cookie=token)

    def password_reset_page(self):
        nonce = secrets.token_urlsafe(24)
        html = Path(__file__).with_name('password_reset.html').read_text(encoding='utf-8')
        body = html.replace('__CSP_NONCE__', nonce).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def send_password_reset_code(self):
        self.rate('password-reset-send', 10, 3600)
        email = normalize_email(self.body(limit=4096).get('email'))
        self.rate('password-reset-send:' + hashlib.sha256(email.encode()).hexdigest(), 5, 3600, shared=True)
        if not RESET_MAIL_SLOTS.acquire(blocking=False):
            raise APIError(503, '邮件服务繁忙，请稍后重试')
        try:
            now = int(time.time())
            code = f'{secrets.randbelow(1000000):06d}'
            with connect() as db:
                db.execute('BEGIN IMMEDIATE')
                last = db.execute('SELECT sent FROM password_reset_codes WHERE email=?', (email,)).fetchone()
                if last and now - last['sent'] < 60:
                    raise APIError(429, '请在 60 秒后重新发送')
                db.execute('DELETE FROM password_reset_codes WHERE expires<=? AND sent<=?', (now, now - 60))
                user = db.execute('SELECT id FROM users WHERE email=? AND email_verified=1', (email,)).fetchone()
                uid = user['id'] if user else None
                hashed = code_digest(email, 'password-reset:' + str(uid), code)
                db.execute('''INSERT INTO password_reset_codes VALUES (?,?,?,?,0,?)
                    ON CONFLICT(email) DO UPDATE SET user_id=excluded.user_id,digest=excluded.digest,
                    expires=excluded.expires,attempts=0,sent=excluded.sent''', (email, uid, hashed, now + CODE_TTL, now))
            Thread(target=deliver_password_reset, args=(email, code, hashed, uid), daemon=True).start()
        except Exception:
            RESET_MAIL_SLOTS.release()
            raise
        return self.reply(200, {'ok': True, 'retryAfter': 60, 'expiresIn': CODE_TTL})

    def reset_password(self):
        self.rate('password-reset-confirm', 30, 900)
        body = self.body(limit=4096)
        email = normalize_email(body.get('email'))
        code, password = body.get('code'), body.get('newPassword')
        if not isinstance(code, str) or not re.fullmatch(r'[0-9]{6}', code):
            raise APIError(400, '请输入 6 位邮箱验证码')
        if not isinstance(password, str) or not 10 <= len(password) <= 128:
            raise APIError(400, '新密码需为 10 至 128 位')
        error = APIError(400, '验证码无效或已过期，请重新获取')
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM password_reset_codes WHERE email=?', (email,)).fetchone()
            if row and row['expires'] > int(time.time()) and row['attempts'] < 5:
                uid = row['user_id']
                if not hmac.compare_digest(row['digest'], code_digest(email, 'password-reset:' + str(uid), code)):
                    db.execute('UPDATE password_reset_codes SET attempts=attempts+1 WHERE email=?', (email,))
                elif uid is not None:
                    salt = secrets.token_hex(16)
                    changed = db.execute('UPDATE users SET salt=?,password=? WHERE id=? AND email=? AND email_verified=1',
                                         (salt, digest(password, salt), uid, email))
                    if changed.rowcount:
                        db.execute('DELETE FROM password_reset_codes WHERE user_id=?', (uid,))
                        db.execute('DELETE FROM account_email_changes WHERE user_id=?', (uid,))
                        db.execute('DELETE FROM quiettranslate_codes WHERE user_id=?', (uid,))
                        db.execute('DELETE FROM sessions WHERE user_id=?', (uid,))
                        error = None
        if error:
            raise error
        return self.reply(200, {'ok': True})

    def security_user(self, db, uid, password):
        # Recheck both credentials and the session inside the write transaction.
        row = db.execute('SELECT u.* FROM users u JOIN sessions s ON s.user_id=u.id WHERE u.id=? AND s.token=? AND s.expires>?', (uid, self.token(), int(time.time()))).fetchone()
        if not row: raise APIError(401, '登录已失效，请重新登录')
        if not isinstance(password, str) or not 10 <= len(password) <= 128:
            raise APIError(400, '请输入当前密码（10 至 128 位）')
        if not hmac.compare_digest(row['password'], digest(password, row['salt'])):
            raise APIError(403, '当前密码不正确')
        return row
    def rotate_sessions(self, db, uid):
        token = secrets.token_urlsafe(32)
        db.execute('DELETE FROM sessions WHERE user_id=?', (uid,))
        db.execute('INSERT INTO sessions VALUES (?,?,?)', (hashlib.sha256(token.encode()).hexdigest(), uid, int(time.time()) + TTL))
        return token
    def account_security(self, path, method):
        user = self.user()
        uid = user['id']
        if method == 'GET':
            with connect() as db:
                created = db.execute('SELECT created FROM users WHERE id=?', (uid,)).fetchone()[0]
                count = db.execute('SELECT count(*) FROM sessions WHERE user_id=? AND expires>?', (uid, int(time.time()))).fetchone()[0]
            return self.reply(200, {'user': user, 'created': created, 'sessions': count})
        self.rate('account-security:' + str(uid), 20, 900)
        self.rate('account-security-ip', 40, 900)
        body = self.body()
        password = body.get('currentPassword')
        now = int(time.time())
        error = None
        token = None
        result = {'ok': True}
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self.security_user(db, uid, password)
            if path == '/api/auth/change-password':
                new = body.get('newPassword')
                if not isinstance(new, str) or not 10 <= len(new) <= 128:
                    raise APIError(400, '新密码需为 10 至 128 位')
                if hmac.compare_digest(password.encode(), new.encode()):
                    raise APIError(400, '新密码不能与当前密码相同')
                salt = secrets.token_hex(16)
                db.execute('UPDATE users SET salt=?,password=? WHERE id=?', (salt, digest(new, salt), uid))
                db.execute('DELETE FROM account_email_changes WHERE user_id=?', (uid,))
                db.execute('DELETE FROM password_reset_codes WHERE user_id=?', (uid,))
                token = self.rotate_sessions(db, uid)
            elif path == '/api/auth/logout-others':
                count = db.execute('DELETE FROM sessions WHERE user_id=? AND token!=?', (uid, self.token())).rowcount
                result['removed'] = count
            else:
                email = normalize_email(body.get('email'))
                if email == row['email']: raise APIError(400, '请输入不同的新邮箱')
                if db.execute('SELECT 1 FROM users WHERE id!=? AND (email=? OR username=?)', (uid, email, email)).fetchone():
                    raise APIError(409, '该邮箱已被使用')
                purpose = 'change-email:' + str(uid)
                if path.endswith('/send-code'):
                    last = db.execute('SELECT sent FROM account_email_changes WHERE user_id=?', (uid,)).fetchone()
                    if last and now - last['sent'] < 60: raise APIError(429, '请等待 60 秒后再获取验证码')
                    code = f'{secrets.randbelow(1000000):06d}'
                    hashed = code_digest(email, purpose, code)
                    db.execute('INSERT INTO account_email_changes VALUES (?,?,?,?,0,?) ON CONFLICT(user_id) DO UPDATE SET email=excluded.email,digest=excluded.digest,expires=excluded.expires,attempts=0,sent=excluded.sent', (uid, email, hashed, now + CODE_TTL, now))
                else:
                    code = body.get('code')
                    if not isinstance(code, str) or not re.fullmatch(r'[0-9]{6}', code):
                        raise APIError(400, '请输入 6 位验证码')
                    challenge = db.execute('SELECT * FROM account_email_changes WHERE user_id=?', (uid,)).fetchone()
                    if not challenge or challenge['email'] != email or challenge['expires'] <= now:
                        raise APIError(400, '请为新邮箱重新获取验证码')
                    if challenge['attempts'] >= 5: raise APIError(429, '验证码错误次数过多，请重新获取')
                    if not hmac.compare_digest(challenge['digest'], code_digest(email, purpose, code)):
                        db.execute('UPDATE account_email_changes SET attempts=attempts+1 WHERE user_id=?', (uid,))
                        error = APIError(400, '验证码不正确')
                    else:
                        username = email if row['username'] == row['email'] else row['username']
                        db.execute('UPDATE users SET email=?,username=?,email_verified=1 WHERE id=?', (email, username, uid))
                        db.execute('DELETE FROM account_email_changes WHERE user_id=?', (uid,))
                        db.execute('DELETE FROM password_reset_codes WHERE user_id=?', (uid,))
                        token = self.rotate_sessions(db, uid)
                        result['user'] = {**user, 'email': email, 'username': username, 'email_verified': 1}
        # Commit failed-code attempts before raising; SMTP is outside the DB lock.
        if error: raise error
        if path.endswith('/send-code'):
            try: send_code_mail(email, code, '更换绑定邮箱')
            except Exception:
                with connect() as db:
                    db.execute('DELETE FROM account_email_changes WHERE user_id=? AND digest=?', (uid, hashed))
                raise APIError(503, '验证码邮件暂时发送失败，请稍后重试')
        return self.reply(200, result, cookie=token)
    def do_GET(self): self.handle_api('GET')
    def do_POST(self): self.handle_api('POST')
    def do_PUT(self): self.handle_api('PUT')
    def do_DELETE(self):
        if urlsplit(self.path).path != '/api/quiettranslate/ai-config':
            return self.reply(405, {'error': '请求方法不支持'})
        self.handle_api('DELETE')
    def handle_api(self, method):
        try:
            if method != 'GET' and self.headers.get('Origin') not in {ORIGIN,*filter(None,os.environ.get('TYPEWORDS_EXTRA_ORIGINS','').split(','))}:
                raise APIError(403, '请求来源校验失败')
            route = urlsplit(self.path)
            if route.path == '/api/quiettranslate/ai-config' and method in ('GET', 'PUT', 'DELETE'):
                return handle_ai_config(self, method, connect, APIError)
            if method == 'POST' and route.path == '/api/music/token':
                return handle_music_token(self, ORIGIN, os.environ.get('TYPEWORDS_MUSIC_SECRET', ''))
            if route.path == '/api/auth/reset-password':
                if method == 'GET':
                    return self.password_reset_page()
                if method == 'POST':
                    return self.reset_password()
            if method == 'POST' and route.path == '/api/auth/reset-password/send-code':
                return self.send_password_reset_code()
            if method == 'POST' and route.path == '/api/quiettranslate/authorize':
                return self.quiettranslate_authorize()
            if method == 'POST' and route.path == '/api/quiettranslate/exchange':
                return self.quiettranslate_exchange()
            if route.path == '/api/book-metadata' and method=='PUT':
                user=self.user();self.rate('book-metadata',60,60)
                body=self.body();bid=body.get('book_id')
                if not isinstance(bid,str) or not bid.startswith('custom-dict-') or len(bid)>100:raise APIError(400,'书籍编号无效')
                name=body.get('name');description=body.get('description')
                if name is not None and (not isinstance(name,str) or not name.strip() or len(name)>120):raise APIError(400,'书名为1至120字')
                if description is not None and (not isinstance(description,str) or len(description)>20000):raise APIError(400,'书籍简介过长')
                image=None
                if 'cover' in body:
                    try:image=decode_cover(body['cover'])
                    except ValueError as e:raise APIError(400,str(e))
                with connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    row=db.execute('SELECT data,updated FROM backups WHERE user_id=?',(user['id'],)).fetchone()
                    payload=json.loads(row['data']) if row else {'books':[]}
                    book=next((b for b in payload['books'] if b.get('id')==bid),None)
                    if not book:raise APIError(404,'当前账号没有这本书')
                    if name is not None:book['name']=name.strip()
                    if description is not None:book['description']=description
                    if image is not None:
                        put_image(db,user['id'],bid,image,kind='manual',source=signature(book))
                        book['cover']='';book['coverManual']=True
                    sync_covers(db,user['id'],payload['books'])
                    updated=max(int(time.time()),row['updated']+1)
                    db.execute('UPDATE backups SET data=?,updated=? WHERE user_id=?',(json.dumps(payload,ensure_ascii=False),updated,user['id']))
                return self.reply(200,{'book':book,'updated':updated})
            if route.path == '/api/book-cover' and method=='GET':
                user=self.user();params=parse_qs(route.query,max_num_fields=3)
                bid=params.get('book',[''])[0]
                if params.get('owner',[str(user['id'])])[0]!=str(user['id']):raise APIError(404,'封面不存在')
                with connect() as db:
                    book=db.execute("SELECT json_extract(b.value,'$.name'),json_extract(b.value,'$.author') FROM backups a,json_each(a.data,'$.books') b WHERE a.user_id=? AND json_extract(b.value,'$.id')=? LIMIT 1",(user['id'],bid)).fetchone()
                    if not book:raise APIError(404,'封面不存在')
                    row=db.execute('SELECT image,mime FROM book_covers WHERE user_id=? AND book_id=?',(user['id'],bid)).fetchone()
                    body,mime=(row[0],row[1]) if row and row[0] else (generated_cover({'name':book[0],'author':book[1] or ''}),'image/svg+xml')
                self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(body)))
                self.send_header('Cache-Control','private, no-store');self.send_header('X-Content-Type-Options','nosniff')
                self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; sandbox")
                self.end_headers();self.wfile.write(body);return
            if route.path == '/api/speech' and method == 'GET':
                user=self.user()
                self.rate('speech', 100, 60)
                params=parse_qs(route.query,max_num_fields=4)
                expected=params.get('owner',[str(user['id'])])[0]
                if expected!=str(user['id']):raise APIError(409, '登录账号已改变，请刷新页面')
                text=params.get('text',[''])[0].strip()
                accent=params.get('accent',['us'])[0]
                if not text or len(text)>2000 or accent not in ('us','uk'): raise APIError(400, '朗读内容或发音选项无效')
                try:
                    body,hit=get_speech(user['id'],text,accent,os.path.join(os.path.dirname(DB),'speech-cache.sqlite3'))
                except SpeechError as e: raise APIError(503,str(e))
                self.send_response(200)
                self.send_header('Content-Type','audio/mpeg')
                self.send_header('Content-Length',str(len(body)))
                self.send_header('Cache-Control','private, no-store')
                self.send_header('X-Content-Type-Options','nosniff')
                self.send_header('X-TypeWords-Speech-Provider','azure')
                self.send_header('X-TypeWords-Speech-Cache','hit' if hit else 'miss')
                self.end_headers();self.wfile.write(body)
                return
            if route.path == '/api/search-history' and method in ['GET', 'POST']:
                user = self.user()
                uid = user['id']
                with connect() as db:
                    if method == 'POST':
                        self.rate('search-history', 120, 60)
                        body = self.body()
                        importing = 'importWords' in body
                        values = body.get('importWords') if importing else [body.get('word')]
                        if not isinstance(values, list) or len(values) > SEARCH_HISTORY_LIMIT:
                            raise APIError(400, '最近查询数量无效')
                        cleaned = []
                        for value in values:
                            if isinstance(value, str) and re.fullmatch(r"[a-z][a-z' -]{0,39}", value.strip(), re.I):
                                value = value.strip().lower()
                                if value not in cleaned: cleaned.append(value)
                        if not importing and not cleaned: raise APIError(400, '最近查询仅支持英文词')
                        db.execute('BEGIN IMMEDIATE')
                        bounds = db.execute('SELECT min(updated),max(updated) FROM search_history WHERE user_id=?', (uid,)).fetchone()
                        if importing:
                            base = (bounds[0] - 1) if bounds[0] is not None else time.time_ns()
                            for index, word in enumerate(cleaned):
                                db.execute('INSERT OR IGNORE INTO search_history VALUES (?,?,?)', (uid, word, base - index))
                        else:
                            stamp = max(time.time_ns(), (bounds[1] or 0) + 1)
                            db.execute('INSERT INTO search_history VALUES (?,?,?) ON CONFLICT(user_id,word) DO UPDATE SET updated=excluded.updated', (uid, cleaned[0], stamp))
                        db.execute('DELETE FROM search_history WHERE user_id=? AND word NOT IN (SELECT word FROM search_history WHERE user_id=? ORDER BY updated DESC,word LIMIT 30)', (uid, uid))
                    words = [row[0] for row in db.execute('SELECT word FROM search_history WHERE user_id=? ORDER BY updated DESC,word LIMIT 30', (uid,))]
                try: entries = lookup_words(words)
                except (FileNotFoundError, sqlite3.Error): entries = []
                return self.reply(200, {'words': words, 'entries': entries})
            if route.path == '/api/preferences' and method in ['GET', 'PUT']:
                user = self.user()
                if method == 'GET': return self.reply(200, {'defaultPage': user['default_page']})
                self.rate('preferences', 30, 60)
                value = self.body().get('defaultPage')
                if not isinstance(value, str) or value not in DEFAULT_PAGES:
                    raise APIError(400, '请选择有效的默认打开页面')
                with connect() as db:
                    db.execute('INSERT INTO user_preferences VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE SET default_page=excluded.default_page,updated=excluded.updated', (user['id'], value, int(time.time())))
                return self.reply(200, {'defaultPage': value})
            if route.path == '/api/dictionary/search' and method == 'GET':
                self.user()
                self.rate('dictionary-search', 90, 60)
                query = parse_qs(route.query, max_num_fields=4).get('q',[''])[0]
                if len(query)>40: raise APIError(400, '请输入不超过 40 个字的中文或英文')
                try: words = search_words(query)
                except FileNotFoundError: raise APIError(503, '词典暂不可用')
                return self.reply(200, {'words': words})
            if route.path == '/api/dictionary/detail' and method == 'GET':
                self.user();self.rate('dictionary-detail',90,60)
                word=parse_qs(route.query,max_num_fields=2).get('word',[''])[0].strip()
                if not word or len(word)>128:raise APIError(400,'单词长度无效')
                try:result=get_word_details(word,os.path.join(os.path.dirname(DB),'dictionary-details.sqlite3'))
                except FileNotFoundError:raise APIError(503,'词典暂不可用')
                return self.reply(200,{'success':result is not None,'data':result,'code':200 if result else 404})
            if route.path == '/api/dictionary/lookup' and method == 'GET':
                self.user()
                self.rate('dictionary-lookup', 300, 60)
                params = parse_qs(route.query, max_num_fields=4)
                word = params.get('word', [''])[0].strip()
                if not word or len(word) > 128: raise APIError(400, '请输入不超过 128 个字符的单词')
                try:
                    result = lookup_word(word)
                except FileNotFoundError:
                    raise APIError(503, '词典数据尚未安装')
                return self.reply(200, {'success': result is not None, 'code': 200 if result else 404,
                    'data': result, 'msg': '' if result else 'ECDICT 未收录该词', 'source': 'ECDICT 1.0.28'})
            if route.path in ('/api/translate', '/api/quiettranslate/translate') and method in ('GET', 'POST'):
                guest = route.path == '/api/quiettranslate/translate'
                user = None if guest else self.user()
                if guest:
                    self.rate('guest-translation:' + method, 20, 60)
                    if method == 'POST':
                        self.rate('guest-translation-global', 60, 60, shared=True)
                else:
                    self.rate('translation', 180, 60)
                if method == 'GET':
                    return self.reply(200, {'targets': ['zh', 'en']})
                body = self.body(limit=65536) if guest else self.body()
                texts = body.get('texts')
                target = body.get('target', 'zh')
                if target not in ('zh', 'en'):
                    raise APIError(400, '仅支持中英互译')
                if (not isinstance(texts, list) or not 1 <= len(texts) <= 6 or
                    any(not isinstance(t, str) or not t.strip() or len(t) > 1000 for t in texts) or
                    sum(map(len, texts)) > 3000):
                    raise APIError(400, '翻译内容过长，请分批提交')
                # Preserve the original English-to-Chinese cache keys for books.
                results = [None] * len(texts)
                if user:
                    hashes = [hashlib.sha256(t.encode()).hexdigest() for t in texts]
                    if target == 'en':
                        hashes = ['zh-en:' + key for key in hashes]
                    with connect() as db:
                        for i, key in enumerate(hashes):
                            row = db.execute('SELECT translated FROM translations WHERE user_id=? AND hash=?', (user['id'], key)).fetchone()
                            if row: results[i] = row['translated']
                missing = [i for i, value in enumerate(results) if value is None]
                if missing:
                    def cache_result(index,value):
                        original=missing[index]
                        if not user or not isinstance(value,str) or not value.strip():return
                        with connect() as db:
                            db.execute('INSERT OR REPLACE INTO translations VALUES (?,?,?,?)',(user['id'],hashes[original],value,int(time.time())))
                    try:
                        batch = [texts[i] for i in missing]
                        if target == 'en':
                            translated = translate_many(batch, on_result=cache_result, target=target)
                        else:
                            translated = translate_many(batch, on_result=cache_result)
                    except UpstreamRateLimited:
                        if all(value is None for value in results):
                            return self.reply(429, {'error': 'Google 翻译暂时限流，请稍后重试或切换翻译引擎',
                                'code': 'GOOGLE_RATE_LIMITED', 'retryAfter': rate_limit_remaining()})
                        translated=[None]*len(missing)
                    except Exception:translated=[None]*len(missing)
                    for index,value in enumerate(translated):
                        if index>=len(missing):break
                        if isinstance(value,str) and value.strip():
                            cache_result(index,value)
                            results[missing[index]]=value
                if all(value is None for value in results):
                    message = '美国服务器暂未取得翻译结果，请稍后重试'
                    raise APIError(503, message if guest else message + '；已保存的译文不会丢失')
                complete=all(value is not None for value in results)
                warning = '部分句子暂未翻译，请稍后重试' if guest else '部分句子暂未翻译，成功部分已按账号保存，稍后可继续重试'
                return self.reply(200, {'translations':results,'complete':complete,'target':target,
                    'warning':'' if complete else warning})
            if route.path == '/api/translation-notifications' and method=='GET':
                user=self.user();self.rate('translation-notifications',120,60)
                with connect() as db:
                    rows=db.execute('''SELECT n.id,n.book_id,json_extract(b.value,'$.name') AS book_name,n.created
                      FROM book_translation_notifications n
                      JOIN book_translation_jobs j ON j.user_id=n.user_id AND j.book_id=n.book_id AND j.source=n.source AND j.status='completed'
                      JOIN backups a ON a.user_id=n.user_id
                      JOIN json_each(a.data,'$.books') b ON json_extract(b.value,'$.id')=n.book_id
                      WHERE n.user_id=? AND n.read_at=0 ORDER BY n.created,n.id LIMIT 21''',(user['id'],)).fetchall()
                return self.reply(200,{'notifications':[dict(row) for row in rows[:20]],'has_more':len(rows)>20})
            if route.path == '/api/translation-notifications/read' and method=='POST':
                user=self.user();self.rate('translation-notifications-read',120,60)
                nid=self.body().get('id')
                if type(nid) is not int or nid<1:raise APIError(400,'提醒编号无效')
                with connect() as db:
                    row=db.execute('SELECT id FROM book_translation_notifications WHERE id=? AND user_id=?',(nid,user['id'])).fetchone()
                    if not row:raise APIError(404,'提醒不存在')
                    db.execute('UPDATE book_translation_notifications SET read_at=CASE WHEN read_at=0 THEN ? ELSE read_at END WHERE id=? AND user_id=?',(time.time(),nid,user['id']))
                return self.reply(200,{'ok':True})
            if route.path == '/api/book-translations' and method=='GET':
                user=self.user();self.rate('book-translations',120,60)
                with connect() as db:
                    row=db.execute('SELECT data FROM backups WHERE user_id=?',(user['id'],)).fetchone()
                    books=json.loads(row[0]).get('books',[]) if row else []
                    jobs={str(b['id']):job_view(db,user['id'],str(b['id'])) for b in books}
                    covers=cover_views(db,user['id'])
                return self.reply(200,{'jobs':jobs,'covers':covers})
            if route.path == '/api/book-translation' and method in ['GET','POST']:
                user=self.user()
                params=parse_qs(route.query,max_num_fields=4)
                body=self.body() if method=='POST' else {}
                bid=body.get('book_id') if method=='POST' else params.get('book',[''])[0]
                if not isinstance(bid,str) or not bid.startswith('custom-dict-') or len(bid)>100:raise APIError(400,'书籍编号无效')
                self.rate('book-translation-'+method,300 if method=='GET' else 30,60)
                with connect() as db:
                    book=find_book(db,user['id'],bid)
                    if not book:raise APIError(404,'当前账号没有这本书')
                    if method=='POST':enqueue_job(db,user['id'],book,reset=True)
                    result={'job':job_view(db,user['id'],bid),'translation':None}
                    aid=params.get('article',[''])[0]
                    if aid:
                        article=next((a for a in book.get('articles',[]) if str(a.get('id'))==aid),None)
                        if article:
                            hydrate_books([{'articles':[article]}],user['id'],db)
                            result['translation']={key:article.get(key) for key in ['id','title','titleTranslate','textTranslate','translationLayout','translationSourceHash']}
                return self.reply(200,result)
            if route.path == '/api/reading-progress' and method in ['GET', 'PUT']:
                user = self.user()
                if method == 'GET':
                    book = urllib.parse.parse_qs(route.query).get('book', [''])[0]
                    if not book or len(book) > 200: raise APIError(400, '书籍编号无效')
                    with connect() as db:
                        row = db.execute('SELECT article_id,chapter_index,updated FROM reading_progress WHERE user_id=? AND book_id=?', (user['id'],book)).fetchone()
                    return self.reply(200, {'progress': dict(row) if row else None})
                self.rate('reading-progress', 240, 60)
                body = self.body()
                book,article,index = body.get('book'),body.get('article'),body.get('index')
                if not isinstance(book,str) or not 1 <= len(book) <= 200 or not isinstance(article,str) or not 1 <= len(article) <= 200 or type(index) is not int or not 0 <= index <= 100000:
                    raise APIError(400, '章节进度无效')
                with connect() as db:
                    db.execute('INSERT INTO reading_progress VALUES (?,?,?,?,?) ON CONFLICT(user_id,book_id) DO UPDATE SET article_id=excluded.article_id,chapter_index=excluded.chapter_index,updated=excluded.updated', (user['id'],book,article,index,int(time.time())))
                return self.reply(200, {'ok': True})
            if route.path == '/api/memory/collect' and method == 'POST':
                user = self.user()
                self.rate('collect', 240, 60)
                body = self.body()
                if 'remove' in body:
                    key = body['remove']
                    if not isinstance(key, str) or not key.strip() or len(key) > 128: raise APIError(400, '单词无效')
                    with connect() as db: db.execute('DELETE FROM collected_words WHERE user_id=? AND word=?', (user['id'],key.strip().lower()))
                    return self.reply(200, {'ok': True})
                words = body.get('words', [body.get('word')])
                if not isinstance(words, list) or not 1 <= len(words) <= 1000: raise APIError(400, '收藏单词数量无效')
                cleaned = []
                for value in words:
                    if not isinstance(value, dict) or not isinstance(value.get('word'), str) or not 0 < len(value['word'].strip()) <= 128:
                        raise APIError(400, '单词无效')
                    if len(json.dumps(value).encode()) > 64000: raise APIError(400, '单词内容过长')
                    word = value['word'].strip()
                    if not value.get('trans'):
                        try: value = lookup_word(word) or value
                        except FileNotFoundError: pass
                    cleaned.append((word.lower(), value))
                with connect() as db:
                    for key, value in cleaned:
                        db.execute('INSERT INTO collected_words VALUES (?,?,?,?) ON CONFLICT(user_id,word) DO UPDATE SET data=excluded.data', (user['id'], key, json.dumps(value,ensure_ascii=False), int(time.time())))
                return self.reply(200, {'ok': True, 'words': [v for _,v in cleaned]})
            if route.path == '/api/memory' and method in ['GET', 'PUT']:
                user = self.user()
                if method == 'GET':
                    with connect() as db:
                        row = db.execute('SELECT data,revision FROM memory_states WHERE user_id=?', (user['id'],)).fetchone()
                        collected = [json.loads(r['data']) for r in db.execute('SELECT data FROM collected_words WHERE user_id=? ORDER BY created DESC, word', (user['id'],))]
                    return self.reply(200, {'state': json.loads(row['data']) if row else None, 'revision': row['revision'] if row else None, 'collectedWords': collected})
                self.rate('memory-save', 240, 60)
                body = self.body()
                state = body.get('state')
                if not isinstance(state, dict) or not isinstance(state.get('dailyLimit'), int) or not 1 <= state['dailyLimit'] <= 200 or not isinstance(state.get('dictionaries'), dict):
                    raise APIError(400, '背单词设置无效')
                payload = json.dumps(state, ensure_ascii=False)
                if len(payload.encode()) > 2 * 1024 * 1024: raise APIError(413, '背单词记录过大')
                with connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    row = db.execute('SELECT revision FROM memory_states WHERE user_id=?', (user['id'],)).fetchone()
                    revision = row['revision'] if row else None
                    if body.get('revision') != revision: raise APIError(409, '其他页面已更新背单词进度，请刷新后继续')
                    revision = (revision or 0) + 1
                    db.execute('INSERT INTO memory_states VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE SET data=excluded.data,revision=excluded.revision', (user['id'], payload, revision))
                return self.reply(200, {'revision': revision})
            if self.path == '/api/health' and method == 'GET':
                return self.reply(200, {'ok': True})
            if route.path == '/api/quiettranslate/update' and method == 'GET':
                try:
                    with open(os.path.join(os.path.dirname(DB), 'quiettranslate-release.json'), 'rb') as release:
                        raw = release.read(8193)
                    if len(raw) > 8192: raise ValueError()
                    metadata = json.loads(raw)
                    if not isinstance(metadata, dict) or not isinstance(metadata.get('version'), str):
                        raise ValueError()
                except (OSError, ValueError):
                    raise APIError(503, '暂时无法读取简译版本')
                result = {'version': metadata['version']}
                if isinstance(metadata.get('downloadURL'), str):
                    result['downloadURL'] = metadata['downloadURL']
                return self.reply(200, result)
            if (route.path == '/api/auth/account' and method == 'GET') or (route.path in ['/api/auth/change-password', '/api/auth/change-email/send-code', '/api/auth/change-email', '/api/auth/logout-others'] and method == 'POST'):
                return self.account_security(route.path, method)
            if self.path == '/api/auth/me' and method == 'GET':
                return self.reply(200, {'user': self.user(verified=False)})
            if self.path == '/api/auth/check' and method == 'GET':
                self.user()
                return self.reply(200, {'ok': True})
            if self.path == '/api/auth/send-code' and method == 'POST':
                data = self.body()
                email = normalize_email(data.get('email'))
                purpose = data.get('purpose', 'register')
                if purpose not in ['register', 'bind', 'verify']: raise APIError(400, '验证码用途无效')
                if purpose == 'bind': self.user(verified=False)
                purpose = 'verify'
                self.rate('send-code', 10, 3600)
                self.rate('email-code:' + hashlib.sha256(email.encode()).hexdigest(), 5, 3600)
                now = int(time.time())
                code = f'{secrets.randbelow(1000000):06d}'
                hashed = code_digest(email, purpose, code)
                with connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    old = db.execute('SELECT sent FROM email_codes WHERE email=? ORDER BY sent DESC LIMIT 1', (email,)).fetchone()
                    if old and now - old['sent'] < 60: raise APIError(429, '请在 60 秒后重新发送')
                    db.execute('DELETE FROM email_codes WHERE expires < ? OR email=?', (now, email))
                    db.execute('INSERT INTO email_codes(email,purpose,digest,expires,attempts,sent) VALUES (?,?,?,?,0,?) ON CONFLICT(email,purpose) DO UPDATE SET digest=excluded.digest,expires=excluded.expires,attempts=0,sent=excluded.sent', (email, purpose, hashed, now + CODE_TTL, now))
                try:
                    send_code_mail(email, code)
                except APIError:
                    with connect() as db:
                        db.execute('DELETE FROM email_codes WHERE email=? AND purpose=? AND digest=?', (email, purpose, hashed))
                    raise
                return self.reply(200, {'ok': True, 'retryAfter': 60, 'expiresIn': CODE_TTL})
            if self.path in ['/api/auth/register', '/api/auth/login', '/api/auth/bind-email'] and method == 'POST':
                self.rate('auth', 30)
                data = self.body()
                password = data.get('password', '')
                remember_device = False
                password_hash = None
                if self.path.endswith('/login'):
                    identity = data.get('email', data.get('username', ''))
                    if not isinstance(identity, str) or not isinstance(password, str) or not 10 <= len(password) <= 128:
                        raise APIError(400, '邮箱或密码格式错误')
                    identity = identity.strip().lower()
                    with connect() as db:
                        row = db.execute('SELECT * FROM users WHERE email=? OR (email IS NULL AND username=?)', (identity, identity)).fetchone()
                    hashed = digest(password, row['salt'] if row else '00' * 16)
                    if not row or not hmac.compare_digest(hashed, row['password']): raise APIError(401, '邮箱或密码错误')
                    uid = row['id']
                    password_hash = row['password']
                    remember_device = bool(row['email_verified']) and data.get('remember_device') is True
                else:
                    email = normalize_email(data.get('email'))
                    code = data.get('code', '')
                    if not isinstance(code, str) or not re.fullmatch(r'[0-9]{6}', code): raise APIError(400, '请输入 6 位邮箱验证码')
                    binding = self.path.endswith('bind-email')
                    # Registration and binding prove the same email ownership.
                    # Read the latest challenge across legacy purposes during migration.
                    purpose = 'verify'
                    old_user = self.user(verified=False) if binding else None
                    if not binding and (not isinstance(password, str) or not 10 <= len(password) <= 128):
                        raise APIError(400, '密码为 10–128 位')
                    error = None
                    with connect() as db:
                        db.execute('BEGIN IMMEDIATE')
                        row = db.execute('SELECT * FROM email_codes WHERE email=? ORDER BY sent DESC LIMIT 1', (email,)).fetchone()
                        now = int(time.time())
                        if not row:
                            error = '请先获取邮箱验证码；已使用的验证码不能重复使用'
                        elif row['expires'] <= now:
                            error = '验证码已过期，请重新获取'
                        elif row['attempts'] >= 5:
                            error = '验证码错误次数过多，请重新获取'
                        elif not hmac.compare_digest(row['digest'], code_digest(email, row['purpose'], code)):
                            db.execute('UPDATE email_codes SET attempts=attempts+1 WHERE email=? AND purpose=?', (email, row['purpose']))
                            sent_at = datetime.fromtimestamp(row['sent'], ZoneInfo('Asia/Shanghai')).strftime('%H:%M:%S')
                            error = '验证码不匹配，请使用最新邮件中的验证码（发送于 ' + sent_at + '）'
                        elif db.execute('SELECT id FROM users WHERE email=?', (email,)).fetchone():
                            error = '该邮箱已注册，请直接登录'
                        else:
                            if binding:
                                uid = old_user['id']
                                db.execute('UPDATE users SET email=?,email_verified=1 WHERE id=?', (email, uid))
                            else:
                                salt = secrets.token_hex(16)
                                cursor = db.execute('INSERT INTO users(username,salt,password,created,email,email_verified) VALUES (?,?,?,?,?,1)', (email, salt, digest(password, salt), now, email))
                                uid = cursor.lastrowid
                                daily = data.get('dailyLimit', 20)
                                if not isinstance(daily, int) or isinstance(daily, bool) or not 1 <= daily <= 200: raise APIError(400, '每日背单词数量为 1–200')
                                plan = {'dailyLimit': daily, 'selectedId': '__collected__', 'sourceChosen': False, 'planConfigured': True, 'dictionaries': {}}
                                db.execute('INSERT INTO memory_states VALUES (?,?,1)', (uid,json.dumps(plan)))
                            db.execute('DELETE FROM email_codes WHERE email=?', (email,))
                    if error: raise APIError(400, error)
                token = self.session(uid, remember_device=remember_device, password_hash=password_hash)
                with connect() as db:
                    user = dict(db.execute('SELECT id,username,email,email_verified FROM users WHERE id=?', (uid,)).fetchone())
                return self.reply(200, {'user': user}, token)
            if self.path == '/api/auth/logout' and method == 'POST':
                with connect() as db:
                    db.execute('DELETE FROM sessions WHERE token=?', (self.token(),))
                return self.reply(200, {'ok': True}, '')
            if self.path == '/api/books' and method in ['GET', 'PUT']:
                user = self.user()
                if method == 'GET':
                    with connect() as db:
                        db.execute('BEGIN IMMEDIATE')
                        row=db.execute('SELECT data,updated FROM backups WHERE user_id=?',(user['id'],)).fetchone()
                        backup=json.loads(row['data']) if row else None
                        updated=row['updated'] if row else None
                        changed=False
                        if backup:
                            changed=hydrate_books(backup.get('books',[]),user['id'],db)
                            changed=sync_covers(db,user['id'],backup.get('books',[])) or changed
                        if backup and changed:
                            updated=max(int(time.time()),updated+1)
                            db.execute('UPDATE backups SET data=?,updated=? WHERE user_id=?',(json.dumps(backup,ensure_ascii=False),updated,user['id']))
                    return self.reply(200, {'backup':backup,'updated':updated})
                self.rate('backup', 30)
                data = self.body()
                books = data.get('books')
                if not isinstance(books, list) or len(books) > 300:
                    raise APIError(400, '书籍数量无效，最多 300 本')
                ids = set()
                for book in books:
                    if not isinstance(book, dict) or book.get('custom') is not True or book.get('system'):
                        raise APIError(400, '仅支持自定义书籍')
                    bid = book.get('id')
                    if not isinstance(bid, str) or not bid.startswith('custom-dict-') or len(bid) > 100 or bid in ids:
                        raise APIError(400, '书籍编号无效或重复')
                    ids.add(bid)
                    if not isinstance(book.get('name'), str) or not 0 < len(book['name']) <= 120:
                        raise APIError(400, '书名无效')
                    articles = book.get('articles')
                    if not isinstance(articles, list) or len(articles) > 10000:
                        raise APIError(400, '章节数据无效')
                    for article in articles:
                        if not isinstance(article, dict) or not isinstance(article.get('text'), str) or not isinstance(article.get('title'), str):
                            raise APIError(400, '章节数据无效')
                        if article.get('audioFileId'):
                            raise APIError(400, '含本地音频的书籍请使用设置中的 ZIP 备份')
                now = int(time.time())
                with connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    row = db.execute('SELECT data,updated FROM backups WHERE user_id=?', (user['id'],)).fetchone()
                    current = row['updated'] if row else None
                    previous_books=json.loads(row['data']).get('books',[]) if row else []
                    if data.get('expectedUpdated') != current:
                        raise APIError(409, '云端备份已更新，请刷新备份信息后重试')
                    now = max(now, (current or 0) + 1)
                    hydrate_books(books,user['id'],db)
                    try:sync_covers(db,user['id'],books)
                    except ValueError as e:raise APIError(400,str(e))
                    payload = json.dumps({'books': books}, ensure_ascii=False)
                    db.execute('INSERT INTO backups VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE SET data=excluded.data,updated=excluded.updated', (user['id'], payload, now))
                    enqueue_changed(db,user['id'],books,previous_books)
                return self.reply(200, {'updated': now, 'count': len(books)})
            raise APIError(404, '接口不存在')
        except APIError as e:
            self.reply(e.status, {'error': e.message})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception:
            self.reply(500, {'error': '服务暂时不可用，请稍后重试'})

if __name__ == '__main__':
    init_db()
    BookTranslationWorker(DB).start()
    CoverWorker(DB).start()
    ThreadingHTTPServer(('127.0.0.1', int(os.environ.get('PORT', '8787'))), Handler).serve_forever()
