"""Small TypeWords plugin: short-lived, music-only HS256 access grants.
Uses the existing verified account; no passwords, email or cookie in the JWT.
"""
import base64
import hashlib
import hmac
import json
import time

AUDIENCE = 'typemusic'
TOKEN_SECONDS = 300

def issue_music_token(user_id, origin, secret, now=None):
    if not isinstance(secret, str) or len(secret) < 64:
        raise ValueError('music authentication not configured')
    if not isinstance(user_id, int) or isinstance(user_id, bool) or user_id <= 0:
        raise ValueError('invalid user')
    if not origin.startswith('https://'):
        raise ValueError('invalid issuer')
    timestamp = int(time.time() if now is None else now)
    def encode(data):
        return base64.urlsafe_b64encode(json.dumps(data, separators=(',', ':')).encode()).decode().rstrip('=')
    header = encode({'alg': 'HS256', 'typ': 'JWT'})
    claims = encode({'iss': origin.rstrip('/'), 'sub': str(user_id), 'aud': AUDIENCE,
                     'scope': 'music', 'iat': timestamp, 'exp': timestamp + TOKEN_SECONDS})
    message = header + '.' + claims
    signature = base64.urlsafe_b64encode(hmac.new(secret.encode(), message.encode(), hashlib.sha256).digest()).decode().rstrip('=')
    return {'token': message + '.' + signature, 'expiresAt': timestamp + TOKEN_SECONDS}

def handle_music_token(handler, origin, secret):
    user = handler.user()  # Existing service rejects revoked/unverified sessions.
    handler.rate('typemusic-token', 30, 60)
    handler.body(limit=1024)
    if not secret or len(secret) < 64:
        return handler.reply(503, {'error': '音乐服务尚未配置'})
    return handler.reply(200, issue_music_token(user['id'], origin, secret))
