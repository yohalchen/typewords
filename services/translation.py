"""Bounded US-server translation; per-result callbacks preserve successful work."""
import json
import time
import urllib.parse
import urllib.request
import urllib.error
import math
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore, Lock

_slots = BoundedSemaphore(3)
_pace = Lock()
_last_request = 0.0
_rate_limited_until = 0.0

class UpstreamRateLimited(RuntimeError):
    pass

def rate_limit_remaining():
    with _pace:
        return max(0, math.ceil(_rate_limited_until - time.monotonic()))

def translate_one(text, *, source='en', target='zh-CN'):
    global _last_request, _rate_limited_until
    url = 'https://translate.googleapis.com/translate_a/single?' + urllib.parse.urlencode({
        'client': 'gtx', 'sl': source, 'tl': target, 'dt': 't', 'q': text})
    request = urllib.request.Request(url, headers={'User-Agent': 'TypeWords/1.0', 'Accept': 'application/json'})
    if not _slots.acquire(timeout=1):raise RuntimeError('翻译繁忙，请稍后重试')
    try:
        for attempt in range(2):
            try:
                with _pace:
                    if time.monotonic() < _rate_limited_until:
                        raise UpstreamRateLimited('Google 翻译暂时限流')
                    delay=.2-(time.monotonic()-_last_request)
                    if delay>0:time.sleep(delay)
                    _last_request=time.monotonic()
                with urllib.request.urlopen(request, timeout=6) as response:
                    result = json.loads(response.read(256000))
                translated = ''.join(row[0] for row in result[0] if row and isinstance(row[0], str)).strip()
                if not translated:raise ValueError('Empty translation')
                return translated
            except urllib.error.HTTPError as error:
                if error.code == 429:
                    try:retry=float(error.headers.get('Retry-After','60'))
                    except (ValueError,TypeError):retry=60
                    if not math.isfinite(retry):retry=60
                    with _pace:
                        _rate_limited_until=max(_rate_limited_until,time.monotonic()+max(60,retry))
                    raise UpstreamRateLimited('Google 翻译暂时限流') from None
                if attempt or error.code not in (500,502,503,504):raise
                try:retry=float(error.headers.get('Retry-After','0.6'))
                except (ValueError,TypeError):retry=.6
                if retry>2:raise
                time.sleep(max(.3,retry))
            except (urllib.error.URLError,TimeoutError,ConnectionError):
                if attempt:raise
                time.sleep(.6)
    finally:_slots.release()

def translate_many(texts,on_result=None, *, target='zh'):
    def one(item):
        index,text=item
        try:
            translated = translate_one(text, source='zh-CN', target='en') if target == 'en' else translate_one(text)
            if on_result:on_result(index,translated)
            return translated
        except Exception:return None
    with ThreadPoolExecutor(max_workers=3) as executor:
        results=list(executor.map(one,enumerate(texts)))
    if all(value is None for value in results) and rate_limit_remaining():
        raise UpstreamRateLimited('Google 翻译暂时限流')
    return results
