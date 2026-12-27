"""Authenticated callers supply the owner. Azure-only TTS, private bounded disk cache."""
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit
from xml.sax.saxutils import escape
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
import urllib.request

FORMAT = 'audio-24khz-48kbitrate-mono-mp3'
MAX_AUDIO = 2 * 1024 * 1024
_LOCKS = [threading.Lock() for _ in range(64)]
_NETWORK = threading.BoundedSemaphore(3)
_CACHE_SCHEMA_LOCK = threading.Lock()

class SpeechError(Exception):
    pass

@dataclass(frozen=True)
class Config:
    key: str = field(repr=False)
    endpoint: str
    us_voice: str = 'en-US-JennyNeural'
    uk_voice: str = 'en-GB-SoniaNeural'
    daily_chars: int = 50000


def config_from_env():
    key = os.environ.get('AZURE_SPEECH_KEY', '').strip()
    region = os.environ.get('AZURE_SPEECH_REGION', '').strip().lower()
    endpoint = os.environ.get('AZURE_SPEECH_ENDPOINT', '').strip()
    if not key or any(c in key for c in '\r\n'):
        raise SpeechError('微软语音尚未配置')
    if not re.fullmatch(r'[a-z][a-z0-9-]{1,40}', region):
        raise SpeechError('微软语音区域配置无效')
    if endpoint:
        try:
            u = urlsplit(endpoint)
            port = u.port
        except ValueError: raise SpeechError('微软语音终结点配置无效')
        if u.scheme != 'https' or u.username or u.password or port not in (None,443) or u.query or u.fragment:
            raise SpeechError('微软语音终结点配置无效')
        host = u.hostname or ''
        if not re.fullmatch(r'[a-z0-9-]+\.(?:cognitiveservices\.azure\.(?:com|cn|us)|api\.cognitive\.(?:microsoft\.com|azure\.cn)|tts\.speech\.(?:microsoft\.com|azure\.(?:cn|us)))', host):
            raise SpeechError('只允许微软官方语音终结点')
        if host.endswith('.cognitiveservices.azure.com') or host.endswith('.cognitiveservices.azure.cn') or host.endswith('.cognitiveservices.azure.us'):
            endpoint = f'https://{host}/cognitiveservices/v1'
        else:
            suffix = 'azure.cn' if host.endswith('.azure.cn') else 'azure.us' if host.endswith('.azure.us') else 'microsoft.com'
            endpoint = f'https://{region}.tts.speech.{suffix}/cognitiveservices/v1'
    else:
        if region.startswith('china'):
            suffix = 'azure.cn'
        elif region.startswith('usgov'):
            suffix = 'azure.us'
        else:
            suffix = 'microsoft.com'
        endpoint = f'https://{region}.tts.speech.{suffix}/cognitiveservices/v1'
    us = os.environ.get('AZURE_SPEECH_VOICE_US','en-US-JennyNeural')
    uk = os.environ.get('AZURE_SPEECH_VOICE_UK','en-GB-SoniaNeural')
    if not re.fullmatch(r'en-US-[A-Za-z0-9-]{1,70}',us) or not re.fullmatch(r'en-GB-[A-Za-z0-9-]{1,70}',uk):
        raise SpeechError('微软英语音色配置无效')
    try: daily = int(os.environ.get('TYPEWORDS_SPEECH_DAILY_CHAR_LIMIT','50000'))
    except ValueError: raise SpeechError('语音每日额度配置无效')
    if not 1 <= daily <= 10000000: raise SpeechError('语音每日额度配置无效')
    return Config(key, endpoint, us, uk, daily)

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def synthesize(config, text, voice, accent):
    lang = 'en-GB' if accent == 'uk' else 'en-US'
    ssml = f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="{lang}"><voice name="{voice}">{escape(text)}</voice></speak>'
    req = urllib.request.Request(config.endpoint, data=ssml.encode(), method='POST', headers={
        'Ocp-Apim-Subscription-Key': config.key, 'Content-Type':'application/ssml+xml',
        'X-Microsoft-OutputFormat':FORMAT, 'User-Agent':'TypeWords-Speech/1.0',
    })
    if not _NETWORK.acquire(timeout=.1): raise SpeechError('语音服务繁忙，请稍后重试')
    try:
        opener=urllib.request.build_opener(_NoRedirect())
        with opener.open(req,timeout=8) as response:
            content_type=response.headers.get('Content-Type','').split(';')[0].lower()
            audio=response.read(MAX_AUDIO+1)
        if content_type not in ('audio/mpeg','audio/mp3') or not audio or len(audio)>MAX_AUDIO:
            raise SpeechError('微软语音未返回有效音频')
        if not (audio.startswith(b'ID3') or (len(audio)>1 and audio[0]==255 and audio[1]&224==224)):
            raise SpeechError('微软语音未返回有效音频')
        return audio
    except SpeechError: raise
    except Exception:
        # Never expose vendor headers, keys, URLs containing text, or response bodies.
        raise SpeechError('微软语音暂不可用，请尝试设备本地朗读') from None
    finally: _NETWORK.release()

