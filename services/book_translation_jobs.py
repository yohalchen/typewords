"""Durable, account-owned whole-book jobs. One fair, resumable background worker."""
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
import sqlite3
import threading
import time
from book_translations import hydrate_books, read_grid, sections, source_hash, split_translation_text
from translation import translate_one


def init_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS book_translation_jobs(
      user_id INTEGER NOT NULL,book_id TEXT NOT NULL,source TEXT NOT NULL,status TEXT NOT NULL,
      total INTEGER NOT NULL,completed INTEGER NOT NULL,chapters INTEGER NOT NULL,chapters_done INTEGER NOT NULL,
      attempts INTEGER NOT NULL,next_run REAL NOT NULL,lease_until REAL NOT NULL,updated REAL NOT NULL,error TEXT NOT NULL,
      PRIMARY KEY(user_id,book_id))''')

    db.execute('''CREATE TABLE IF NOT EXISTS book_translation_notifications(
      id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL,book_id TEXT NOT NULL,source TEXT NOT NULL,
      created REAL NOT NULL,read_at REAL NOT NULL DEFAULT 0,UNIQUE(user_id,book_id,source))''')
    db.execute('CREATE INDEX IF NOT EXISTS translation_notifications_unread ON book_translation_notifications(user_id,read_at,id)')
    # Upgrade existing completed jobs once; acknowledged events keep their read timestamp.
    db.execute("INSERT OR IGNORE INTO book_translation_notifications(user_id,book_id,source,created) SELECT user_id,book_id,source,updated FROM book_translation_jobs WHERE status='completed'")


def completion_notice(db,owner,bid,source):
    db.execute('INSERT OR IGNORE INTO book_translation_notifications(user_id,book_id,source,created) VALUES (?,?,?,?)',(owner,bid,source,time.time()))


def book_hash(book):
    source=[(str(a.get('id','')),a.get('title',''),sections(a.get('text',''))) for a in book.get('articles',[])]
    return hashlib.sha256(json.dumps(source,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def find_book(db,owner,bid):
    row=db.execute('SELECT data FROM backups WHERE user_id=?',(owner,)).fetchone()
    if not row:return None
    return next((b for b in json.loads(row[0]).get('books',[]) if str(b.get('id'))==bid),None)


def plan_book(db,owner,book):
    # This mutates only our in-memory snapshot. Cached translations are durable;
    # do not bump the book backup revision on every background batch.
    hydrate_books([book],owner,db)
    total=completed=chapters=chapters_done=0
    missing={}
    for article in book.get('articles',[]):
        source=sections(article.get('text',''));grid=read_grid(article,list(map(len,source)))
        count=done=0
        title=article.get('title','')
        if isinstance(title,str) and re.search('[a-zA-Z]',title):
            total+=1;count+=1
            if (article.get('titleTranslate') or '').strip():completed+=1;done+=1
            else:
                for piece in split_translation_text(title):
                    key=hashlib.sha256(piece.encode()).hexdigest()
                    if key not in missing and not db.execute('SELECT 1 FROM translations WHERE user_id=? AND hash=?',(owner,key)).fetchone():missing[key]=piece
        for i,paragraph in enumerate(source):
            for j,text in enumerate(paragraph):
                if not re.search('[a-zA-Z]',text):continue
                total+=1;count+=1
                if grid[i][j].strip():completed+=1;done+=1;continue
                for piece in split_translation_text(text):
                    key=hashlib.sha256(piece.encode()).hexdigest()
                    if key not in missing and not db.execute('SELECT 1 FROM translations WHERE user_id=? AND hash=?',(owner,key)).fetchone():missing[key]=piece
        if count:chapters+=1;chapters_done+=int(done==count)
    return {'total':total,'completed':completed,'chapters':chapters,'chapters_done':chapters_done},missing


def enqueue_job(db,owner,book,reset=False):
    bid=str(book['id']);fingerprint=book_hash(book)
    old=db.execute('SELECT source,status FROM book_translation_jobs WHERE user_id=? AND book_id=?',(owner,bid)).fetchone()
    if old and old[0]==fingerprint and old[1]!='cancelled' and not reset:return
    stats,missing=plan_book(db,owner,book)
    status='completed' if not missing else 'queued'
    db.execute('''INSERT INTO book_translation_jobs VALUES (?,?,?,?,?,?,?,?,0,0,0,?,'')
      ON CONFLICT(user_id,book_id) DO UPDATE SET source=excluded.source,status=excluded.status,total=excluded.total,
      completed=excluded.completed,chapters=excluded.chapters,chapters_done=excluded.chapters_done,
      attempts=0,next_run=0,lease_until=0,updated=excluded.updated,error='' ''',
      (owner,bid,fingerprint,status,stats['total'],stats['completed'],stats['chapters'],stats['chapters_done'],time.time()))
    if status=='completed':completion_notice(db,owner,bid,fingerprint)


def enqueue_changed(db,owner,books,previous):
    old={str(b['id']):book_hash(b) for b in previous}
    ids={str(b['id']) for b in books}
    for book in books:
        if old.get(str(book['id']))!=book_hash(book):enqueue_job(db,owner,book)
    for row in db.execute('SELECT book_id FROM book_translation_jobs WHERE user_id=?',(owner,)).fetchall():
        if row[0] not in ids:db.execute("UPDATE book_translation_jobs SET status='cancelled',lease_until=0,updated=? WHERE user_id=? AND book_id=?",(time.time(),owner,row[0]))


def job_view(db,owner,bid):
    row=db.execute('SELECT status,total,completed,chapters,chapters_done,updated,error FROM book_translation_jobs WHERE user_id=? AND book_id=?',(owner,bid)).fetchone()
    if not row:return None
    status,total,completed,chapters,chapters_done,updated,error=tuple(row)
    return {'book_id':bid,'status':status,'total':total,'completed':completed,'total_chapters':chapters,
      'completed_chapters':chapters_done,'percent':100 if status=='completed' else min(99,int(100*completed/total)) if total else 0,
      'updated':updated,'error':error}


class BookTranslationWorker:
    def __init__(self,path,translate_fn=None):
        self.path=path;self.translate=translate_fn or translate_one;self.stop=threading.Event()
    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=15);db.row_factory=sqlite3.Row
        try:
            with db:yield db
        finally:db.close()
    def recover(self):
        # Reconcile already opted-in jobs after a source-fingerprint upgrade (e.g. title support).
        with self.db() as db:
            for owner,bid,fingerprint in db.execute("SELECT user_id,book_id,source FROM book_translation_jobs WHERE status!='cancelled'").fetchall():
                book=find_book(db,owner,bid)
                if book and book_hash(book)!=fingerprint:enqueue_job(db,owner,book,reset=True)
        with self.db() as db:db.execute("UPDATE book_translation_jobs SET status='queued',lease_until=0,next_run=0 WHERE status='running'")
    def cache(self,owner,text,value):
        if not isinstance(value,str) or not value.strip():return
        with self.db() as db:db.execute('INSERT OR REPLACE INTO translations VALUES (?,?,?,?)',(owner,hashlib.sha256(text.encode()).hexdigest(),value.strip(),int(time.time())))
    def translate_batch(self,owner,texts):
        # Adjacent short lines can share one request only when boundaries survive exactly.
        # Otherwise translate separately rather than guessing which Chinese line belongs where.
        result=self.translate('\n'.join(texts))
        lines=result.split('\n') if isinstance(result,str) else []
        if len(lines)==len(texts) and all(line.strip() for line in lines):
            for text,value in zip(texts,lines):self.cache(owner,text,value)
            return len(texts)
        if len(texts)==1:return 0
        def one(text):
            try:
                value=self.translate(text)
                if isinstance(value,str) and value.strip():self.cache(owner,text,value);return 1
            except Exception:pass
            return 0
        with ThreadPoolExecutor(max_workers=2) as pool:return sum(pool.map(one,texts))
    def step(self):
        now=time.time()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute("SELECT * FROM book_translation_jobs WHERE status IN ('queued','running','retrying') AND next_run<=? AND lease_until<=? ORDER BY updated,user_id,book_id LIMIT 1",(now,now)).fetchone()
            if not row:return False
            job=dict(row);owner=job['user_id'];bid=job['book_id'];fingerprint=job['source']
            db.execute("UPDATE book_translation_jobs SET status='running',lease_until=?,updated=? WHERE user_id=? AND book_id=?",(now+120,now,owner,bid))
        try:
            with self.db() as db:
                book=find_book(db,owner,bid)
                if not book:
                    db.execute("UPDATE book_translation_jobs SET status='cancelled',lease_until=0 WHERE user_id=? AND book_id=?",(owner,bid));return True
                if book_hash(book)!=fingerprint:enqueue_job(db,owner,book,reset=True);return True
                stats,missing=plan_book(db,owner,book)
            batches=[];texts=[];size=0
            for text in missing.values():
                if texts and (len(texts)>=8 or size+len(text)+1>850):
                    batches.append(texts);texts=[];size=0
                    if len(batches)>=3:break
                texts.append(text);size+=len(text)+1
            if texts:batches.append(texts)
            def translate_group(group):
                try:return self.translate_batch(owner,group)
                except Exception:return 0
            with ThreadPoolExecutor(max_workers=3) as pool:
                successes=sum(pool.map(translate_group,batches))
            with self.db() as db:
                current=db.execute('SELECT source,status FROM book_translation_jobs WHERE user_id=? AND book_id=?',(owner,bid)).fetchone()
                if not current or current[0]!=fingerprint or current[1]=='cancelled':return True
                book=find_book(db,owner,bid)
                if not book:return True
                if book_hash(book)!=fingerprint:enqueue_job(db,owner,book,reset=True);return True
                stats,missing=plan_book(db,owner,book)
                if not missing:status='completed';attempts=0;next_run=0;error=''
                elif successes:status='queued';attempts=0;next_run=time.time()+.25;error=''
                else:
                    attempts=job['attempts']+1;status='paused' if attempts>=8 else 'retrying'
                    next_run=time.time()+min(900,15*2**min(attempts,6))
                    error='翻译服务暂不可用，后台稍后自动重试；已完成部分已保存'
                db.execute('''UPDATE book_translation_jobs SET status=?,total=?,completed=?,chapters=?,chapters_done=?,
                  attempts=?,next_run=?,lease_until=0,updated=?,error=? WHERE user_id=? AND book_id=? AND source=?''',
                  (status,stats['total'],stats['completed'],stats['chapters'],stats['chapters_done'],attempts,next_run,time.time(),error,owner,bid,fingerprint))
                if status=='completed':completion_notice(db,owner,bid,fingerprint)
        except Exception:
            with self.db() as db:
                attempts=job['attempts']+1
                db.execute("UPDATE book_translation_jobs SET status=?,attempts=?,next_run=?,lease_until=0,updated=?,error=? WHERE user_id=? AND book_id=? AND source=? AND status!='cancelled'",
                  ('paused' if attempts>=8 else 'retrying',attempts,time.time()+min(900,15*2**min(attempts,6)),time.time(),
                   '翻译服务暂不可用，后台稍后自动重试；已完成部分已保存',owner,bid,fingerprint))
        return True
    def run(self):
        self.recover()
        while not self.stop.is_set():
            try:active=self.step()
            except Exception:active=False
            self.stop.wait(.25 if active else 1)
    def start(self):
        thread=threading.Thread(target=self.run,name='book-translation-worker',daemon=True);thread.start();return thread
