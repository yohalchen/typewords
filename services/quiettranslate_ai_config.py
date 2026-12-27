"""Per-account QuietTranslate configuration, encrypted separately from the session DB."""
import json
import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit

MAX_CONFIG_BYTES = 8192

def init_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS quiettranslate_ai_configs (
        user_id INTEGER PRIMARY KEY, ciphertext BLOB NOT NULL
    )""")

def read_key():
    directory = os.environ.get("CREDENTIALS_DIRECTORY")
    if not directory:
        raise ValueError("missing credentials directory")
    key = (Path(directory) / "quiettranslate-ai").read_bytes()
    if len(key) != 32:
        raise ValueError("invalid encryption key")
    return key

def validate(payload, api_error):
    config = payload if isinstance(payload, dict) else {}
    if set(config) != {"endpoint", "model", "apiKey"}:
        raise api_error(400, "AI 配置字段无效")
    for field, limit in (("endpoint", 2048), ("model", 256), ("apiKey", 4096)):
        value = config.get(field)
        if not isinstance(value, str) or len(value.encode("utf-8", errors="replace")) > limit or any(ord(c) < 32 for c in value):
            raise api_error(400, "AI 配置字段无效")
    try:
        endpoint = urlsplit(config["endpoint"])
        if endpoint.scheme != "https" or not endpoint.hostname or endpoint.username is not None or endpoint.password is not None or endpoint.query or endpoint.fragment:
            raise ValueError("invalid endpoint")
    except ValueError:
        raise api_error(400, "账号同步仅支持 HTTPS API 地址") from None
    if not config["model"].strip() or not config["apiKey"].strip():
        raise api_error(400, "同步需要填写模型和 API 密钥")
    return config

def handle_ai_config(handler, method, connect, api_error):
    user_id = handler.user()["id"]
    handler.rate("quiettranslate-ai-config:" + str(user_id), 60, 60)
    if method == "DELETE":
        with connect() as db:
            db.execute("DELETE FROM quiettranslate_ai_configs WHERE user_id=?", (user_id,))
        return handler.reply(200, {"configuration": None})
    if method == "GET":
        with connect() as db:
            row = db.execute("SELECT ciphertext FROM quiettranslate_ai_configs WHERE user_id=?", (user_id,)).fetchone()
        if not row:
            return handler.reply(200, {"configuration": None})
    else:
        try:
            length = int(handler.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if not 0 < length <= MAX_CONFIG_BYTES:
            raise api_error(400, "AI 配置大小无效")
        config = validate(handler.body(), api_error)
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        aead = AESGCM(read_key())
        aad = ("quiettranslate-ai:v1:" + str(user_id)).encode()
        if method == "GET":
            encrypted = row["ciphertext"]
            if encrypted[:1] != b"\x01":
                raise ValueError("invalid encrypted record")
            config = json.loads(aead.decrypt(encrypted[1:13], encrypted[13:], aad))
        else:
            nonce = secrets.token_bytes(12)
            encrypted = b"\x01" + nonce + aead.encrypt(nonce, json.dumps(config, ensure_ascii=True).encode(), aad)
    except Exception:
        # Never include plaintext, ciphertext, or key material in errors or logging.
        raise api_error(503, "AI 配置暂时无法同步") from None
    if method == "PUT":
        with connect() as db:
            db.execute("""INSERT INTO quiettranslate_ai_configs (user_id,ciphertext) VALUES (?,?)
                       ON CONFLICT(user_id) DO UPDATE SET ciphertext=excluded.ciphertext""", (user_id, encrypted))
        return handler.reply(200, {"saved": True})
    return handler.reply(200, {"configuration": config})
