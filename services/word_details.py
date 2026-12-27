"""Public dictionary enrichment from Wiktionary/Kaikki; same-origin clients, bounded persistent cache."""
import copy,html,json,os,re,sqlite3,time,urllib.error,urllib.parse,urllib.request
from pathlib import Path
from threading import BoundedSemaphore,Lock
from ecdict_data import lookup_word
SEED_DB=os.environ.get('TYPEWORDS_WORD_DETAILS_SEED','/opt/typewords-data/word-details-seed.sqlite3')
MAX_BYTES=2*1024*1024
_slots=BoundedSemaphore(3)
_locks=[Lock() for _ in range(64)]

def clean(value,limit=1200):
    return re.sub(r'<[^>]*>','',html.unescape(str(value or ''))).strip()[:limit]

def source_url(word):return 'https://en.wiktionary.org/wiki/'+urllib.parse.quote(word,safe='')+'#English'

def fetch_entry(word):
    parts=[word[0],word[:2],word+'.jsonl']
    url='https://kaikki.org/dictionary/English/meaning/'+'/'.join(urllib.parse.quote(p,safe='') for p in parts)
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    req=urllib.request.Request(url,headers={'User-Agent':'TypeWords/1.0 (cached dictionary; '+os.environ.get('TYPEWORDS_ORIGIN','https://example.com')+')','Accept':'application/json,application/x-ndjson'})
    try:
        with urllib.request.build_opener(NoRedirect).open(req,timeout=7) as response:
            if int(response.headers.get('Content-Length','0'))>MAX_BYTES:raise ValueError('Dictionary entry too large')
            raw=response.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:raise ValueError('Dictionary entry too large')
        entries=[json.loads(line) for line in raw.decode('utf-8').splitlines() if line.strip()]
        return [e for e in entries if e.get('lang_code')=='en' and e.get('word','').casefold()==word.casefold()][:12]
    except urllib.error.HTTPError as error:
        if error.code==404:return []
        raise

def extract(entries,word):
    sounds=[];examples={};origins=[];parts=[]
    token=re.compile(r'(?<![A-Za-z])'+re.escape(word)+r'(?![A-Za-z])',re.I)
    for entry in entries:
        sounds.extend(entry.get('sounds',[]))
        origin=entry.get('etymology_text','')
        if origin:
            lines=[s.strip() for s in origin.splitlines() if s.strip()]
            # New Wiktextract trees precede the human-readable etymology sentence.
            if lines and lines[0]=='Etymology tree':
                starts=[i for i,s in enumerate(lines) if re.match(r'^(From |Borrowed |Compound |Blend |Equivalent |Surface |Origin |Uncertain |Probably )',s)]
                lines=lines[starts[-1]:] if starts else []
            text=clean('\n'.join(lines),900)
            if text and text not in origins:origins.append(text)
        for template in entry.get('etymology_templates',[]):
            args=template.get('args',{});name=template.get('name','')
            start=2 if name in ('affix','af','suffix','prefix','compound','confix','blend') else 3 if name=='ety' and str(args.get('2','')).lstrip(':') in ('af','affix','suffix','prefix','compound','blend') else 0
            if start:
                candidates=[clean(re.sub(r'<[^>]*>','',str(args[str(i)])),70) for i in range(start,start+8) if str(i) in args]
                if 2<=len(candidates)<=5 and all(re.fullmatch(r"[A-Za-z][A-Za-z '-]*|-?[A-Za-z]+-?",p) for p in candidates):parts=candidates;break
        for sense in entry.get('senses',[]):
            for example in sense.get('examples',[]):
                text=clean(example.get('text'),500)
                if 8<=len(text)<=220 and token.search(text) and '[...]' not in text:
                    examples.setdefault(text,{'c':text,'cn':clean(example.get('translation') or example.get('english'),500)})
    def ipa(preferred):
        options=[s for s in sounds if s.get('ipa') and any(t in preferred for t in s.get('tags',[]))]
        return clean(options[0]['ipa'],160).strip('/[]') if options else ''
    uk=ipa({'Received-Pronunciation','UK','UK-English','Southern-England','Standard-Southern-British'})
    us=ipa({'General-American','US','US-English','Canada'})
    if not uk and not us:
        generic=next((s.get('ipa') for s in sounds if s.get('ipa')),None)
        us=clean(generic,160).strip('/[]') if generic else ''
    out={'sentences':sorted(examples.values(),key=lambda s:len(s['c']))[:3],
         'etymology':[{'t':word,'d':text} for text in origins[:2]],'mnemonics':[]}
    if uk:out['phonetic0']=uk
    if us:out['phonetic1']=us
    if uk or us:out['phoneticSource']='Wiktionary'
    if parts:
        suffixes={'-al':'形容词后缀：与…有关','-ly':'副词后缀','-ness':'名词后缀：状态或性质','-less':'缺少…的','-ful':'充满…的','-able':'能够…的','-er':'人或事物的后缀','-ist':'从事…的人'}
        hints=[]
        for part in parts:
            meaning=suffixes.get(part,'')
            if not meaning and not part.startswith('-'):
                base=lookup_word(part)
                if base:meaning='；'.join(re.split(r'[，,;；\n]',base.get('trans',[{}])[0].get('cn',''))[:2]).strip()[:25]
            hints.append(part+('（'+meaning+'）' if meaning else ''))
        out['mnemonics']=[{'t':'构词拆解','d':' + '.join(hints)}]
    if entries:out['detailSources']=[{'name':'Wiktionary / Kaikki','url':source_url(word),'license':'CC BY-SA 4.0','licenseUrl':'https://creativecommons.org/licenses/by-sa/4.0/'}]
    return out