class SpeechCache:
    def __init__(self,path,max_bytes=256*1024*1024,owner_bytes=32*1024*1024,ttl=30*86400):
        self.path=str(path);self.max_bytes=max_bytes;self.owner_bytes=owner_bytes;self.ttl=ttl
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        with _CACHE_SCHEMA_LOCK, self.db() as db:
            db.execute('PRAGMA auto_vacuum=INCREMENTAL')
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''CREATE TABLE IF NOT EXISTS audio(owner INTEGER NOT NULL, hash TEXT NOT NULL, audio BLOB NOT NULL, size INTEGER NOT NULL, created REAL NOT NULL, accessed REAL NOT NULL, PRIMARY KEY(owner,hash));
              CREATE INDEX IF NOT EXISTS audio_lru ON audio(accessed);
              CREATE TABLE IF NOT EXISTS usage(day TEXT PRIMARY KEY, chars INTEGER NOT NULL);''')
        os.chmod(self.path,0o600)
    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=10)
        try:
            with db:yield db
        finally:db.close()
    def get(self,owner,digest,now):
        with self.db() as db:
            row=db.execute('SELECT audio,created FROM audio WHERE owner=? AND hash=?',(owner,digest)).fetchone()
            if row and row[1]>now-self.ttl:
                db.execute('UPDATE audio SET accessed=? WHERE owner=? AND hash=?',(now,owner,digest))
                return row[0]
            if row:db.execute('DELETE FROM audio WHERE owner=? AND hash=?',(owner,digest))
    def reserve(self,chars,limit,now):
        day=time.strftime('%Y-%m-%d',time.gmtime(now))
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            current=db.execute('SELECT chars FROM usage WHERE day=?',(day,)).fetchone()
            if (current[0] if current else 0)+chars>limit:raise SpeechError('今日云端朗读额度已用完，请使用设备本地朗读')
            db.execute('INSERT INTO usage VALUES (?,?) ON CONFLICT(day) DO UPDATE SET chars=chars+excluded.chars',(day,chars))
            db.execute('DELETE FROM usage WHERE day<?',(time.strftime('%Y-%m-%d',time.gmtime(now-31*86400)),))
    def put(self,owner,digest,audio,now):
        if len(audio)>min(self.owner_bytes,self.max_bytes):return
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM audio WHERE created<=?',(now-self.ttl,))
            db.execute('DELETE FROM audio WHERE owner=? AND hash=?',(owner,digest))
            total=db.execute('SELECT COALESCE(SUM(size),0) FROM audio WHERE owner=?',(owner,)).fetchone()[0]
            while total+len(audio)>self.owner_bytes:
                row=db.execute('SELECT hash,size FROM audio WHERE owner=? ORDER BY accessed,hash LIMIT 1',(owner,)).fetchone()
                db.execute('DELETE FROM audio WHERE owner=? AND hash=?',(owner,row[0]));total-=row[1]
            total=db.execute('SELECT COALESCE(SUM(size),0) FROM audio').fetchone()[0]
            while total+len(audio)>self.max_bytes:
                row=db.execute('SELECT owner,hash,size FROM audio ORDER BY accessed,owner,hash LIMIT 1').fetchone()
                db.execute('DELETE FROM audio WHERE owner=? AND hash=?',(row[0],row[1]));total-=row[2]
            db.execute('INSERT INTO audio VALUES (?,?,?,?,?,?)',(owner,digest,audio,len(audio),now,now))
        with self.db() as db:db.execute('PRAGMA incremental_vacuum(256)')

def get_speech(owner,text,accent,cache_path):
    if type(owner) is not int or owner<1:raise SpeechError('朗读账号无效')
    if not isinstance(text,str) or not text.strip() or len(text)>2000 or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',text):
        raise SpeechError('朗读内容长度或格式无效')
    if accent not in ('us','uk'):raise SpeechError('英语发音选项无效')
    text=text.strip();config=config_from_env()
    voice=config.uk_voice if accent=='uk' else config.us_voice
    digest=hashlib.sha256(json.dumps(['azure',config.endpoint,voice,FORMAT,text],ensure_ascii=False).encode()).hexdigest()
    cache=SpeechCache(cache_path)
    lock=_LOCKS[int(hashlib.sha256(f'{owner}:{digest}'.encode()).hexdigest(),16)%len(_LOCKS)]
    if not lock.acquire(timeout=10):raise SpeechError('语音服务繁忙，请稍后重试')
    try:
        now=time.time();audio=cache.get(owner,digest,now)
        if audio:return audio,True
        cache.reserve(len(text),config.daily_chars,now)
        audio=synthesize(config,text,voice,accent)
        cache.put(owner,digest,audio,now)
        return audio,False
    finally:lock.release()
