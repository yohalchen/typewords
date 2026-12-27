"""Private persistent covers: embedded images first, bounded public metadata lookup second."""
import base64
import hashlib
import html
import json
import re
import sqlite3
import struct
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import urllib.error
from book_translation_jobs import find_book
MAX_IMAGE=512*1024

def init_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS book_covers(user_id INTEGER NOT NULL,book_id TEXT NOT NULL,
      image BLOB,mime TEXT,status TEXT NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,next_run REAL NOT NULL DEFAULT 0,
      source TEXT NOT NULL DEFAULT '',kind TEXT NOT NULL DEFAULT '',source_url TEXT NOT NULL DEFAULT '',updated REAL NOT NULL,
      PRIMARY KEY(user_id,book_id))''')

def image_type(data):
    if not isinstance(data,bytes) or not 24<=len(data)<=MAX_IMAGE:raise ValueError('封面大小无效')
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        width,height=struct.unpack('>II',data[16:24]);mime='image/png'
    elif data.startswith(b'\xff\xd8'):
        cursor=2;width=height=0;mime='image/jpeg'
        while cursor+4<=len(data):
            if data[cursor]!=255:break
            marker=data[cursor+1];cursor+=2
            if marker in (0xd8,0xd9):continue
            if marker in (0xda,0x00):break
            size=int.from_bytes(data[cursor:cursor+2],'big')
            if size<2 or cursor+size>len(data):break
            if marker in (0xc0,0xc1,0xc2,0xc3,0xc5,0xc6,0xc7,0xc9,0xca,0xcb,0xcd,0xce,0xcf) and size>=7:
                height,width=struct.unpack('>HH',data[cursor+3:cursor+7]);break
            cursor+=size
    else:raise ValueError('封面仅支持 JPEG/PNG 图片')
    if not 1<=width<=6000 or not 1<=height<=6000 or width*height>12000000:raise ValueError('封面尺寸无效')
    return mime

def metadata(book):
    return {'title':str(book.get('name',''))[:120],'author':str(book.get('author') or '')[:160],
      'isbn':re.sub('[^0-9Xx]','',str(book.get('isbn') or ''))[:13]}
def signature(book):return hashlib.sha256(json.dumps(metadata(book),sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def cover_url(owner,bid,version=0):return '/api/book-cover?'+urllib.parse.urlencode({'book':bid,'owner':owner,'v':str(version)})

def put_image(db,owner,bid,data,kind='epub',source='',source_url=''):
    mime=image_type(data) if kind!='generated' else 'image/svg+xml'
    db.execute('''INSERT INTO book_covers(user_id,book_id,image,mime,status,source,kind,source_url,updated)
      VALUES (?,?,?,?,'ready',?,?,?,?) ON CONFLICT(user_id,book_id) DO UPDATE SET image=excluded.image,mime=excluded.mime,
      status='ready',attempts=0,next_run=0,source=excluded.source,kind=excluded.kind,source_url=excluded.source_url,updated=excluded.updated''',
      (owner,bid,data,mime,source,kind,source_url,time.time()))

def decode_cover(value):
    if not isinstance(value,str) or len(value)>MAX_IMAGE*4//3+100:raise ValueError('封面过大或格式无效')
    match=re.fullmatch(r'data:image/(?:jpeg|png);base64,([A-Za-z0-9+/=]+)',value)
    if not match:raise ValueError('封面格式无效，仅支持JPEG/PNG图片')
    try:data=base64.b64decode(match[1],validate=True)
    except Exception:raise ValueError('封面格式无效') from None
    image_type(data)
    return data

def cover_source(kind,url=''):
    return url or {'manual':'手动上传封面','epub':'EPUB 内嵌封面'}.get(kind,'自动书名封面')

def sync_covers(db,owner,books):
    changed=False;ids=set()
    for book in books:
        bid=str(book.get('id',''))
        if not book.get('custom') or book.get('system') or not bid.startswith('custom-dict-'):continue
        ids.add(bid);cover=book.get('cover') or '';fingerprint=signature(book)
        if not isinstance(cover,str):raise ValueError('封面格式无效')
        if cover.startswith('data:'):
            data=decode_cover(cover)
            existing=db.execute('SELECT kind FROM book_covers WHERE user_id=? AND book_id=?',(owner,bid)).fetchone()
            # Normal backup/import writes may not overwrite a manually chosen cover.
            # Replacements use the explicit, authenticated metadata endpoint.
            if not existing or existing[0]!='manual':
                put_image(db,owner,bid,data,kind='manual' if book.get('coverManual') is True else 'epub',source=fingerprint)
            cover=cover_url(owner,bid);book['cover']=cover;changed=True
        row=db.execute('SELECT status,source,kind,source_url,updated FROM book_covers WHERE user_id=? AND book_id=?',(owner,bid)).fetchone()
        managed=not cover or cover.startswith('/api/book-cover?') or bool(row and row[2]=='manual')
        if not managed:
            db.execute('DELETE FROM book_covers WHERE user_id=? AND book_id=?',(owner,bid))
            continue
        if managed and (not row or (row[2] in ('','generated') and row[1]!=fingerprint)):
            db.execute('''INSERT INTO book_covers(user_id,book_id,status,source,updated) VALUES (?,?,'queued',?,?)
              ON CONFLICT(user_id,book_id) DO UPDATE SET status='queued',attempts=0,next_run=0,source=excluded.source,updated=excluded.updated''',(owner,bid,fingerprint,time.time()))
            row=db.execute('SELECT status,source,kind,source_url,updated FROM book_covers WHERE user_id=? AND book_id=?',(owner,bid)).fetchone()
        if managed and row:
            if row[2]=='manual' and book.get('coverManual') is not True:book['coverManual']=True;changed=True
            value=cover_url(owner,bid,row[4])
            for key,value in {'cover':value,'coverSource':cover_source(row[2],row[3])}.items():
                if book.get(key)!=value:book[key]=value;changed=True
    for (bid,) in db.execute('SELECT book_id FROM book_covers WHERE user_id=?',(owner,)).fetchall():
        if bid not in ids:db.execute('DELETE FROM book_covers WHERE user_id=? AND book_id=?',(owner,bid))
    return changed

def normalize(text):return ''.join(c for c in unicodedata.normalize('NFKC',text).casefold() if c.isalnum())
def pick_match(meta,docs):
    title=normalize(meta['title']);author=normalize(meta['author']);isbn=meta['isbn'];matches=[]
    for doc in docs:
        if type(doc.get('cover_i')) is not int or doc['cover_i']<=0:continue
        exact_isbn=bool(isbn and isbn in doc.get('isbn',[]))
        if not exact_isbn and normalize(str(doc.get('title','')))!=title:continue
        if author and not exact_isbn and not any(normalize(str(a))==author for a in doc.get('author_name',[])):continue
        if not re.fullmatch(r'/works/OL\d+W',str(doc.get('key',''))):continue
        if exact_isbn:return doc
        matches.append(doc)
    # A title alone is insufficient when different authors have books with that title.
    if not author and len({tuple(sorted(normalize(str(a)) for a in d.get('author_name',[]))) for d in matches})>1:return None
    return matches[0] if matches else None

class NoRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections=3
    max_repeats=2
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        parsed=urllib.parse.urlsplit(newurl)
        host=parsed.hostname or ''
        if parsed.scheme!='https' or parsed.username or parsed.password or parsed.port not in (None,443):return None
        if host not in ('openlibrary.org','covers.openlibrary.org','archive.org') and not host.endswith('.archive.org'):return None
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def fetch_public_cover(meta):
    # Fixed official hosts, no arbitrary user URL fetching. One worker paces requests below 1/s.
    params={'title':meta['title'],'fields':'key,title,author_name,cover_i,isbn','limit':5}
    if meta['author']:params['author']=meta['author']
    if len(meta['isbn']) in (10,13):params={'q':'isbn:'+meta['isbn'],'fields':params['fields'],'limit':5}
    opener=urllib.request.build_opener(NoRedirect())
    def get(url,limit):
        request=urllib.request.Request(url,headers={'User-Agent':'TypeWordsBookCovers/1.0','Accept':'application/json,image/jpeg'})
        with opener.open(request,timeout=8) as response:
            data=response.read(limit+1)
            if len(data)>limit:raise ValueError('封面响应过大')
            return data
    docs=json.loads(get('https://openlibrary.org/search.json?'+urllib.parse.urlencode(params),128*1024)).get('docs',[])
    chosen=pick_match(meta,docs)
    if not chosen:return None
    time.sleep(1.1)
    try:data=get('https://covers.openlibrary.org/b/id/'+str(chosen['cover_i'])+'-M.jpg?default=false',MAX_IMAGE)
    except urllib.error.HTTPError as e:
        if e.code==404:return None
        raise
    image_type(data)
    return data,'https://openlibrary.org'+chosen['key']

def generated_cover(book):
    meta=metadata(book);title=meta['title'];lines=[title[i:i+16] for i in range(0,min(len(title),96),16)]
    text=''.join('<text x="34" y="'+str(145+i*38)+'" font-size="27" fill="white">'+html.escape(line)+'</text>' for i,line in enumerate(lines))
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="360" height="520" viewBox="0 0 360 520"><rect width="360" height="520" fill="#315b69"/><rect x="18" y="18" width="324" height="484" fill="none" stroke="#9cc5c2"/><g font-family="sans-serif">'+text+'<text x="34" y="460" font-size="17" fill="#d4e7df">'+html.escape(meta['author'][:28] or 'MY READING COLLECTION')+'</text></g></svg>').encode()

class CoverWorker:
    def __init__(self,path,fetch=None):self.path=path;self.fetch=fetch or fetch_public_cover;self.stop=threading.Event()
    def db(self):return sqlite3.connect(self.path,timeout=15)
    def step(self):
        db=self.db()
        try:
            with db:
                db.execute('BEGIN IMMEDIATE')
                row=db.execute("SELECT user_id,book_id,source,attempts FROM book_covers WHERE status IN ('queued','retrying') AND next_run<=? ORDER BY updated LIMIT 1",(time.time(),)).fetchone()
                if not row:return False
                owner,bid,fingerprint,attempts=row;book=find_book(db,owner,bid)
                if not book:db.execute('DELETE FROM book_covers WHERE user_id=? AND book_id=?',(owner,bid));return True
                db.execute("UPDATE book_covers SET status='running' WHERE user_id=? AND book_id=?",(owner,bid))
            try:
                found=self.fetch(metadata(book));failed=False
            except Exception:found=None;failed=True
            with db:
                db.execute('BEGIN IMMEDIATE')
                current=find_book(db,owner,bid)
                status=db.execute('SELECT status,source FROM book_covers WHERE user_id=? AND book_id=?',(owner,bid)).fetchone()
                if not current or not status or status!=('running',fingerprint):return True
                if signature(current)!=fingerprint:
                    db.execute("UPDATE book_covers SET status='queued',source=?,attempts=0,next_run=0 WHERE user_id=? AND book_id=?",(signature(current),owner,bid));return True
                if found:put_image(db,owner,bid,found[0],kind='openlibrary',source=fingerprint,source_url=found[1])
                else:
                    # Show a saved book-title cover even if matching/network lookup fails.
                    data=generated_cover(current)
                    put_image(db,owner,bid,data,kind='generated',source=fingerprint)
                    if failed and attempts<3:
                        db.execute("UPDATE book_covers SET status='retrying',attempts=?,next_run=? WHERE user_id=? AND book_id=?",(attempts+1,time.time()+60*2**attempts,owner,bid))
            return True
        finally:db.close()
    def run(self):
        db=self.db()
        try:
            with db:db.execute("UPDATE book_covers SET status='queued' WHERE status='running'")
        finally:db.close()
        while not self.stop.is_set():
            try:active=self.step()
            except Exception:active=False
            self.stop.wait(2.2 if active else 3)
    def start(self):
        thread=threading.Thread(target=self.run,daemon=True,name='book-cover-worker');thread.start();return thread


def cover_views(db,owner):
    return {bid:{'cover':cover_url(owner,bid,updated),'coverSource':cover_source(kind,url),'coverManual':kind=='manual'} for bid,updated,kind,url in db.execute('SELECT book_id,updated,kind,source_url FROM book_covers WHERE user_id=?',(owner,))}