def seed_word(word):
    if not Path(SEED_DB).is_file():return {}
    with sqlite3.connect('file:'+SEED_DB+'?mode=ro',uri=True,timeout=2) as db:
        row=db.execute('SELECT data FROM seed WHERE word=?',(word.lower(),)).fetchone()
    return json.loads(row[0]) if row else {}

def merge(base,*extras):
    out=copy.deepcopy(base)
    for extra in extras:
        for key in ('phonetic0','phonetic1','phoneticSource'):
            if extra.get(key):out[key]=extra[key]
        for field in ('sentences','phrases','etymology','mnemonics','detailSources'):
            rows=[*out.get(field,[]),*extra.get(field,[])]
            out[field]=list({json.dumps(v,sort_keys=True,ensure_ascii=False):v for v in rows}.values())
        if extra.get('relWords',{}).get('rels'):out['relWords']=extra['relWords']
    out['sentences']=sorted(out.get('sentences',[]),key=lambda s:len(s.get('c','')))[:3]
    return out

def get_word_details(word,cache_path,fetcher=None):
    base=lookup_word(word)
    if base is None:return None
    canonical=base['word'];seed=seed_word(canonical);cached={};stamp=0
    with sqlite3.connect(cache_path,timeout=5) as db:
        db.execute('CREATE TABLE IF NOT EXISTS word_details(word TEXT PRIMARY KEY,data TEXT NOT NULL,updated REAL NOT NULL)')
        row=db.execute('SELECT data,updated FROM word_details WHERE word=?',(canonical.lower(),)).fetchone()
        if row:cached=json.loads(row[0]);stamp=row[1]
    ttl=30*86400 if cached.get('detailSources') else 6*3600
    failed=False
    if time.time()-stamp>=ttl and re.fullmatch(r"[A-Za-z][A-Za-z' -]{0,79}",canonical):
        with _locks[hash(canonical.lower())%len(_locks)]:
            # Recheck after another request may have filled the same shared public cache.
            with sqlite3.connect(cache_path,timeout=5) as db:
                row=db.execute('SELECT data,updated FROM word_details WHERE word=?',(canonical.lower(),)).fetchone()
            if row and time.time()-row[1]<(30*86400 if json.loads(row[0]).get('detailSources') else 6*3600):cached=json.loads(row[0])
            elif _slots.acquire(timeout=.2):
                try:
                    cached=extract((fetcher or fetch_entry)(canonical),canonical)
                    with sqlite3.connect(cache_path,timeout=5) as db:
                        db.execute('INSERT OR REPLACE INTO word_details VALUES (?,?,?)',(canonical.lower(),json.dumps(cached,ensure_ascii=False),time.time()))
                        count=db.execute('SELECT count(*) FROM word_details').fetchone()[0]
                        if count>20000:db.execute('DELETE FROM word_details WHERE word IN (SELECT word FROM word_details ORDER BY updated LIMIT ?)',(count-20000,))
                except Exception:failed=True
                finally:_slots.release()
            else:failed=True
    result=merge(base,seed,cached)
    result['detailStatus']='partial' if failed else 'ready'
    if failed:result['detailWarning']='扩展词典暂时无法连接，已保留现有资料，可点击重试。'
    return result
